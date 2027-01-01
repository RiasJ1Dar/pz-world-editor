"""The game's compiled cells, read and written without any other program.

  X_Y.lotheader        "LOTH", 1, tile names, chunk size 8x8, levels, rooms, buildings, 1024 bytes of zombie density
  world_X_Y.lotpack    "LOTP", 1, 1024 chunks: offsets, then every square bottom level first (x outer, y inner);
                       -1, n skips n empty squares; k + 1, room, k tile numbers is a square
  chunkdata_X_Y.bin    0, 1, then per chunk (y outer, x inner) one code or 2 + 64 flags of the ground level

Whole numbers are 32-bit little-endian, offsets 64-bit. A game cell read and written again is the same byte for byte.
"""
from __future__ import annotations

import struct
from array import array
from functools import lru_cache
from pathlib import Path

from . import tileprops
from .config import GAME_MAPS
from .lotsrc import CELL, CHUNK, CHUNKS_PER_SIDE, Header, Pack, Room, density_text, density_values, names

CHUNKS = CHUNKS_PER_SIDE * CHUNKS_PER_SIDE
MAP = "Muldraugh, KY"
SQUARES = CHUNK * CHUNK
MIN_LEVEL, MAX_LEVEL = -32, 31
SOLID, NORTH, WEST, WATER, ROOM, NOTHING = 1, 2, 4, 8, 16, 32
_CODES = {0: 0, SOLID: 1, WATER: 3, ROOM: 4, NOTHING: 5}  # flags of a whole chunk -> its one-byte code
_FLAGS = {c: f for f, c in _CODES.items()}


class LotError(ValueError):
    pass


class _Reader:
    def __init__(self, data: bytes, magic: bytes):
        self.b, self.at = data, 0
        self.version = 0
        if data[:4] == magic:
            self.at = 4
            self.version = self.int()
        else:
            self.version = self.int()
        if self.version not in (0, 1):
            raise LotError(f"невідома версія файлу карти: {self.version}")

    def int(self) -> int:
        self.at += 4
        return struct.unpack_from("<i", self.b, self.at - 4)[0]

    def ints(self, n: int) -> tuple:
        self.at += 4 * n
        return struct.unpack_from(f"<{n}i", self.b, self.at - 4 * n)

    def text(self) -> str:
        end = self.b.index(b"\n", self.at)
        s = self.b[self.at:end].decode("utf-8", "replace")
        self.at = end + 1
        return s


def parse_header(data: bytes) -> Header:
    try:
        r = _Reader(data, b"LOTH")
        tiles = [r.text().strip() for _ in range(r.int())]
        if r.version == 0:
            r.at += 1
        if r.ints(2) != (CHUNK, CHUNK):
            raise LotError("клітинка не з Build 42: чанк не 8×8")
        mn, mx = r.ints(2) if r.version else (0, r.int() - 1)
        rooms = []
        for _ in range(r.int()):
            name, level = r.text(), r.int()
            rects = [r.ints(4) for _ in range(r.int())]
            rooms.append(Room(name, level, rects, [r.ints(3) for _ in range(r.int())]))
        buildings = [list(r.ints(r.int())) for _ in range(r.int())]
    except (struct.error, ValueError) as ex:
        raise ex if isinstance(ex, LotError) else LotError("файл .lotheader обірваний") from None
    zombies = data[r.at:r.at + CHUNKS]
    if len(zombies) != CHUNKS:
        raise LotError("файл .lotheader обірваний")
    return Header(r.version, mn, mx, tiles, rooms, buildings, density_text(zombies))


def header_bytes(h: Header) -> bytes:
    def i(*v):
        return struct.pack(f"<{len(v)}i", *v)

    def s(v):
        return v.encode("utf-8") + b"\n"

    if not MIN_LEVEL <= h.min_level <= h.max_level <= MAX_LEVEL:
        raise LotError(f"рівні {h.min_level}…{h.max_level}: у грі від {MIN_LEVEL} до {MAX_LEVEL}")
    out = [b"LOTH", i(1, len(h.tiles)), *(s(t) for t in h.tiles), i(CHUNK, CHUNK, h.min_level, h.max_level, len(h.rooms))]
    for n, room in enumerate(h.rooms):
        for x, y, w, d in room.rects:
            if min(w, d) < 1:  # over the edge of the cell is fine: the game's own houses do that
                raise LotError(f"кімната {n} ({room.name}) порожня")
        out += [s(room.name), i(room.level, len(room.rects)), *(i(*q) for q in room.rects),
                i(len(room.objects)), *(i(*o) for o in room.objects)]
    out.append(i(len(h.buildings)))
    for b in h.buildings:
        if any(not 0 <= q < len(h.rooms) for q in b):
            raise LotError("будівля посилається на кімнату, якої немає")
        out.append(i(len(b), *b))
    zombies = density_values(h.density_text)
    if len(zombies) != CHUNKS or any(not 0 <= v <= 255 for v in zombies):
        raise LotError("густина зомбі: треба 1024 числа від 0 до 255")
    return b"".join(out) + bytes(zombies)


