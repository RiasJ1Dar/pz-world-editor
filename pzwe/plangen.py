"""Whole buildings drawn by the editor itself: by a purpose and a size (design), blocks of flats by numbers (apartments).
Ready plans and parts of buildings are in planparts.py; both draw with Sheet. Everything comes out as a plan of plans.py."""
from __future__ import annotations

import itertools
import random
import re
from collections import Counter

from . import plans, roofs

SHAPES = ("rect", "l", "t", "courtyard", "annex")
LAYOUTS = ("slab", "staggered", "courtyard")
BIG = plans.MAX  # sides of a generated building
RAIL = {"N": "fixtures_railings_01_25", "W": "fixtures_railings_01_24"}
STYLES = {
    "cottage": {"outer": "walls_exterior_wooden_01_24", "sheet": "roofs_30_02", "door_out": "fixtures_doors_01_4", "door_in": "fixtures_doors_01_4", "window": "fixtures_windows_01_0"},
    "siding": {"outer": "walls_exterior_house_01_32", "sheet": "roofs_30_01", "door_out": "fixtures_doors_01_44", "door_in": "fixtures_doors_01_0", "window": "fixtures_windows_01_24"},
    "brick": {"outer": "walls_exterior_house_01_16", "sheet": "roofs_30_02", "door_out": "fixtures_doors_01_44", "door_in": "fixtures_doors_01_0", "window": "fixtures_windows_01_24"},
    "stone": {"outer": "walls_exterior_house_02_0", "sheet": "roofs_30_06", "door_out": "fixtures_doors_02_4", "door_in": "fixtures_doors_01_4", "window": "fixtures_windows_01_0"},
    "modern": {"outer": "location_shop_mall_01_0", "sheet": "roofs_30_01", "door_out": "fixtures_doors_01_40", "door_in": "fixtures_doors_01_0", "window": "fixtures_windows_01_56"},
    "panel": {"outer": "walls_commercial_03_48", "sheet": "roofs_30_06", "door_out": "fixtures_doors_01_20", "door_in": "fixtures_doors_01_4", "window": "fixtures_windows_01_24"},
    "commercial": {"outer": "walls_commercial_03_16", "sheet": "roofs_30_08", "door_out": "fixtures_doors_01_48", "door_in": "fixtures_doors_01_56", "window": "fixtures_windows_01_56"},
    "industrial": {"outer": "industry_01_0", "sheet": "roofs_30_08", "door_out": "fixtures_doors_01_52", "door_in": "fixtures_doors_01_52", "window": "fixtures_windows_01_32"},
}
HOMES = ("cottage", "siding", "brick", "stone", "modern")
# purpose -> {way: how the floor is divided, bay: width of a room along the corridor, small: rooms for the smallest bays, fill: the rest}
KINDS = {
    "house": {"uk": "Житловий будинок", "en": "House", "way": "home", "bay": 5, "small": ("bathroom", "closet"), "fill": ("bedroom", "bedroom", "kidsbedroom", "office"), "style": HOMES},
    "apartments": {"uk": "Багатоквартирний", "en": "Apartments", "way": "bays", "bay": 8, "small": (), "fill": ("flat",), "style": ("brick", "panel", "stone", "modern")},
    "hotel": {"uk": "Готель", "en": "Hotel", "way": "bays", "bay": 5, "small": ("laundry", "janitor"), "fill": ("motelroom",), "style": ("brick", "siding", "modern")},
    "school": {"uk": "Школа", "en": "School", "way": "bays", "bay": 8, "small": ("bathroom", "janitor", "office", "breakroom"), "fill": ("classroom",), "style": ("brick", "stone", "commercial")},
    "clinic": {"uk": "Лікарня", "en": "Clinic", "way": "bays", "bay": 5, "small": ("bathroom", "medicalstorage", "office"), "fill": ("medical", "hospitalroom", "medicaloffice"), "style": ("commercial", "modern", "brick")},
    "office": {"uk": "Контора", "en": "Offices", "way": "bays", "bay": 5, "small": ("bathroom", "officestorage", "breakroom"), "fill": ("office",), "style": ("commercial", "modern", "brick")},
    "shop": {"uk": "Крамниця", "en": "Shop", "way": "band", "band": 3, "main": ("conveniencestore", "grocery", "toolstore", "clothesstore", "pharmacy"), "style": ("commercial", "brick", "modern")},
    "warehouse": {"uk": "Склад", "en": "Warehouse", "way": "band", "band": 4, "main": ("warehouse",), "style": ("industrial", "commercial")},
    "industrial": {"uk": "Цех", "en": "Workshop hall", "way": "band", "band": 4, "main": ("weldingworkshop", "warehouse"), "style": ("industrial", "commercial")},
    "garage": {"uk": "Гараж-майстерня", "en": "Garage", "way": "band", "band": 4, "main": ("mechanic",), "style": ("industrial", "commercial", "brick")},
}
TINY = {"house": "livingroom", "shop": "conveniencestore", "garage": "garage", "warehouse": "storage", "industrial": "shed"}


# ---------------------------------------------------------------- the sheet a plan is drawn on

