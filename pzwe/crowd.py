"""How many zombies live in each 8x8 block of a new map: as many as the game puts among as many rooms.

The end of a cell's header has a number for each block. In the game's own map (42.23) it is 0 outside the towns and 1.7-2.4 on the
average inside them, 7 to 10 at the very most. LIKE is what the 44 800 built-up blocks of that map have, by the share of the 5x5
blocks around that is floor of rooms (all floors above the ground together: 1.0 is as much floor as ground). The numbers are whole,
so 1.5 is 1 in one block and 2 in the next one. `zombies` of the map (90 = as in the game) makes all of them bigger or smaller."""
from __future__ import annotations

import math
import os
import zlib
from functools import lru_cache
from pathlib import Path

from . import basecell, lotbin

SIDE, BLOCK, R = 32, 8, 2
USUAL, MOST = 90, 10  # the setting that means «as in the game»; the biggest number of the game's map
LIKE = [(0, 0), (.025, .77), (.075, 1.24), (.125, 1.48), (.2, 1.62), (.3, 1.75), (.5, 1.89), (.7, 1.98), (.9, 2.1), (1.1, 2.2), (1.5, 2.55), (2, 3.04)]
WILD = .05  # a stray one in the woods of a map of nature: one block of twenty


def like(share: float) -> float:
    """The number the game has where this share is built up."""
    for (a, u), (b, v) in zip(LIKE, LIKE[1:]):
        if share <= b:
            return u + (v - u) * (share - a) / (b - a)
    return LIKE[-1][1]


@lru_cache(maxsize=8192)
def _floors(path: str, _stamp: int, _size: int) -> tuple | None:
    """Squares of rooms above the ground in each block of a cell, x * 32 + y; None: no rooms."""
    out = [0] * (SIDE * SIDE)
    for r in lotbin.parse_header(Path(path).read_bytes()).rooms:
        if r.level < 0:
            continue
        for x, y, w, h in r.rects:
            for i in range(max(0, x // BLOCK), min(SIDE, (x + w - 1) // BLOCK + 1)):
                a = min(x + w, (i + 1) * BLOCK) - max(x, i * BLOCK)
                for j in range(max(0, y // BLOCK), min(SIDE, (y + h - 1) // BLOCK + 1)):
                    out[i * SIDE + j] += a * (min(y + h, (j + 1) * BLOCK) - max(y, j * BLOCK))
    return tuple(out) if any(out) else None


def _cell(folder: Path, cx: int, cy: int) -> tuple | None:
    f = folder / f"{cx}_{cy}.lotheader"
    try:
        s = f.stat()
    except OSError:
        return None
    return _floors(str(f), s.st_mtime_ns, s.st_size)


def numbers(folder: Path, cx: int, cy: int, zombies: int = USUAL, wild: bool = False) -> bytes:
    """The 1024 numbers of a cell of the map in this folder (its neighbours count too)."""
    near = {(i, j): _cell(folder, cx + i, cy + j) for i in (-1, 0, 1) for j in (-1, 0, 1)}
    times, out = max(0, zombies) / USUAL, bytearray(SIDE * SIDE)
    if not times or not wild and not any(near.values()):
        return bytes(out)
    n = SIDE + 2 * R
    # sums over the 5x5 blocks around, by a table of running totals
    total = [[0] * (n + 1) for _ in range(n + 1)]
    for i in range(n):
        x = i - R
        row = 0
        for j in range(n):
            y = j - R
            c = near[(x // SIDE), (y // SIDE)]
            row += c[x % SIDE * SIDE + y % SIDE] if c else 0
            total[i + 1][j + 1] = total[i][j + 1] + row
    k, area = 2 * R + 1, ((2 * R + 1) * BLOCK) ** 2
    for i in range(SIDE):
        for j in range(SIDE):
            got = total[i + k][j + k] - total[i][j + k] - total[i + k][j] + total[i][j]
            v = (like(got / area) if got else WILD if wild else 0) * times
            if v:
                chance = zlib.crc32(b"%d,%d" % (cx * SIDE + i, cy * SIDE + j)) / 2 ** 32
                out[i * SIDE + j] = min(max(MOST, round(MOST * times)), 255, math.floor(v + chance))
    return bytes(out)


def of(p: dict, folder: Path, cx: int, cy: int) -> bytes:
    m = p["new_map"]
    return numbers(folder, cx, cy, m.get("zombies", USUAL), m.get("base", "blank") != "blank")


def write(p: dict, out: Path) -> int:
    """Put the numbers into the headers of the finished cells of the new map; what the person painted stays on top."""
    from . import cellrules, newmap
    n, own, world = 0, newmap.own_cells(p), basecell.world(p)
    for f in sorted(out.glob("*.lotheader")):
        cx, cy = map(int, f.stem.split("_"))
        if (cx, cy) not in own and basecell.in_game(world, cx, cy):
            continue
        s, raw = f.stat(), f.read_bytes()
        end = cellrules.painted(p, cx, cy, of(p, out, cx, cy) if (cx, cy) in own else bytes(lotbin.CHUNKS))  # or an empty cell round it
        if raw[-lotbin.CHUNKS:] != end:
            f.write_bytes(raw[:-lotbin.CHUNKS] + end)
            os.utime(f, ns=(s.st_atime_ns, s.st_mtime_ns))  # bigmap.copy_cells knows its files by the time
            n += 1
    return n


def seen(p: dict, mod_id: str, cx: int, cy: int) -> bytes | None:
    """The numbers of a cell of the new map for the window: of the built mod, before that of the drawn base."""
    from . import house_copy
    built = house_copy.map_dir(mod_id)
    if (built / f"{cx}_{cy}.lotheader").exists():
        return of(p, built, cx, cy)
    d = basecell.folder(basecell.world(p), cx, cy)
    return of(p, d, cx, cy) if d else None
