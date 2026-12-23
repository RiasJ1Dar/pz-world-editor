"""The road and the power line from a new map to the game's world, laid by the program: they start at the streets of the map, keep
off houses, go over water by bridges, and end at the nearest road (tower) of the game. Where nothing lies between the two maps, cells
of plain ground are added for them. A map in the place of a town of the game gets the cut roads of the game joined to its streets.

What is laid is common lines of the project (group "link"), so a person can move, change or remove each of them, or draw others."""
from __future__ import annotations

import heapq
import json
import math

from . import basecell, newmap, power
from .config import GAME_MAPS, RUNS_DIR

C, K = 256, 8  # squares in a cell, in a step of the search
N = C // K
GROUP = "link"
ROADS = ("primary", "secondary", "tertiary")
_ROAD = {"kind": "road", "surface": "asphalt", "group": GROUP}
# the road by the size of the place: (its look, roads of the game it may end at, streets of the map it starts from: the least width)
SORTS = {
    "village": ({**_ROAD, "width": 6}, ("primary", "secondary", "tertiary"), 0),
    "town": ({**_ROAD, "width": 8, "center": "yellow", "edge": "white"}, ("primary", "secondary"), 8),
    "city": ({**_ROAD, "width": 14, "center": "double", "curb": True, "walk": 1, "walk_surface": "floors_exterior_tilesandstone_01_3"}, ("primary",), 11),
}
TOWN, CITY = 1500, 12000  # buildings
LIKE = {"primary": "city", "secondary": "town", "tertiary": "village"}
WET, RAIL, NEW, SHUT = 14, 4, 2, 255
JOINS = 12  # cut roads joined at most
TURN = 40  # squares a bend of the road takes on each side of its corner
EDGE = 48  # ground on both sides of a road where there was no map


# ---------------------------------------------------------------- cells of the lines

def extra(p: dict) -> list[list[int]]:
    """The cells the lines of the project need where neither the game nor the new map has any."""
    from . import roads
    m = p.get("new_map")
    if not m or not p.get("lines"):
        return []
    bare = basecell.world({**p, "new_map": {k: v for k, v in m.items() if k != "road"}})
    need = set()
    for q in p["lines"]:
        if q["kind"] in ("road", "rail", "power"):
            need |= _cells(q["points"], EDGE if q["kind"] != "power" else 16)
    out = {c for c in need if not basecell.has(bare, *c)}
    real = {c for c in roads.touched(p)} if out else set()  # a line that only passes near the edge of a map needs nothing
    near = {(x + i, y + j) for x, y in out & real for i in (-1, 0, 1) for j in (-1, 0, 1)}
    return [list(c) for c in sorted(out & near) if min(c) >= 0]