class Sheet:
    """Rooms by key: "bedroom#2" is a room of the name before the #. Squares with one key on one level are one room."""

    def __init__(self, w: int, h: int):
        self.w, self.h = w, h
        self.at: dict[int, dict] = {}
        self.links: list = []
        self.gates: list = []
        self.stairs: list = []
        self.paint: dict = {}  # {key: {"wall", "floor"}} of rooms that do not look as such rooms usually do
        self.doors: dict = {}  # {(level, room, room): door tile}
        self.rails: list = []  # [(level, w, h)]: flat roofs people walk on, with a railing along their edge

    def room(self, z: int, key: str, x: int, y: int, w: int, h: int, over: bool = False) -> None:
        g = self.at.setdefault(z, {})
        for j in range(y, y + h):
            for i in range(x, x + w):
                if not (0 <= i < self.w and 0 <= j < self.h):
                    raise ValueError(f"{key}: outside the sheet")
                if (i, j) in g and not over:
                    raise ValueError(f"{key} and {g[i, j]} overlap")
                g[i, j] = key

    def door(self, z: int, a: str, b: str) -> None:
        self.links.append((z, a, b))

    def gate(self, z: int, key: str, side: str) -> None:
        self.gates.append((z, key, side))

    def stair(self, z: int, x: int, y: int, dir: str = "N") -> None:
        self.stairs.append({"x": x, "y": y, "z": z, "dir": dir})

    def busy(self, z: int) -> set:
        out = set()
        for s in self.stairs:
            if z in (s["z"], s["z"] + 1):
                out |= {(s["x"] + (s["dir"] == "W") * i, s["y"] + (s["dir"] == "N") * i) for i in (1, 2, 3)}
        return out

    def _walls(self, z: int, a: str, b: str | None, side: str = "") -> list:
        """Edges between two rooms, or of a room and the outside on one side."""
        g, busy, out = self.at[z], self.busy(z), []
        for (x, y), key in g.items():
            if key != a:
                continue
            for d, (dx, dy) in plans.STEP.items():
                o = (x + dx, y + dy)
                if (not side or d == side) and g.get(o) == b and (x, y) not in busy and o not in busy:
                    out.append((d, y if d in "NS" else x, x if d in "NS" else y, (x, y)))
        return out

    def _open(self, edges: dict, z: int, places: list, what: str, tile: str | None = None) -> None:
        if not places:
            raise ValueError(f"No common wall: {what}, level {z}")
        lines: dict = {}
        for d, line, along, at in sorted(places):
            lines.setdefault((d, line), []).append(at)
        run = max(lines.values(), key=len)
        d = next(k for k, q in lines.items() if q is run)[0]
        x, y = run[len(run) // 2]
        x, y = (x, y + 1) if d == "S" else (x + 1, y) if d == "E" else (x, y)
        edges[f"{z},{x},{y},{'N' if d in 'NS' else 'W'}"] = {"kind": "door", **({"tile": tile} if tile else {})}

    def plan(self, name: str, style: str, roof: str, **roof_more) -> dict:
        keys: dict = {}
        for z in sorted(self.at):
            for q in sorted(self.at[z], key=lambda k: (k[1], k[0])):
                keys.setdefault(self.at[z][q], len(keys) + 1)
        edges: dict = {}
        for z, a, b in self.links:
            self._open(edges, z, self._walls(z, a, b), f"{a} - {b}", self.doors.get((z, a, b)))
        for z, a, side in self.gates:
            self._open(edges, z, self._walls(z, a, None, side), f"{a} {side}")
        for z, g in self.at.items():  # a balcony has a railing
            for (x, y), key in g.items() if z > 0 else ():
                if key.split("#")[0] == plans.PORCH:
                    for d, (dx, dy) in plans.STEP.items():
                        if (x + dx, y + dy) not in g:
                            s = "N" if d in "NS" else "W"
                            edges[f"{z},{x + (d == 'E')},{y + (d == 'S')},{s}"] = {"kind": "wall", "wall": "=" + RAIL[s]}
        for z, w, h in self.rails:
            for s, line in (("N", [(x, y) for x in range(w) for y in (0, h)]), ("W", [(x, y) for y in range(h) for x in (0, w)])):
                for x, y in line:
                    if (x, y) not in self.at[z] and (x - (s == "W"), y - (s == "N")) not in self.at[z]:
                        edges[f"{z},{x},{y},{s}"] = {"kind": "wall", "wall": "=" + RAIL[s]}
        st = STYLES[style]
        return plans.clean({
            "name": name, "w": self.w, "h": self.h, "rooms": [{"name": k.split("#")[0], **self.paint.get(k, {})} for k in keys],
            "levels": {str(z): [[keys.get(g.get((x, y)), 0) for x in range(self.w)] for y in range(self.h)] for z, g in self.at.items()},
            "edges": edges, "stairs": self.stairs, "style": {k: st[k] for k in ("outer", "door_out", "door_in", "window")},
            "roof": {"type": roof, "sheet": st["sheet"], **roof_more}})


def finish(p: dict, seed: int = 1, furniture: bool = True, alike: dict | None = None) -> dict:
    """Missing doors, windows, furniture. alike = {level: the level it repeats}: its furniture is copied, not thought out again."""
    p = plans.auto_openings(p)
    wide = lambda z: sum(map(bool, itertools.chain(*p["levels"][str(z)])))  # noqa: E731
    for z in sorted(int(q) for q in p["levels"]) if furniture else ():
        if alike and z in alike and 2 * wide(z) > wide(alike[z]):  # not the hut on a roof
            p["things"] += [{**t, "z": z} for t in p["things"] if t["z"] == alike[z]]
        else:
            p = plans.furnish(p, z, seed=seed * 1009 + z * 31)
    p = plans.clean(p)
    c = plans.check(p)
    if c["status"] == "block":
        raise ValueError(c["problems"][0])
    return p


def _whole(v, low: int, high: int, what: str) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        n = low - 1
    if not low <= n <= high:
        raise ValueError(f"{what}: від {low} до {high}")
    return n


# ---------------------------------------------------------------- by a purpose and a size

def _mask(shape: str, w: int, h: int) -> set:
    r = min(8, max(3, min(w, h) // 3))
    inside = {"rect": lambda x, y: True, "l": lambda x, y: x < w // 2 or y < h // 2,
              "t": lambda x, y: y < max(3, h // 3) or abs(2 * x + 1 - w) <= max(4, w // 3),
              "courtyard": lambda x, y: not (r <= x < w - r and r <= y < h - r),
              "annex": lambda x, y: x < 2 * w // 3 or y < h // 2}[shape]
    return {(x, y) for x in range(w) for y in range(h) if inside(x, y)}


def _spine(shape: str, w: int, h: int, t: int, shift: int) -> list[tuple[int, int, int, int]]:
    """Corridors t wide through every wing; none when a wing is too narrow for rooms on both sides (or one, round a yard)."""
    if shape == "rect":
        if min(w, h) < t + 6:
            return []
        shift = shift if min(w, h) >= t + 8 else 0
        return [(0, (h - t) // 2 + shift, w, t)] if w >= h else [((w - t) // 2 + shift, 0, t, h)]
    if shape == "courtyard":
        r = min(8, max(3, min(w, h) // 3))
        a = r - t
        return [] if a < 3 else [(a, a, w - 2 * a, t), (a, h - r, w - 2 * a, t), (a, a, t, h - 2 * a), (w - r, a, t, h - 2 * a)]
    top = {"l": h // 2, "t": max(3, h // 3), "annex": h // 2}[shape]
    left, wide = {"l": (0, w // 2), "t": (0, w), "annex": (0, 2 * w // 3)}[shape]
    leg = max(4, w // 3) if shape == "t" else wide
    if min(top, leg) < t + 6:
        return []
    y, x = (top - t) // 2, left + (wide - t) // 2
    return [(0 if shape != "l" else x, y, w if shape != "l" else w - x, t), (x, y, t, h - y)]


def _own_spine(inside: set, t: int) -> list[tuple[int, int, int, int]]:
    """Corridors for an outline: through the longest wing, and through the others as far as a corridor already there."""
    out: list = []
    have: set = set()
    for x, y, w, h in sorted(roofs.wings(inside), key=lambda r: -r[2] * r[3]):
        if min(w, h) < t + 6:
            continue
        wide = w >= h
        for flat in (wide, not wide) if out else (wide,):
            line = [(i, y + (h - t) // 2 + k) for i in range(x, x + w) for k in range(t)] if flat else [(x + (w - t) // 2 + k, j) for j in range(y, y + h) for k in range(t)]
            lane = {q[0] if flat else q[1] for q in line}
            across = sorted({q[1] if flat else q[0] for q in line})
            for step in (1, -1) if out else ():  # on, until it meets one
                n = max(lane) if step > 0 else min(lane)
                more = set()
                while True:
                    n += step
                    cells = {(n, k) if flat else (k, n) for k in across}
                    if not cells <= inside:
                        break
                    more.add(n)
                    if cells & have:
                        lane |= more
                        break
            a, b = min(lane), max(lane) + 1
            rect = (a, across[0], b - a, t) if flat else (across[0], a, t, b - a)
            cells = {(i, j) for i in range(rect[0], rect[0] + rect[2]) for j in range(rect[1], rect[1] + rect[3])}
            if cells <= inside and (not out or cells & have):
                out.append(rect)
                have |= cells
                break
    return out


def _stairs_in(spine: list, inside: set) -> dict | None:
    """A straight run of five in the corridor with a lane beside it."""
    for x, y, w, h in sorted(spine, key=lambda q: -max(q[2:])):
        n = h > w
        size, thick = (h, w) if n else (w, h)
        if size < 7 or thick < 2:
            continue
        side = 1 if thick > 2 else 0
        for at in (1, size - 6):
            s = {"x": x + side, "y": y + at, "dir": "N"} if n else {"x": x + at, "y": y + side, "dir": "W"}
            if all((s["x"] + (not n) * i, s["y"] + n * i) in inside for i in range(5)):
                return s
    return None


def _well(inside: set, w: int, h: int, rnd: random.Random) -> tuple[tuple, dict]:
    """A stairwell for a building without corridors: against an outer wall, so that what is left makes good rooms."""
    short = min(w, h)
    wide = short if short <= 4 else 3
    best = []
    for n in (True, False):
        for size in (6, 5):
            a, b = (wide, size) if n else (size, wide)
            for x in range(w - a + 1):
                for y in range(h - b + 1):
                    cells = {(x + i, y + j) for i in range(a) for j in range(b)}
                    if not cells <= inside:
                        continue
                    edge = sum((x + i, y - 1) not in inside for i in range(a)) + sum((x + i, y + b) not in inside for i in range(a)) \
                        + sum((x - 1, y + j) not in inside for j in range(b)) + sum((x + a, y + j) not in inside for j in range(b))
                    south = sum((x + i, y + b) not in inside for i in range(a))
                    best.append((edge * 2 - south - (size == 5) * 6 + rnd.random(), (x, y, a, b), n))
    if not best:
        raise ValueError("Для сходів замало місця: потрібно хоча б 5 квадратів уздовж і 3 впоперек")
    _, (x, y, a, b), n = max(best)
    side = 1 if wide > 2 else 0
    return (x, y, a, b), {"x": x + (side if n else 0), "y": y + (0 if n else side), "dir": "N" if n else "W"}


def _cut(g: dict, rect: tuple, names: list, rnd: random.Random) -> None:
    """Divide a rectangle between rooms by their weights, always across its longer side."""
    x, y, w, h = rect
    if len(names) == 1 or max(w, h) < 4 or w * h < 9:
        for i in range(x, x + w):
            for j in range(y, y + h):
                g[i, j] = names[0][0]
        return
    half = max(1, len(names) // 2)
    a, b = names[:half], names[half:]
    size = max(w, h)
    part = sum(q[1] for q in a) / sum(q[1] for q in names)
    n = min(size - 2, max(2, round(size * part) + (rnd.choice((-1, 0, 0, 1)) if size > 8 else 0)))
    if w >= h:
        _cut(g, (x, y, n, h), a, rnd)
        _cut(g, (x + n, y, w - n, h), b, rnd)
    else:
        _cut(g, (x, y, w, n), a, rnd)
        _cut(g, (x, y + n, w, h - n), b, rnd)


def _share(g: dict, rects: list, names: list, rnd: random.Random) -> None:
    """Rooms for several rectangles: each takes as much of the list as its size asks for."""
    rects = sorted(rects, key=lambda r: -r[2] * r[3])
    left, area = list(names), sum(r[2] * r[3] for r in rects)
    for i, r in enumerate(rects):
        if not left:
            _cut(g, r, [(f"{'closet' if r[2] * r[3] < 9 else 'storage'}#{i}", 1)], rnd)
            continue
        n = len(left) if i == len(rects) - 1 else max(1, min(len(left), round(len(names) * r[2] * r[3] / area)))
        _cut(g, r, left[:n], rnd)
        left = left[n:]


def _home_rooms(area: int, z: int, floors: int, rnd: random.Random) -> list:
    if z < 0:
        return [("basement", 4)] + ([("laundry", 1.5)] if area >= 60 else []) + ([("storage", 2)] if area >= 90 else [])
    if z > 0:
        n = max(1, min(6, area // 28))
        out = [(f"{'kidsbedroom' if i % 3 == 1 else 'bedroom'}#{i}", 3) for i in range(n)]
        out[len(out) // 2:len(out) // 2] = [("bathroom", 1.3)] if area >= 20 else []
        return out + ([("closet", .8)] if area >= 110 else []) + ([("office", 2)] if area >= 200 else [])
    beds = 0 if floors > 1 and area < 130 else 1 if area < 90 else 2 if area < 170 else 3
    out = [("livingroom", 4), ("kitchen", 2.4)]
    out += [("diningroom", 2)] if area >= 110 else []
    out += [("hall#in", 1.4)] if area >= 80 else []
    out += [("bathroom", 1.2)] if area >= 24 else []
    out += [(f"{'kidsbedroom' if i == 1 else 'bedroom'}#{i}", 2.8) for i in range(beds)] if area >= 36 else []
    out += [("laundry", 1)] if area >= 140 else []
    out += [("garagestorage", 2.5)] if area >= 200 else []
    return out


def _flat(s: Sheet, z: int, g: dict, rect: tuple, side: str, no: str, rnd: random.Random, kind: str) -> None:
    """A flat or a hotel room in a bay; side = where the corridor is. u runs along the corridor, v away from it."""
    x, y, w, h = rect
    U, V = (w, h) if side in "NS" else (h, w)

    def put(key, u, v, a, b):
        for i in range(u, u + a):
            for j in range(v, v + b):
                q = {"N": (x + i, y + j), "S": (x + i, y + h - 1 - j), "W": (x + j, y + i), "E": (x + w - 1 - j, y + i)}[side]
                g[q] = f"{key}#{no}"
    if kind == "motelroom":
        put("motelroom", 0, 0, U, V)
        if U >= 4 and V >= 5:
            put("bathroom", rnd.choice((0, U - 2)), V - 2, 2, 2)
            s.door(z, f"motelroom#{no}", f"bathroom#{no}")
        return
    if U < 6 or V < 5:
        put("livingroom", 0, 0, U, V)
        return
    f = max(3, V // 2)
    b, p = 3 if U >= 8 else 2, U // 2
    flip = rnd.random() < .5
    put("livingroom", b if flip else 0, 0, U - b, f)
    put("bathroom", 0 if flip else U - b, 0, b, f)
    one, two = rnd.sample(("bedroom", "kitchen"), 2)
    put(one, 0, f, p, V - f)
    put(two, p, f, U - p, V - f)
    for q in ("bathroom", "bedroom", "kitchen"):
        s.door(z, f"livingroom#{no}", f"{q}#{no}")


def _bays(s: Sheet, z: int, g: dict, inside: set, spine: set, k: dict, floors: int, rnd: random.Random) -> None:
    """Rooms on both sides of the corridors."""
    bays = []
    for x, y, w, h in plans._rects(inside - spine):
        touch = {"N": sum((i, y - 1) in spine for i in range(x, x + w)), "S": sum((i, y + h) in spine for i in range(x, x + w)),
                 "W": sum((x - 1, j) in spine for j in range(y, y + h)), "E": sum((x + w, j) in spine for j in range(y, y + h))}
        side = max(touch, key=touch.get)
        size = w if side in "NS" else h
        n = max(1, round(size / k["bay"]))
        marks = [round(size * i / n) for i in range(n + 1)]
        for a, b in zip(marks, marks[1:]):
            bays.append(((x + a, y, b - a, h) if side in "NS" else (x, y + a, w, b - a), side, touch[side]))
    kinds: dict = {}
    order = sorted(range(len(bays)), key=lambda i: (bays[i][0][2] * bays[i][0][3], rnd.random()))
    if z == 0 and k["way"] == "bays" and len(bays) > 3:  # the way in, on the south side when it can be
        mid = sum(q[0] for q in inside) / len(inside)
        door = lambda i: (bays[i][0][1] + bays[i][0][3], -abs(bays[i][0][0] + bays[i][0][2] / 2 - mid))  # noqa: E731
        south = [i for i in order if bays[i][2] and bays[i][1] == "N" and (bays[i][0][0], bays[i][0][1] + bays[i][0][3]) not in inside]
        if south:
            kinds[max(south, key=door)] = "lobby"
    order = [i for i in order if i not in kinds]
    small = [n for n in (k["small"] if z >= 0 else ("bathroom",)) if not (n == "laundry" and z > 0)]
    for i, name in zip(order, small[:max(0, (len(order) + 1) // 2)]):
        kinds[i] = name
    rest = [i for i in range(len(bays)) if i not in kinds]
    turn = rnd.randrange(len(k["fill"]))
    for n, i in enumerate(rest):
        kinds[i] = k["fill"][(n + turn) % len(k["fill"])] if z >= 0 else "storage"
    for i, (r, side, _) in enumerate(bays):
        name = kinds[i]
        if name in ("flat", "motelroom"):
            _flat(s, z, g, r, side, str(i), rnd, name)
            continue
        for a in range(r[0], r[0] + r[2]):
            for b in range(r[1], r[1] + r[3]):
                g[a, b] = f"{name}#{i}"
        if name == "lobby":
            s.door(z, f"lobby#{i}", "hall")
            s.gate(z, f"lobby#{i}", "S")


def _tails(g: dict) -> None:
    """A strip of a room one square wide along the corridor makes the corridor wider: nothing can stand in such a room."""
    broad = {(x + a, y + b) for x, y in g for a in (0, 1) for b in (0, 1)
             if len({g.get((x + i, y + j)) for i in (0, 1) for j in (0, 1)}) == 1}
    thin = {q for q in g if q not in broad and g[q] != "hall"}
    while thin:
        first = thin.pop()
        piece, todo = {first}, [first]
        while todo:
            x, y = todo.pop()
            for dx, dy in plans.STEP.values():
                o = (x + dx, y + dy)
                if o in thin and g[o] == g[first]:
                    thin.discard(o)
                    piece.add(o)
                    todo.append(o)
        by = {q for q in piece if any(g.get((q[0] + dx, q[1] + dy)) == "hall" for dx, dy in plans.STEP.values())}
        if len(by) >= 4:
            g.update(dict.fromkeys(by, "hall"))


def _tidy(g: dict, keep: set) -> None:
    """Scraps too small for a room go to the neighbour they share the longest wall with."""
    for _ in range(4):
        seen, done = set(), True
        for q in sorted(g):
            if q in seen or g[q] in keep:
                continue
            piece, todo = {q}, [q]
            while todo:
                x, y = todo.pop()
                for dx, dy in plans.STEP.values():
                    o = (x + dx, y + dy)
                    if o not in piece and g.get(o) == g[q]:
                        piece.add(o)
                        todo.append(o)
            seen |= piece
            if len(piece) > 3 and any({(x + 1, y), (x, y + 1), (x + 1, y + 1)} <= piece for x, y in piece):
                continue
            near = Counter(g[o] for x, y in piece for dx, dy in plans.STEP.values() if (o := (x + dx, y + dy)) in g and o not in piece)
            if near:
                key = max(near, key=lambda n: (n not in keep, near[n], n))
                g.update(dict.fromkeys(piece, key))
                done = False
        if done:
            return


def design(kind: str = "house", w: int = 14, h: int = 12, floors: int = 1, basements: int = 0, shape: str = "rect", seed: int = 1,
           style: str = "", furniture: bool = True, name: str = "", main: str = "", back: tuple = (),
           cells: frozenset | None = None) -> dict:
    """A building for a purpose: the same numbers always give the same plan, another seed gives another one.
    main, back = the names of the front room and of those behind it, for shops, garages and workshops.
    cells = the squares of an outline of its own, in place of a shape."""
    k = KINDS.get(kind)
    if not k:
        raise ValueError(f"Немає такого призначення будівлі: {kind}")
    if shape not in SHAPES:
        raise ValueError(f"Немає такої форми будівлі: {shape}")
    if style and style not in STYLES:
        raise ValueError(f"Немає такого стилю: {style}")
    w, h = _whole(w, 2, BIG, "Ширина"), _whole(h, 2, BIG, "Довжина")
    floors, basements = _whole(floors, 1, plans.MAX_Z + 1, "Поверхи"), _whole(basements, 0, -plans.MIN_Z, "Підвали")
    seed = _whole(seed, 0, 2 ** 31 - 1, "Число варіанта")
    if shape != "rect" and min(w, h) < 10:
        raise ValueError("Для такої форми потрібно хоча б 10×10 квадратів")
    many = floors + basements > 1
    if many and (max(w, h) < 5 or min(w, h) < 3):
        raise ValueError("Для сходів замало місця: потрібно хоча б 5 квадратів уздовж і 3 впоперек")
    rnd = random.Random(f"{kind},{w},{h},{shape},{seed}")
    style = style or rnd.choice(k["style"])
    inside = set(cells) if cells else _mask(shape, w, h)
    if cells:
        shape = "own"
    s = Sheet(w, h)
    spine: list = []
    if k["way"] != "band":
        shift = rnd.choice((-1, 0, 1))
        for t in (3, 2) if many else (2,):
            spine = spine or (_own_spine(inside, t) if cells else _spine(shape, w, h, t, shift))
    if k["way"] == "home" and (w * h < 180 or not many):
        spine = []
    hall = {(i, j) for x, y, a, b in spine for i in range(x, x + a) for j in range(y, y + b)} & inside
    run = _stairs_in(spine, inside) if many and spine else None
    if many and not run:
        well, run = _well(inside - hall, w, h, rnd)
        hall |= {(i, j) for i in range(well[0], well[0] + well[2]) for j in range(well[1], well[1] + well[3])}
    behind, asked, main = back[0] if back else "storage", main, main or (rnd.choice(k["main"]) if k["way"] == "band" else "")
    twins = {}
    for z in range(-basements, floors):
        if z > 1 or z < -1:  # upper floors repeat the first one, deep basements the first basement
            twins[z] = 1 if z > 0 else -1
            continue
        g = dict.fromkeys(hall, "hall")
        area = len(inside) - len(hall)
        if area and min(w, h) < 6 and k["way"] != "home":
            g.update(dict.fromkeys(inside - hall, "storage" if z < 0 else asked or TINY.get(kind, "office")))
        elif k["way"] == "band":
            deep = max(3, h // k["band"])
            back = {q for q in inside - hall if q[1] < deep}
            g.update(dict.fromkeys(inside - hall - back, ("storage" if kind == "shop" else "warehouse") if z < 0 else main))
            names = [(behind if z >= 0 else "storage", 4)] + ([("bathroom", 1.4)] if w >= 6 else []) + ([("office", 2.2)] if w >= 10 else [])
            _share(g, plans._rects(back), rnd.sample(names, len(names)), rnd)
        elif spine and (k["way"] == "bays" or z > 0):
            _bays(s, z, g, inside, hall, k, floors, rnd)
        elif k["way"] == "home":
            _share(g, plans._rects(inside - hall), _home_rooms(area, z, floors, rnd), rnd)
        else:
            names = [(f"{k['fill'][i % len(k['fill'])]}#{i}".replace("flat", "bedroom"), 3) for i in range(max(1, area // 30))]
            if kind == "apartments":
                names = _home_rooms(area, 0, 1, rnd)
            elif area >= 24:
                names.append(("bathroom", 1.3))
            _share(g, plans._rects(inside - hall), names if z >= 0 else [("storage", 1)], rnd)
        if cells:
            _tails(g)
        _tidy(g, {"hall"})
        s.at[z] = g
    alike = {}
    for z in range(-basements, floors):
        if z in twins:
            s.at[z] = s.at[twins[z]]
            s.links += [(z, a, b) for q, a, b in s.links if q == twins[z]]
            first = twins[z] * 2  # two different sets of furniture, then again
            alike |= {z: first if z % 2 == 0 else twins[z]} if abs(z) > 2 else {}
        if z < floors - 1 and many:
            s.stairs.append({**run, "z": z})
    s.links = [q for q in s.links if s._walls(*q)]  # a scrap may have taken a wall away: auto_openings finds another way
    s.gates = [q for q in s.gates if s._walls(q[0], q[1], None, q[2])]
    if basements:  # the deepest one is copied last, from a level already furnished
        alike = {z: a for z, a in alike.items() if z > 0}
    if shape == "rect" and floors <= 3 and max(w, h) <= 40 and k["way"] != "band":
        roof = rnd.choice(("gable", "gable", "hip", "shed") if kind == "house" and min(w, h) <= 12 else ("gable", "hip"))
        if roof == "shed" and h > 8:  # one slope over a deep house would stand higher than the house itself
            roof = "gable"
    elif cells and kind == "house" and floors <= 3:
        roof = "hip"
    else:
        roof = "flat"
    if floors > plans.MAX_Z:
        roof = "flat"
    p = finish(s.plan(name or f"{k['uk']} {w}×{h}", style, roof), seed, furniture, alike)
    return p


# ---------------------------------------------------------------- blocks of flats by numbers

def flatbox(s: Sheet, z: int, no: str, x: int, y: int, w: int, h: int, side: str, stairs_hall: str = "hall", mix: int = 0) -> None:
    """A flat with its own hall in a rectangle (9 x 8 and more). side = the wall where the stairwell is. The hall goes in from
    the door, small rooms stand on both sides of it, the living room lies across its end."""
    U, V = (w, h) if side in "NS" else (h, w)
    if U < 8 or V < 8:
        raise ValueError("A flat needs 8 x 8 squares")

    def put(key, u, v, a, b):
        if mix & 1:
            u = U - u - a
        q = {"N": (x + u, y + v, a, b), "S": (x + u, y + h - v - b, a, b), "W": (x + v, y + u, b, a), "E": (x + w - v - b, y + u, b, a)}[side]
        s.room(z, f"{key}#{no}", *q)
    c = (U - 2) // 2
    end = 4 if V < 12 else 5 + (mix >> 1 & 1)  # depth of the living room
    n = V - end
    put("hall", c, 0, 2, n)
    put("livingroom", 0, n, U, end)
    a = 2 if n < 6 else 3
    wet = [("bathroom", a), ("kitchen", n - a)]
    v = 0
    for key, size in wet if mix & 4 else wet[::-1]:
        put(key, 0, v, c, size)
        v += size
    if n >= 8:
        put("bedroom", c + 2, 0, U - c - 2, n // 2)
        put("kidsbedroom", c + 2, n // 2, U - c - 2, n - n // 2)
    else:
        put("bedroom", c + 2, 0, U - c - 2, n)
    for key in ("livingroom", "bathroom", "kitchen", "bedroom", *(["kidsbedroom"] if n >= 8 else [])):
        s.door(z, f"hall#{no}", f"{key}#{no}")
    s.door(z, stairs_hall, f"hall#{no}")


def _strip_flat(s: Sheet, z: int, no: str, x: int, y: int, left: bool, south: bool, hall: str, mix: int) -> None:
    """A flat 12 x 6 with all its windows on one side; left = it stands to the left of the stairwell."""
    def put(key, u, v, a, b):  # u from the stairwell, v from the inner wall
        s.room(z, f"{key}#{no}", x + 12 - u - a if left else x + u, y + v if south else y + 6 - v - b, a, b)
    living = 5 if mix & 1 else 4
    put("hall", 0, 0, 9, 2)
    put("bathroom", 9, 0, 3, 2)
    put("livingroom", 0, 2, living, 4)
    put("kitchen", living, 2, 3, 4)
    put("bedroom", living + 3, 2, 9 - living, 4)
    for key in ("bathroom", "livingroom", "kitchen", "bedroom"):
        s.door(z, f"hall#{no}", f"{key}#{no}")
    s.door(z, hall, f"hall#{no}")


def apartments(entrances: int = 2, floors: int = 5, flats: int = 2, layout: str = "slab", style: str = "brick", seed: int = 1,
               balconies: bool = True, basement: bool = False, furniture: bool = True, name: str = "", roof: str = "") -> dict:
    """A block of flats: entrances (stairwells), floors, flats on a floor of one entrance. No way inside from one entrance to another."""
    entrances, flats = _whole(entrances, 1, 4, "Під'їзди"), _whole(flats, 1, 4, "Квартир на поверсі в під'їзді")
    floors, seed = _whole(floors, 1, plans.MAX_Z + 1, "Поверхи"), _whole(seed, 0, 2 ** 31 - 1, "Число варіанта")
    if entrances * flats > 8:
        raise ValueError("Щонайбільше 8 квартир на поверсі: зменште кількість під'їздів або квартир")
    if layout not in LAYOUTS:
        raise ValueError(f"Немає такого розташування: {layout}")
    if style not in STYLES:
        raise ValueError(f"Немає такого стилю: {style}")
    big = flats > 2
    side, deep = (12, 12) if big else (9, 8)
    wide = side * (2 if flats > 1 else 1) + 3
    step = [0] * entrances
    if layout == "staggered":
        step = [3 * (i % 2) for i in range(entrances)]
    elif layout == "courtyard":  # the yard is open to the south, the entrances look into it
        step = [0, 6] if entrances == 2 else [0 if 0 < i < entrances - 1 else 6 for i in range(entrances)]
    s = Sheet(wide * entrances, deep + max(step) + (1 if balconies and floors > 1 else 0))
    rnd = random.Random(f"{entrances},{flats},{layout},{seed}")
    mixes = {(z, e, a): rnd.randrange(8) for z in (0, 1, 2) for e in range(entrances) for a in range(flats)}
    alike = {}
    for z in range(-1 if basement else 0, floors):
        for e, dy in enumerate(step):
            x0 = wide * e
            hall, hx = f"hall#{e}", x0 + side
            s.room(z, hall, hx, dy, 3, deep)
            if z < floors - 1:
                s.stair(z, hx + 1, dy + 1)
            if z < 0:
                for a in range(min(flats, 2)):
                    s.room(z, f"storage#{e}{a}", x0 if a == 0 else hx + 3, dy, side, deep)
                    s.door(z, hall, f"storage#{e}{a}")
                continue
            if z == 0:
                s.gate(z, hall, "S")
            for a in range(flats):
                mix, no, left = mixes[(z if z < 3 else 2 - z % 2, e, a)], f"{e}{a}", a % 2 == 0
                x = x0 if left else hx + 3
                if big:
                    _strip_flat(s, z, no, x, dy + (6 if a < 2 else 0), left, a < 2, hall, mix)
                else:
                    flatbox(s, z, no, x, dy, side, deep, "E" if left else "W", hall, mix)
                if balconies and z > 0 and (a < 2 or not big):
                    row = dy + deep
                    if any((i, row) in s.at[z] for i in range(x, x + side)):
                        continue
                    cells = [i for i in range(x, x + side) if s.at[z].get((i, row - 1)) == f"livingroom#{no}"]
                    if len(cells) >= 3:
                        s.room(z, f"{plans.PORCH}#{no}", cells[0], row, min(4, len(cells)), 1)
                        s.door(z, f"livingroom#{no}", f"{plans.PORCH}#{no}")
        if z > 2:
            alike[z] = 2 - z % 2
    _stairwells(s, seed)
    roof = roof or ("flat" if floors > plans.MAX_Z else "gable" if floors <= 2 and layout == "slab" and flats != 3 else "flat")
    return finish(s.plan(name or f"Багатоповерхівка {entrances}×{floors}×{flats}", style, roof), seed, furniture, alike)


BLOCK_W, BLOCK_H = (11, 100), (8, 18)  # what block() can be: along the front, deep


def sections(w: int) -> list[tuple[int, int, int]]:
    """The entrances of a block of flats w wide: (its first square, to the left of the stairwell, to the right of it)."""
    n = max(1, round(w / 23))
    while n > 1 and w // n < 19:
        n -= 1
    out, x = [], 0
    for i in range(n):
        wide = w * (i + 1) // n - w * i // n
        if wide < 19:
            out.append((x, wide - 3, 0))
        else:
            out.append((x, (wide - 3) // 2, wide - 3 - (wide - 3) // 2))
        x += wide
    return out


# the stairwell of an old block of flats: oil paint of one colour in the whole house, tiles on the floor, a door of its own for every flat
PAINT = ("walls_interior_house_02_32", "walls_interior_house_02_32", "walls_interior_house_02_4", "walls_interior_house_01_48", "walls_interior_house_02_0", "walls_interior_house_04_4", "walls_interior_house_04_20")
TILED = ("floors_interior_tilesandwood_01_10", "floors_interior_tilesandwood_01_28", "floors_interior_tilesandwood_01_23")
FLAT_DOORS = ("fixtures_doors_02_24", "fixtures_doors_02_24", "fixtures_doors_01_4", "fixtures_doors_01_12", "fixtures_doors_02_16", "fixtures_doors_01_52")
CELLAR = {"wall": "walls_garage_01_36", "floor": "floors_interior_tilesandwood_01_18"}


def _stairwells(s: Sheet, seed: int) -> None:
    """Paint the stairwells hall#0, hall#1… and hang the doors of the flats."""
    rnd = random.Random(f"paint {seed}")
    look = {"wall": rnd.choice(PAINT), "floor": rnd.choice(TILED)}
    wells = {k for g in s.at.values() for k in g.values() if re.fullmatch(r"hall#\d", k)}
    s.paint |= dict.fromkeys(wells, look)
    for z, a, b in s.links:
        if z >= 0 and a in wells and b.startswith("hall#"):
            s.doors[z, a, b] = rnd.choice(FLAT_DOORS)
    for k in {k for k in s.at.get(-1, {}).values()}:
        s.paint[k] = CELLAR
    for z, a, b in s.links:
        if z < 0:
            s.doors[z, a, b] = "fixtures_doors_01_28"


def _cellar(s: Sheet, parts: list, w: int, h: int, rnd: random.Random) -> None:
    """The basement under a block of flats: stairs down from every entrance, one passage along the whole house, store rooms of the
    flats on both sides of it, a laundry and a boiler room."""
    z, top = -1, 5
    wide = 2 if h >= 10 else h - top  # a narrow house has store rooms on one side only
    s.room(z, "hall#way", 0, top, w, wide)
    rooms = []
    for e, (x, left, right) in enumerate(parts):
        hx = x + left
        s.room(z, "hall#way", hx, 0, 3, top)
        s.stair(z, hx + 1, 1)
        rooms += [(fx, 0, side, top) for fx, side in ((x, left), (hx + 3, right)) if side]
    if h - top - wide >= 3:
        rooms.append((0, top + wide, w, h - top - wide))
    cells = []
    for x, y, a, b in rooms:
        n = max(1, a // 4)
        cells += [(x + a * i // n, y, a * (i + 1) // n - a * i // n, b) for i in range(n)]
    special = dict(zip(rnd.sample(range(len(cells)), min(2, len(cells) // 3)), ("laundry", "janitor")))
    for i, q in enumerate(cells):
        key = f"{special.get(i) or 'storageunit'}#c{i}"
        s.room(z, key, *q)
        s.door(z, "hall#way", key)


def _store(s: Sheet, key: str, main: str, back: str, x: int, w: int, h: int, y: int = 0, north: bool = False) -> None:
    """A shop with its own door to the street (south, or north): the shop itself, behind it a store room and a toilet."""
    deep = 3 if h >= 9 else 2
    behind = y + h - deep if north else y
    s.room(0, f"{main}#{key}", x, y + deep * (not north), w, h - deep)
    wet = 2 if w >= 6 else 0
    s.room(0, f"{back}#{key}", x, behind, w - wet, deep)
    s.door(0, f"{main}#{key}", f"{back}#{key}")
    if wet:
        s.room(0, f"bathroom#{key}", x + w - wet, behind, wet, deep)
        s.door(0, f"{main}#{key}", f"bathroom#{key}")
    s.gate(0, f"{main}#{key}", "N" if north else "S")


STALL = 6  # squares along the front of one stall of a market


def row(w: int, h: int, stores: list, style: str = "commercial", seed: int = 1, name: str = "") -> dict:
    """Shops side by side under one roof, their doors to the south; without furniture. stores = [(front room, back room)].
    A deep building has a second row, back to back with the first, its doors to the north. A narrow one is a row of a market: stalls
    of one room, as many as there is room for, by turns."""
    w, h = _whole(w, 5, BIG, "Ширина"), _whole(h, 2, BIG, "Довжина")
    if h < 6:
        s, n = Sheet(w, h), max(1, w // STALL)
        for i in range(n):
            x, main = w * i // n, f"{stores[i % len(stores)][0]}#t{i}"
            s.room(0, main, x, 0, w * (i + 1) // n - x, h)
            s.gate(0, main, "S")
        return s.plan(name or f"Торговий ряд {w}×{h}", style, "flat")
    s, wide = Sheet(w, h), max(1, w // 7)
    two = h > 24 and len(stores) > 1
    front = list(stores)[:min(wide, (len(stores) + 1) // 2) if two else wide]
    back_row = list(stores)[len(front):len(front) + wide] if two else []
    cut = h // 2 if two else 0
    for k, (line, y, deep) in enumerate(((front, cut, h - cut), (back_row, 0, cut))):
        for i, (main, back) in enumerate(line):
            x = w * i // len(line)
            _store(s, f"s{k}{i}", main, back, x, w * (i + 1) // len(line) - x, deep, y, bool(k))
    return s.plan(name or f"Крамниці {w}×{h}", style, "flat")


def boxes(w: int, h: int, style: str = "brick", seed: int = 1, name: str = "") -> dict:
    """Garages in a row, each with a door of its own to the south; without furniture."""
    w, h = _whole(w, 3, BIG, "Ширина"), _whole(h, 3, BIG, "Довжина")
    s, n = Sheet(w, h), max(1, w // 4)
    for i in range(n):
        x = w * i // n
        s.room(0, f"garagestorage#{i}", x, 0, w * (i + 1) // n - x, h)
        s.gate(0, f"garagestorage#{i}", "S")
    return s.plan(name or f"Гаражі {w}×{h}", style, "flat")


ROOF_FROM = 4  # floors a block of flats has for the way to its roof
HUT = 6  # the depth of the hut


def block(w: int, h: int, floors: int, style: str = "panel", seed: int = 1, name: str = "", stores: list = (), basement: bool = True) -> dict:
    """A block of flats of exactly w x h squares, its entrances to the south; without furniture. Balconies (floors > 1) add a row
    to the south of it. stores = [(front room, back room)]: shops on the ground floor in place of flats."""
    w, h = _whole(w, *BLOCK_W, "Ширина"), _whole(h, *BLOCK_H, "Довжина")
    floors = _whole(floors, 1, plans.MAX_Z + 1, "Поверхи")
    if style not in STYLES:
        raise ValueError(f"Немає такого стилю: {style}")
    s, rnd = Sheet(w, h + (floors > 1)), random.Random(f"{w},{h},{seed}")
    parts = sections(w)
    mixes = {(z, e, a): rnd.randrange(8) for z in (0, 1, 2) for e in range(len(parts)) for a in (0, 1)}
    sides = [(e, a) for e, (_, left, right) in enumerate(parts) for a in (0, 1) if (left, right)[a]]
    stores = dict(zip(sides, stores)) if floors > 1 else {}
    if basement:
        _cellar(s, parts, w, h, rnd)
    for z in range(floors):
        for e, (x, left, right) in enumerate(parts):
            hall, hx = f"hall#{e}", x + left
            s.room(z, hall, hx, 0, 3, h)
            if z < floors - 1:
                s.stair(z, hx + 1, 1)
            if z == 0:
                s.gate(0, hall, "S")
            for a, (fx, wide) in enumerate(((x, left), (hx + 3, right))):
                if not wide:
                    continue
                no = f"{e}{a}"
                if z == 0 and (e, a) in stores:
                    _store(s, f"s{no}", *stores[e, a], fx, wide, h)
                    continue
                flatbox(s, z, no, fx, 0, wide, h, "W" if a else "E", hall, mixes[(z if z < 3 else 2 - z % 2, e, a)])
                cells = [i for i in range(fx, fx + wide) if s.at[z].get((i, h - 1)) == f"livingroom#{no}"]
                if z and len(cells) >= 3:
                    s.room(z, f"{plans.PORCH}#{no}", cells[0], h, min(4, len(cells)), 1)
                    s.door(z, f"livingroom#{no}", f"{plans.PORCH}#{no}")
    if ROOF_FROM <= floors < plans.MAX_Z:  # the stairs go on to the flat roof: a hut over each stairwell, a railing round the roof
        for e, (x, left, _) in enumerate(parts):
            s.room(floors, f"hall#{e}", x + left, 0, 3, HUT)
            s.stair(floors - 1, x + left + 1, 1)
            s.gate(floors, f"hall#{e}", "S")
        s.rails.append((floors, w, h))
    _stairwells(s, seed)
    return s.plan(name or f"Багатоповерхівка {w}×{h}, поверхів: {floors}", style, "flat")


def copied_floors(low: int, high: int) -> dict:
    """The levels whose furniture may be the same as two floors below."""
    return {z: 2 - z % 2 for z in range(max(3, low), high + 1)}
