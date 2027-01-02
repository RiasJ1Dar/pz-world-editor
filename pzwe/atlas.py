"""The in-game map (key M): worldmap.xml and worldmap.xml.bin of a map folder.

The game reads the .bin when it is there, and asks for the .xml first. If a map folder of a mod has anything for a cell,
the game takes nothing for that cell from the maps below it (ISMapDefinitions.lua), so a mod that changes a cell brings
the whole cell: the game's outlines with the project's changes. worldmap-forest.xml is a second file of the same kind.

A feature is (type, rings, properties): ("Polygon", [[(x, y), …], …], [(name, value), …]); points count from the corner
of the cell. A feature may go over the edge of its cell.
The small-scale picture of the map (pyramid.zip) is drawn by the game's authors and stays as it is.
"""
from __future__ import annotations

import math
import shutil
import struct
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import quoteattr

from . import basecell, lotsrc
from .config import GAME_MAPS

CELL = 256
MARK = "<!-- PZ World Editor -->"  # a map without it belongs to somebody else and is left alone
FILES = ("worldmap.xml", "worldmap-forest.xml")
POINTS_MAX = 32767  # shorts per cell: the game keeps the offset of a ring in a signed short


class _Reader:
    def __init__(self, data: bytes):
        self.d, self.i = data, 0

    def take(self, fmt: str) -> tuple:
        v = struct.unpack_from("<" + fmt, self.d, self.i)
        self.i += struct.calcsize("<" + fmt)
        return v

    def feature(self, words: list[str] | None) -> tuple | None:
        """One feature; without `words` only step over it."""
        kind, rings = self.take("hB")
        geometry = []
        for _ in range(rings):
            n, = self.take("h")
            if words is None:
                self.i += 4 * n
            else:
                v = self.take(f"{2 * n}h")
                geometry.append(list(zip(v[0::2], v[1::2])))
        n, = self.take("B")
        if words is None:
            self.i += 4 * n
            return None
        v = self.take(f"{2 * n}h")
        return words[kind], geometry, [(words[a], words[b]) for a, b in zip(v[0::2], v[1::2])]


@lru_cache(maxsize=8)
def _index(path: str, _stamp: int) -> tuple[bytes, list[str], dict[tuple[int, int], int]]:
    data = Path(path).read_bytes()
    if data[:4] != b"IGMB":
        raise ValueError(f"не файл карти гри: {Path(path).name}")
    r = _Reader(data)
    r.i = 4
    version, size, width, height = r.take("4i")
    if version != 2 or size != CELL:
        raise ValueError(f"карта гри не від Build 42: {Path(path).name}")
    words = []
    for _ in range(r.take("i")[0]):
        n, = r.take("h")
        words.append(data[r.i:r.i + n].decode("utf-8"))
        r.i += n
    where = {}
    for _ in range(width * height):
        at = r.i
        x, = r.take("i")
        if x == -1:
            continue
        y, n = r.take("2i")
        where[x, y] = at
        for _ in range(n):
            r.feature(None)
    return data, words, where


def _open(path: Path):
    return _index(str(path), path.stat().st_mtime_ns)


def cells(path: Path) -> list[tuple[int, int]]:
    return list(_open(path)[2])


def read_cell(path: Path, cx: int, cy: int) -> list[tuple]:
    """The features of a cell in a .bin file ([] when it has none)."""
    if not path.exists():
        return []
    data, words, where = _open(path)
    if (cx, cy) not in where:
        return []
    r = _Reader(data)
    r.i = where[cx, cy] + 8
    return [r.feature(words) for _ in range(r.take("i")[0])]


