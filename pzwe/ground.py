"""Painted ground: grass, sand, roads, water, forest and any floor of the game on the squares of the map.

A ground of the game is a block of 16 tiles in blends_natural_01/02 and blends_street_01: 0, 5, 6, 7 are the middle,
1…4 the corners NW, SE, SW, NE, 8…11 the edges N, W, E, S (12…15 the same once more). Where two grounds meet, the
stronger one lays its edge on the square of the weaker one. The order below was counted on eight cells of the
game's own map (which ground has its edges on which), so painted ground joins the land around it as the game's does.

project["ground"] = {"cells": {"41,40": raster}, "tiles": [...]}; a raster is 256 x 256 bytes, row by row, packed:
0 = the game's own ground, 1…31 = KINDS, from OWN on = tiles[n - OWN], a floor chosen by name.
"""
from __future__ import annotations

import base64
import zlib
from functools import lru_cache

from . import basecell, lotbin, tileprops, zones

C = 256
MAP = "Muldraugh, KY"
N, W, S = "blends_natural_01_", "blends_natural_02_", "blends_street_01_"
# the strongest first; the last number: how many middle tiles the block has
GROUNDS = [(W, 0, 4), (N, 96, 4), (N, 16, 4), (N, 32, 4), (N, 48, 4), (N, 0, 4), (N, 80, 4), (N, 64, 4), (S, 16, 2), (S, 0, 2),
           (S, 48, 4), (S, 96, 4), (S, 32, 4), (S, 64, 4), (S, 80, 4)]
RANK = {(s, b): i for i, (s, b, _) in enumerate(GROUNDS)}
MIDDLE = {(s, b): (0, 5, 6, 7)[:n] for s, b, n in GROUNDS}
FOREST, WATER = "forest", "water"
# id: (code, ground, colour on the map)
KINDS = {
    "grass_dark": (1, (N, 16), "#4c6a35"), "grass": (2, (N, 32), "#6b8544"), "grass_light": (3, (N, 48), "#8d9a55"),
    "dirt_grass": (4, (N, 80), "#8a7a4b"), "dirt": (5, (N, 64), "#7a5f40"), "sand": (6, (N, 0), "#c9b382"),
    "clay": (7, (N, 96), "#8f6a4f"), WATER: (8, (W, 0), "#3f6f8f"), "asphalt": (9, (S, 80), "#5b5b5d"),
    "asphalt_dark": (10, (S, 96), "#48484a"), "asphalt_old": (11, (S, 64), "#6c6b69"), "asphalt_light": (12, (S, 32), "#7d7c7a"),
    "gravel": (13, (S, 48), "#97928a"), "asphalt_broken": (14, (S, 0), "#525049"), "gravel_broken": (15, (S, 16), "#8b867b"),
    FOREST: (20, (N, 16), "#2f4a26"),
}
BY_CODE = {c: k for k, (c, _, _) in KINDS.items()}
OWN = 32
GRASS = {16: (0, 8, 16), 32: (24, 32, 40), 48: (48, 56, 64)}  # blends_grassoverlays_01: long, middle, short; six of each
TREES = [f"vegetation_trees_01_{i}" for i in (8, 9, 10, 11)]  # the game's generator makes real trees of them
RADIUS_MAX, SQUARES_MAX, CELLS_MAX = 24, 16 * C * C, 64
_PLANTS = ("vegetation_", "e_", "jumbo_tree", "blends_grassoverlays", "f_")
_COVER = ("blends_natural_", "blends_street_", "street_trafficlines", "floors_overlay_street")


def chance(x: int, y: int, salt: int = 0) -> int:
    """A steady number 0…9999 for a square: the same picture after every build."""
    v = ((x * 73856093) ^ (y * 19349663) ^ (salt * 83492791)) & 0xFFFFFFFF
    v = ((v ^ (v >> 15)) * 2246822519) & 0xFFFFFFFF
    return ((v ^ (v >> 13)) & 0xFFFFFF) % 10000


