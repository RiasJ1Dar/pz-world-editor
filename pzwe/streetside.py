"""Small things of a real town: benches, bins, traffic lights, bus stops, playgrounds, fountains, monuments.

Where OpenStreetMap knows them they stand in their own places. A bench by every entrance of a block of flats and benches along the
paths of a park are added, for hardly anybody draws those. The game has no bus shelters and no wires of trolleybuses: a stop is a
bench and a bin, the wires are left out.
"""
from __future__ import annotations

import math

from . import decor

POLE = "lighting_outdoor_01_16"
LAMP = {"N": 8, "E": 9, "S": 10, "W": 11}
LIGHT = ({"W": 12, "S": 13, "E": 22, "N": 23}, {"W": 20, "S": 21, "E": 14, "N": 15})  # seen from the front, from behind
SIDES = {"N": (0, -1), "E": (1, 0), "S": (0, 1), "W": (-1, 0)}
BACK = {"N": "S", "S": "N", "E": "W", "W": "E"}
BENCH = {"S": "furniture_seating_outdoor_01_0", "E": "furniture_seating_outdoor_01_2", "N": "furniture_seating_outdoor_01_4", "W": "furniture_seating_outdoor_01_6"}
DUMPSTER = {"E": "trashcontainers_01_9", "S": "trashcontainers_01_10"}
ONE = {"bin": "trashcontainers_01_21", "post": "street_decoration_01_8", "hydrant": "street_decoration_01_12", "fountain": "location_community_park_01_48",
       "statue": "location_entertainment_gallery_02_54", "bust": "location_entertainment_gallery_02_50"}
PARK = "location_community_park_01_"
SWINGS = [[0, 0, 0, PARK + "1"], [0, 1, 0, PARK + "0"], [1, 0, 0, PARK + "3"], [2, 0, 0, PARK + "4"], [3, 0, 0, PARK + "2"], [3, 0, 0, PARK + "1"], [3, 1, 0, PARK + "0"]]
PLAY = ("swings", "17", "49", "20", "31")  # the swings, a slide, a castle, a merry-go-round, one more slide
REACH = {"light": 14, "stop": 12, "lamp": 5, "bench": 5, "bin": 5, "dumpster": 7, "fountain": 6, "post": 7, "hydrant": 7, "statue": 7, "bust": 7}
APART = {"light": 12, "stop": 10, "lamp": 9, "dumpster": 3, "fountain": 6}  # squares between two of a kind; the rest: 2
NAMES = {"light": "світлофорів", "stop": "зупинок", "lamp": "ліхтарів", "bench": "лавок", "home": "лавок біля під'їздів", "bin": "урн", "dumpster": "сміттєвих баків",
         "fountain": "фонтанів", "post": "поштових скриньок", "hydrant": "гідрантів", "statue": "пам'ятників", "bust": "погрудь", "play": "дитячих майданчиків"}
MOST = 3000  # for a map of 2048 squares a side


def kind(t: dict) -> str | None:
    """What a point of the data is here."""
    a, h = t.get("amenity"), t.get("highway")
    if h in ("traffic_signals", "bus_stop", "street_lamp"):
        return {"traffic_signals": "light", "bus_stop": "stop", "street_lamp": "lamp"}[h]
    if a in ("bench", "waste_basket", "waste_disposal", "recycling", "fountain", "post_box"):
        return {"bench": "bench", "waste_basket": "bin", "fountain": "fountain", "post_box": "post"}.get(a, "dumpster")
    if t.get("leisure") == "playground":
        return "play"
    if t.get("emergency") == "fire_hydrant" and t.get("fire_hydrant:type", "pillar") == "pillar":
        return "hydrant"
    if t.get("memorial") == "bust" or t.get("artwork_type") == "bust":
        return "bust"
    if t.get("historic") == "monument" or t.get("memorial") == "statue" or t.get("artwork_type") in ("statue", "sculpture"):
        return "statue"
    return None


def _towards(dx: float, dy: float) -> str:
    return ("E" if dx > 0 else "W") if abs(dx) >= abs(dy) else "S" if dy > 0 else "N"