def _cells(points: list, edge: int) -> set[tuple[int, int]]:
    out = set()
    for a, b in zip(points, points[1:]):
        n = max(1, int(math.dist(a, b) // 32))
        for i in range(n + 1):
            x, y = (a[k] + (b[k] - a[k]) * i / n for k in (0, 1))
            out |= {(int(x + s) // C, int(y + t) // C) for s in (-edge, edge) for t in (-edge, edge)}
    return out


def fill(pk, p: dict, cx: int, cy: int, world: str) -> int:
    """The edge of the game's map ends inside its last cells: under a road that leaves it the rest of the cell gets ground."""
    from . import ground, roads
    if not p.get("lines") or basecell.is_own(world, cx, cy) or (cx, cy) not in roads.touched(p):
        return 0
    if not any(q["kind"] in ("road", "rail", "power") and (cx, cy) in _cells(q["points"], EDGE) for q in p["lines"]):
        return 0
    code, low, n = ground.KINDS[(p.get("new_map") or {}).get("ground", "grass_dark")][0], -pk.min_level * 64, 0
    for i, ch in enumerate(pk.chunks):
        x0, y0 = cx * C + i // 32 * 8, cy * C + i % 32 * 8
        for k in range(64):
            if not (ch.get(low + k) or (0, ()))[1]:
                ch[low + k] = (-1, ground.fresh({}, code, x0 + k // 8, y0 + k % 8))
                n += 1
    return n


def tidy(p: dict) -> None:
    """Keep only the added cells that are needed. Called after every change of the project."""
    m = p.get("new_map")
    if not m:
        return
    need = extra(p)
    if need:
        m["road"] = need
    else:
        m.pop("road", None)


# ---------------------------------------------------------------- what is on the way

class _Land:
    """Roads, houses and water of the game and of the new map, by cells."""

    def __init__(self, p: dict):
        from . import bigmap
        self.p, self.own, self.game = p, newmap.own_cells(p), newmap._game_cells()
        self.base = bigmap.folder(p)
        self.shut = set().union(*(q["cells"] for q in newmap._own_maps(p.get("mod_id", ""))), set()) - self.own
        self.kept: dict = {}
        self.big: dict = {}  # the streets of the map by cells: [points, width]
        about = bigmap.mains(self.base) if self.base and not bigmap.left(self.base) else {
            "lines": [[q["points"], q["width"]] for q in p.get("lines", []) if q["kind"] == "road" and q.get("group") != GROUP and q["surface"] != "water"],
            "houses": len(p.get("moved", []))}
        for pts, wide in about["lines"]:
            for c in _cells(pts, 0):
                self.big.setdefault(c, []).append((pts, wide))
        size = about["houses"] or len(self.own) * 40  # a map made from nothing has streets first
        self.sort = "city" if size >= CITY else "town" if size >= TOWN else "village"
        self.houses: dict = {}
        for h in p.get("moved", []):
            x, y, w, k = h["bbox"]
            self.houses.setdefault((x // C, y // C), []).append((x, y, x + w, y + k))

    def at(self, c: tuple[int, int]) -> dict:
        """{road, house, water, rail: lists of rings in squares of the world}"""
        if c in self.kept:
            return self.kept[c]
        from . import atlas
        out: dict = {"road": [], **{k: [] for k in ROADS}, "house": [], "water": [], "rail": []}
        if c in self.own:
            fs = atlas.read_cell(self.base / f"{atlas.FILES[0]}.bin", *c) if self.base else []
            fs = [*fs, *newmap.features(self.p, *c)[0]]
            out["house"] += [[(a, b), (d, b), (d, e), (a, e)] for a, b, d, e in self.houses.get(c, [])]
        elif c in self.game:
            fs = atlas.read_cell(GAME_MAPS / basecell.MAP / f"{atlas.FILES[0]}.bin", *c)
        else:
            fs = []
        for kind, rings, props in fs:
            if kind != "Polygon":
                continue
            k = dict((q[0], q[1]) for q in props)
            what = "road" if k.get("highway") in ROADS else "house" if "building" in k else "water" if "water" in k else "rail" if "railway" in k else None
            if what:
                ring = [(c[0] * C + x, c[1] * C + y) for x, y in rings[0]]
                out[what].append(ring)
                if what == "road":
                    out[k["highway"]].append(ring)
        self.kept[c] = out
        return out

    def is_own(self, c) -> bool:
        return c in self.own

    def inside(self, q) -> bool:
        return (int(q[0]) // C, int(q[1]) // C) in self.own

    def street(self, q, far: float = 40) -> tuple | None:
        """The nearest place on a street: (point, width)."""
        c, best = (int(q[0]) // C, int(q[1]) // C), None
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for pts, w in self.big.get((c[0] + i, c[1] + j), ()):
                    for a, b in zip(pts, pts[1:]):
                        n = math.dist(a, b) ** 2
                        t = max(0, min(1, ((q[0] - a[0]) * (b[0] - a[0]) + (q[1] - a[1]) * (b[1] - a[1])) / n)) if n else 0
                        s = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                        d = math.dist(s, q)
                        if d < far and self.inside(s) and (best is None or d < best[0]):
                            best = d, s, w
        return best and best[1:]

    def exits(self) -> list[tuple]:
        """Where streets leave the map: (point, direction out, width)."""
        out, seen = [], set()
        for pts, w in {json.dumps(v[0]): v for some in self.big.values() for v in some}.values():
            for way in (pts, pts[::-1]):
                gone, a = 0.0, way[0]
                for b in way[1:]:
                    n = max(1, int(math.dist(a, b) // 4))
                    for k in range(1, n + 1):
                        p, q = ((a[0] + (b[0] - a[0]) * v / n, a[1] + (b[1] - a[1]) * v / n) for v in (k - 1, k))
                        gone += math.dist(p, q)
                        if gone < 24 or not self.inside(p) or not (d := math.dist(p, q)):
                            continue
                        h = (q[0] - p[0]) / d, (q[1] - p[1]) / d
                        end = b is way[-1] and k == n
                        if self.inside(q) and not (end and not self.inside((q[0] + 16 * h[0], q[1] + 16 * h[1]))):
                            continue
                        c = tuple(int((q[i] + 16 * h[i]) // C) for i in (0, 1))
                        if c not in self.shut and (s := (round(p[0]) // 24, round(p[1]) // 24)) not in seen:
                            seen.add(s)
                            out.append((p, h, w))
                    a = b
        return out


def _raster(land: _Land, box: tuple, gap: int = 2, step: int = K, sort: str | None = None, least: int | None = None):
    """(price of each step, roads of the new map, roads of the game) of the cells x0, y0, x1, y1 (the last ones included)."""
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = box
    n = C // step
    size = (x1 - x0 + 1) * n, (y1 - y0 + 1) * n
    cost, mine, theirs = (Image.new("L", size, v) for v in (1, 0, 0))
    pens = [ImageDraw.Draw(im) for im in (cost, mine, theirs)]
    cells = [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
    for x, y in cells:
        if (x, y) in land.shut or (x, y) not in land.own and (x, y) not in land.game:
            pens[0].rectangle([(x - x0) * n, (y - y0) * n, (x - x0 + 1) * n - 1, (y - y0 + 1) * n - 1], fill=SHUT if (x, y) in land.shut else NEW)
    small = lambda r: [((x - x0 * C) / step, (y - y0 * C) / step) for x, y in r]  # noqa: E731
    for what, price in (("water", WET), ("rail", RAIL), ("house", SHUT)):
        for c in cells:
            for r in land.at(c)[what]:
                r = small(r)
                pens[0].polygon(r, fill=price)
                if what == "house" and gap:
                    pens[0].line([*r, r[0]], fill=price, width=gap)
    kinds, wide = SORTS[sort][1:] if sort else (("road",), 0)
    wide = wide if least is None else least
    streets = [(q, w) for c in cells if c in land.own for q, w in land.big.get(c, ()) if wide and w >= wide]
    for q, w in streets:
        pens[1].line(small(q), fill=1, width=max(1, round(w / step)))
    for c in cells:
        own = land.is_own(c)
        for k in ("road",) if own else kinds:
            for r in land.at(c)[k] if not own or not streets else ():
                pens[1 if own else 2].polygon(small(r), fill=1)
    return cost, mine, theirs


def _search(cost, starts: list, goals: set) -> list | None:
    """The cheapest way from any of the starts to any of the goals, in steps."""
    w, h = cost.size
    price, best, came = cost.load(), {s: 0.0 for s in starts}, {}
    heap = [(0.0, s) for s in starts]
    heapq.heapify(heap)
    while heap:
        d, s = heapq.heappop(heap)
        if d > best[s]:
            continue
        if s in goals:
            way = [s]
            while s in came:
                s = came[s]
                way.append(s)
            return way[::-1]
        x, y = s
        for i, j, k in ((1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, 1.42), (1, -1, 1.42), (-1, 1, 1.42), (-1, -1, 1.42)):
            q = x + i, y + j
            if not (0 <= q[0] < w and 0 <= q[1] < h) or price[q] == SHUT and q not in goals:
                continue
            e = d + k * (price[q] if price[q] != SHUT else 1)
            if e < best.get(q, 1e18):
                best[q], came[q] = e, s
                heapq.heappush(heap, (e, q))
    return None


def _clear(price, a: tuple, b: tuple, most: int) -> bool:
    n = max(1, round(max(abs(b[0] - a[0]), abs(b[1] - a[1])) * 2))
    return all(price[round(a[0] + (b[0] - a[0]) * i / n), round(a[1] + (b[1] - a[1]) * i / n)] <= most for i in range(1, n))


def _straight(cost, way: list) -> list:
    """The way with as few bends as the houses and the water let."""
    price, out, i = cost.load(), [way[0]], 0
    while i < len(way) - 1:
        j = len(way) - 1
        while j > i + 1 and not _clear(price, way[i], way[j], max(price[s] for s in way[i + 1:j]) if j > i + 1 else SHUT):
            j -= 1 if j - i < 24 else max(1, (j - i) // 12)
        i = j
        out.append(way[i])
    return out


def _bends(pts: list, turn: float) -> list[list]:
    """The straight pieces of a way and the round bends between them, in turn."""
    out, at = [], pts[0]
    for a, b, c in zip(pts, pts[1:], pts[2:]):
        if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) < .03 * math.dist(a, b) * math.dist(b, c):
            continue  # it goes on straight
        k = min(turn, math.dist(a, b) / 2.2, math.dist(b, c) / 2.2)
        p, q = (tuple(b[i] + (s[i] - b[i]) * k / math.dist(b, s) for i in (0, 1)) for s in (a, c))
        out += [[at, p], [tuple((1 - t) ** 2 * p[i] + 2 * t * (1 - t) * b[i] + t * t * q[i] for i in (0, 1)) for t in (v / 8 for v in range(9))]]
        at = q
    return [*out, [at, pts[-1]]]


def _taper(wide: int, last: int) -> int:
    """How long a road takes to come to another width."""
    return max(32, min(96, 8 * abs(wide - last)))


def _lay(land: "_Land", cost, way: list, box: tuple, sort: str, legs: bool = False, out_of: tuple | None = None) -> list[dict]:
    """The lines of a way; those over water are bridges. Where it meets a narrower street of the map it narrows to it little by little.
    out_of: (point, width) of the street the way goes on from."""
    price, look = cost.load(), SORTS[sort][0]
    wide, curb = look["width"], look.get("curb")
    small = lambda q: ((q[0] - box[0] * C - K // 2) / K, (q[1] - box[1] * C - K // 2) / K)  # noqa: E731
    wet = lambda a, b: not _clear(price, small(a), small(b), WET - 1)  # noqa: E731
    pts = [(box[0] * C + x * K + K // 2, box[1] * C + y * K + K // 2) for x, y in (_legs(way) if legs else _straight(cost, way))]
    ends = {0: None, -1: None}  # (width) of the street at an end in the new map
    if out_of:
        pts, ends[0] = [tuple(out_of[0]), *pts], out_of[1]
    for i in (0, -1):
        if i == 0 and out_of:
            continue
        if land.inside(pts[i]):
            street = land.street(pts[i])
            pts[i], ends[i] = street or (pts[i], 6)
        else:
            pts[i] = tuple(_meet(land, *map(round, pts[i])) or pts[i])
    pts = [q for i, q in enumerate(pts) if not i or q != pts[i - 1]]
    if len(pts) < 2:
        return []
    stub = None
    if not land.inside(pts[-1]):
        pts, stub = _corner(land, pts)
    out: list = []

    def put(run: list, narrow: int = 0, back: bool = False):
        run = [[round(x), round(y)] for x, y in run]
        run = [q for i, q in enumerate(run) if not i or q != run[i - 1]]
        if len(run) < 2:
            return
        over = any(wet(a, b) for a, b in zip(run, run[1:]))
        old = out[-1] if out else None
        if not (narrow or curb or over) and old and not (old["bridge"] or old.get("narrow")) and old["points"][-1] == run[0] and \
                len(old["points"]) + len(run) < 60 and sum(math.dist(a, b) for a, b in zip(old["points"], old["points"][1:])) + math.dist(run[0], run[-1]) < 3000:
            old["points"] += run[1:]
        else:
            out.append({**look, "points": run[::-1] if back else run, "bridge": over, "guard": over, **({"narrow": narrow} if narrow else {})})

    runs = _bends(pts, TURN if legs or out_of else 24)
    for n, run in enumerate(runs):
        a, b = run[0], run[-1]
        long, part = math.dist(a, b), lambda k: tuple(a[i] + (b[i] - a[i]) * k for i in (0, 1))  # noqa: B023
        if len(run) > 2:
            put(run)
            continue
        first = _taper(wide, ends[0]) / long if long and not n and ends[0] and ends[0] < wide else 0
        last = _taper(wide, ends[-1]) / long if long and n == len(runs) - 1 and ends[-1] and ends[-1] < wide else 0
        if first + last > 1:
            first, last = first / (first + last), last / (first + last)
        if first:
            put([a, part(first)][::-1], ends[0])
        k = max(1, math.ceil(long * (1 - first - last) / 1500))  # a line of the editor takes 24 cells at most
        for i in range(k if first + last < 1 else 0):
            put([part(first + (1 - first - last) * v / k) for v in (i, i + 1)])
        if last:
            put([part(1 - last), b], ends[-1])
    if stub:  # what is left of the old corner grows over; a line of the same width lies under those after it
        out.insert(max(0, len(out) - 2), {**_ROAD, "surface": stub[2], "width": wide, "points": [[round(v) for v in q] for q in stub[:2]], "old": True})
    return out


def _corner(land: "_Land", pts: list) -> tuple[list, tuple | None]:
    """Where the road of the game ends just there, the two are one road with a bend, not a crossing: go on along it a little.
    -> (the way, the end of the old road that is left aside: its two ends and the ground around it)"""
    from . import ground, roads
    a, b = pts[-2], pts[-1]
    k = 0 if abs(b[0] - a[0]) >= abs(b[1] - a[1]) else 1  # the axis the way comes along
    if abs(b[1 - k] - a[1 - k]) > .2 * abs(b[k] - a[k]) or abs(b[k] - a[k]) < 2 * TURN:
        return pts, None
    at = lambda u, v: roads.game_at(*((round(u), round(v)) if k == 0 else (round(v), round(u)))) == 1  # noqa: E731
    d = 1 if b[k] > a[k] else -1

    def across(v):  # the two sides of the game's road there
        some = [u for u in range(-12, 28) if at(b[k] + u * d, v)]
        return (some[0], some[-1]) if some and some[-1] - some[0] == len(some) - 1 and len(some) >= 5 else None
    long = {}
    for s in (1, -1):
        n = 0
        while n < 80 and across(b[1 - k] + s * n):
            n += 4
        long[s] = n
    s = max(long, key=long.get)
    if long[s] < 80 or long[-s] > 20:
        return pts, None
    q = across(b[1 - k] + s * 72)
    u, v = b[k] + d * (q[0] + q[1] + 1) / 2, b[1 - k]
    turn = (lambda p: p) if k == 0 else (lambda p: p[::-1])
    around = roads.game_tile(*(round(w) for w in turn((u + 14 * d, v + s * 8))))
    kind = next((n for n, w in ground.KINDS.items() if around and w[1] == ground.ground_of(around)), "grass_dark")
    old = turn((u, v - s * (long[-s] + 2))), turn((u, v + s * (TURN - 8))), kind
    return [*pts[:-1], turn((u, v)), turn((u, v + s * 72))], old if q[1] - q[0] < 15 else None


def _meet(land: "_Land", x: int, y: int, far: int = 24) -> list | None:
    """The nearest square of a road of the game: the way was looked for in steps of 8 squares and may stop short of it."""
    from . import roads
    got = min(((math.hypot(i, j), i, j) for i in range(-far, far + 1) for j in range(-far, far + 1)
               if roads.game_at(x + i, y + j) == 1 and not land.inside((x + i, y + j))), default=None)
    if not got or not got[0]:
        return None
    n, i, j = got
    return [round(x + i + 2 * i / n), round(y + j + 2 * j / n)]


# ---------------------------------------------------------------- the road

def _pixels(im) -> list:
    w, raw = im.size[0], im.tobytes()
    return [(i % w, i // w) for i, v in enumerate(raw) if v]


def _box(cells, edge: int) -> tuple[int, int, int, int]:
    xs, ys = [c[0] for c in cells], [c[1] for c in cells]
    return max(0, min(xs) - edge), max(0, min(ys) - edge), max(xs) + edge, max(ys) + edge


def _roads(land: _Land, sort: str) -> list[dict]:
    """The road of a map that lies beside the game's: from its streets (a city: from its wide ones) to the roads of the game that suit it."""
    kinds = SORTS[sort][1]
    suits = lambda c: any(land.at(c)[k] for k in kinds)  # noqa: E731
    mine = [c for c in land.own if land.at(c)["road"]]
    if not mine:
        return []
    wide, exits = SORTS[sort][2], land.exits()
    for least in sorted({wide or 6, 6, 4}, reverse=True):  # the widest streets that leave the map go on as the road
        some = [q for q in exits if q[2] >= least]
        if some and (out := _out(land, sort, suits, some)):
            return out
    most = max((w for v in land.big.values() for _, w in v), default=0)
    wide = min(wide, most)
    ring = sorted({c for c, v in land.big.items() if c in land.own and any(w >= wide for _, w in v)} or mine)
    far = 2 * math.ceil((SORTS[sort][0]["width"] / 2 + 5) / K)  # the houses keep off the side of the road, not off its middle
    for _, a, c in _pairs(land, ring, suits)[:3]:
        for edge, gap in ((3, far), (5, far), (4, 2), (5, 0)):
            box = _box((a, c), edge)
            cost, m, t = _raster(land, box, gap, sort=sort, least=wide)
            goals = set(_pixels(t))
            way = sort != "village" and _square_way(cost, _pixels(m), goals, HARD, 25)
            if way and len(way) > 1:
                return _lay(land, cost, way, box, sort, True)
            way = _search(cost, _pixels(m), goals)
            if way and len(way) > 1:
                return _lay(land, cost, way, box, sort)
    return []


def _out(land: _Land, sort: str, suits, exits: list) -> list[dict]:
    """The road that goes on from a street where it leaves the map, in its direction."""
    wide = SORTS[sort][0]["width"]
    far = 2 * math.ceil((wide / 2 + 5) / K)
    for _, a, c in _pairs(land, sorted({tuple(int(v) // C for v in q[0]) for q in exits}), suits)[:3]:
        left = list(exits)
        for edge, gap in ((3, far), (5, far)):
            box = _box((a, c), edge)
            cost, _, t = _raster(land, box, gap, sort=sort)
            (w, h), price, goals = cost.size, cost.load(), set(_pixels(t))
            starts = {}
            for q in left:
                (x, y), (i, j), width = q
                n = (_taper(wide, width) if width < wide else 16) + TURN
                s = tuple(int((v + d * n - o * C) // K) for v, d, o in ((x, i, box[0]), (y, j, box[1])))
                if 0 <= s[0] < w and 0 <= s[1] < h and all(price[p] < WET for p in _between(((x - box[0] * C) / K, (y - box[1] * C) / K), s, 3) if 0 <= p[0] < w and 0 <= p[1] < h):
                    starts[s] = q
            for _ in range(8):
                way = starts and (sort != "village" and _square_way(cost, list(starts), goals, HARD, 25) or _search(cost, list(starts), goals))
                if not way or len(way) < 2:
                    break
                (x, y), (i, j), width = starts[way[0]]
                on = way[min(len(way) - 1, 6)]
                if (on[0] - way[0][0]) * i + (on[1] - way[0][1]) * j < -.2 * math.dist(on, way[0]):
                    del starts[way[0]]  # it would turn right back
                    continue
                return _lay(land, cost, way, box, sort, sort != "village", ((x - 8 * i, y - 8 * j), width))
    return []


def _between(a: tuple, b: tuple, skip: int = 0) -> list:
    n = max(1, round(math.dist(a, b) * 2))
    return [(int(a[0] + (b[0] - a[0]) * k / n), int(a[1] + (b[1] - a[1]) * k / n)) for k in range(skip * 2, n + 1)]


def _pairs(land: _Land, ring: list, suits) -> list[tuple]:
    """(distance, cell of the map, cell of the game with a road), the nearest first."""
    theirs = [c for c in land.game - land.own if c not in land.shut]
    # the game's cells by how far they are from the map: the first with a road
    x0, y0, x1, y1 = _box(ring, 0)
    theirs.sort(key=lambda c: math.hypot(max(x0 - c[0], 0, c[0] - x1), max(y0 - c[1], 0, c[1] - y1)))
    pairs = []
    for c in theirs:
        far = math.hypot(max(x0 - c[0], 0, c[0] - x1), max(y0 - c[1], 0, c[1] - y1))
        if pairs and far > pairs[0][0] + 1 or len(pairs) > 400:
            break
        if suits(c):
            a = min(ring, key=lambda q: math.dist(q, c))
            pairs.append((math.dist(a, c), a, c))
            pairs.sort()
    return pairs


def _cut(land: _Land) -> list[dict]:
    """The roads of the game that end at the edge of a map in the place of a town: each goes on to the nearest street."""
    out, ends = [], []
    for c in sorted(land.game - land.own):
        sides = [d for d in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (c[0] + d[0], c[1] + d[1]) in land.own]
        if not sides or not land.at(c)["road"]:
            continue
        _, _, t = _raster(land, (*c, *c), 0)
        road = set(_pixels(t))
        kinds = {k: set(_pixels(_raster(land, (*c, *c), 0, sort=s)[2])) for k, s in (("primary", "city"), ("secondary", "town"), ("tertiary", "village"))}
        for i, j in sides:
            run: list = []
            for k in range(N + 1):
                s = (N - 1 if i > 0 else 0, k) if i else (k, N - 1 if j > 0 else 0)
                if k < N and s in road:
                    run.append(s)
                elif run:
                    at = run[len(run) // 2]
                    ends.append((c, at, (i, j), next((LIKE[k] for k in ROADS if at in kinds[k]), "village")))
                    run = []
    ends.sort(key=lambda q: ("city", "town", "village").index(q[3]))
    for c, s, (i, j), sort in ends[:JOINS]:
        inside = c[0] + i, c[1] + j
        for edge in (2, 5):
            box = _box((c, inside), edge)
            cost, m, _ = _raster(land, box, 0)
            w, h = cost.size
            for x in range(box[0], box[2] + 1):  # the way lies in the new map only
                for y in range(box[1], box[3] + 1):
                    if (x, y) not in land.own:
                        cost.paste(SHUT, ((x - box[0]) * N, (y - box[1]) * N, (x - box[0] + 1) * N, (y - box[1] + 1) * N))
            at = (c[0] - box[0]) * N + s[0], (c[1] - box[1]) * N + s[1]
            way = _search(cost, [at], set(_pixels(m)))
            if way and len(way) > 1:
                out += _lay(land, cost, way, box, sort)
                break
    return out


# ---------------------------------------------------------------- the power line

def towers() -> list[tuple[int, int]]:
    """The middles of the game's towers, read from its map once."""
    f = RUNS_DIR / "_worlded-cache" / "power-towers.json"
    src = GAME_MAPS / basecell.MAP
    from .config import GAME_DIR
    stamp = [int((GAME_DIR / "SVNRevision.txt").stat().st_mtime) if (GAME_DIR / "SVNRevision.txt").exists() else 0, len(newmap._game_cells())]
    try:
        q = json.loads(f.read_text(encoding="utf-8"))
        if q["stamp"] == stamp:
            return [tuple(v) for v in q["towers"]]
    except (OSError, ValueError, KeyError):
        pass
    from . import lotbin
    feet = {}
    for h in src.glob("*.lotheader"):
        raw = h.read_bytes()
        if f"{power.SHEET}7\n".encode() not in raw:
            continue
        cx, cy = map(int, h.stem.split("_"))
        _, pk = lotbin.load(src, cx, cy)
        low = -pk.min_level * 64
        for i, ch in enumerate(pk.chunks):
            for k in range(64):
                for t in (ch.get(low + k) or (0, ()))[1]:
                    if t in (f"{power.SHEET}7", f"{power.SHEET}1"):  # the first and the last corner of a tower
                        feet[cx * C + i // 32 * 8 + k // 8, cy * C + i % 32 * 8 + k % 8] = int(t[len(power.SHEET):])
    out = [(x + 2, y + 3) for (x, y), t in sorted(feet.items()) if t == 7]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"stamp": stamp, "towers": out}), encoding="utf-8")
    return out


OVER = {1: 1, NEW: 6, SHUT: 4}  # wires: what a step costs over free ground, nothing, houses (the rest: 2)
HARD = {1: 1, NEW: 2, RAIL: RAIL, WET: WET, SHUT: None}  # a highway


def _legs(way: list) -> list:
    """The bends of a way along the axes, with its ends."""
    return [way[0]] + [q for p, q, r in zip(way, way[1:], way[2:]) if (p[0] == q[0]) != (q[0] == r[0])] + [way[-1]]


def _square_way(cost, starts: list, goals: set, prices: dict = OVER, bend: int = 40) -> list | None:
    """A way of straight legs along the axes with few bends; wires may pass over houses, but it bends on free ground only."""
    w, h = cost.size
    price, best, came = cost.load(), {}, {}
    heap = []
    for s in starts:
        for d in (0, 1):
            best[s, d] = 0.0
            heap.append((0.0, s, d))
    heapq.heapify(heap)
    while heap:
        e, s, d = heapq.heappop(heap)
        if e > best[s, d]:
            continue
        if s in goals:
            way, k = [s], (s, d)
            while k in came:
                k = came[k]
                if k[0] != way[-1]:
                    way.append(k[0])
            return way[::-1]
        if price[s] <= NEW and e + bend < best.get((s, 1 - d), 1e18):
            best[s, 1 - d], came[s, 1 - d] = e + bend, (s, d)
            heapq.heappush(heap, (e + bend, s, 1 - d))
        for i in (-1, 1):
            q = (s[0] + i, s[1]) if d == 0 else (s[0], s[1] + i)
            if 0 <= q[0] < w and 0 <= q[1] < h:
                v = prices.get(price[q], 2)
                if v is None:
                    if q not in goals:
                        continue
                    v = 1
                v += e
                if v < best.get((q, d), 1e18):
                    best[q, d], came[q, d] = v, (s, d)
                    heapq.heappush(heap, (v, q, d))
    return None


def _wires(land: _Land, lines: list[dict]) -> list[dict]:
    """The power line beside a new road: from the edge of the map to the game's line, or to where the road ends."""
    lines = [q for q in lines if not q.get("old")]
    a, b = lines[0]["points"][-1 if lines[0].get("narrow") else 0], lines[-1]["points"][-1]
    near = sorted((math.dist(q, b), q) for q in towers() if (q[0] // C, q[1] // C) not in land.own)
    to = near[0][1] if near and near[0][0] < 3000 else None
    step, end = 16, to or b
    box = _box([(int(q[0]) // C, int(q[1]) // C) for q in (a, b, end)], 1)
    cost, mine, theirs = _raster(land, box, 2, step)
    price, (w, h) = cost.load(), cost.size
    road = set(_pixels(mine)) | set(_pixels(theirs))
    for q in lines:  # the new road is in nobody's way but a tower's
        for c, d in zip(q["points"], q["points"][1:]):
            n = max(1, int(math.dist(c, d) // 8))
            road |= {(int((c[0] + (d[0] - c[0]) * i / n) // step) - box[0] * C // step, int((c[1] + (d[1] - c[1]) * i / n) // step) - box[1] * C // step) for i in range(n + 1)}
    wide = {(x + i, y + j) for x, y in road for i in (-1, 0, 1) for j in (-1, 0, 1)}
    free = lambda s: 1 <= s[0] < w - 1 and 1 <= s[1] < h - 1 and s not in wide and all(price[s[0] + i, s[1] + j] <= NEW for i in (-1, 0, 1) for j in (-1, 0, 1))  # noqa: E731
    small = lambda q: (int(q[0] // step) - box[0] * C // step, int(q[1] // step) - box[1] * C // step)  # noqa: E731

    def round_(q, lo, hi, own=None):
        x, y = small(q)
        return [s for s in ((x + i, y + j) for i in range(-hi, hi + 1) for j in range(-hi, hi + 1)) if max(abs(s[0] - x), abs(s[1] - y)) >= lo and free(s)
                and (own is None or ((s[0] * step // C + box[0], s[1] * step // C + box[1]) in land.own) == own)]
    starts = round_(a, 2, 12, True) or round_(a, 2, 24)
    goals = set(round_(end, 1, 4) if to else round_(end, 2, 12, False))
    if not starts or not goals:
        return []
    for s in wide:  # it bends off the roads
        if 0 <= s[0] < w and 0 <= s[1] < h and price[s] <= NEW:
            price[s] = 3
    way = _square_way(cost, starts, goals)
    if not way or len(way) < 4:
        return []
    legs = _legs(way)
    pts = [legs[0]]
    for c, d in zip(legs, legs[1:]):  # the towers between the bends, on free ground
        k = 1 if c[0] == d[0] else 0
        long = abs(d[k] - c[k])
        n = max(1, round(long * step / power.SPAN))
        for i in range(1, n):
            u = c[k] + (d[k] - c[k]) * i / n
            some = [s for o in range(int(long / n / 3) + 1) for v in {round(u) + o, round(u) - o} if free(s := (c[0], v) if k else (v, c[1]))]
            if some:
                pts.append(some[0])
        pts.append(d)
    pts = [[box[0] * C + x * step + step // 2, box[1] * C + y * step + step // 2] for x, y in pts]
    out, n = [], 6
    for i in range(0, len(pts) - 1, n):
        out.append({"kind": "power", "span": 2000, "group": GROUP, "points": pts[i:i + n + 1]})
    return out


# ---------------------------------------------------------------- the project

def drop(p: dict) -> int:
    """Take away what the program laid."""
    n = len(p.get("lines", []))
    if n:
        p["lines"] = [q for q in p["lines"] if q.get("group") != GROUP]
    if p.get("new_map"):
        p["new_map"].pop("road", None)
    return n - len(p.get("lines", []))


def can(p: dict) -> bool:
    m = p.get("new_map")
    return bool(m) and not m.get("alone")


def lay(p: dict, road: bool = True, wires: bool = True, sort: str = "") -> dict:
    """Join the new map to the game's world anew; sort: village | town | city, "" = by the number of its houses. -> {road: squares, bridges, wires: towers, joined: roads of the game}."""
    from . import roads
    if not can(p):
        raise ValueError("Дорогу до гри можна прокласти лише для карти, що лежить у світі гри")
    if sort and sort not in SORTS:
        raise ValueError("Немає такого виду дороги")
    drop(p)
    land = _Land(p)
    sort = sort or land.sort
    over = bool(land.own & land.game)
    lines = (_cut(land) if over else _roads(land, sort)) if road or wires else []
    poles = _wires(land, lines) if wires and lines and not over else []
    laid = [roads.make({k: v for k, v in q.items() if k != "old"}) for q in [*(lines if road else []), *poles]]
    p.setdefault("lines", []).extend(laid)
    if laid:
        roads.clear_way(p, laid)
    tidy(p)
    streets = [q for q in laid if q["kind"] == "road"]
    return {"road": sum(roads.length(q) for q in streets), "bridges": sum(q["bridge"] for q in streets),
            "wires": sum(len(power.towers(q["points"], q["span"])) for q in laid if q["kind"] == "power"), "over": over, "sort": sort,
            "cells": len(p["new_map"].get("road", []))}