def to_bytes(maps: dict[tuple[int, int], list[tuple]]) -> bytes:
    """The .bin of these cells."""
    x0, x1 = min(x for x, _ in maps), max(x for x, _ in maps)
    y0, y1 = min(y for _, y in maps), max(y for _, y in maps)
    words: dict[str, int] = {}
    body = bytearray()
    for y in range(y0, y1 + 1):
        for x in range(x0, x1 + 1):
            if (x, y) not in maps:
                body += struct.pack("<i", -1)
                continue
            features = maps[x, y]
            if sum(2 * len(ring) for _, rings, _ in features for ring in rings) > POINTS_MAX:
                raise ValueError(f"Забагато контурів на карті гри в клітинці {x},{y}")
            body += struct.pack("<3i", x, y, len(features))
            for kind, rings, props in features:
                body += struct.pack("<hB", words.setdefault(kind, len(words)), len(rings))
                for ring in rings:
                    body += struct.pack(f"<h{2 * len(ring)}h", len(ring), *(v for p in ring for v in p))
                body += struct.pack("<B", len(props))
                for a, b in props:
                    body += struct.pack("<2h", words.setdefault(a, len(words)), words.setdefault(b, len(words)))
    head = b"IGMB" + struct.pack("<5i", 2, CELL, x1 - x0 + 1, y1 - y0 + 1, len(words))
    for w in words:
        b = w.encode("utf-8")
        head += struct.pack("<h", len(b)) + b
    return head + bytes(body)


def to_xml(maps: dict[tuple[int, int], list[tuple]]) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>', f'<world version="1.0" cellSize="{CELL}">', MARK, SHOWN]
    for (x, y), features in sorted(maps.items()):
        out.append(f' <cell x="{x}" y="{y}">')
        for kind, rings, props in features:
            out.append(f'  <feature>\n   <geometry type="{kind}">')
            for ring in rings:
                out.append("    <coordinates>" + "".join(f'<point x="{a}" y="{b}"/>' for a, b in ring) + "</coordinates>")
            out.append("   </geometry>\n   <properties>")
            out += [f"    <property name={quoteattr(a)} value={quoteattr(b)}/>" for a, b in props]
            out.append("   </properties>\n  </feature>")
        out.append(" </cell>")
    return "\n".join(out + ["</world>", ""])


# The game cuts the polygons of a cell into triangles when it shows them, a street seven times over (for every distance), and keeps the
# place of the first corner in a signed short: past 32767 corners the map breaks the whole game. A street made of little steps gets there.
CORNERS = 30000
STREET, OTHER = 34, 3  # corners of triangles for one point of a polygon, no fewer than the game makes of ours
BLOCK = 2  # squares in a block the streets of a map are made of
SIMPLER = ((1.5, 0), (1.5, 6), (1.5, 12), (2, 20), (2, 40), (3, 60))  # squares a border may move to become straight; patches and holes of fewer blocks go
ROOM = 8  # the game makes room for the triangles by the points of the outer ring: with its holes a polygon has no more than so many times those



def weight(features: list[tuple]) -> int:
    """How many corners of triangles the game makes of a cell, or a little more."""
    return sum(len(r) * (STREET if any(a == "highway" for a, _ in props) else OTHER) for kind, rings, props in features if kind == "Polygon" for r in rings)


def _straight(pts: list, far: float) -> list:
    """A line with fewer points, nowhere farther than that from the old one; its ends stay."""
    keep, todo = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while todo:
        a, b = todo.pop()
        (x, y), (u, v) = pts[a], pts[b]
        dx, dy = u - x, v - y
        long = math.hypot(dx, dy)
        worst, at = far, None
        for i in range(a + 1, b):
            p, q = pts[i][0] - x, pts[i][1] - y
            d = abs(p * dy - q * dx) / long if long else math.hypot(p, q)
            if d > worst:
                worst, at = d, i
        if at is not None:
            keep.add(at)
            todo += [(a, at), (at, b)]
    return [pts[i] for i in sorted(keep)]


def _area(ring: list) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1])) / 2


def _joined(blocks: set) -> set:
    """A slanting path is blocks touching at corners: one more block at each corner makes it whole."""
    more = set()
    for x, y in blocks:
        for d in (1, -1):
            if (x + d, y + 1) in blocks and (x + d, y) not in blocks and (x, y + 1) not in blocks:
                more.add((x, y + 1))
    return blocks | more