class _Ground:
    """The squares of the map where small things may stand."""

    def __init__(self, out: dict, taken: list, n: int, x0: int, y0: int, most: int):
        self.out, self.taken, self.n, self.x0, self.y0, self.left, self.at, self.count = out, taken, n, x0, y0, most, {}, 0

    def is_(self, x: int, y: int, *what: int) -> bool:
        return 0 <= x < self.n and 0 <= y < self.n and self.taken[y][x] in what

    def put(self, name: str, x: int, y: int, parts: list[list], room: int = 0) -> bool:
        """One thing on free squares, room: with so many free ones round it."""
        mine = {(x + q[0], y + q[1]) for q in parts}
        if self.left <= 0 or not all(self.is_(a + i, b + j, 0) for a, b in mine for i in range(-room, room + 1) for j in range(-room, room + 1)):
            return False
        for a, b in mine:
            self.taken[b][a] = 2
        self.out["decor"].append({"x": x + self.x0, "y": y + self.y0, "z": 0, "tile": parts[0][3], "parts": parts, "group": "map"})
        self.at.setdefault(name, set()).add((x, y))
        self.left -= 1
        self.count += 1
        return True

    def tile(self, name: str, x: int, y: int, tile: str, room: int = 0) -> bool:
        return self.put(name, x, y, decor.make(tile, 0, 0)["parts"], room)

    def apart(self, name: str, x: float, y: float) -> bool:
        r = APART.get(name, 2)
        return all(max(abs(a - x), abs(b - y)) >= r for a, b in self.at.get(name, ()))

    def near(self, x: float, y: float, reach: int):
        """Free squares round a point, the nearest first."""
        u, v = round(x), round(y)
        return sorted(((u + i, v + j) for i in range(-reach, reach + 1) for j in range(-reach, reach + 1) if i * i + j * j <= reach * reach and self.is_(u + i, v + j, 0)),
                      key=lambda q: ((q[0] - x) ** 2 + (q[1] - y) ** 2, q))

    def way(self, x: int, y: int, what: tuple, reach: int = 7) -> str | None:
        """The side on which the nearest street or path lies."""
        return next((s for d in range(1, reach + 1) for s, (i, j) in SIDES.items() if self.is_(x + i * d, y + j * d, *what)), None)


def _light(g: _Ground, x: float, y: float) -> None:
    """Two poles on the two sides of the street, their lights over it."""
    first = None
    for u, v in g.near(x, y, REACH["light"]):
        side = g.way(u, v, (1,), 1)
        if not side or first and (u - x) * (first[0] - x) + (v - y) * (first[1] - y) >= 0:
            continue
        if g.put("light", u, v, [[0, 0, 0, POLE], [0, 0, 1, f"lighting_outdoor_01_{LIGHT[bool(first)][side]}"]]):
            if first:
                return
            first = u, v


def _bench(g: _Ground, x: int, y: int, face: str, name: str = "bench") -> bool:
    return g.tile(name, x, y, BENCH[face])


def _play(g: _Ground, x: int, y: int, inside, luck) -> bool:
    """A playground round a point: as many things as it has room for."""
    some = False
    for i, what in enumerate(PLAY):
        parts = SWINGS if what == "swings" else decor.make(PARK + what, 0, 0)["parts"]
        spots = [q for q in g.near(x, y, 11) if inside(*q)]
        luck.at(x, y, i)
        if any(g.put("play", *q, parts, 1) for q in spots[:160]):
            some = True
    if some:  # and where the parents sit
        for q in g.near(x, y, 11):
            if inside(*q) and g.tile("bench", *q, BENCH[_towards(x - q[0], y - q[1])], 1):
                break
    return some