def parse_pack(data: bytes, h: Header, raw: bool = False) -> Pack:
    """The squares of a cell; tile numbers and levels come from its header. Room numbers are those of the header's
    outlines (room_squares), with raw=True those written in the file."""
    r = _Reader(data, b"LOTP")
    if r.int() != CHUNKS:
        raise LotError("розмір клітинки не 256×256 квадратів")
    offsets = struct.unpack_from(f"<{CHUNKS}q", data, r.at)
    n, tiles = SQUARES * (h.max_level - h.min_level + 1), h.tiles
    p = Pack(r.version, h.min_level, h.max_level)
    shift = {k: array("i") for k in range(4)}
    try:
        for start in offsets:
            words = shift[start % 4]  # a chunk starts at any 4-byte step from the table; keep one view per remainder
            if not words:
                words.frombytes(data[start % 4:start % 4 + (len(data) - start % 4) // 4 * 4])
            at, pos, chunk = start // 4, 0, {}
            while pos < n:
                k = words[at]
                if k == -1:
                    pos += max(1, words[at + 1])
                    at += 2
                elif k < 2:
                    pos, at = pos + 1, at + 1
                else:
                    chunk[pos] = (words[at + 1], [tiles[t] for t in words[at + 2:at + 1 + k]])
                    pos, at = pos + 1, at + 1 + k
            if pos != n:
                raise LotError("чанк клітинки має зайві квадрати")
            p.chunks.append(chunk)
    except IndexError:
        raise LotError("файл .lotpack обірваний або не від цього .lotheader") from None
    if not raw:
        for chunk in p.chunks:
            for pos, (room, ts) in chunk.items():
                if room != -1:
                    chunk[pos] = (-1, ts)
        for (x, y, z), i in room_squares(h).items():
            chunk = p.chunks[x // CHUNK * CHUNKS_PER_SIDE + y // CHUNK]
            pos = (z - h.min_level) * SQUARES + x % CHUNK * CHUNK + y % CHUNK
            if pos in chunk:
                chunk[pos] = (i, chunk[pos][1])
    return p


def pack_bytes(p: Pack, tiles: list[str]) -> bytes:
    if len(p.chunks) != CHUNKS:
        raise LotError("клітинка має складатися з 1024 чанків")
    number = {t: i for i, t in enumerate(tiles)}
    n = SQUARES * (p.max_level - p.min_level + 1)
    words, offsets, base = array("i"), [], 12 + 8 * CHUNKS
    for chunk in p.chunks:
        offsets.append(base + 4 * len(words))
        at = 0
        for pos in sorted(chunk):
            room, ts = chunk[pos]
            if not ts:
                continue
            if not 0 <= pos < n:
                raise LotError("квадрат поза рівнями клітинки")
            if pos > at:
                words.extend((-1, pos - at))
            words.extend((len(ts) + 1, room))
            words.extend(number[t] for t in ts)
            at = pos + 1
        if at < n:
            words.extend((-1, n - at))
    return b"LOTP" + struct.pack("<2i", 1, CHUNKS) + struct.pack(f"<{CHUNKS}q", *offsets) + words.tobytes()


def used_tiles(p: Pack) -> list[str]:
    """The tile names a cell uses, in the order of the game's files (by bytes)."""
    return sorted({t for c in p.chunks for _, ts in c.values() for t in ts}, key=lambda t: t.encode("utf-8"))


# ---------------------------------------------------------------- navigation (chunkdata)

def parse_nav(data: bytes) -> list[bytes]:
    """1024 x 64 flags, chunk = cy * 32 + cx, square = y * 8 + x."""
    if data[:2] != b"\0\1":
        raise LotError("невідомий файл chunkdata")
    out, at = [], 2
    for _ in range(CHUNKS):
        code = data[at] if at < len(data) else 255
        at += 1
        if code == 2:
            out.append(data[at:at + SQUARES])
            at += SQUARES
        elif code in _FLAGS:
            out.append(bytes([_FLAGS[code]]) * SQUARES)
        else:
            raise LotError("файл chunkdata пошкоджений")
    if at != len(data):
        raise LotError("файл chunkdata пошкоджений")
    return out


def nav_bytes(chunks: list[bytes]) -> bytes:
    out = [b"\0\1"]
    for c in chunks:
        code = _CODES.get(c[0]) if c.count(c[0]) == SQUARES else None
        out.append(b"\2" + bytes(c) if code is None else bytes([code]))
    return b"".join(out)


@lru_cache(maxsize=60000)
def tile_flags(tile: str) -> int:
    """What a tile adds to its square, the way the game itself works it out."""
    p = tileprops.props(tile)
    f = 0
    if "water" in p:
        f |= WATER
    elif "tree" not in p and ("solid" in p or "solidtrans" in p or any(k.startswith("stairs") for k in p)):
        f |= SOLID
    for d, bit in (("N", NORTH), ("W", WEST)):
        if f"Hoppable{d}" in p:
            f |= bit << 8  # a low fence takes the edge back
            f &= ~bit
        elif any(k in p for k in (f"Wall{d}", f"Wall{d}Trans", "WallNW", "WallNWTrans", f"DoorWall{d}", f"window{d}",
                                  f"Window{d}", f"TallHoppable{d}")):
            f |= bit
    return f


def room_squares(h: Header, z: int | None = None) -> dict[tuple[int, int, int], int]:
    """{(x, y, level): room number} from the outlines in the header: the only place the game takes rooms from.
    The room numbers inside the game's own .lotpack files are of no use, the game does not read them."""
    out = {}
    for i, r in enumerate(h.rooms):
        if z is None or r.level == z:
            for x, y, w, d in r.rects:
                for X in range(max(0, x), min(CELL, x + w)):
                    for Y in range(max(0, y), min(CELL, y + d)):
                        out[X, Y, r.level] = i
    return out


def nav_flags(h: Header, p: Pack) -> list[bytes]:
    """The navigation flags of a cell worked out from its tiles and rooms."""
    rooms, base = room_squares(h, 0), -p.min_level * SQUARES
    over = {(x + i, y + j, 0) for r in h.guests if r.level == 0 for x, y, w, d in r.rects for i in range(w) for j in range(d)}
    out = []
    for cy in range(CHUNKS_PER_SIDE):
        for cx in range(CHUNKS_PER_SIDE):
            chunk, flags = p.chunks[cx * CHUNKS_PER_SIDE + cy], bytearray(SQUARES)
            some = {pos % SQUARES for pos in chunk}
            for pos in range(SQUARES):
                x, y = divmod(pos, CHUNK)
                f = 0
                if pos not in some:
                    f = NOTHING
                elif base + pos in chunk:
                    for t in chunk[base + pos][1]:
                        f |= tile_flags(t)
                    f = f & 63 & ~(f >> 8)
                    if f & WATER:
                        f &= ~SOLID
                if (at := (cx * CHUNK + x, cy * CHUNK + y, 0)) in rooms or at in over:
                    f = f & ~NOTHING | ROOM
                flags[y * CHUNK + x] = f
            out.append(bytes(flags))
    return out


# ---------------------------------------------------------------- a cell on disk

def load(directory, cx: int, cy: int) -> tuple[Header, Pack]:
    d, n = Path(directory), names(cx, cy)
    h = parse_header((d / n["header"]).read_bytes())
    return h, load_pack(d, cx, cy, h)


def load_pack(directory, cx: int, cy: int, h: Header) -> Pack:
    """The squares of a cell. An empty pack stands for the game's own squares, as it does in the game."""
    d, n = Path(directory), names(cx, cy)
    data = (d / n["pack"]).read_bytes()
    game = GAME_MAPS / MAP / n["pack"]
    if data == empty_pack(h) and game.exists():
        data = game.read_bytes()
        whole = parse_header((game.parent / n["header"]).read_bytes())
        h = Header(**{**vars(h), "tiles": whole.tiles, "min_level": whole.min_level, "max_level": whole.max_level})
    return parse_pack(data, h)


def empty_pack(h: Header) -> bytes:
    return _empty_pack(h.min_level, h.max_level)


@lru_cache(maxsize=64)
def _empty_pack(low: int, high: int) -> bytes:
    return pack_bytes(Pack(1, low, high, [{} for _ in range(CHUNKS)]), [])


def is_shell(directory, cx: int, cy: int) -> bool:
    d, n = Path(directory), names(cx, cy)
    f = d / n["pack"]
    return f.exists() and f.stat().st_size == len(_empty_pack(0, 0)) and (d / n["header"]).exists() \
        and f.read_bytes() == empty_pack(parse_header((d / n["header"]).read_bytes()))


def save_shell(directory, cx: int, cy: int, h: Header) -> dict:
    """A cell of rooms and zombie density only: with an empty pack and no navigation file the game takes the squares
    from the map below (CellLoader.LoadCellBinaryChunk goes on to it for every square that is still empty)."""
    d, n = Path(directory), names(cx, cy)
    d.mkdir(parents=True, exist_ok=True)
    data = {n["header"]: header_bytes(h), n["pack"]: empty_pack(h)}
    for name, b in data.items():
        (d / name).write_bytes(b)
    (d / n["chunkdata"]).unlink(missing_ok=True)
    return {"ok": True, "cell": [cx, cy], "files": list(data), "bytes": sum(map(len, data.values()))}


# The game still thinks in old cells of 300x300 squares here: a map folder gives rooms and zombie density to old cell
# (a, b) only when it has the new cells (a * 300 // 256, b * 300 // 256) and (that + 1, that + 1) (MapFiles.postLoad);
# everywhere else the rooms and the density of the map below count, whatever the folder's own header says. And once an
# old cell is the folder's, the rooms of the map below are gone from all of it, so the folder must have every new
# cell it lies on.
OLD = 300


def old_cells_of(have: set[tuple[int, int]]) -> set[tuple[int, int]]:
    """The old cells a map folder with these cells takes over."""
    out = set()
    for x, y in have:
        for a in range(x * CELL // OLD, (x * CELL + CELL - 1) // OLD + 1):
            for b in range(y * CELL // OLD, (y * CELL + CELL - 1) // OLD + 1):
                p, q = a * OLD // CELL, b * OLD // CELL
                if (p, q) in have and (p + 1, q + 1) in have:
                    out.add((a, b))
    return out


def cells_under(a: int, b: int) -> set[tuple[int, int]]:
    """The new cells an old cell lies on, with the two that make it the folder's."""
    p, q = a * OLD // CELL, b * OLD // CELL
    return {(x, y) for x in range(p, max(p + 1, (a * OLD + OLD - 1) // CELL) + 1)
            for y in range(q, max(q + 1, (b * OLD + OLD - 1) // CELL) + 1)}


def complete(have: set[tuple[int, int]], wanted: set[tuple[int, int]] = frozenset()) -> set[tuple[int, int]]:
    """The cells a map folder must have so that the wanted old cells are its own and no room of the map gets lost."""
    out = set(have)
    todo = set(wanted) | old_cells_of(out)
    done: set[tuple[int, int]] = set()
    while todo:
        for a, b in todo:
            out |= cells_under(a, b)
        done |= todo
        todo = old_cells_of(out) - done
    return out


_flags: dict[tuple, list[bytes]] = {}  # those of the cells read last, as they are on the disk


def note_flags(directory, cx: int, cy: int, h: Header, p: Pack) -> None:
    """For who has just read a cell and is going to change it and save(base=) it: the cell need not be read once more for its flags."""
    key = str(directory), cx, cy, (Path(directory) / names(cx, cy)["pack"]).stat().st_mtime_ns
    if key not in _flags:
        _flags[key] = nav_flags(h, p)
        while len(_flags) > 16:
            del _flags[next(iter(_flags))]


def _flags_of(directory: str, cx: int, cy: int, stamp: int) -> list[bytes]:
    return _flags.get((directory, cx, cy, stamp)) or nav_flags(*load(directory, cx, cy))


def save(directory, cx: int, cy: int, h: Header, p: Pack, base=None) -> dict:
    """Write the three files of a cell. base: a folder with the same cell before the change (the game's own): squares
    whose flags did not change keep the flags they have there."""
    d, n = Path(directory), names(cx, cy)
    flags = nav_flags(h, p)
    if base is not None and (Path(base) / n["chunkdata"]).exists():
        old = parse_nav((Path(base) / n["chunkdata"]).read_bytes())
        was = _flags_of(str(base), cx, cy, (Path(base) / n["pack"]).stat().st_mtime_ns)
        flags = [a if a_old == mine else bytes(o if w == m else m for o, w, m in zip(a, a_old, mine))
                 for a, a_old, mine in zip(old, was, flags)]
    h.version = p.version = 1
    h.tiles = used_tiles(p)
    h.min_level, h.max_level = p.min_level, p.max_level
    data = {n["header"]: header_bytes(h), n["pack"]: pack_bytes(p, h.tiles), n["chunkdata"]: nav_bytes(flags)}
    d.mkdir(parents=True, exist_ok=True)
    for name, b in data.items():
        (d / name).write_bytes(b)
    return {"ok": True, "cell": [cx, cy], "files": list(data), "bytes": sum(map(len, data.values()))}