def _patches(blocks: set) -> list[set]:
    """The blocks that hold together side by side."""
    left, out = set(blocks), []
    while left:
        todo, one = [left.pop()], set()
        while todo:
            x, y = q = todo.pop()
            one.add(q)
            for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if n in left:
                    left.discard(n)
                    todo.append(n)
        out.append(one)
    return out


def _pieces(blocks: set, x: int, y: int, side: int, far: float, least: int) -> list[list[list]]:
    """The outlines of the blocks in a square piece of the cell, each with its holes."""
    out = []
    for patch in _patches({q for q in blocks if x <= q[0] < x + side and y <= q[1] < y + side}):
        if len(patch) < least:
            continue
        rings = sorted((r for r in outline(patch) if _area(r) > 0 or -_area(r) >= least), key=_area, reverse=True)
        new = []
        for ring in rings:
            edge = [i for i, (a, b) in enumerate(ring) if a in (x, x + side) or b in (y, y + side)]  # where it goes on in the next piece
            if len(edge) < 2:
                i = edge[0] if edge else 0
                edge = sorted({i, max(range(len(ring)), key=lambda j: math.dist(ring[i], ring[j]))})
            line = [(a * BLOCK, b * BLOCK) for a, b in ring]
            one = []
            for i, j in zip(edge, edge[1:] + [edge[0] + len(ring)]):
                one += _straight([line[k % len(line)] for k in range(i, j + 1)], far)[:-1]
            new.append(one if len(one) > 2 and _area(one) * _area(line) > 0 else line)
        if side > 1 and sum(map(len, new)) > ROOM * len(new[0]):
            half = side // 2
            out += [p for i in (0, half) for j in (0, half) for p in _pieces(patch, x + i, y + j, half, far, 0)]
        else:
            out.append(new)
    return out