def place(out: dict, spots: list, belts: list, taken: list, n: int, x0: int, y0: int, most: int, luck) -> dict[str, int]:
    """Put the small things down: spots [(kind, (x, y))] of the data, belts [(rings, holes, tags)] its areas. -> how many of each kind"""
    from PIL import Image, ImageDraw
    g = _Ground(out, taken, n, x0, y0, most)
    had: dict[str, int] = {}
    spots = [(k, p) for k, p in spots if 0 <= p[0] < n and 0 <= p[1] < n]
    for name, (x, y) in sorted((q for q in spots if q[0] != "play"), key=lambda q: (list(REACH).index(q[0]), q[1])):
        if not g.apart(name, x, y):
            continue
        before = len(g.at.get(name, ()))
        if name == "light":
            _light(g, x, y)
        else:
            for u, v in g.near(x, y, REACH[name]):
                side = g.way(u, v, (1, 4))
                if name == "stop":  # by the street itself: a bench that looks at it, and a bin
                    if g.way(u, v, (1,), 1) and _bench(g, u, v, g.way(u, v, (1,), 1), "stop"):
                        any(g.tile("bin", *q, ONE["bin"]) for q in g.near(u, v, 3))
                        break
                elif name == "lamp":
                    if g.put("lamp", u, v, [[0, 0, 0, POLE], [0, 0, 1, f"lighting_outdoor_01_{LAMP[side or 'S']}"]]):
                        break
                elif name == "bench":
                    if _bench(g, u, v, side or "S"):
                        break
                elif g.tile(name, u, v, DUMPSTER["E" if side in ("E", "W") else "S"] if name == "dumpster" else ONE[name], name in ("fountain", "statue")):
                    break
        had[name] = had.get(name, 0) + len(g.at.get(name, ())) - before

    def area(rings, holes):
        a, b = (max(0, math.floor(min(p[i] for r in rings for p in r))) for i in (0, 1))
        c, d = (min(n - 1, math.ceil(max(p[i] for r in rings for p in r))) for i in (0, 1))
        if c <= a or d <= b:
            return None
        mask = Image.new("1", (c - a + 1, d - b + 1))
        pen = ImageDraw.Draw(mask)
        for some, v in ((rings, 1), (holes, 0)):
            for r in some:
                pen.polygon([(x - a, y - b) for x, y in r], fill=v)
        px = mask.load()
        return a, b, c, d, lambda x, y: a <= x <= c and b <= y <= d and px[x - a, y - b]

    grounds = [q for rings, holes, t in belts if t.get("leisure") == "playground" and (q := area(rings, holes))]
    for a, b, c, d, inside in grounds:
        had["play"] = had.get("play", 0) + _play(g, (a + c) // 2, (b + d) // 2, inside, luck)
    for name, (x, y) in spots:
        if name == "play" and not any(a - 3 <= x <= c + 3 and b - 3 <= y <= d + 3 for a, b, c, d, _ in grounds):
            had["play"] = had.get("play", 0) + _play(g, round(x), round(y), lambda *_: True, luck)

    for h in out["houses"]:  # a bench by every entrance of a block of flats
        for (x, y), side in entrances(h):
            (i, j), (k, l) = SIDES[side], (1, 0) if side in "NS" else (0, 1)
            x, y = x - x0, y - y0
            if any(_bench(g, x + i * away + k * off, y + j * away + l * off, side, "home") for away in (1, 2, 3) for off in (2, -3, 3, -4)):
                had["home"] = had.get("home", 0) + 1

    parks = [q for rings, holes, t in belts if t.get("leisure") in ("park", "garden") and (q := area(rings, holes))]
    for a, b, c, d, inside in parks:  # along the paths of the parks
        for y in range(b, d + 1, 2):
            for x in range(a, c + 1, 2):
                if not inside(x, y) or not g.is_(x, y, 0) or not (side := g.way(x, y, (4,), 1)):
                    continue
                if all(max(abs(u - x), abs(v - y)) >= 18 for u, v in g.at.get("bench", ())) and _bench(g, x, y, side):
                    had["bench"] = had.get("bench", 0) + 1
                    if luck.at(x, y).random() < .5:
                        had["bin"] = had.get("bin", 0) + any(g.tile("bin", *q, ONE["bin"]) for q in g.near(x, y, 3))
    return had


def entrances(h: dict) -> list[tuple[tuple[int, int], str]]:
    """[((x, y), side)]: the squares of a block of flats just inside its doors to the street."""
    from . import plangen
    own = h.get("own")
    if not own or len(own) > 5 or not own[0].startswith("flats") or h.get("floors", 1) < 3:
        return []
    x, y, w, k = h["bbox"]
    at, side = [s + left + 1 for s, left, _ in plangen.sections(own[1])], h["side"]
    if side in ("e", "n"):  # a house is drawn with its front to the south and turned
        at = [own[1] - 1 - v for v in at]
    return [((x + v, y + k - 1 if side == "s" else y) if side in "ns" else (x + w - 1 if side == "e" else x, y + v), side.upper()) for v in at]