@lru_cache(maxsize=None)
def ground_of(tile: str) -> tuple[str, int] | None:
    """The ground a floor tile is the middle of."""
    s, _, n = tile.rpartition("_")
    if s not in ("blends_natural_01", "blends_natural_02", "blends_street_01") or not n.isdigit():
        return None
    k = (s + "_", int(n) // 16 * 16)
    return k if k in RANK and int(n) % 16 in (0, 5, 6, 7) else None


def _asphalt(tile: str) -> bool:
    k = ground_of(tile)
    return bool(k) and k[0] == S and k[1] in (0, 32, 64, 80, 96)


@lru_cache(maxsize=None)
def _is_edge(tile: str) -> bool:
    return tile.startswith(("blends_natural_", "blends_street_")) and ground_of(tile) is None


# ---------------------------------------------------------------- the rasters

def pack(raster: bytes) -> str:
    return base64.b64encode(zlib.compress(bytes(raster), 9)).decode("ascii")


@lru_cache(maxsize=64)
def unpack(text: str) -> bytes:
    raw = zlib.decompress(base64.b64decode(text))
    if len(raw) != C * C:
        raise ValueError("Пошкоджений малюнок землі в проєкті")
    return raw


def rasters(p: dict) -> dict[tuple[int, int], bytes]:
    return {tuple(int(v) for v in k.split(",")): unpack(t) for k, t in p.get("ground", {}).get("cells", {}).items()}


def _stamp(points, r: int) -> set[tuple[int, int]]:
    """The squares a round brush covers along a line through the points."""
    foot = [(i, j) for i in range(1 - r, r) for j in range(1 - r, r) if i * i + j * j <= r * r]
    path, last = [], None
    for q in points:
        x, y = int(q[0]), int(q[1])
        n = max(abs(x - last[0]), abs(y - last[1])) if last else 0
        path += [(round(last[0] + (x - last[0]) * i / n), round(last[1] + (y - last[1]) * i / n)) for i in range(1, n + 1)] \
            if n else [(x, y)]
        last = (x, y)
        if len(path) * len(foot) > 64 * SQUARES_MAX:
            break
    return {(x + i, y + j) for x, y in set(path) for i, j in foot}


def squares(shape: str = "brush", points=None, rect=None, radius: int = 1) -> set[tuple[int, int]]:
    """The squares of a stroke: "brush" goes through the points, "area" fills a rectangle or a polygon."""
    if shape == "area":
        rects = zones.area(rect, points)[1]
        if sum(w * h for _, _, w, h in rects) > SQUARES_MAX:
            raise ValueError("Завелика ділянка землі: найбільше 1024×1024 квадратів за раз")
        return {(i, j) for x, y, w, h in rects for i in range(x, x + w) for j in range(y, y + h)}
    if shape != "brush" or not points:
        raise ValueError("Проведіть пензлем по карті")
    if not 1 <= int(radius) <= RADIUS_MAX:
        raise ValueError("Розмір пензля: від 1 до 24")
    out = _stamp(points, int(radius))
    if len(out) > SQUARES_MAX:
        raise ValueError("Завеликий мазок: зробіть його коротшим")
    return out


def is_water(p: dict, code: int) -> bool:
    return code == KINDS[WATER][0] or (code >= OWN and tileprops.is_water(p["ground"]["tiles"][code - OWN]))


def _code(g: dict, what: str) -> int:
    if what == "erase":
        return 0
    if what in KINDS:
        return KINDS[what][0]
    if not tileprops.exists(what) or not tileprops.is_floor(what):
        raise ValueError("Це не покриття землі: виберіть підлогу з каталогу")
    tiles = g.setdefault("tiles", [])
    if what not in tiles:
        if len(tiles) >= 256 - OWN:
            raise ValueError("Забагато різних покриттів у проєкті: найбільше 224")
        tiles.append(what)
    return OWN + tiles.index(what)


def occupied(p: dict) -> set[tuple[int, int]]:
    """Squares of the project's own things that water must not flood."""
    from . import decor
    out = {(int(q["x"]), int(q["y"])) for k in ("placements", "objects", "spawn_points") for q in p.get(k, []) if "x" in q and "y" in q}
    for m in p.get("moved", []):
        x, y, w, h = m["bbox"]
        out |= {(i, j) for i in range(x, x + w + 1) for j in range(y, y + h + 1)}
    return out | {(x, y) for q in p.get("decor", []) for x, y, z, _ in decor.squares(q) if z == 0}


def strokes(p: dict, list_: list[dict]) -> dict:
    """Several strokes one after another, as one edit."""
    if not list_ or len(list_) > 500:
        raise ValueError("Проведіть пензлем по карті")
    out = {"painted": 0, "skipped": 0}
    for s in list_:
        r = paint(p, s["what"], s.get("shape", "brush"), s.get("points"), s.get("rect"), s.get("radius", 1))
        out = {k: out[k] + r[k] for k in out}
    if len(p.get("ground", {}).get("cells", {})) > 4096:
        raise ValueError("Забагато клітинок із намальованою землею: найбільше 4096")
    return out


def paint(p: dict, what: str, shape: str = "brush", points=None, rect=None, radius: int = 1) -> dict:
    """One stroke. Returns {painted, skipped, cells}; skipped: squares water left dry because something stands there."""
    todo = squares(shape, points, rect, radius)
    cells = {(x // C, y // C) for x, y in todo}
    world = basecell.world(p)
    missing = {c for c in cells if not basecell.has(world, *c)}
    if cells and cells == missing:
        raise ValueError("Тут немає карти гри")
    if len(cells) > CELLS_MAX:
        raise ValueError(f"Завелика ділянка: зачіпає {len(cells)} клітинок карти, найбільше {CELLS_MAX}")
    g = p.setdefault("ground", {})
    code = _code(g, what)
    dry = todo & occupied(p) if code and is_water(p, code) else set()
    data = {c: bytearray(unpack(g["cells"][f"{c[0]},{c[1]}"]) if f"{c[0]},{c[1]}" in g.get("cells", {}) else C * C)
            for c in cells - missing}
    n = 0
    for x, y in todo - dry:
        r = data.get((x // C, y // C))
        i = y % C * C + x % C
        if r is not None and r[i] != code:
            r[i] = code
            n += 1
    out = g.setdefault("cells", {})
    for (cx, cy), r in data.items():
        if any(r):
            out[f"{cx},{cy}"] = pack(r)
        else:
            out.pop(f"{cx},{cy}", None)
    tidy(p)
    return {"painted": n, "skipped": len(dry), "cells": sorted(map(list, data))}


def bare(p: dict, squares, wet: bool = False, only=None) -> int:
    """Take the painted ground from under what is put down now (paint lies above roads and houses). Water stays unless wet;
    only: the codes to take."""
    cells, n = p.get("ground", {}).get("cells", {}), 0
    by: dict = {}
    for x, y in squares if cells else ():
        by.setdefault(f"{x // C},{y // C}", []).append(y % C * C + x % C)
    for k, ids in by.items():
        if k not in cells:
            continue
        r = bytearray(unpack(cells[k]))
        for i in ids:
            if r[i] and (wet or not is_water(p, r[i])) and (only is None or r[i] in only):
                r[i] = 0
                n += 1
        if any(r):
            cells[k] = pack(r)
        else:
            del cells[k]
    return n


def tidy(p: dict) -> None:
    """Drop floors nothing uses and the empty record."""
    g = p.get("ground", {})
    if not g.get("cells"):
        p.pop("ground", None)
        return
    tiles = g.get("tiles", [])
    used = sorted({v for r in rasters(p).values() for v in set(r) if v >= OWN})
    if len(used) != len(tiles):
        new = bytes(range(OWN)) + bytes(OWN + used.index(v) if v in used else 0 for v in range(OWN, 256))
        g["cells"] = {k: pack(unpack(t).translate(new)) for k, t in g["cells"].items()}
        g["tiles"] = [tiles[v - OWN] for v in used]
    if not g.get("tiles"):
        g.pop("tiles", None)


# ---------------------------------------------------------------- the cells of the mod

def _strip(r: bytes, side: str) -> bytes:
    return {"n": r[:C], "s": r[-C:], "w": r[::C], "e": r[C - 1::C]}[side]


def cells(p: dict) -> dict[tuple[int, int], list]:
    """Cells to build with what decides their ground: their own raster and the edges of the painted cells beside."""
    out: dict = {}
    tiles, world = p.get("ground", {}).get("tiles", []), basecell.world(p)
    for (cx, cy), r in rasters(p).items():
        out.setdefault((cx, cy), []).append([zlib.crc32(r), tiles])
        for side, c in (("n", (cx, cy - 1)), ("s", (cx, cy + 1)), ("w", (cx - 1, cy)), ("e", (cx + 1, cy))):
            s = _strip(r, side)
            if any(s) and basecell.has(world, *c):
                out.setdefault(c, []).append([side, zlib.crc32(s), tiles])
    return {c: sorted(v, key=str) for c, v in out.items()}


def _kind(p: dict, code: int) -> tuple[str, int] | None:
    return ground_of(p["ground"]["tiles"][code - OWN]) if code >= OWN else KINDS[BY_CODE[code]][1]


@lru_cache(maxsize=32)
def _border(cx: int, cy: int, side: str, map_folder: str) -> tuple:
    """The grounds along one side of a cell of the game's map."""
    d = basecell.folder(map_folder, cx, cy)
    if d and d.parent == basecell.BLANK_DIR:  # plain ground: no need to read it
        return (KINDS[basecell.parse(map_folder)[1]["ground"]][1][:2],) * C
    if d is None:
        return (None,) * C
    _, pk = lotbin.load(d, cx, cy)
    out = []
    for i in range(C):
        x, y = {"n": (i, 0), "s": (i, C - 1), "w": (0, i), "e": (C - 1, i)}[side]
        v = pk.chunks[x // 8 * 32 + y // 8].get(-pk.min_level * 64 + x % 8 * 8 + y % 8)
        out.append(ground_of(v[1][0]) if v and v[1] else None)
    return tuple(out)


def edges(mine: tuple[str, int], beside: dict[str, tuple[str, int] | None], x: int, y: int) -> list[str]:
    """The edge tiles on a square of ground `mine` with the grounds n, w, e, s of it, the weakest first."""
    out = []
    if all(k is None or k == mine for k in beside.values()):
        return out
    for k in sorted({k for k in beside.values() if k and RANK[k] < RANK[mine]}, key=RANK.get, reverse=True):
        d = {c for c, v in beside.items() if v == k}
        done = set()
        for a, b, n in (("n", "w", 1), ("s", "e", 2), ("s", "w", 3), ("n", "e", 4)):
            if a in d and b in d:
                out.append(f"{k[0]}{k[1] + n}")
                done |= {a, b}
        more = 4 if k[0] != S and chance(x, y, 5) < 5000 else 0  # the game has no second set of edges for streets
        out += [f"{k[0]}{k[1] + 8 + i + more}" for i, c in enumerate("nwes") if c in d - done]
    return out


def fresh(p: dict, code: int, x: int, y: int) -> list[str]:
    """The floor of a painted square with its grass and trees."""
    if code >= OWN:
        return [p["ground"]["tiles"][code - OWN]]
    s, b = KINDS[BY_CODE[code]][1]
    mid = MIDDLE[s, b]
    out = [f"{s}{b + mid[chance(x, y) % len(mid)]}"]
    if code == KINDS[FOREST][0] and chance(x, y, 1) < 2000:
        return out + [TREES[chance(x, y, 2) % len(TREES)]]
    if s == N and b in GRASS:
        v = chance(x, y, 3)
        i = 0 if v < 2500 else 1 if v < 3500 else 2 if v < 4500 else None
        if i is not None:
            out.append(f"blends_grassoverlays_01_{GRASS[b][i] + chance(x, y, 4) % 6}")
    return out


def indoors(h) -> set[tuple[int, int]]:
    """Squares of the ground floor of houses, with the walls on their east and south sides."""
    return {(i, j) for r in (*h.rooms, *h.guests) if r.level == 0 and r.name != "emptyoutside" for x, y, w, d in r.rects
            for i in range(x, x + w + 1) for j in range(y, y + d + 1)}


def apply(h, pk, p: dict, cx: int, cy: int, map_folder: str = MAP) -> dict:
    """Lay the painted ground into a cell. Floors inside houses stay."""
    all_ = rasters(p)
    mine = all_.get((cx, cy))
    base = -pk.min_level * 64
    soft = p.get("_soft", {}).get((cx, cy))  # squares of roads (roads.merged): water of the game stays, pavements leave its roads
    house = indoors(h)
    done, wet = set(), 0

    def at(x: int, y: int):
        return pk.chunks[x // 8 * 32 + y // 8], base + x % 8 * 8 + y % 8

    # the walls on the east and south stand on squares that are outside: the ground goes up to them
    rooms = {(i, j) for r in (*h.rooms, *h.guests) if r.level == 0 and r.name != "emptyoutside" for x, y, w, d in r.rects for i in range(x, x + w) for j in range(y, y + d)}
    by_wall = {q for q in house - rooms if 0 <= min(q) and max(q) < C and (v := at(*q)[0].get(at(*q)[1])) and v[1] and ground_of(v[1][0])}
    house = house - by_wall

    for i, code in enumerate(mine or b""):
        if not code:
            continue
        x, y = i % C, i // C
        if (x, y) in house:
            continue
        ch, pos = at(x, y)
        room, old = ch.get(pos) or (-1, [])
        water = is_water(p, code)
        if water and (x, y) in by_wall:  # a ditch ends at the wall of a house: water leaves nothing on its square
            continue
        if soft and soft[i] and old and not water and (tileprops.is_water(old[0]) or soft[i] == 2 and _asphalt(old[0])):
            continue
        wet += water
        keep = [] if water else [t for t in old[1:] if not t.startswith(_PLANTS + _COVER)]
        if old and not water and not (ground_of(old[0]) or tileprops.is_floor(old[0])):
            keep.insert(0, old[0])
        new = fresh(p, code, cx * C + x, cy * C + y)
        ch[pos] = (room, new[:1] + keep + (new[1:] if (x, y) not in by_wall else []))
        done.add((x, y))
    sides = {}
    for side, c, theirs in (("n", (cx, cy - 1), "s"), ("s", (cx, cy + 1), "n"), ("w", (cx - 1, cy), "e"), ("e", (cx + 1, cy), "w")):
        painted = _strip(all_[c], theirs) if c in all_ else bytes(C)
        game = _border(*c, theirs, map_folder)
        sides[side] = [(_kind(p, v) if v else game[i], bool(v)) for i, v in enumerate(painted)]

    wide = C + 2  # the ground of every square, with a row of the neighbour cells round it: the edges do not change it
    lies: list = [None] * (wide * wide)
    for x in range(C):
        for y in range(C):
            ch, pos = at(x, y)
            if (v := ch.get(pos)) and v[1] and (x, y) not in house:
                lies[(y + 1) * wide + x + 1] = ground_of(v[1][0])
    for i in range(C):
        lies[i + 1], lies[(C + 1) * wide + i + 1] = sides["n"][i][0], sides["s"][i][0]
        lies[(i + 1) * wide], lies[(i + 1) * wide + C + 1] = sides["w"][i][0], sides["e"][i][0]

    near = done | {(x + i, y + j) for x, y in done for i, j in ((0, 1), (0, -1), (1, 0), (-1, 0)) if 0 <= x + i < C and 0 <= y + j < C}
    for i in range(C):
        near |= {q for side, q in (("n", (i, 0)), ("s", (i, C - 1)), ("w", (0, i)), ("e", (C - 1, i))) if sides[side][i][1]}
    for x, y in near:
        o = (y + 1) * wide + x + 1
        if not (g := lies[o]):
            continue
        ch, pos = at(x, y)
        room, ts = ch[pos]
        rest = [t for t in ts[1:] if not _is_edge(t)]
        lay = edges(g, {"n": lies[o - wide], "w": lies[o - 1], "e": lies[o + 1], "s": lies[o + wide]}, cx * C + x, cy * C + y)
        ch[pos] = (room, ts[:1] + lay + rest)
    return {"squares": len(done), "water": wet, "edges": len(near)}


# ---------------------------------------------------------------- lists for the window

NAMES = {
    "grass_dark": ("Темна трава", "Dark grass"), "grass": ("Трава", "Grass"), "grass_light": ("Світла трава", "Light grass"),
    "dirt_grass": ("Ґрунт із травою", "Dirt with grass"), "dirt": ("Ґрунт", "Dirt"), "sand": ("Пісок", "Sand"), "clay": ("Глина", "Clay"),
    WATER: ("Вода", "Water"), "asphalt": ("Асфальт", "Asphalt"), "asphalt_dark": ("Темний асфальт", "Dark asphalt"),
    "asphalt_old": ("Старий асфальт", "Old asphalt"), "asphalt_light": ("Світлий асфальт", "Light asphalt"),
    "gravel": ("Гравій", "Gravel"), "asphalt_broken": ("Розбитий асфальт", "Broken asphalt"),
    "gravel_broken": ("Розбитий гравій", "Broken gravel"), FOREST: ("Ліс", "Forest")}


def catalog() -> list[dict]:
    return [{"id": k, "code": c, "uk": NAMES[k][0], "en": NAMES[k][1], "color": col, "tile": f"{g[0]}{g[1]}"}
            for k, (c, g, col) in KINDS.items()]


def has_any(p: dict) -> bool:
    return bool(p.get("ground", {}).get("cells"))


def count(p: dict) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in rasters(p).values():
        for v in set(r) - {0}:
            k = BY_CODE.get(v) or p["ground"]["tiles"][v - OWN]
            out[k] = out.get(k, 0) + r.count(v)
    return out


def summary(p: dict) -> list[str]:
    n = sum(count(p).values())
    return [f"Намальована земля: {n} кв."] if n else []