def streets(features: list[tuple], far: float = SIMPLER[0][0], least: int = 0) -> list[tuple]:
    """The same features, and the streets made of rectangles of blocks have outlines instead: fewer points, and no steps on a slant."""
    blocks: dict = {}
    rest = []
    for f in features:
        r = f[1][0]
        xs, ys = {a for a, _ in r}, {b for _, b in r}
        if len(f[1]) == 1 and len(r) == 4 and len(xs) == len(ys) == 2 and not any(v % BLOCK for v in xs | ys) and any(a == "highway" for a, _ in f[2]):
            blocks.setdefault(tuple(f[2]), set()).update((i, j) for i in range(min(xs) // BLOCK, max(xs) // BLOCK) for j in range(min(ys) // BLOCK, max(ys) // BLOCK))
        else:
            rest.append(f)
    return rest + [("Polygon", rings, list(props)) for props, all_ in blocks.items() for rings in _pieces(_joined(all_), 0, 0, CELL // BLOCK, far, least)]


def light(features: list[tuple], most: int = CORNERS) -> list[tuple]:
    """Streets with straight borders, as simple as it takes for the game to be able to show the cell."""
    for far, least in SIMPLER:
        out = streets(features, far, least)
        if weight(out) <= most:
            return out
    over = weight(out) - most
    small = sorted((f for f in out if any(a == "highway" for a, _ in f[2])), key=lambda f: abs(_area(f[1][0])))
    gone = set()
    for f in small:  # a map without its smallest paths is better than a game that fell
        if over <= 0:
            break
        gone.add(id(f))
        over -= weight([f])
    return [f for f in out if id(f) not in gone]


SHOWN = "<!-- every cell fits the game, houses are in all their cells -->"  # in the head of the file: write() saw to it


def write(folder: Path, name: str, maps: dict[tuple[int, int], list[tuple]]) -> None:
    """name (.xml) and its .bin; without cells both go."""
    xml = folder / name
    if not maps:
        xml.unlink(missing_ok=True)
        Path(f"{xml}.bin").unlink(missing_ok=True)
        return
    maps = {c: light(fs) if weight(fs) > CORNERS else fs for c, fs in maps.items()}
    data = to_bytes(maps)
    for f, b in ((Path(f"{xml}.bin"), data), (xml, to_xml(maps).encode("utf-8"))):  # never half a file, however full the disk
        t = Path(f"{f}.tmp")
        t.write_bytes(b)
        t.replace(f)


# ------------------------------------------------------------------ the project's houses

def outline(squares: set[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    """The borders of a set of squares as rings of corners (outer ones and holes)."""
    step = {}
    for x, y in squares:
        for a, b, n in (((x, y), (x + 1, y), (x, y - 1)), ((x + 1, y), (x + 1, y + 1), (x + 1, y)),
                        ((x + 1, y + 1), (x, y + 1), (x, y + 1)), ((x, y + 1), (x, y), (x - 1, y))):
            if n not in squares:
                step.setdefault(a, []).append(b)
    rings = []
    while step:
        start = at = min(step)
        ring, way = [], None
        while at in step:
            nexts = step[at]
            # two squares touching at a corner: turn right, so that each keeps its own ring
            b = next((n for n in nexts if way and (n[0] - at[0], n[1] - at[1]) == (-way[1], way[0])), nexts[0])
            nexts.remove(b)
            if not nexts:
                del step[at]
            d = (b[0] - at[0], b[1] - at[1])
            if d != way:
                ring.append(at)
            way, at = d, b
            if at == start:
                break
        rings.append(ring)
    return rings


def _box(feature: tuple) -> tuple[int, int, int, int]:
    xs, ys = [x for r in feature[1] for x, _ in r], [y for r in feature[1] for _, y in r]
    return min(xs), min(ys), max(xs), max(ys)


def _of_house(feature: tuple, x: int, y: int, w: int, h: int) -> bool:
    """Is it the outline of the house in this box (local squares)? Most of the outline lies in the box."""
    if not any(k == "building" for k, _ in feature[2]):
        return False
    a, b, c, d = _box(feature)
    inside = max(0, min(c, x + w) - max(a, x)) * max(0, min(d, y + h) - max(b, y))
    return inside * 2 > max(1, (c - a) * (d - b))


def house_features(b: dict, map_folder: str) -> list[tuple]:
    """The outlines of a game house (placement.building_at), in world squares."""
    x, y, w, h = b["bbox"]
    cx, cy = b["cell"]
    found = [f for f in read_cell(basecell.game_dir(map_folder) / "worldmap.xml.bin", cx, cy)
             if _of_house(f, x - cx * CELL, y - cy * CELL, w, h)]
    return [_shift(f, cx * CELL, cy * CELL) for f in found]


def _shift(f: tuple, dx: int, dy: int) -> tuple:
    return f[0], [[(x + dx, y + dy) for x, y in r] for r in f[1]], f[2]


def rooms_feature(h: lotsrc.Header, box: list[int], cx: int, cy: int) -> list[tuple]:
    """An outline made from the rooms of the house standing in the box (a house of another mod has none in the game)."""
    x, y, w, d = box[0] - cx * CELL, box[1] - cy * CELL, box[2], box[3]
    squares = {(i, j) for r in h.rooms if r.level >= 0 and r.name != "emptyoutside" for a, b, rw, rh in r.rects
               for i in range(a, a + rw) for j in range(b, b + rh) if x <= i < x + w and y <= j < y + d}
    return [("Polygon", [r], [("building", "Residential")]) for r in outline(squares)] if squares else []


def moved_features(m: dict, h: lotsrc.Header, map_folder: str) -> list[tuple]:
    """What a house the project put looks like on the paper map; h = the cell it stands in."""
    from . import district, house_copy
    cx, cy = m["cell"]
    if not m.get("source"):
        b = house_copy._cut(*m["src"], district.MARGIN, map_folder)
        if b["map"]:
            dx, dy = m["to"][0] - b["bbox"][0], m["to"][1] - b["bbox"][1]
            return [_shift(f, dx - cx * CELL, dy - cy * CELL) for f in b["map"]]
    return rooms_feature(h, m["bbox"], cx, cy)


def spread(maps: dict[tuple[int, int], list[tuple]], also=()) -> dict[tuple[int, int], list[tuple]]:
    """A house over the edge of its cell is in the other ones too, as in the game's own map: the game cuts an outline off at the edge.
    Only the cells of maps and also get it: the map of any other is the game's."""
    out = {c: list(fs) for c, fs in maps.items()}
    may = maps.keys() | set(also)
    for (cx, cy), fs in maps.items():
        for f in fs:
            a, b, c, d = _box(f)
            if a >= 0 and b >= 0 and c <= CELL and d <= CELL:
                continue
            for i in range(a // CELL, (c - 1) // CELL + 1):
                for j in range(b // CELL, (d - 1) // CELL + 1):
                    if (i, j) != (0, 0) and (to := (cx + i, cy + j)) in may:
                        g = _shift(f, -i * CELL, -j * CELL)
                        if g not in out.setdefault(to, []):
                            out[to].append(g)
    return out


def mend(folder: Path, own=()) -> bool:
    """The map of a town made before 0.10.0: its streets were of little steps, and where there are many the game fell when it showed them;
    and a house over the edge of a cell was cut there. own: the cells of the town."""
    f = folder / FILES[0]
    b = Path(f"{f}.bin")
    if not f.exists() or not b.exists():
        return False
    with f.open(encoding="utf-8", errors="replace") as h:
        head = h.read(400)
    if MARK not in head or SHOWN in head:
        return False
    write(folder, FILES[0], spread({c: read_cell(b, *c) for c in cells(b)}, own))
    return True


def update(folder: Path, p: dict, map_folder: str = "Muldraugh, KY") -> int:
    """Write the in-game map of the cells where the project demolished houses or put new ones. Returns their number."""
    from . import bigmap, house_copy, lotbin, newmap
    mine = folder / FILES[0]
    if mine.exists() and MARK not in mine.read_text(encoding="utf-8", errors="replace")[:400]:
        return 0
    todo = {c for k in ("demolished", "moved") for r in p.get(k, []) for c in house_copy.cells_of(r)} | newmap.own_cells(p)
    todo = {c for c in todo if (folder / f"{c[0]}_{c[1]}.lotheader").exists()}
    game = GAME_MAPS / map_folder
    maps, forest, own = {}, {}, newmap.own_cells(p)
    base = bigmap.folder(p)
    if base:
        mend(base, own)
    if base and not any(p.get(k) for k in ("demolished", "moved", "ground", "lines")) and todo <= own:
        for name in FILES:
            for n in (name, f"{name}.bin"):
                a, b = base / n, folder / n
                if a.exists() and not (b.exists() and (b.stat().st_mtime_ns, b.stat().st_size) == (a.stat().st_mtime_ns, a.stat().st_size)):
                    shutil.copy2(a, b)
        return len(todo)
    for cx, cy in sorted(todo):
        fs, wood = newmap.features(p, cx, cy) if (cx, cy) in own else (read_cell(game / "worldmap.xml.bin", cx, cy), None)
        if base and (cx, cy) in own:
            fs, wood = read_cell(base / f"{FILES[0]}.bin", cx, cy) + fs, read_cell(base / f"{FILES[1]}.bin", cx, cy) + wood
        for r in p.get("demolished", []):
            if (cx, cy) in house_copy.cells_of(r):
                x, y, w, h = r["bbox"]
                fs = [f for f in fs if not _of_house(f, x - cx * CELL, y - cy * CELL, w, h)]
        for m in p.get("moved", []):
            if m["cell"] != [cx, cy]:
                continue
            fs += moved_features(m, lotbin.load(folder, cx, cy)[0], map_folder)
        if fs:
            maps[cx, cy] = fs
            wood = read_cell(game / "worldmap-forest.xml.bin", cx, cy) if wood is None else wood
        if wood:
            forest[cx, cy] = wood
    write(folder, FILES[0], spread(maps, todo))
    write(folder, FILES[1], forest)
    return len(maps)
