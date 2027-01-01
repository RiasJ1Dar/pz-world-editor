"""The names of streets on the map of the game (key M): streets.xml of a map folder.

The game reads that file of every map, writes the names along the streets and takes their squares for a road, as on its own map. Where
a map of a mod has cells of its own the names of the maps under it are hidden, so those that still hold are written again.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree
from xml.sax.saxutils import quoteattr

from . import basecell

FILE = "streets.xml"
C, OLD = 256, 300  # a cell of the map; the squares by which the game hides names
POINTS = 120  # of one street: the game has room for 384 when it cuts a street at the edge of a cell
SHORTEST = 12  # squares: a name does not fit along less
SHORT = {"вулиця": "вул.", "проспект": "просп.", "провулок": "пров.", "бульвар": "бульв.", "площа": "пл.", "набережна": "наб.", "ulica": "ul.", "aleja": "al.",
         "street": "St", "avenue": "Ave", "road": "Rd", "lane": "Ln", "drive": "Dr", "boulevard": "Blvd"}


def short(name: str) -> str:
    """A name as it is written on maps: the word for a street cut short."""
    words = [SHORT.get(w.casefold(), w) for w in str(name).split()]
    return re.sub(r"[\x00-\x1f]", "", " ".join(words))[:60]


def split(pts: list, inside) -> list[list]:
    """The parts of a line that lie where inside(x, y) is true; it may change only at the edges of cells."""
    out, now = [], []
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        cuts = {0.0, 1.0}
        for a, b in ((ax, bx), (ay, by)):
            for size in (C, OLD) if a != b else ():
                lo, hi = sorted((a, b))
                cuts |= {(k * size - a) / (b - a) for k in range(math.ceil(lo / size), math.floor(hi / size) + 1)}
        cuts = sorted(t for t in cuts if 0 <= t <= 1)
        for s, t in zip(cuts, cuts[1:]):
            m = (s + t) / 2
            if t - s < 1e-9:
                continue
            p, q = ((ax + (bx - ax) * v, ay + (by - ay) * v) for v in (s, t))
            if inside(ax + (bx - ax) * m, ay + (by - ay) * m):
                if now and now[-1] == p and len(now) > 1 and s > 0:
                    now[-1] = q  # the same stretch goes on
                else:
                    now = now + [q] if now else [p, q]
            elif now:
                out.append(now)
                now = []
    return [*out, now] if now else out


def chain(ways: list[tuple[str, int, list]]) -> list[list]:
    """Join the ways of one street that go on one another: [[name, width, [[x, y], ...]], ...], the same for the same town."""
    by: dict[str, list] = {}
    for name, width, pts in ways:
        pts = [[round(x), round(y)] for x, y in pts]
        pts = [p for i, p in enumerate(pts) if not i or p != pts[i - 1]]
        if len(pts) > 1:
            by.setdefault(name, []).append([width, pts])
    out = []
    for name, some in by.items():
        ends: dict[tuple, list[int]] = {}
        for i, (_, p) in enumerate(some):
            for q in (p[0], p[-1]):
                ends.setdefault(tuple(q), []).append(i)
        used: set[int] = set()
        for i in sorted(range(len(some)), key=lambda i: min(len(ends[tuple(some[i][1][k])]) for k in (0, -1))):  # from the ends of a street on
            if i in used:
                continue
            used.add(i)
            width, line = some[i][0], list(some[i][1])
            for _ in range(2):
                while (j := next((j for j in ends[tuple(line[-1])] if j not in used), None)) is not None:
                    used.add(j)
                    p = some[j][1]
                    line += p[1:] if p[0] == line[-1] else p[-2::-1]
                line.reverse()
            out.append([name, width, line])
    return out


def _length(pts: list) -> float:
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


@lru_cache(maxsize=4)
def _read(f: str, _stamp: int) -> tuple:
    some = []
    for s in ElementTree.parse(f).getroot().iter("street"):
        pts = [(float(p.get("x", 0)), float(p.get("y", 0))) for p in s.iter("point")]
        if len(pts) > 1 and s.get("name"):
            some.append((s.get("name"), int(float(s.get("width") or 5)), pts))
    return tuple(some)


def of_game(map_folder: str) -> tuple:
    """((name, width, points), ...) of a map of the game."""
    f = basecell.game_dir(map_folder) / FILE
    return _read(str(f), f.stat().st_mtime_ns) if f.exists() else ()


def hides(cells: set[tuple[int, int]]) -> set[tuple[int, int]]:
    """The squares of 300 in which the game hides the names of the maps below (MapFiles.hasCell300)."""
    out = set()
    for cx, cy in cells:
        for i in range(math.floor(cx * C / OLD), math.floor((cx + 1) * C / OLD) + 1):
            for j in range(math.floor(cy * C / OLD), math.floor((cy + 1) * C / OLD) + 1):
                a, b = i * OLD // C, j * OLD // C
                if (a, b) in cells and (a + 1, b + 1) in cells:
                    out.add((i, j))
    return out


def of_project(p: dict, cells: set[tuple[int, int]], map_folder: str = basecell.MAP) -> list[list]:
    """All the names to write for a project whose map has these cells."""
    from . import bigmap, newmap
    m, out = p.get("new_map"), []
    own = newmap.own_cells(p) if m else set()
    if m:
        d = bigmap.folder(p)
        kept = bigmap._load(d / NAMES) if d and (d / NAMES).exists() else m.get("names") or []
        x0, y0 = m["cells"][0] * C, m["cells"][1] * C
        for name, width, pts in kept:
            out += [[name, width, q] for q in split([(x + x0, y + y0) for x, y in pts], lambda x, y: (x // C, y // C) in own)]
    for q in p.get("lines") or []:  # a street the person has given a name
        if q.get("name") and q["kind"] == "road":
            out.append([short(q["name"]), q["width"], [tuple(v) for v in q["points"]]])
    if not (m and m.get("alone")):
        dark = hides(cells)
        for name, width, pts in of_game(map_folder) if dark else ():
            out += [[name, width, q] for q in split(list(pts), lambda x, y: (x // OLD, y // OLD) in dark and (x // C, y // C) not in own)]
    return [q for q in out if _length(q[2]) >= SHORTEST]


NAMES = "names.json"  # of a big town, beside the rest of its base: squares from the corner of the map


def to_xml(streets: list, mark: str) -> str:
    rows = ['<?xml version="1.0" encoding="UTF-8"?>', f"<!-- {mark} -->", '<streets version="1">']
    for name, width, pts in streets:
        for i in range(0, max(1, len(pts) - 1), POINTS - 1):
            rows.append(f'    <street name={quoteattr(name)} width="{max(2, round(width))}"><points>' +
                        "".join(f'<point x="{x:.1f}" y="{y:.1f}"/>' for x, y in pts[i:i + POINTS]) + "</points></street>")
    return "\n".join([*rows, "</streets>", ""])


def text(out: Path, p: dict, mark: str) -> str | None:
    """What streets.xml of the map folder has to hold; None: no such file is needed."""
    cells = {tuple(int(v) for v in f.stem.split("_")) for f in out.glob("*.lotheader")}
    some = of_project(p, cells, p.get("map", basecell.MAP))
    return to_xml(some, mark) if some else None
