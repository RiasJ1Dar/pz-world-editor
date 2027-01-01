"""A new map made of a real place: OpenStreetMap data (osm.py) becomes ground, streets, rails, fences and houses of the game.

The place is a square round a centre: size squares of the map, scale metres in each. Houses and streets of the game stand
along the axes of the map, so the place is turned until most of its streets do too, and streets that are nearly straight
are straightened (never by more than SHIFT squares). A real building gives way to a house of the game that is most like it
in size, use and floors and looks at the nearest street. Everything goes into the usual layers of the project; the houses
are a district of their own ("real": true). What the game has nothing like (blocks of flats, tall and very big buildings) is
drawn to the size and the floors of the real one (plangen.py) and becomes a building of the project. project["new_map"]["real"] remembers where the data comes from.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import random
import re
import shutil
import struct
import time
import zlib
from array import array
from functools import lru_cache
from collections import Counter
from operator import sub
from pathlib import Path

from . import __version__, basecell, bend, bigmap, churches, decor, district, facade, footprints, ground, jobs, needs, newmap, osm, outline, overture, parking, placement, plangen, planparts, plans, planstore, quarter, regions, roads, roofs, satellite, services, sheets, shelf, streetnames, streetside, workers, zones
from . import trees as crowns, village
from .dice import Dice, Used

C = 256
MADE = 11  # one more when own_plan draws the same key in another way
STONES = [f"location_community_cemetary_01_{i}" for i in (0, 2, 4, 8, 0, 2)]  # headstones that look south
EXTRA_MAX = 60
SHIFT, HOUSES_MAX, LINES_MAX, TREES_MAX, ZONES_MAX, PLANS_MAX = 8, 8000, 6000, 6000, 300, 1500
SIZE_MAX = 20480  # squares: a city of 20 x 20 km


def _most(v: int, n: int) -> int:
    """A limit for a map of n squares a side: those above are for 2048."""
    return int(v * max(1, (n / 2048) ** 2))


DEFAULTS = {"size": 512, "scale": 1.0, "turn": None, "look": "mixed", "zombies": 90, "houses": True, "paths": True, "fences": True, "seed": 1, "wealth": True, "supply": True, "form": "map"}
FORMS = ("map", "game")  # buildings drawn after their real outline, or houses of the game like them
NOT_BUILT = {"roof", "construction", "ruins", "collapsed", "proposed", "tent", "container"}
CLASS_WIDTH = {"motorway": 24, "trunk": 16, "primary": 12, "secondary": 9, "tertiary": 7, "service": 3.5, "track": 3, "pedestrian": 9, "steps": 2}
WALK = {"footway", "path", "cycleway", "bridleway", "pedestrian", "steps", "corridor"}
NO_ROAD = {"proposed", "construction", "elevator", "platform", "corridor", "razed", "abandoned", "raceway", "bus_stop", "rest_area", "services"}
SOFT = {"unpaved": "dirt", "dirt": "dirt", "earth": "dirt", "ground": "dirt", "mud": "dirt", "grass": "dirt_grass", "sand": "sand", "gravel": "gravel",
        "fine_gravel": "gravel", "compacted": "gravel", "pebblestone": "gravel", "wood": "gravel"}
WATER_WIDTH = {"river": 14, "canal": 9, "stream": 3, "ditch": 1.5, "drain": 1.5}
SOWN = ("dirt_grass", "dirt_grass", "grass_light", "grass", "dirt", "grass_light", "grass_dark")  # ploughed, stubble, green
FIELD, BOG, YARD_FARM = "field", "bog", "farmyard"
LAND = {("natural", "wood"): ground.FOREST, ("landuse", "forest"): ground.FOREST, ("natural", "scrub"): "grass_dark", ("natural", "heath"): "grass_light", ("natural", "wetland"): BOG,
        ("natural", "grassland"): "grass", ("landuse", "meadow"): "grass", ("landuse", "grass"): "grass", ("landuse", "village_green"): "grass",
        ("landuse", "recreation_ground"): "grass", ("leisure", "park"): "grass", ("leisure", "garden"): "grass", ("leisure", "pitch"): "grass",
        ("leisure", "golf_course"): "grass", ("landuse", "cemetery"): "grass", ("amenity", "grave_yard"): "grass", ("landuse", "farmland"): FIELD, ("landuse", "orchard"): "grass",
        ("landuse", "vineyard"): "dirt_grass", ("landuse", "farmyard"): YARD_FARM, ("natural", "beach"): "sand", ("natural", "sand"): "sand",
        ("leisure", "playground"): "sand", ("landuse", "quarry"): "gravel", ("landuse", "construction"): "dirt", ("landuse", "brownfield"): "dirt",
        ("landuse", "railway"): "gravel", ("natural", "bare_rock"): "gravel", ("natural", "scree"): "gravel"}
WET = {("natural", "water"), ("natural", "bay"), ("landuse", "reservoir"), ("landuse", "basin"), ("waterway", "riverbank"), ("waterway", "dock"),
       ("leisure", "swimming_pool")}
ZONES = {("landuse", "residential"): "TownZone", ("landuse", "commercial"): "TownZone", ("landuse", "retail"): "TownZone", ("landuse", "industrial"): "TownZone",
         ("landuse", "farmland"): "FarmLand", ("landuse", "farmyard"): "Farm", ("landuse", "forest"): "Forest", ("natural", "wood"): "Forest"}
SMALL_HOME, FLATS, SHOP = (1, ("home",), district.HOME, 30, 330), (1, ("home",), district.FLATS, 60, 1500), (3, ("shop",), None, 40, 1600)
POOLS = {
    "home": [SMALL_HOME], "flats": [FLATS], "shop": [SHOP], "food": [(1, ("food",), None, 40, 900)], "office": [(1, ("office", "services"), None, 50, 1600)],
    "services": [(1, ("services", "office"), None, 40, 1600)], "industry": [(1, ("industry",), None, 40, 3000)], "education": [(1, ("education",), None, 60, 4000)],
    "medical": [(1, ("medical",), None, 60, 4000)], "farm": [(1, ("farm",), None, 20, 900)], "shed": [(1, ("outbuilding",), None, 6, 160)],
}
BUILDING = {
    "flats": {"apartments", "dormitory", "hotel", "residential", "barracks"}, "home": {"house", "detached", "semidetached_house", "terrace", "bungalow", "cabin", "farm", "villa"},
    "shop": {"retail", "supermarket", "kiosk", "shop"}, "office": {"office", "commercial", "government", "civic", "public"},
    "services": {"church", "chapel", "cathedral", "mosque", "temple", "synagogue", "religious", "fire_station", "train_station", "transportation"},
    "industry": {"industrial", "warehouse", "manufacture", "factory", "depot", "hangar"}, "education": {"school", "university", "college", "kindergarten"},
    "medical": {"hospital", "clinic"}, "farm": {"barn", "stable", "cowshed", "farm_auxiliary", "greenhouse", "sty"},
    "shed": {"garage", "garages", "shed", "hut", "carport", "service", "toilets"},
}
AMENITY = {"food": {"restaurant", "cafe", "fast_food", "bar", "pub", "food_court"}, "education": {"school", "university", "college", "kindergarten"},
           "medical": {"hospital", "clinic", "doctors", "dentist", "pharmacy"}, "services": {"fire_station", "police", "place_of_worship", "bank", "post_office", "library", "fuel"}}
OWN = {"flats": "apartments", "office": "office", "services": "office", "education": "school", "medical": "clinic", "shop": "shop", "food": "shop",
       "industry": "industrial", "farm": "warehouse", "home": "house", "shed": "shed", "boxes": "boxes"}  # what plangen draws when the game has nothing like it
HALLS = {"church", "fire", "theatre", "fuel", "mechanic", "gym"}  # one high room, not floors of rooms
TURN = {"s": 0, "w": 1, "n": 2, "e": 3}  # quarters from a front to the south
KIND_OF = {v: k for k, vs in BUILDING.items() for v in vs}
USE_OF = {v: k for k, vs in AMENITY.items() for v in vs}


# ---------------------------------------------------------------- where a point of the Earth lies on the map

LESS = .88


class Frame:
    def __init__(self, lat: float, lon: float, size: int, scale: float, turn: float, bend_: dict | None = None):
        """bend_: {"lat", "lon": the middle of its net, "net": bend.text()}: every quarter turned with its streets."""
        self.lat, self.lon, self.size, self.scale, self.turn = lat, lon, size, scale, turn
        a = math.radians(lat)
        self.ky = 111132.92 - 559.82 * math.cos(2 * a) + 1.175 * math.cos(4 * a)  # metres in a degree
        self.kx = 111412.84 * math.cos(a) - 93.5 * math.cos(3 * a)
        self.c, self.s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
        self.bend = None
        if bend_:
            self.bend, half = bend.read(bend_["net"]), 0
            half = (self.bend.w - 1) * self.bend.step / 2
            u, v = self._flat((bend_["lon"], bend_["lat"]))
            self.to = half - u, half - v  # from the squares of this map to those of the net
            a, b = self.bend.move(size / 2 + self.to[0], size / 2 + self.to[1])
            self.off = size / 2 - a, size / 2 - b  # the middle of the map stays the middle

    def put(self, p) -> tuple[float, float]:
        x, y = self._flat(p)
        if self.bend:
            x, y = self.bend.move(x + self.to[0], y + self.to[1])
            return x + self.off[0], y + self.off[1]
        return x, y

    def whole(self, ring: list) -> list[tuple[float, float]]:
        """A house keeps its corners and its size (LESS at the least, where the ground is pressed together): it is moved and turned
        with the ground under it, only the ground between the houses is stretched."""
        flat = [self._flat(p) for p in ring]
        if not self.bend:
            return flat
        x0, y0, x1, y1 = (f(p[i] for p in flat) for f, i in ((min, 0), (min, 1), (max, 0), (max, 1)))
        x, y, d = (x0 + x1) / 2, (y0 + y1) / 2, max(self.bend.step / 2, (x1 - x0) / 2, (y1 - y0) / 2)
        to = lambda u, v: self.bend.move(u + self.to[0], v + self.to[1])  # noqa: E731
        (a, b), (c, e), (g, h), (i, j), (k, m) = to(x, y), to(x - d, y), to(x + d, y), to(x, y - d), to(x, y + d)
        ax, ay, bx, by = (g - c) / d / 2, (h - e) / d / 2, (k - i) / d / 2, (m - j) / d / 2
        turn, size = math.atan2(ay - bx, ax + by), min(1.0, max(LESS, math.sqrt(max(0.0, ax * by - ay * bx))))
        cos, sin = math.cos(turn) * size, math.sin(turn) * size
        return [(a + self.off[0] + (u - x) * cos - (v - y) * sin, b + self.off[1] + (u - x) * sin + (v - y) * cos) for u, v in flat]

    def _flat(self, p) -> tuple[float, float]:
        x, y = (p[0] - self.lon) * self.kx, (self.lat - p[1]) * self.ky
        return (x * self.c - y * self.s) / self.scale + self.size / 2, (x * self.s + y * self.c) / self.scale + self.size / 2

    def back(self, x: float, y: float) -> tuple[float, float]:
        if self.bend:
            x, y = self.bend.back(x - self.off[0], y - self.off[1])
            x, y = x - self.to[0], y - self.to[1]
        x, y = (x - self.size / 2) * self.scale, (y - self.size / 2) * self.scale
        return self.lon + (x * self.c + y * self.s) / self.kx, self.lat - (y * self.c - x * self.s) / self.ky

    def box(self, more: float = 0) -> list[float]:
        return self.round(-more, -more, self.size + more, self.size + more)

    def round(self, x0: float, y0: float, x1: float, y1: float) -> list[float]:
        """The degrees that hold a rectangle of the map."""
        k = 24 if self.bend else 1
        side = [i / k for i in range(k + 1)]
        q = [self.back(x0 + (x1 - x0) * i, y0 + (y1 - y0) * j) for i in side for j in side if i in (0, 1) or j in (0, 1)]
        return [min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q)]


def frame_of(m: dict) -> Frame:
    r = m["real"]
    return Frame(r["lat"], r["lon"], m["size"], r["scale"], r["turn"] or 0, r.get("bend"))


def options(lat, lon, size=512, scale=1.0, turn=None, look="mixed", zombies=90, houses=True, paths=True, fences=True, seed=1, wealth=True, supply=True, form="map", alone=False, at=None, over=None,
            file=None, place="", town=None, extra=None, sky=True, straight=False) -> dict:
    """straight: every quarter is turned with its streets until both go along the axes (bend.py); settle() does it.
    extra: what the data lacks: [{need: a key of needs.NEEDS, addr: "street, number" or "lat, lon"}] for a place, [{floors: 1…16, addr}] for
    the height of a building."""
    lat, lon, scale = float(lat), float(lon), float(scale)
    if not (-84 <= lat <= 84 and -179 <= lon <= 179):
        raise ValueError("Ділянка має лежати між 179° заходу й сходу та 84° півдня й півночі")
    if not .5 <= scale <= 4:
        raise ValueError("Масштаб: від 0,5 до 4 метрів у квадраті")
    if form not in FORMS:
        raise ValueError(f"Немає такого вигляду будинків: {form}")
    if turn is not None and not -45 <= float(turn) <= 45:
        raise ValueError("Поворот: від -45 до 45 градусів")
    m = newmap.options(size=size, base="blank", look=look, seed=int(seed), forest=0, zombies=zombies, alone=alone, at=at, most=SIZE_MAX, over=over)
    m["real"] = {"lat": lat, "lon": lon, "scale": scale, "turn": None if turn is None else float(turn), "place": " ".join(str(place or "").split())[:120],
                 "houses": bool(houses), "paths": bool(paths), "fences": bool(fences), "wealth": bool(wealth), "supply": bool(supply), "form": form, "file": file or None, "sky": bool(sky), **({"straight": True} if straight else {})}
    if town:  # its border, as a ring of [lon, lat]
        ring = [(float(q[0]), float(q[1])) for q in town]
        if len(ring) < 3 or len(ring) > 5000:
            raise ValueError("Межа міста незрозуміла: виберіть квадрат вручну")
        m["real"]["town"] = ring
    if extra:
        if len(extra) > EXTRA_MAX:
            raise ValueError(f"За один раз можна додати до {EXTRA_MAX} закладів")
        m["real"]["extra"] = []
        for q in extra:
            high = q.get("floors")
            if high is not None and not (isinstance(high, int) and not isinstance(high, bool) and 1 <= high <= HIGHEST):
                raise ValueError(f"Поверхів може бути від 1 до {HIGHEST}")
            if high is None and q.get("need") not in needs.NEEDS:
                raise ValueError(f"Немає такого закладу: {q.get('need')}")
            if not (addr := " ".join(str(q.get("addr") or "").split())[:120]):
                raise ValueError("Напишіть адресу закладу")
            m["real"]["extra"].append({"floors": high, "addr": addr} if high else {"need": q["need"], "addr": addr})
    return m


HIGHEST = 16  # floors a person can give a building


def snap(need: float) -> int:
    """The size of a map that holds so many squares."""
    step = C if need <= 1024 else 2 * C if need <= 4096 else 4 * C
    return max(C, min(SIZE_MAX, math.ceil(need / step) * step))


def settle(opts: dict, agree: bool) -> tuple[dict, dict]:
    """The options and the data. fit: the program itself finds the middle and the size that take the whole town in, turned as its
    streets go (town = its border)."""
    opts = dict(opts)
    fit = opts.pop("fit", False)
    if not (fit and opts.get("town")):
        m = _within(options(**opts))
        d = data(m, agree)
        if m["real"].get("straight") and d["items"]:
            r = m["real"]
            if r["turn"] is None:
                r["turn"] = _turn(d["items"], frame_of(m))
            if got := _bend(d["items"], m):
                r["bend"] = got
                m = _within(m)
                d = data(m, agree)
        return m, _town_only(d, m)
    m = options(**{**opts, "alone": True, "over": None, "at": None, "size": C})
    ring = m["real"]["town"]
    lon, lat = ((min(q[i] for q in ring) + max(q[i] for q in ring)) / 2 for i in (0, 1))

    def frame(turn: float, net: dict | None = None) -> tuple[float, float, float]:
        g = Frame(lat, lon, 0, m["real"]["scale"], turn, net)
        at = [g.put(q) for q in ring]
        x0, x1, y0, y1 = min(q[0] for q in at), max(q[0] for q in at), min(q[1] for q in at), max(q[1] for q in at)
        need = max(x1 - x0, y1 - y0) + 64
        if bigmap.RECORDS < need <= SIZE_MAX:  # its corner is the corner of the map: _within() cuts the rest off
            return *g.back(x0 - 32 + snap(need) / 2, y0 - 32 + snap(need) / 2), need
        return *g.back((x0 + x1) / 2, (y0 + y1) / 2), need

    turn, d = opts.get("turn"), None
    if turn is None:
        m = options(**{**opts, "alone": True, "over": None, "at": None, "lat": lat, "lon": lon, "size": snap(frame(0)[2])})
        first = _data_box(m)
        d = data(m, agree)
        turn = _turn(d["items"], Frame(lat, lon, m["size"], m["real"]["scale"], 0))
    x, y, need = frame(turn)
    m, net = options(**{**opts, "lat": y, "lon": x, "size": snap(need), "turn": turn}), None
    if m["real"].get("straight"):
        if d is None:
            first = _data_box(m)
            d = data(m, agree)
        if net := _bend(d["items"], m):
            x, y, need = frame(turn, net)
            m = options(**{**opts, "lat": y, "lon": x, "size": snap(need), "turn": turn})
            m["real"]["bend"] = net
    if at := _off_the_lines(d["items"] if d else data(m, agree)["items"], m):
        real = m["real"]
        m = options(**{**opts, "lat": at[1], "lon": at[0], "size": m["size"], "turn": turn})
        m["real"] |= {k: real[k] for k in ("bend",) if real.get(k)}
    m = _within(m)
    box = _data_box(m)
    if d is None or not (first[0] <= box[0] and first[1] <= box[1] and first[2] >= box[2] and first[3] >= box[3]):
        d = data(m, agree)
    return m, _town_only(d, m)


def _off_the_lines(items: list[dict], m: dict) -> tuple[float, float] | None:
    """A building of the game lies in one cell of the map, so one on the line between two cells has to stand aside. The whole town is
    moved by some squares to where the lines meet the fewest and smallest buildings, without a cell more: the new middle of the map."""
    f, ring, houses = frame_of(m), m["real"]["town"], []
    for q in items:
        if q["tags"].get("building", "no") in NOT_BUILT | {"no"} or not q.get("rings") or not regions._inside(q["rings"][0][0], [ring]):
            continue
        r = f.whole(q["rings"][0])
        houses.append([(min(p[i] for p in r) - 3, max(p[i] for p in r) + 3) for i in (0, 1)])
    move = []
    for i in (0, 1):
        at = [f.put(p)[i] for p in ring]
        lo, hi = min(at) - EDGE, max(at) + EDGE
        end = min(m["size"], math.ceil(hi / C) * C) if m["size"] > bigmap.RECORDS else m["size"]
        cost = [0.0] * C  # of every shift: the sides of the buildings that a line would go through
        for a, b in (h[i] for h in houses):
            side = b - a
            if side < C:
                for k in range(-math.floor(b), math.ceil(-a)):
                    cost[k % C] += side
        can = [k for k in range(math.ceil(-lo), math.floor(end - hi) + 1)] or [0]
        best = min(can, key=lambda k: (cost[k % C], abs(k)))
        move.append(best if cost[best % C] < .95 * cost[0] else 0)
    half = m["size"] / 2
    return f.back(half - move[0], half - move[1]) if any(move) else None


EDGE = 21  # squares round a town at the least
WORTH = .03  # the share of houses that has to get straight


def _bend(items: list[dict], m: dict) -> dict | None:
    """The net that sets every quarter straight together with its streets; None when the place is straight enough as it is."""
    r, lines = m["real"], []
    f = Frame(r["lat"], r["lon"], m["size"], r["scale"], r["turn"] or 0)
    edge = m["size"] * .1  # the net is a little wider than the map
    jobs.tell("bend")
    for q in items:
        t = q["tags"]
        if t.get("building", "no") != "no" and q.get("rings"):
            lines.append(([f.put(v) for v in q["rings"][0]], .5, True))
        elif "highway" in t and q.get("line") and _look(t, r["scale"], m["look"]):
            lines.append(([f.put(v) for v in q["line"]], 1, False))
    lines = [([(x + edge, y + edge) for x, y in p], k, o) for p, k, o in lines]
    net, was, now = bend.best(lines, m["size"] + 2 * edge)
    if not net or was - now < WORTH and bend.askew(lines) - bend.askew(lines, net) < 1.5:
        return None
    half = (net.w - 1) * net.step / 2 - edge  # the middle of the net in the squares of the map
    lon, lat = f.back(half, half)
    out = {"lat": lat, "lon": lon, "net": bend.text(net)}
    g, houses = Frame(f.lat, f.lon, f.size, f.scale, f.turn, out), ([], [])
    for q in items:  # the houses of the map itself, as they will stand on it
        if q["tags"].get("building", "no") not in NOT_BUILT | {"no"} and q.get("rings"):
            ring = g.whole(q["rings"][0])
            if 0 <= ring[0][0] < g.size and 0 <= ring[0][1] < g.size:
                houses[0].append(([f.put(p) for p in q["rings"][0]], 1, True))
                houses[1].append((ring, 1, True))
    return out | {"crooked": [round(100 * bend.crooked(v)) for v in houses]}


def _within(m: dict) -> dict:
    """A big map of a town has only the cells its border goes through or round, not the whole square."""
    r = m["real"]
    if not r.get("town") or m["size"] <= bigmap.RECORDS or r["turn"] is None:
        return m
    from PIL import Image, ImageDraw
    n, k = m["size"] // C, 16
    f, im = frame_of(m), Image.new("L", (n * k, n * k), 0)
    ring = [tuple(v * k / C for v in f.put(p)) for p in r["town"]]
    pen = ImageDraw.Draw(im)
    pen.polygon(ring, fill=255)
    pen.line([*ring, ring[0]], fill=255, width=3)
    rows = ["".join("1" if im.crop((i * k, j * k, i * k + k, j * k + k)).getbbox() else "0" for i in range(n)) for j in range(n)]
    h = max((j + 1 for j, v in enumerate(rows) if "1" in v), default=0)
    if not h:
        raise ValueError("Межа міста не потрапляє на карту: виберіть місто ще раз")
    w = max(v.rfind("1") + 1 for v in rows)
    rows = _no_holes(rows)
    m["cells"], m["shape"] = [*m["cells"][:2], w, h], [v[:w] for v in rows[:h]]
    return m


def _no_holes(rows: list[str]) -> list[str]:
    """The cells a border goes round belong to the town too: in the game a missing cell in its middle is a black pit."""
    n, h = max(map(len, rows)), len(rows)
    out, todo = set(), [(x, y) for y in range(-1, h + 1) for x in range(-1, n + 1) if x in (-1, n) or y in (-1, h)]
    while todo:
        x, y = todo.pop()
        if (x, y) in out or not (-1 <= x <= n and -1 <= y <= h) or 0 <= y < h and 0 <= x < len(rows[y]) and rows[y][x] == "1":
            continue
        out.add((x, y))
        todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
    return ["".join("0" if (x, y) in out else "1" for x in range(n)) for y in range(h)]


def _town_only(d: dict, m: dict) -> dict:
    """Buildings of the neighbours stay out of a town taken by its border."""
    if not m.get("shape"):
        return d
    ring = [m["real"]["town"]]
    return {**d, "items": [q for q in d["items"] if not (q.get("rings") and q["tags"].get("building", "no") != "no") or regions._inside(q["rings"][0][0], ring)]}


def outside(items: list[dict], m: dict) -> int:
    """How many buildings of the town the map does not take in."""
    ring, r = m["real"].get("town"), m["real"]
    if not ring:
        return 0
    f, n = frame_of(m), 0
    for q in items:
        if q.get("rings") and q["tags"].get("building", "no") != "no":
            p = q["rings"][0][0]
            x, y = f.put(p)
            n += not (0 <= x < m["size"] and 0 <= y < m["size"]) and regions._inside(p, [ring])
    return n


def _turn(items: list[dict], f) -> float:
    turn, share = street_turn(items, f)
    return turn if share >= .3 else 0.0  # else no street grid to follow


def street_turn(items: list[dict], f: Frame) -> tuple[float, float]:
    """(how far to turn the place so that its streets go along the axes, what share of them then does)"""
    bins = [0.0] * 180  # half degrees of 0…90
    for q in items:
        if "line" in q and q["tags"].get("highway", "") not in WALK | NO_ROAD | {"", "track"}:
            pts = [f.put(p) for p in q["line"]]
            for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                if min(ax, ay, bx, by) >= 0 and max(ax, ay, bx, by) <= f.size:
                    bins[int(math.degrees(math.atan2(by - ay, bx - ax)) % 90 * 2) % 180] += math.hypot(bx - ax, by - ay)
    total = sum(bins)
    if not total:
        return 0.0, 0.0
    near = lambda i, r: sum(bins[(i + k) % 180] * (r + 1 - abs(k)) for k in range(-r, r + 1))  # noqa: E731
    best = max(range(180), key=lambda i: (near(i, 6), -min(i, 180 - i)))
    angle = best / 2 + .25
    share = sum(bins[(best + k) % 180] for k in range(-10, 11)) / total
    turn = -angle if angle <= 45 else 90 - angle
    return (0.0 if abs(turn) < .6 else round(turn, 1)), share


# ---------------------------------------------------------------- lines

def metres(text) -> float | None:
    """"7,5", "20 ft", "12'6\\"" -> metres; None: not a width."""
    t = str(text or "").strip().lower().replace(",", ".")
    if m := re.fullmatch(r"(\d+(?:\.\d+)?)\s*'\s*(?:(\d+(?:\.\d+)?)\s*\")?", t):
        v = float(m[1]) * .3048 + float(m[2] or 0) * .0254
        return v if float(m[2] or 0) < 12 and 0 < v <= 60 else None
    if m := re.fullmatch(r"(\d+(?:\.\d+)?)\s*(m|ft)?", t):
        v = float(m[1]) * (.3048 if m[2] == "ft" else 1)
        return v if 0 < v <= 60 else None
    return None


def road_width(tags: dict) -> float:
    """Metres: as measured, by the lanes, or usual for this class of road."""
    kind = tags.get("highway", "")
    v = metres(tags.get("width")) or metres(tags.get("est_width"))
    if v:
        return v
    num = lambda k: min(8, int(tags[k])) if re.fullmatch(r"\d{1,4}", tags.get(k, "")) and int(tags[k]) else 0  # noqa: E731
    one = tags["oneway"] in ("yes", "true", "1", "-1") if "oneway" in tags else tags.get("junction") == "roundabout"
    if kind not in WALK:
        n = num("lanes")
        a, b = num("lanes:forward"), num("lanes:backward")
        if not n and (a and b or one and (a or b)):
            n = min(8, a + b + num("lanes:both_ways"))
        if not n and one and kind in ("residential", "unclassified", "living_street", "road"):
            n = 1
        if n:
            return n * 3.2 + 1
    if kind.endswith("_link"):
        return 4.2
    return CLASS_WIDTH.get(kind, 2.5 if kind in WALK else 6)


def straighten(ways: list[list[tuple[float, float]]], lean: float = 14, shift: float = SHIFT) -> list[list[tuple[float, float]]]:
    """Streets nearly along an axis are laid along it. Points common to several streets stay common."""
    key = lambda p: (round(p[0], 2), round(p[1], 2))  # noqa: E731
    up: list[dict] = [{}, {}]  # for x and for y: point -> its group's head
    span: list[dict] = [{}, {}]

    def head(k, p):
        while up[k].setdefault(p, p) != p:
            up[k][p] = p = up[k][up[k][p]]
        return p
    parts = []
    for w in ways:
        for a, b in zip(w, w[1:]):
            dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
            n = math.hypot(dx, dy)
            if n and min(dx, dy) <= n * math.sin(math.radians(lean)):
                parts.append((n, 0 if dx < dy else 1, key(a), key(b)))
    for n, k, a, b in sorted(parts, reverse=True):
        a, b = head(k, a), head(k, b)
        if a == b:
            continue
        (lo, hi, s, m), (lo2, hi2, s2, m2) = (span[k].get(q, (q[k], q[k], 0, 0)) for q in (a, b))
        lo, hi = min(lo, lo2), max(hi, hi2)
        if hi - lo <= shift:
            up[k][b] = a
            span[k][a] = (lo, hi, s + s2 + n * (lo + hi) / 2, m + m2 + n)

    def lay(p):
        q = key(p)
        out = []
        for k in (0, 1):
            g = span[k].get(head(k, q))
            out.append(round((g[0] + g[1]) / 2) if g else p[k])
        return tuple(out)
    return [[lay(p) for p in w] for w in ways]


def simple(pts: list, off: float = .7) -> list:
    """Leave out points that lie on the way anyway (Douglas–Peucker)."""
    if len(pts) < 3:
        return list(pts)
    (ax, ay), (bx, by) = pts[0], pts[-1]
    n = math.hypot(bx - ax, by - ay)
    d = [abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / n if n else math.hypot(x - ax, y - ay) for x, y in pts[1:-1]]
    i = max(range(len(d)), key=d.__getitem__)
    return [pts[0], pts[-1]] if d[i] <= off else simple(pts[:i + 2], off)[:-1] + simple(pts[i + 1:], off)


def clip(pts: list, lo: float, hi: float) -> list[list]:
    """The parts of a line inside the square lo…hi."""
    out, now = [], []
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        t0, t1, dx, dy = 0.0, 1.0, bx - ax, by - ay
        for d, q in ((-dx, ax - lo), (dx, hi - ax), (-dy, ay - lo), (dy, hi - ay)):
            if d == 0:
                if q < 0:
                    t0, t1 = 1.0, 0.0
            elif d < 0:
                t0 = max(t0, q / d)
            else:
                t1 = min(t1, q / d)
        if t0 >= t1:
            if len(now) > 1:
                out.append(now)
            now = []
            continue
        a, b = (ax + dx * t0, ay + dy * t0), (ax + dx * t1, ay + dy * t1)
        if not now or t0 > 0:
            if len(now) > 1:
                out.append(now)
            now = [a]
        now.append(b)
        if t1 < 1:
            out.append(now)
            now = []
    if len(now) > 1:
        out.append(now)
    return out


def join(ways: list[tuple[tuple, list]]) -> list[tuple[tuple, list]]:
    """Ways of one look that go on from one another become one: OpenStreetMap cuts a street at every change."""
    ends: dict = {}
    left = {i: (s, [tuple(p) for p in w]) for i, (s, w) in enumerate(ways)}
    for i, (s, w) in left.items():
        for p in {w[0], w[-1]}:
            ends.setdefault((s, p), set()).add(i)
    turn = lambda a, b, c: abs((math.degrees(math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0])) + 180) % 360 - 180)  # noqa: E731
    out = []
    while left:
        i, (s, w) = left.popitem()
        for p in {w[0], w[-1]}:
            ends[s, p].discard(i)
        for _ in (0, 1):
            while w[0] != w[-1] and len(w) < roads.POINTS_MAX // 2:
                best = None
                for j in ends.get((s, w[-1]), ()):
                    o = left[j][1]
                    o = o if o[0] == w[-1] else o[::-1]
                    a = turn(w[-2], w[-1], o[1])
                    if a < 50 and (best is None or a < best[0]) and len(o) < roads.POINTS_MAX // 2:
                        best = a, j, o
                if not best:
                    break
                _, j, o = best
                left.pop(j)
                for p in {o[0], o[-1]}:
                    ends[s, p].discard(j)
                w = w + o[1:]
            w = w[::-1]
        out.append((s, w))
    return out


def _look(t: dict, scale: float, look: str) -> tuple | None:
    """The look of a road: (order, fields); None: not a road one sees."""
    kind = t.get("highway", "")
    if not kind or kind in NO_ROAD or t.get("tunnel", "no") not in ("no", "culvert") or t.get("indoor") == "yes" or t.get("area") == "yes":
        return None
    if t.get("layer", "0").startswith("-") or t.get("footway") in ("sidewalk", "crossing"):
        return None
    m = road_width(t)
    w = max(1, min(32, round(m / scale)))
    main, side = newmap.LOOKS[look][3:]
    soft = SOFT.get(t.get("surface", "")) or ("dirt" if kind == "track" else None)
    if soft == "dirt" and kind not in ("track", "path", "footway", "bridleway", "cycleway", "steps", "pedestrian"):
        soft = "gravel"  # a street of beaten earth is grey from above, the dirt of the game is a ploughed field
    q = {"kind": "road", "width": w}
    if t.get("bridge", "no") not in ("no", "0", "false"):
        q |= {"bridge": True, "guard": True}
    if kind in WALK:
        return 0, {**q, "width": max(1, w), "surface": soft or ("asphalt_light" if t.get("surface") in ("asphalt", "concrete", "paving_stones") else "gravel")}
    big = kind.split("_")[0] in ("motorway", "trunk", "primary", "secondary", "tertiary")
    q |= {"surface": soft or (main if big else "asphalt_light" if kind == "service" else side)}
    if not soft and kind != "service" and w >= 4:
        one = t.get("oneway") in ("yes", "true", "1", "-1") or t.get("junction") == "roundabout"
        if big and w >= 7 and not one:
            q["center"] = "yellow"
        if any(t.get(k) in ("both", "left", "right", "yes", "separate") for k in ("sidewalk", "sidewalk:both", "sidewalk:left", "sidewalk:right")):
            q |= {"walk": 2, "curb": True}
        if t.get("lit") == "yes":
            q["lamps"] = 24
    if kind in ("residential", "unclassified", "living_street", "road") and not any(t.get(k) for k in ("width", "est_width", "lanes", "lanes:forward", "lanes:backward")):
        q["usual"] = True  # nobody has measured it
    return (3 if big else 1 if kind in ("service", "track") else 2), q


# ---------------------------------------------------------------- the place becomes a map

def _tag(t: dict, table) -> object:
    return next((table[k, t[k]] for k in ("landuse", "natural", "leisure", "waterway") if (k, t.get(k)) in table), None)


def _field(im, rings: list, holes: list) -> None:
    """Ploughland is not one brown sheet: the fields differ, and a big one is cut into strips along its longest side."""
    from PIL import Image, ImageDraw
    w, h = im.size
    for ring in rings:
        x0, y0 = max(0, int(min(p[0] for p in ring))), max(0, int(min(p[1] for p in ring)))
        x1, y1 = min(w, int(max(p[0] for p in ring)) + 2), min(h, int(max(p[1] for p in ring)) + 2)
        if x0 >= x1 or y0 >= y1:
            continue
        move = lambda r: [(p[0] - x0, p[1] - y0) for p in r]  # noqa: E731,B023
        mask = Image.new("1", (x1 - x0, y1 - y0), 0)
        pen = ImageDraw.Draw(mask)
        pen.polygon(move(ring), fill=1)
        for q in holes:
            pen.polygon(move(q), fill=0)
        dice = random.Random(round(ring[0][0]) * 7919 + round(ring[0][1]))
        a, b = max(zip(ring, ring[1:]), key=lambda q: math.dist(*q))
        long = math.dist(a, b) or 1
        u = (b[0] - a[0]) / long, (b[1] - a[1]) / long
        side = [(p[0] - a[0]) * -u[1] + (p[1] - a[1]) * u[0] for p in ring]
        lo, hi = min(side), max(side)
        sheet = Image.new("L", mask.size, ground.KINDS[last := dice.choice(SOWN)][0])
        if _area([ring]) > 30_000 and hi - lo > 120:
            pen, v, far = ImageDraw.Draw(sheet), lo, w + h
            while v < hi:
                more = dice.randint(50, 130)
                last = dice.choice([k for k in SOWN if k != last])
                at = [(a[0] - x0 + u[0] * s - u[1] * t, a[1] - y0 + u[1] * s + u[0] * t) for s, t in ((-far, v), (far, v), (far, v + more), (-far, v + more))]
                pen.polygon(at, fill=ground.KINDS[last][0])
                v += more
        im.paste(sheet, (x0, y0), mask)


PAVED = {"flats": 26, "boxes": 12, "industry": 34, "shop": 26, "food": 22, "office": 24, "services": 20, "medical": 22, "education": 14, "farm": 30}  # metres of a yard with asphalt
NEAR = 6  # metres from the walls where a yard half green on the picture has its asphalt; the rest of it is lawn
APRON = 2  # squares of asphalt along the walls of a block or a public building
OWN_YARD = 9  # metres round a small house that stay its green yard, even next to a shop
TOWNS = {"residential", "commercial", "retail", "industrial", "construction", "garages", "railway", "farmyard", "cemetery", "allotments", "education", "institutional"}
MARK, WETLAND, WASTE = 250, 251, 249  # ploughland and marshes, until the satellite tells what is there


def _done(land: list, homes: list) -> tuple[list, list]:
    """Building sites of the data where the houses already stand: ordinary quarters by now. -> (the land without them, their outlines)"""
    at = [((min(p[0] for p in r) + max(p[0] for p in r)) / 2, (min(p[1] for p in r) + max(p[1] for p in r)) / 2, _area([r]))
          for r, t in homes if t.get("building") not in NOT_BUILT]
    stay, done = [], []
    for q in land:
        if q[2] == "dirt":
            (a, b, c, d) = (f(p[i] for r in q[0] for p in r) for f, i in ((min, 0), (min, 1), (max, 0), (max, 1)))
            if sum(s for x, y, s in at if a <= x <= c and b <= y <= d and any(_inside((x, y), r) for r in q[0])) > .06 * _area(q[0]):
                done.append(q[0])
                continue
        stay.append(q)
    return stay, done


def _blocks(h: dict) -> bool:
    return h["type"] == "flats" or (h.get("own") or [""])[0].split("+")[0] in ("flats", "apartments") or h["type"] == "home" and h["floors"] > 2


def _paving(im, houses: list, seen: dict | None, done: list, scale: float, x0: int, y0: int) -> None:
    """Asphalt between the houses: along the walls of blocks and public buildings, and in their yards where the satellites see no grass
    (without them: only near the walls). Gardens of small houses, parks, lawns of the data, woods and water stay."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    n, step = im.width, satellite.step(im.width)
    kind = lambda h: "flats" if _blocks(h) else h["type"]  # noqa: E731
    big = [(kind(h), h) for h in houses if kind(h) in PAVED and (kind(h) != "farm" or h["bbox"][2] * h["bbox"][3] * scale * scale >= 200)]  # not a greenhouse
    if not big:
        return
    k = math.ceil(n / step)
    look = {"industry": "asphalt_old", "boxes": "asphalt_old", "farm": "gravel"}
    masks: dict = {}
    walls = Image.new("L", (k, k), 0)
    for what, h in big:
        c = look.get(what, "asphalt_light")
        if c not in masks:
            masks[c] = Image.new("L", (k, k), 0)
        x, y, w, d = h["bbox"]
        for q, r in ((masks[c], (PAVED[what] if seen else NEAR) / scale), (walls, NEAR / scale)):
            ImageDraw.Draw(q).rounded_rectangle([(x - x0 - r) / step, (y - y0 - r) / step, (x - x0 + w + r) / step, (y - y0 + d + r) / step], r / step, fill=255)
    if "asphalt_old" in masks and "asphalt_light" in masks:
        masks["asphalt_old"] = ImageChops.subtract(masks["asphalt_old"], masks["asphalt_light"])
    for c in masks if "gravel" in masks else ():
        if c != "gravel":
            masks["gravel"] = ImageChops.subtract(masks["gravel"], masks[c])
    if "asphalt_light" in masks:  # a yard of a small house is greener than a pixel of the satellite, which holds its roof too
        own = Image.new("L", (k, k), 0)
        pen = ImageDraw.Draw(own)
        for h in houses:
            if kind(h) == "home":
                (x, y, w, d), r = h["bbox"], OWN_YARD / scale
                pen.rectangle([(x - x0 - r) / step, (y - y0 - r) / step, (x - x0 + w + r) / step, (y - y0 + d + r) / step], fill=255)
        masks["asphalt_light"] = ImageChops.subtract(masks["asphalt_light"], ImageChops.subtract(own, walls))
    if seen:
        new = Image.new("L", (k, k), 0)
        pen = ImageDraw.Draw(new)
        for rings in done:
            for ring in rings:
                pen.polygon([(x / step, y / step) for x, y in ring], fill=255)
        new = new if done else None
        some = satellite.paved(seen, new)
        grey = ImageChops.lighter(satellite.paved(seen, new, satellite.GREY), ImageChops.multiply(some, walls))
        yard = satellite.paved(seen, new, 999) if "gravel" in masks else None  # the picture is summer's: weeds in the gravel of a farm
        masks = {c: ImageChops.multiply(q, some if c == "asphalt_old" else yard if c == "gravel" else grey) for c, q in masks.items()}  # a factory has no lawns
    bare = [255 if v in (0, ground.KINDS["dirt_grass"][0]) else 0 for v in range(256)]
    for top in range(0, k, 256):  # a strip after another: a city needs little memory
        a, b = max(0, top - 2), min(k, top + 258)
        u, v = top * step, min(n, (top + 256) * step)
        strip = im.crop((0, u, n, v))
        free = strip.point(bare)
        for c, q in masks.items():
            part = q.crop((0, a, k, b))
            if part.getbbox():
                part = part.resize((k * step, (b - a) * step), Image.BILINEAR).crop((0, u - a * step, n, v - a * step))
                strip.paste(ground.KINDS[c][0], (0, 0), ImageChops.multiply(part.point([255 if e > 127 else 0 for e in range(256)]), free))
        im.paste(strip, (0, u))
    soft = [255 if e in {ground.KINDS[c][0] for c in ("grass", "grass_light", "grass_dark", "dirt_grass", "dirt")} | {0} else 0 for e in range(256)]
    for what, h in big:
        if what == "boxes":
            continue
        x, y, w, d = h["bbox"]
        e = APRON
        own = Image.new("L", (w + 2 * e, d + 2 * e), 0)
        if h.get("own") and len(h["own"]) > 5:
            _, ow, oh, _, turn, text = h["own"][:6]
            for i, j in outline.turn(outline.cells(text), ow, oh, turn):
                own.putpixel((i + e, j + e), 255)
        else:
            own.paste(255, (e, e, e + w, e + d))
        box = (x - x0 - e, y - y0 - e, x - x0 + w + e, y - y0 + d + e)
        here = im.crop(box)
        im.paste(ground.KINDS[look.get(what, "asphalt_light")][0], box[:2], ImageChops.multiply(own.filter(ImageFilter.MaxFilter(2 * e + 1)), here.point(soft)))


GARDEN = 35  # metres round a house where trees stand one by one: a garden, not a wood


def _seen(im, sky: dict, towns: list, homes: list, notes: list, have: list = ()) -> list:
    """What satellites see goes on the raster: each field gets its colour; where OpenStreetMap says nothing, woods, meadows, fields
    and water are added. What OpenStreetMap has drawn stays. have: the trees of the data. -> trees that stand one by one"""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    see, step, n = satellite.grounds(sky), satellite.step(im.width), im.width
    k = see["field"].width
    built = Image.new("L", (k, k), 0)
    pen = ImageDraw.Draw(built)
    for rings in towns:
        for ring in rings:
            pen.polygon([(x / step, y / step) for x, y in ring], fill=255)
    for ring in homes:
        (ax, bx), (ay, by) = ((min(q), max(q)) for q in zip(*ring))
        more = GARDEN / sky.get("scale", 1)
        pen.ellipse([(ax - more) / step, (ay - more) / step, (bx + more) / step, (by + more) / step], fill=255)
    small = im.resize((k, k), Image.NEAREST, (0, 0, min(n, k * step), min(n, k * step)))
    only = lambda q, codes: q.point([255 if v in codes else 0 for v in range(256)])  # noqa: E731
    both = lambda a, b: sum(ImageChops.multiply(a, b).histogram()[128:])  # noqa: E731
    much = lambda a: sum(a.histogram()[128:])  # noqa: E731
    wood, field, bare = only(small, {ground.KINDS[ground.FOREST][0]}), only(small, {MARK}), only(small, {0})
    trees_, high = see["is_tree"], None
    if "high" in sky:  # crowns a metre or two in size, not squares of ten: gardens and meadows with a few trees are no woods
        high = crowns.moved(sky["high"], crowns.aside(sky["high"], homes))
        trees_ = crowns.woods(high, k, step, built, sky.get("scale", 1))
        see["is_grass"] = ImageChops.lighter(see["is_grass"], ImageChops.multiply(ImageChops.subtract(see["is_tree"], trees_), ImageChops.invert(built)))
    if (a := much(wood)) > 400:
        notes.append(f"Звірено із супутником: ліс збігається на {round(100 * both(wood, trees_) / a)} %")
    if (a := much(field)) > 400:
        notes.append(f"Звірено із супутником: поля збігаються на {round(100 * both(field, see['field']) / a)} %")
    alone = ImageChops.multiply(ImageChops.multiply(trees_, bare), built)
    woods = trees_ if high else ImageChops.multiply(trees_, ImageChops.invert(built)).filter(ImageFilter.ModeFilter(3))
    if (a := both(woods, bare) * (step * sky.get("scale", 1)) ** 2 / 10_000) >= 1:
        notes.append(f"Із супутника додано ліс і гаї, яких немає в OpenStreetMap: {round(a)} га")
    grow = lambda q: ImageChops.multiply(see["field"], q)  # noqa: E731
    # (where, the mask, the code); a field takes its colour even where the class is uncertain
    plan = [(MARK, see[c], ground.KINDS[c][0]) for c, _ in satellite.COLOURS]
    plan += [(MARK, woods, ground.KINDS[ground.FOREST][0]), (MARK, see["is_grass"], ground.KINDS["grass"][0])]
    plan += [(WETLAND, see["is_water"], ground.KINDS[ground.WATER][0]), (WETLAND, trees_, ground.KINDS[ground.FOREST][0])]
    out_of_town = ImageChops.invert(built)
    plan += [(0, ImageChops.multiply(grow(see[c]), out_of_town), ground.KINDS[c][0]) for c, _ in satellite.COLOURS]
    plan += [(0, see["is_" + c], ground.KINDS[c][0]) for c in ("grass", "dirt_grass", "grass_dark")]
    plan += [(0, woods, ground.KINDS[ground.FOREST][0]), (0, see["is_water"].filter(ImageFilter.ModeFilter(5)), ground.KINDS[ground.WATER][0])]
    rows = 256  # in pixels of the small pictures; one strip of the map after another, so that a city needs little memory
    for top in range(0, k, rows):
        a, b = max(0, top - 2), min(k, top + rows + 2)
        y0, y1 = top * step, min(n, (top + rows) * step)
        if y0 >= n:
            break
        strip = im.crop((0, y0, n, y1))
        waste = only(strip, {WASTE})
        where = {0: only(strip, {0}), MARK: only(strip, {MARK, WASTE}), WETLAND: only(strip, {WETLAND})}
        for c, mask, code in plan:
            part = mask.crop((0, a, k, b))
            if not part.getbbox():
                continue
            part = part.resize((k * step, (b - a) * step), Image.BILINEAR).crop((0, y0 - a * step, n, y1 - a * step))
            strip.paste(code, (0, 0), ImageChops.multiply(part.point([255 if v > 127 else 0 for v in range(256)]), where[c]))
        strip.paste(ground.KINDS["dirt_grass"][0], (0, 0), only(strip, {MARK, WASTE}))
        if waste.getbbox():  # bare ground of a building site is rubble, not a ploughed field
            strip.paste(ground.KINDS["gravel"][0], (0, 0), ImageChops.multiply(waste, only(strip, {ground.KINDS["dirt"][0]})))
        strip.paste(ground.KINDS["grass_dark"][0], (0, 0), only(strip, {WETLAND}))
        im.paste(strip, (0, y0))
    if high:
        raw, own = im.load(), {ground.KINDS[q][0] for q in (ground.FOREST, ground.WATER)}
        out = crowns.single(high, lambda x, y: x >= n or y >= n or raw[x, y] in own, _most(TREES_MAX, n) - len(have), have, n)
        notes.append(f"Дерева поставлено там, де згори видно їхні крони: {len(out)}")
        return out
    dice, spots, px = random.Random(n), [], alone.load()
    for y in range(0, k, 2):
        for x in range(0, k, 2):
            if px[x, y]:
                spots.append((x * step + dice.randrange(2 * step), y * step + dice.randrange(2 * step)))
    dice.shuffle(spots)
    return spots


def _area(rings: list) -> float:
    return sum(abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:]))) / 2 for r in rings)


def convert(items: list[dict], m: dict, sky=None, only: tuple | None = None, facts: dict | None = None) -> dict:
    """The data on the squares of the map m; writes nothing. sky(frame) -> the pictures of satellite.on_map.
    only (x0, y0, x1, y1): just what is near these squares of the map; it comes out as it does with the whole map;
    facts: what the program has seen in the whole town (out["facts"] of that time), so that a part is judged as it was then."""
    from PIL import Image, ImageDraw
    n, r = m["size"], m["real"]
    x0, y0 = (v * C for v in m["cells"][:2])
    f = Frame(r["lat"], r["lon"], n, r["scale"], 0)
    share = None
    if r["turn"] is None:
        r["turn"], share = street_turn(items, f)
        if share < .3:  # no street grid to follow
            r["turn"] = 0.0
    f = frame_of(m)
    notes: list[str] = []
    if q := (r.get("bend") or {}).get("crooked"):
        notes.append(f"Землю повернуто разом із кварталами: будинків, що стояли б криво до вулиць, було {q[0]} %, лишилося {q[1]} %")
    im = Image.new("L", (n, n), 0)
    pen = ImageDraw.Draw(im)
    inside = lambda pts: max(p[0] for p in pts) >= 0 and min(p[0] for p in pts) < n and max(p[1] for p in pts) >= 0 and min(p[1] for p in pts) < n  # noqa: E731

    def fill(rings, holes, code):
        if len(rings) == 1 and not holes:
            pen.polygon(rings[0], fill=code)
            return
        mask = Image.new("1", (n, n), 0)
        d = ImageDraw.Draw(mask)
        for ring in rings:
            d.polygon(ring, fill=1)
        for ring in holes:
            d.polygon(ring, fill=0)
        im.paste(code, (0, 0), mask)

    named: list = []  # streets with their names
    called: list = []  # the name of each of lines_
    soft = village.surfaces(items, f.put, r["scale"], SOFT, BUILDING["flats"])
    whole, facts = facts is None, {} if facts is None else facts
    if whole:
        facts["soft"] = soft
    else:
        soft = {k: facts.get("soft", {}).get(k, v) for k, v in soft.items()}
    if n_ := sum(v is not None for v in soft.values()):
        notes.append(f"Вулиць без асфальту, про які в OpenStreetMap не написано (за сусідніми вулицями й розміром місця): {n_}")
    if only:
        items = near(items, f, only)
    land, wet, lots, homes, use_at, lines_, rails, fences, trees, belts, gates, things = [], [], [], [], [], [], [], [], [], [], [], []
    for q in items:
        t = q["tags"]
        if "at" in q:
            p = f.put(q["at"])
            if 0 <= p[0] < n and 0 <= p[1] < n:
                if t.get("natural") == "tree":
                    trees.append(p)
                elif t.get("barrier") in ("gate", "swing_gate", "lift_gate", "sliding_gate", "wicket_gate", "entrance"):
                    gates.append(p)
                elif small := streetside.kind(t):
                    things.append((small, p))
                elif (need := needs.of(t)) or _use(t):
                    use_at.append((p, _use(t) or "services", need))
            continue
        if "rings" in q:
            if t.get("building", "no") != "no" and len(q["rings"]) == 1:  # with its yards, all of it at once
                all_ = f.whole([p for k in ("rings", "holes") for ring in q[k] for p in ring])
                rings, holes = ([[all_.pop(0) for _ in ring] for ring in q[k]] for k in ("rings", "holes"))
                rings, holes = list(rings), list(holes)
            else:
                rings, holes = ([[f.put(p) for p in ring] for ring in q[k]] for k in ("rings", "holes"))
            rings = [ring for ring in rings if inside(ring)]
            if not rings:
                continue
            if t.get("building", "no") != "no":
                for ring in rings:
                    yards = [h for h in holes if _area([h]) * r["scale"] ** 2 > 80 and _inside(h[0], ring)]
                    homes.append((outline.with_yard(ring, yards), {**t, YARD: "yes"}) if yards else (ring, t))
                continue
            belts.append((rings, holes, t))
            if any((k, t.get(k)) in WET for k in ("natural", "landuse", "waterway", "leisure")):
                wet.append((rings, holes))
            elif t.get("amenity") == "parking" and t.get("parking", "surface") in ("surface", "street_side", "lane"):
                lots.append(rings[0])
            elif t.get("highway") in ("pedestrian", "footway", "service"):
                land.append((rings, holes, "asphalt_light"))
            elif what := _tag(t, LAND):
                land.append((rings, holes, what))
            continue
        pts = [f.put(p) for p in q["line"]]
        if not inside(pts):
            continue
        if t.get("waterway") in WATER_WIDTH and t.get("tunnel", "no") == "no":
            w = max(1, round((metres(t.get("width")) or WATER_WIDTH[t["waterway"]]) / r["scale"]))
            wet.append((pts, w))
        elif t.get("railway") in ("rail", "light_rail", "narrow_gauge") and t.get("tunnel", "no") == "no" and t.get("service") not in ("yard", "siding"):
            rails.append(pts)
        elif look := _look({**t, "surface": {"dirt_grass": "grass"}.get(what, what)} if (what := soft.get(q["id"])) else t, r["scale"], m["look"]):
            if t.get("name"):
                named.append((_street(t["name"]), pts))
            if look[0] or r["paths"]:
                lines_.append((look, pts))
                called.append(streetnames.short(t["name"]) if t.get("name") else "")
        elif t.get("barrier") in ("fence", "wall", "city_wall", "retaining_wall"):
            fences.append((pts, "concrete" if "wall" in t["barrier"] else {"chain_link": "chain_high", "metal": "iron_low", "wire": "wire", "barbed_wire": "wire"}.get(
                t.get("fence_type", ""), "wood_low")))
        elif t.get("natural") == "tree_row":
            for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                k = max(1, round(math.hypot(bx - ax, by - ay) / 6))
                trees += [(ax + (bx - ax) * i / k, ay + (by - ay) * i / k) for i in range(k)]

    land, done = _done(land, homes)
    seen = None
    if sky and r.get("sky", True):
        try:
            jobs.tell("sky")
            seen = sky(f)
            seen["scale"] = r["scale"]
            m["real"]["seen"] = "; ".join([satellite.CREDIT, *([sheets.CREDIT_CROWNS] if "high" in seen else []), *([sheets.CREDIT_WORKS] if "works" in seen else [])])
            if "high" not in seen:
                notes.append("Карта крон дерев зараз недоступна: ліс узято з грубішого знімка")
        except (ValueError, OSError, struct.error, zlib.error):
            notes.append("Супутникові знімки зараз недоступні: колір полів узято навмання")
    for rings, holes, what in sorted(land, key=lambda q: -_area(q[0])):
        if what in (FIELD, "dirt") and seen:  # a building site may have been a meadow for years
            fill(rings, holes, MARK if what == FIELD else WASTE)
            continue
        if what == BOG:  # reeds and sedge, open water only where it is seen
            fill(rings, holes, WETLAND if seen else ground.KINDS["grass_dark"][0])
            continue
        if what == FIELD:
            _field(im, rings, holes)
            continue
        if what == YARD_FARM:  # its ground is what the satellite sees
            if not seen:
                fill(rings, holes, ground.KINDS["dirt_grass"][0])
            continue
        fill(rings, holes, ground.KINDS[what][0])
    if seen:
        for a, b in wet:  # water of the map first: the satellite adds only what is not there
            if not isinstance(b, int):
                fill(a, b, ground.KINDS[ground.WATER][0])
        more = _seen(im, seen, [q[0] for q in belts if q[2].get("landuse") in TOWNS], [h[0] for h in homes], notes, trees)
        trees += more[:max(0, _most(TREES_MAX, n) - len(trees))]
    water = ground.KINDS[ground.WATER][0]
    for a, b in wet:
        if isinstance(b, int):
            pen.line(a, fill=water, width=b, joint="curve")
        else:
            fill(a, b, water)
    for ring in lots:
        pen.polygon(ring, fill=ground.KINDS["asphalt_light"][0])
    raw = im.load()

    # streets: straight, whole, in the order the small ones go under the big ones
    laid = straighten([w for _, w in lines_] + rails)
    built: list = []
    if r["houses"] and homes:
        sides = [None if o < 2 or q["kind"] != "road" else q["width"] / 2 + q.get("walk", 0) + 1 for (o, q), _ in lines_] + [None] * len(rails)
        fixed = [bool(q.get("bridge")) for (_, q), _ in lines_] + [True] * len(rails)
        laid = _step_aside(laid, sides, fixed, [h[0] for h in homes], lambda x, y: 0 <= x < n and 0 <= y < n and raw[x, y] == water)
        built = _built([h[0] for h in homes], n)
        laid = _go_round(laid, sides, fixed, built, n, lambda x, y: raw[x, y] == water)
    names = streetnames.chain([(s, q["width"], v) for s, ((_, q), _), w in zip(called, lines_, laid) if s for v in clip(simple(w, 1.5), 1, n - 2)])
    ways = [((o, tuple(sorted(q.items()))), simple(w)) for ((o, q), _), w in zip(lines_, laid)]
    streets = []
    for (o, look), w in sorted(join([q for q in ways if len(q[1]) > 1]), key=lambda q: q[0][0]):
        q = dict(look)
        pad = max(2, q["width"] // 2 + 2 + q.get("walk", 0))
        for part in clip(w, pad, n - 1 - pad):
            pts = [[round(x), round(y)] for x, y in part]
            pts = [p for i, p in enumerate(pts) if not i or p != pts[i - 1]]
            if len(pts) < 2 or sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(pts, pts[1:])) < 3:
                continue
            over = any(raw[x, y] == water for x, y in _along(pts))
            for i in range(0, len(pts) - 1, roads.POINTS_MAX - 1):
                streets.append((o, {**q, **({"bridge": True} if over else {}), "group": "map",
                                    "points": [[x + x0, y + y0] for x, y in pts[i:i + roads.POINTS_MAX]]}))
    bent = 0
    for w in laid[len(lines_):]:
        for part in clip(simple(w), 4, n - 5):
            pts = [[round(x), round(y)] for x, y in part]
            for a, b in zip(pts, pts[1:]):
                if a == b:
                    continue
                straight = a[0] == b[0] or a[1] == b[1]
                bent += not straight
                streets.append((4, {"group": "map", "points": [[a[0] + x0, a[1] + y0], [b[0] + x0, b[1] + y0]],
                                    **({"kind": "rail", "width": 5} if straight else {"kind": "road", "surface": "gravel", "width": 4})}))
    if bent:
        notes.append("Рейки в грі йдуть лише рівно по сторонах світу: навскісні ділянки залізниці стали насипом із гравію")
    if len(streets) > _most(LINES_MAX, n):
        notes.append("Доріг забагато для одного проєкту: найдрібніші стежки пропущено")
        streets = streets[-_most(LINES_MAX, n):]
    _make_room(streets, homes if r["houses"] else [], x0, y0)
    lines = [roads.make(q) for _, q in streets]
    taken = [bytearray(n) for _ in range(n)]  # 1: a way, 2: a house or its yard, 3: water, 4: a path or a driveway
    wet_, flat = bytes(3 if v == water else 0 for v in range(256)), im.tobytes()
    for y in range(n):
        taken[y][:] = flat[y * n:(y + 1) * n].translate(wet_)
    rows: dict = {}
    _roads_on(lines, taken, n, x0, y0, [o < 2 for o, _ in streets], rows)
    for ring in lots:
        lines += _stalls(ring, taken, n, x0, y0, built)

    out = {"lines": lines, "houses": [], "lots": [], "yard": [], "decor": [], "zones": [], "notes": notes, "raster": im, "share": share, "needs": {}, "names": names, "facts": facts, "whole": whole,
           "count": {"streets": len(streets), "buildings": len(homes), "houses": 0, "fences": 0, "trees": 0}}
    if r["houses"] and homes and r.get("extra"):
        out["fixed"] = _extra(r["extra"], homes, named, f, r["scale"], notes)
    if fronts := [q for q in homes if q[1].get(FRONT)]:
        out["fronts"] = []
        for ring, t, *_ in fronts:
            a, b, c, d_ = outline._box(ring)
            out["fronts"].append(((a + c) / 2, (b + d_) / 2, max(4, min(c - a, d_ - b) / 2), t[FRONT]))
    if r["houses"] and homes:
        homes = village.boxes(homes, [q[0] for q in belts if q[2].get("landuse") == "garages"], r["scale"], lambda t: _use(t) or t.get("addr:housenumber"))
        if seen and "works" in seen:
            homes = _works(homes, seen["works"], satellite.step(n), r["scale"], notes)
        _houses(out, homes, use_at, belts, taken, m, r["scale"], x0, y0)
        _paving(im, out["houses"], seen, done, r["scale"], x0, y0)
        luck = Dice(m["seed"] * 19 + 11)
        for q in out["yard"]:  # the way into a garage stays free
            if q["kind"] == "parking":
                (a, b), (c, d) = q["points"]
                for y in range(max(b - y0, 0), min(d - y0 + 1, n)):
                    for x in range(max(a - x0, 0), min(c - x0 + 1, n)):
                        taken[y][x] = taken[y][x] or 2
        _outside(m, taken, n)
        out["count"]["pumps"] = parking.pumps(out, out.pop("stations", []), pen, taken, x0, y0, luck)
        out["count"]["cars"] = parking.places(out, _blocks, pen, taken, r["scale"], _most(400, n), x0, y0, luck)
        out["count"]["yards"] = _yards(out, belts, taken, n, x0, y0, Dice(m["seed"] * 31 + 7))
        if seen:
            out["count"]["gardens"] = _gardens(im, out["houses"], belts, seen, taken, r["scale"], x0, y0, random.Random(m["seed"] * 13 + 5))
    dead = [(rings, holes) for rings, holes, t in belts if t.get("landuse") == "cemetery" or t.get("amenity") == "grave_yard"]
    if r["fences"]:
        fences += [([*ring, ring[0]], "iron_low") for rings, _ in dead for ring in rings if not _fenced(ring, fences)]
        out["count"]["fences"] = _fences(out, fences, gates, taken, n, x0, y0)
    out["count"]["graves"] = _graves(out, dead, taken, n, x0, y0, Dice(m["seed"] * 17 + 3))
    if r["houses"]:
        put = streetside.place(out, things, belts, taken, n, x0, y0, _most(streetside.MOST, n), Dice(m["seed"] * 23 + 9))
        out["count"]["things"] = sum(put.values())
        if put:
            notes.append("Вуличні дрібниці: " + ", ".join(f"{streetside.NAMES[k]} {v}" for k, v in put.items() if v))
    spots = {(int(x), int(y)) for x, y in trees}
    hard = [v in (ground.KINDS["asphalt_light"][0], ground.KINDS["asphalt_old"][0]) for v in range(256)]
    for x, y in sorted(spots)[:_most(TREES_MAX, n)]:
        if 0 <= x < n and 0 <= y < n and not taken[y][x]:
            out["count"]["trees"] += 1
            if hard[im.getpixel((x, y))]:  # a tree in a yard with asphalt has its own bit of lawn
                pen.rectangle([x - 1, y - 1, x + 1, y + 1], fill=ground.KINDS["grass"][0])
            out["decor"].append({**decor.make(ground.TREES[(x + y) % len(ground.TREES)], x + x0, y + y0), "group": "map"})
    out["zones"] += _zones(belts, n, x0, y0)
    if out["houses"]:
        for y in range(n):
            taken[y][:] = flat[y * n:(y + 1) * n].translate(wet_)
        _roads_on(lines[:len(streets)], taken, n, x0, y0, [o < 2 for o, _ in streets], rows)
        _review(out, taken, x0, y0)
    return out


def _review(out: dict, ground_: list, x0: int, y0: int) -> None:
    """The last look at the finished town, apart from the rules the houses were placed by: none may stand on a street, on rails,
    in the water or in another house. ground_: the streets (1) and the water (3) drawn anew."""
    bad: dict = {}
    for i, h in enumerate(out["houses"]):
        spans = _spans(h, x0, y0)
        rows = [ground_[j][a:b] for j, a, b in spans]
        why = next((name for v, name in ((1, "на дорозі"), (5, "на дорозі"), (3, "у воді"), (2, "в іншому будинку")) if any(v in r for r in rows)), None)
        if why:
            bad[i] = why
            continue
        for j, a, b in spans:
            ground_[j][a:b] = b"\2" * (b - a)
    if bad:
        gone = {(x - 1, y - 1, w + 2, h + 2) for i in bad for x, y, w, h in [out["houses"][i]["bbox"]]}
        stay = {(x - 1, y - 1, w + 2, h + 2) for i, q in enumerate(out["houses"]) if i not in bad for x, y, w, h in [q["bbox"]]}
        out["houses"] = [h for i, h in enumerate(out["houses"]) if i not in bad]
        out["lots"] = [q for q in out["lots"] if tuple(q) not in gone or tuple(q) in stay]
        out["notes"].append("Перевірка прибрала будинки, що стояли не на місці: " + ", ".join(f"{v} {list(bad.values()).count(v)}" for v in dict.fromkeys(bad.values())))
    else:
        out["notes"].append(f"Перевірено всі будинки ({len(out['houses'])}): жоден не стоїть на дорозі, на колії, у воді чи в іншому будинку")


def _street(name: str) -> frozenset:
    """The words of a street's name that tell it from others."""
    words = re.sub(r"[^\w'’ʼ]+", " ", name.casefold()).replace("’", "'").replace("ʼ", "'").split()
    return frozenset(w for w in words if w not in ("вулиця", "вул", "проспект", "просп", "пр", "площа", "пл", "провулок", "пров", "бульвар", "бульв", "street", "st", "road", "rd", "avenue", "ave", "імені", "ім"))


def _extra(extra: list[dict], homes: list, named: list, f, scale: float, notes: list) -> dict:
    """Make houses the places the person named: by the address, by a point, or the biggest house of the street without numbers.
    Returns the floors given by hand: {the id of the building in the data: how many}."""
    mid = lambda ring: ((min(p[0] for p in ring) + max(p[0] for p in ring)) / 2, (min(p[1] for p in ring) + max(p[1] for p in ring)) / 2)  # noqa: E731
    shops, fixed = set(), {}
    for q in extra:
        q.pop("at", None)
        what, got, used = needs.NEEDS.get(q.get("need")), None, set() if q.get("floors") else shops  # the last word on floors counts
        if point := re.fullmatch(r"\s*(-?\d{1,2}\.\d+)\s*[,;\s]\s*(-?\d{1,3}\.\d+)\s*", q["addr"]):
            at = f.put((float(point[2]), float(point[1])))
            got = min((i for i in range(len(homes)) if i not in used), key=lambda i: (not _inside(at, homes[i][0]), math.dist(at, mid(homes[i][0]))), default=None)
            if got is not None and not _inside(at, homes[got][0]) and math.dist(at, mid(homes[got][0])) * scale > 60:
                got = None
        else:
            number = (re.findall(r"\d+\s*[/\-]?\s*\w?\b", q["addr"]) or [""])[-1]
            street = _street(q["addr"][:q["addr"].rfind(number)] if number else q["addr"])
            number = re.sub(r"\s", "", number).casefold()
            if street:
                got = next((i for i, (_, t) in enumerate(homes) if number and i not in used and re.sub(r"\s", "", t.get("addr:housenumber", "")).casefold() == number
                            and street <= _street(t.get("addr:street", ""))), None)
                if got is None and not q.get("floors"):  # nobody means the floors of just any house
                    marks = [p for words, pts in named if street <= words for p in _along(pts)]
                    near = {(x // 32 + i, y // 32 + j) for x, y in marks for i in (-1, 0, 1) for j in (-1, 0, 1)}
                    close = [i for i, (ring, t) in enumerate(homes) if i not in used and (int(mid(ring)[0]) // 32, int(mid(ring)[1]) // 32) in near
                             and min(math.dist(mid(ring), p) for p in marks[::4] or marks) * scale < 50 and t["building"] not in NOT_BUILT and _use(t) is None]
                    got = max(close, key=lambda i: _area([homes[i][0]]), default=None)
                    if got is not None:
                        notes.append(f"{q['addr']}: номера цього будинку на карті немає, узято найбільший будинок вулиці")
        if got is None:
            notes.append(f"{q['addr']}: такого місця на карті не знайдено")
            continue
        used.add(got)
        ring, t = homes[got]
        q["at"] = [round(v, 6) for v in f.back(*mid(ring))[::-1]]  # lat, lon
        if q.get("floors"):
            for i, (r, v) in enumerate(homes):  # all the parts of one building
                if i == got or v.get(WHOSE) and v.get(WHOSE) == t.get(WHOSE):
                    homes[i] = (r, {**v, "building:levels": str(q["floors"])})
                    fixed[v.get(WHOSE)] = q["floors"]
            continue
        key = next(k for k in needs.KEYS if what.get(k))
        old = {k: v for k, v in t.items() if k not in needs.KEYS}
        homes[got] = (ring, {**old, "building": "yes", key: what[key].split()[0]})
    return fixed


def _fenced(ring: list, fences: list) -> bool:
    """Has the data a fence of its own round this place?"""
    marks = ring[::max(1, len(ring) // 12)]
    x0, y0, x1, y1 = (f(p[k] for p in ring) + e for f, k, e in ((min, 0, -12), (min, 1, -12), (max, 0, 12), (max, 1, 12)))
    fences = [q for q in fences if max(p[0] for p in q[0]) >= x0 and min(p[0] for p in q[0]) <= x1 and max(p[1] for p in q[0]) >= y0 and min(p[1] for p in q[0]) <= y1]
    own = {(int(x) // 6 + i, int(y) // 6 + j) for pts, _ in fences for x, y in _along(pts) for i in (-1, 0, 1) for j in (-1, 0, 1)}
    return sum((int(x) // 6, int(y) // 6) in own for x, y in marks) * 2 > len(marks)


def _graves(out: dict, dead: list, taken: list, n: int, x0: int, y0: int, luck) -> int:
    """Rows of headstones in the cemeteries, with paths between the blocks and a tree here and there, as the game's cemeteries have them."""
    from PIL import Image, ImageDraw
    count, most = 0, _most(5000, n)
    for rings, holes in dead:
        for ring in rings:
            a, b = (max(0, math.floor(min(p[i] for p in ring))) for i in (0, 1))
            c, d = (min(n - 1, math.ceil(max(p[i] for p in ring))) for i in (0, 1))
            if c - a < 6 or d - b < 6:
                continue
            luck.at(a, b)
            mask = Image.new("1", (c - a + 1, d - b + 1))
            pen = ImageDraw.Draw(mask)
            pen.polygon([(x - a, y - b) for x, y in ring], fill=1)
            for h in holes:
                pen.polygon([(x - a, y - b) for x, y in h], fill=0)
            inside_, (w, h) = mask.load(), mask.size
            free = lambda x, y: 2 <= x < w - 2 and 2 <= y < h - 2 and all(inside_[x + i, y + j] and not taken[y + b + j][x + a + i] for i, j in ((-2, 0), (2, 0), (0, -2), (0, 2), (0, 0), (0, 1)))  # noqa: E731,B023
            step = 2 if w * h < 9000 else 3
            for y in range(3, h - 2, 5):
                if y // 5 % 8 == 7:  # a path
                    continue
                for x in range(3, w - 2, step):
                    if x % 33 < 4 or count >= most or not free(x, y) or luck.random() < .1:
                        continue
                    tree = luck.random() < .012
                    tile = luck.choice(ground.TREES) if tree else luck.choice(STONES)
                    out["decor"].append({**decor.make(tile, x + a + x0, y + b + y0), "group": "map"})
                    taken[y + b][x + a] = 2
                    count += not tree
    return count


YIELDS = 4  # squares a street may go aside
ROUND = 12  # and how far it may go round a house
BESIDE = 5  # squares from the middle of another street that are its own


def _built(rings: list, n: int) -> list[bytearray]:
    """1 where the houses will stand: each turned straight on its own ground."""
    built = [bytearray(n) for _ in range(n)]
    for ring in rings:
        q = outline._turn(ring)[2]
        for y, b in outline.rows(q, 0).items() if outline._box(q)[0] >= 1 else ():
            while b and 0 <= y < n:
                at = (b & -b).bit_length() - 1
                long = ((b >> at) + 1 & ~(b >> at)).bit_length() - 1
                built[y][at:min(n, at + long)] = b"\1" * (min(n, at + long) - at)
                b = b >> at + long << at + long
    return built


def _go_round(ways: list, sides: list, fixed: list, built: list, n: int, wet) -> list:
    """The ways led round the houses they still lie on. The houses and the streets of a map were drawn by different people and differ by
    some metres, so a street may go right through a house with free ground on both sides of it. Where it does, it goes as little aside
    as it must and comes back; crossings, ends, bridges and rails stay, and it comes no nearer to another street and into no water.
    sides: as in _step_aside; built: of _built."""
    key = lambda p: (round(p[0], 2), round(p[1], 2))  # noqa: E731
    seen: dict = {}
    lanes = [bytearray(n + 1) for _ in range(n + 1)]  # the middles of the ways, each with a number no other way near it has
    used: dict = {}  # {field of 64 squares: the numbers taken there, a bit a number}
    names = []
    for w in ways:
        mine = {(int(a[0] + (b[0] - a[0]) * j / m) // 64, int(a[1] + (b[1] - a[1]) * j / m) // 64)
                for a, b in zip(w, w[1:]) for m in (max(1, math.ceil(math.dist(a, b) / 16)),) for j in range(m + 1)}
        taken = 0
        for x, y in {(x + i, y + j) for x, y in mine for i in (-1, 0, 1) for j in (-1, 0, 1)}:
            taken |= used.get((x, y), 0)
        k = (~taken & taken + 1).bit_length() - 1  # the lowest that is free
        names.append(min(k + 1, 255))  # 255: so many ways at one place that it has none of its own, it stays where it is
        for q in mine:
            used[q] = used.get(q, 0) | 1 << k

    def draw(i: int, w: list) -> None:
        for a, b in zip(w, w[1:]):
            m = max(1, math.ceil(math.dist(a, b)))
            for j in range(m + 1):
                x, y = int(a[0] + (b[0] - a[0]) * j / m), int(a[1] + (b[1] - a[1]) * j / m)
                if 0 <= x < n and 0 <= y < n:
                    lanes[y][x] = lanes[y][x + 1] = lanes[y + 1][x] = lanes[y + 1][x + 1] = names[i]  # two wide: nothing slips through
    for i, w in enumerate(ways):
        for p in w:
            seen[key(p)] = seen.get(key(p), 0) + 1
        if sides[i] is not None or fixed[i]:
            draw(i, w)

    def free(x: float, y: float, rows: list) -> int:
        x, y = int(x), int(y)
        return rows[y][x] if 0 <= x < n and 0 <= y < n else 0

    def on_houses(w: list, half: int) -> int:
        got = 0
        for a, b in zip(w, w[1:]):
            far = math.dist(a, b)
            m = max(1, round(far))
            u, v = ((a[1] - b[1]) / far, (b[0] - a[0]) / far) if far else (0, 0)
            got += sum(free(a[0] + (b[0] - a[0]) * j / m + u * t, a[1] + (b[1] - a[1]) * j / m + v * t, built) for j in range(m) for t in range(-half, half + 1))
        return got
    out = []
    for i, w in enumerate(ways):
        if sides[i] is None or fixed[i] or len(w) < 2 or names[i] == 255:
            out.append(w)
            continue
        if not i % 50:
            jobs.tell("streets", i, len(ways))
        half, me = int(sides[i]), names[i]
        about = range(-1, 2) if half < 5 else range(-2, 3)  # what lies between one point of the line and the next
        dear = .6 if half < 5 else 1.5  # a lane winds, a big road keeps straight
        line = []  # [x, y, to the side x, y, a corner of the way, stays]
        turns = [((a[1] - b[1]) / d, (b[0] - a[0]) / d) if (d := math.dist(a, b)) else (0, 0) for a, b in zip(w, w[1:])]
        for k, p in enumerate(w):
            (a, b), (c, d) = turns[max(0, k - 1)], turns[min(k, len(turns) - 1)]
            u, v = a + c, b + d
            long = math.hypot(u, v)
            line.append((*p, *((u / long, v / long) if long > .5 else (c, d)), True, seen[key(p)] > 1))
            if k < len(turns):
                q = w[k + 1]
                m = max(1, round(math.dist(p, q) / (3 if half < 5 else 4)))  # so gently it goes aside: one square in so many
                line += [(p[0] + (q[0] - p[0]) * j / m, p[1] + (q[1] - p[1]) * j / m, *turns[k], False, False) for j in range(1, m)]
        bad = []
        for k, (x, y, u, v, *_) in enumerate(line):
            a, b = max(0, int(x) - half - 1), int(x) + half + 2
            if b > 0 and any(built[j].find(1, a, b) >= 0 for j in range(max(0, int(y) - half - 1), min(n, int(y) + half + 2))) \
                    and any(free(x + u * t, y + v * t, built) for t in range(-half, half + 1)):
                bad.append(k)
        if not bad:
            out.append(w)
            continue
        shift, last, end = [0] * len(line), -1, len(line) - 1
        while bad:  # one stretch after another: from a crossing or some way before the house to some way after it
            a = b = bad[0]
            while bad and bad[0] <= b + 24:
                b = bad.pop(0)
            lo, hi = a, b
            while lo > last + 1 and a - lo < 12 and not line[lo][5]:
                lo -= 1
            while hi < end and hi - b < 12 and not line[hi][5]:
                hi += 1
            loose = {k for k, at in ((0, a), (end, b)) if abs(k - at) < 4}  # an end that is on a house itself may go with the rest
            was, cost0, ways_ = None, 0.0, []
            for k in range(lo, hi + 1):
                x, y, u, v, _, stays = line[k]
                full = [0]
                for t in range(-ROUND - half, ROUND + half + 1):
                    full.append(full[-1] + max(free(x + u * t + v * e, y + v * t - u * e, built) for e in (-2, 0, 2)))  # a little before and after too: corners
                there = []  # how far another street is, to the left and to the right
                for s in (-1, 1):
                    there.append(next((t for t in range(1, ROUND + half + BESIDE + 1) if any(free(x + u * t * s + v * e, y + v * t * s - u * e, lanes) not in (0, me) for e in about)), 99))
                flood = [0]
                for t in range(-ROUND - half, ROUND + half + 1):
                    flood.append(flood[-1] + any(0 <= X < n and 0 <= Y < n and wet(int(X), int(Y)) for X, Y in ((x + u * t + v * e, y + v * t - u * e) for e in about)))
                here = []
                for t in range(-ROUND, ROUND + 1):
                    c = full[t + ROUND + 2 * half + 1] - full[t + ROUND] + .02 * abs(t)
                    if t:
                        X, Y, gap = x + u * t, y + v * t, there[t > 0]
                        if stays or (k == lo or k == hi) and k not in loose or k in (0, end) and k not in loose \
                                or not (half < X < n - half and half < Y < n - half) or abs(t) >= gap:
                            c += 1000
                        else:
                            c += 3 * (max(0, half + BESIDE - gap + abs(t)) - max(0, half + BESIDE - gap))
                            c += 20 * max(0, flood[t + ROUND + 2 * half + 1] - flood[t + ROUND] - flood[ROUND + 2 * half + 1] + flood[ROUND])
                    here.append(c)
                cost0 += here[ROUND]
                if was is None:
                    was = here
                    ways_.append(None)
                    continue
                new, came = [], []
                for t, c in enumerate(here):
                    best = min((was[s] + dear * abs(s - t), abs(s - t), s) for s in (t, t - 1, t + 1) if 0 <= s < len(was))
                    new.append(best[0] + c)
                    came.append(best[2])
                was = new
                ways_.append(came)
            t = min(range(len(was)), key=lambda t: (was[t], abs(t - ROUND)))
            if was[t] < cost0 - 4:
                for k in range(hi, lo - 1, -1):
                    shift[k] = t - ROUND
                    t = ways_[k - lo][t] if k > lo else t
            last = hi
        new = _untied([(x + u * s, y + v * s, stays) if s else (x, y, stays) for k, ((x, y, u, v, corner, stays), s) in enumerate(zip(line, shift))
                       if corner or 0 < k < end and shift[k] - shift[k - 1] != shift[k + 1] - shift[k]]) if any(shift) else None
        if new and on_houses(new, half) < on_houses(w, half):
            draw(i, new)
            out.append(new)
        else:
            out.append(w)
    return out


def _untied(way: list) -> list | None:
    """A way of (x, y, stays) without the little loops and the steps back that come where a bend goes aside; None if one is at a place that stays."""
    way, j = list(way), 0
    while j < len(way) - 1:
        a, b, far = way[j], way[j + 1], 0.0
        for k in range(j + 2, len(way) - 1):
            c, d = way[k], way[k + 1]
            far += math.dist(way[k - 1][:2], c[:2])
            if far > 5 * ROUND:
                break
            ux, uy, vx, vy = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
            if not (z := ux * vy - uy * vx):
                continue
            s, t = ((c[0] - a[0]) * vy - (c[1] - a[1]) * vx) / z, ((c[0] - a[0]) * uy - (c[1] - a[1]) * ux) / z
            if 0 <= s <= 1 and 0 <= t <= 1:
                if any(q[2] for q in way[j + 1:k + 1]):
                    return None
                way[j + 1:k + 1] = [(a[0] + ux * s, a[1] + uy * s, False)]
                break
        j += 1
    j = 1
    while 0 < j < len(way) - 1:
        a, b, c = way[j - 1:j + 2]
        p, q = math.dist(a[:2], b[:2]), math.dist(b[:2], c[:2])
        if min(p, q) < .01 or (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < -.5 * p * q and min(p, q) < 2 * ROUND:
            if b[2]:
                return None
            del way[j]
            j = max(1, j - 1)
        else:
            j += 1
    return [q[:2] for q in way]


def _step_aside(ways: list, sides: list, fixed: list, rings: list, wet) -> list:
    """The ways moved off the houses. Where the ground was pressed together or a street was straightened, it may lie on the houses of one
    side although there is room on the other. sides: for each way, how far from its middle the houses may begin (None: it does not ask);
    fixed: a bridge or rails stay. Places common to several ways stay common, what goes along an axis still does."""
    key = lambda p: (round(p[0], 2), round(p[1], 2))  # noqa: E731
    up: tuple = ({}, {})  # for x and y: a place -> the head of all that are in one straight line with it

    def head(k, p):
        while up[k].setdefault(p, p) != p:
            up[k][p] = p = up[k][up[k][p]]
        return p
    parts = [[(key(a), key(b)) for a, b in zip(w, w[1:]) if key(a) != key(b)] for w in ways]
    flat = lambda a, b: 0 if abs(a[0] - b[0]) < .02 else 1 if abs(a[1] - b[1]) < .02 else None  # noqa: E731
    for some in parts:
        for a, b in some:
            if (k := flat(a, b)) is not None:
                up[k][head(k, a)] = head(k, b)
    at: dict = {}
    walls = []
    for i, ring in enumerate(rings):
        x, y = outline._centre(ring)
        walls.append((x, y, [(a[0] + (b[0] - a[0]) * j / m, a[1] + (b[1] - a[1]) * j / m) for a, b in zip(ring, ring[1:])
                             for m in (max(1, math.ceil(math.dist(a, b) / 3)),) for j in range(m)]))
        a, b, c, d = outline._box(ring)
        for u in range(int(a) // 16, int(c) // 16 + 1):
            for v in range(int(b) // 16, int(d) // 16 + 1):
                at.setdefault((u, v), []).append(i)

    def asks(a, b, half) -> dict:
        """house -> (its side, how far the way has to go from it), to the left and to the right of a piece of a way"""
        far, got = math.dist(a, b), {}
        ux, uy, m, r = (b[0] - a[0]) / far, (b[1] - a[1]) / far, math.ceil(far / 8), half + YIELDS
        near = {i for j in range(m + 1) for x, y in ((a[0] + (b[0] - a[0]) * j / m, a[1] + (b[1] - a[1]) * j / m),)
                for u in range(int(x - r) // 16, int(x + r) // 16 + 1) for v in range(int(y - r) // 16, int(y + r) // 16 + 1) for i in at.get((u, v), ())}
        for i in near:
            x, y, edge = walls[i]
            side = 1 if (y - a[1]) * ux - (x - a[0]) * uy > 0 else -1
            off = min((side * ((q - a[1]) * ux - (p - a[0]) * uy) for p, q in edge if 0 <= (p - a[0]) * ux + (q - a[1]) * uy <= far), default=99)
            if -half < off < half + YIELDS:  # one the way goes right through is no neighbour of it
                got[i] = side, half - off
        return got

    def best(some) -> int:
        """Squares to the side where the houses of the left (-1) and of the right (1) together are freest."""
        return min(range(-YIELDS, YIELDS + 1), key=lambda t: (sum(max(0, need + side * t) for side, need in some) + .3 * abs(t), abs(t)))
    lines: tuple = ({}, {})  # the head of a straight line -> what its houses ask
    loose: dict = {}  # a place on a slanting way -> the moves its pieces want
    for some, half in zip(parts, sides):
        if half is None:
            continue
        want = [asks(a, b, half) for a, b in some]
        for j, (a, b) in enumerate(some):
            far, k = math.dist(a, b), flat(a, b)
            if k is not None:
                sign = (-1 if b[1] > a[1] else 1) if k == 0 else (1 if b[0] > a[0] else -1)  # the left hand as x or y of the map
                line = lines[k].setdefault(head(k, a), {})
                for i, (side, need) in want[j].items():
                    if i not in line or need > line[i][1]:
                        line[i] = side * sign, need
                continue
            all_ = dict(want[j])
            for way in (-1, 1):  # and of the pieces before and after it: a way bends softly
                gone, i = far / 2, j + way
                while 0 <= i < len(some) and gone < 30:
                    for h, q in want[i].items():
                        if h not in all_ or q[1] > all_[h][1]:
                            all_[h] = q
                    gone, i = gone + math.dist(*some[i]), i + way
            t = best(all_.values())
            move = -(b[1] - a[1]) / far * t, (b[0] - a[0]) / far * t
            for p in (a, b):
                loose.setdefault(p, []).append(move)
    moved = ({h: best(q.values()) for h, q in lines[0].items()}, {h: best(q.values()) for h, q in lines[1].items()})
    for some, stays in zip(parts, fixed):
        for p in (p for q in some for p in q) if stays else ():
            loose[p] = [(0, 0)]
            for k in (0, 1):
                moved[k][head(k, p)] = 0

    def to(p) -> tuple:
        out_ = []
        for k in (0, 1):
            h, own = head(k, p), loose.get(p, ((0, 0),))
            out_.append(p[k] + (moved[k][h] if h in moved[k] else sum(q[k] for q in own) / len(own) if len_[k].get(h, 0) < 2 else 0))
        return tuple(out_)
    len_: tuple = ({}, {})
    for p in {p for some in parts for q in some for p in q}:
        for k in (0, 1):
            len_[k][head(k, p)] = len_[k].get(head(k, p), 0) + 1
    for some in parts:  # not into the water
        for a, b in some:
            c, d = to(a), to(b)
            if (c, d) != (a, b) and any(wet(round(x), round(y)) for x, y in _along([c, d])) and not any(wet(round(x), round(y)) for x, y in _along([a, b])):
                for p in (a, b):
                    loose[p] = [(0, 0)]
                    for k in (0, 1):
                        moved[k][head(k, p)] = 0
    return [[to(key(p)) for p in w] for w in ways]


def _make_room(streets: list, homes: list, x0: int, y0: int) -> None:
    """A street is as wide as the houses along it leave it: a lane between old yards has 4 or 5 metres, not the usual 6, and its houses need
    not step back from it. One with so many lanes first loses its pavements, then up to a third of its width."""
    some = []
    for _, q in streets:
        usual = q.pop("usual", None)
        if q["kind"] == "road" and not q.get("bridge") and (q["width"] > 4 or q.get("walk")):
            some.append((q, 4 if usual else max(4, math.ceil(.65 * q["width"]))))
    if not some or not homes:
        return
    at: dict = {}
    for i, (ring, _) in enumerate(homes):
        a, b, c, d = outline._box(ring)
        if (c - a) * (d - b) > 1.1 * _area([ring]):
            a, b, c, d = outline._box(outline._turn(ring)[2])
        for u in range(int(a - 14) // 16, int(c + 14) // 16 + 1):
            for v in range(int(b - 14) // 16, int(d + 14) // 16 + 1):
                at.setdefault((u, v), []).append((i, a, b, c, d))
    for q, least in some:
        gaps, half = {}, q["width"] / 2 + q.get("walk", 0) + 2
        way = _along([(x - x0, y - y0) for x, y in q["points"]])
        for x, y in way[::2]:
            for i, a, b, c, d in at.get((int(x) // 16, int(y) // 16), ()):
                gap = math.hypot(max(a - x, 0, x - c), max(b - y, 0, y - d))
                if gap < gaps.get(i, half):
                    gaps[i] = gap
        crowd = max(1, len(way) / 150)
        while (q.get("walk") or q["width"] > least) and sum(g < q["width"] / 2 + q.get("walk", 0) + 1 for g in gaps.values()) >= crowd:
            if q.get("walk"):
                q["walk"] -= 1
            else:
                q["width"] -= 1


def _roads_on(lines: list, taken: list, n: int, x0: int, y0: int, small: list, rows: dict | None = None) -> None:
    """Mark the squares of the streets that lie on the ground, a street at a time: all at once would not go into the memory.
    rows: {number of a street: its rows, three numbers each}, kept for the second time the same streets are laid."""
    rows = {} if rows is None else rows
    for i, r in enumerate(lines):
        if not i % 50:
            jobs.tell("streets", i, len(lines))
        if r.get("level") or r["kind"] not in ("road", "rail", "parking"):
            continue
        if r["kind"] == "parking":
            (a, b), (c, d) = r["points"]
            some = [v for y in range(b, d + 1) for v in (y, a, c)]
        else:
            some = rows.get(i)
            if some is None:
                some = rows[i] = array("i", [v for q in roads.runs(r["points"], r["width"] + 2 * r.get("walk", 0), r.get("curve", False),
                                                                   r.get("narrow", 0) and r["narrow"] + 2 * r.get("walk", 0)) for v in q])
        # nothing may stand on a railway, and it is no street to go out to; a crossing stays a street
        now = TO_RAIL if r["kind"] == "rail" else TO_SMALL if small[i] else TO_STREET
        for y, a, b in zip(some[::3], some[1::3], some[2::3]):
            a, b = max(a - x0, 0), min(b - x0 + 1, n)
            if a < b and y0 <= y < y0 + n:
                row = taken[y - y0]
                row[a:b] = row[a:b].translate(now)


HELD = 6  # in taken, while a building looks for its place: the ground of a neighbour that is still to come
TO_RAIL, TO_SMALL, TO_STREET = (bytes(f(v) for v in range(256)) for f in (lambda v: v if v in (1, 4) else 5, lambda v: 1 if v == 1 else 4, lambda v: 1))  # what a square becomes


def _along(pts: list) -> list[tuple[int, int]]:
    out = []
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        k = max(math.ceil(max(abs(ax - bx), abs(ay - by))), 1)
        out += [(round(ax + (bx - ax) * i / k), round(ay + (by - ay) * i / k)) for i in range(k + 1)]
    return out


def _stalls(ring: list, taken: list, n: int, x0: int, y0: int, built: list = ()) -> list[dict]:
    """Rows of places for cars in a car park whose sides go along the axes; not where a house will stand."""
    a, b, c, d = (round(v) for v in (min(p[0] for p in ring), min(p[1] for p in ring), max(p[0] for p in ring), max(p[1] for p in ring)))
    a, b, c, d = max(a, 1), max(b, 1), min(c, n - 2), min(d, n - 2)
    if (c - a) * (d - b) > 1.45 * _area([ring]) or min(c - a, d - b) < 6:
        return []
    wide, out = c - a >= d - b, []
    across, along = (d - b, c - a) if wide else (c - a, d - b)
    for k, start in enumerate(range(0, across - 4, 11)):  # a row of places, then room to drive
        for u in range(0, along - 5, 24):
            e = min(u + 24, along) - 1
            q = [a + u, b + start, a + e, b + start + 4] if wide else [a + start, b + u, a + start + 4, b + e]
            if e - u < 5 or any(taken[y][x] for x in range(q[0], q[2] + 1) for y in range(q[1], q[3] + 1)) \
                    or built and any(any(built[y][q[0] - 1:q[2] + 2]) for y in range(q[1] - 1, q[3] + 2)):
                continue
            out.append(roads.make({"kind": "parking", "surface": "asphalt_light", "dir": "NW"[not wide], "group": "map",
                                   "points": [[q[0] + x0, q[1] + y0], [q[2] + x0, q[3] + y0]]}))
            for y in range(q[1], q[3] + 1):
                for x in range(q[0], q[2] + 1):
                    taken[y][x] = 1
    return out


def _use(t: dict) -> str | None:
    if t.get("shop") and t["shop"] != "vacant" or t.get("craft"):
        return "shop"
    if t.get("amenity") in USE_OF:
        return USE_OF[t["amenity"]]
    if t.get("healthcare"):
        return "medical"
    if t.get("office"):
        return "office"
    return "industry" if t.get("man_made") == "works" else "flats" if t.get("tourism") in ("hotel", "hostel", "motel") else None


def _inside(p, ring) -> bool:
    x, y, hit = p[0], p[1], False
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            hit = not hit
    return hit


def _kind(ring: list, t: dict, area: float, use_at: list, belts: list) -> str:
    own = _use(t) or KIND_OF.get(t["building"])
    if t["building"] == "residential" and area < 260:
        own = "home"
    if own == "home" and area > 100 and any(use == "education" and _inside(p, ring) for p, use, _ in use_at):
        return "education"  # a kindergarten in what was a house
    if own in ("home", "shed", "farm", "industry", "education", "medical"):
        return own
    x0, x1, y0, y1 = min(p[0] for p in ring), max(p[0] for p in ring), min(p[1] for p in ring), max(p[1] for p in ring)
    for p, use, _ in use_at:
        if x0 <= p[0] <= x1 and y0 <= p[1] <= y1 and _inside(p, ring):
            if use != "medical" or area > 200:  # a chemist's is a shop
                return use
            return "shop"
    if own:
        return own
    mid = ((x0 + x1) / 2, (y0 + y1) / 2)
    for rings, box, q in belts:
        if box[0] <= mid[0] <= box[2] and box[1] <= mid[1] <= box[3]:
            if any(_inside(mid, g) for g in rings):
                k = {"industrial": "industry", "retail": "shop", "commercial": "office", "farmyard": "farm"}.get(q.get("landuse")) or USE_OF[q["amenity"]]
                return "shed" if area < 35 else k
    levels = int(t["building:levels"]) if re.fullmatch(r"\d{1,2}", t.get("building:levels", "")) else 0
    if levels < 4 and area > 420 and t["building"] != "yes":  # a grandstand, a pavilion: not a word about homes
        return "services"
    return "shed" if area < 35 else "flats" if levels > 3 or area > 420 else "home"


SIGHTS = {"name", "amenity", "leisure", "attraction", "historic", "castle_type", "sport", "tourism", "disused:amenity", "man_made", "religion"}
FRONT = "worlded:front"  # the side of its entrance a person has chosen
WHOSE = "worlded:id"  # which building of the data a house stands for: _tally counts them
PIECE = "worlded:piece"  # a tag of our own: not the first piece of a bent building
GUESS = "worlded:floors"  # floors of a block nobody has counted, from the blocks round it
YARD = "worlded:yard"  # the building goes all round a yard
RING = "worlded:ring"  # the outline of a block of flats or a big hall as the map has it
WORK = "worlded:works"  # seen by the satellites: "yes" a building where nobody lives, "no" one with homes
STALLS = "worlded:stalls"  # it stands on the ground of a market: people trade in it, whatever it is called
BOOTHS = "worlded:booths"  # a trading row: the booths of the market it is made of, [(which building of the data, its outline)], and what they sell
TRUE = "worlded:true"  # the outlines as the map has them: the ground a building leaves to its neighbours
AT_HOME = 2.6  # squares: a building that loses a strip to a street or a neighbour gets smaller, its middle goes no further than this
LONG = 40  # squares: a plain building longer than this and really slanting, whose ends leave its place when it is turned straight, is built in steps
SLANT = 12  # degrees
AGAIN = 2  # times the houses that are aside are placed anew
TRADE = {"yes", "retail", "commercial", "kiosk", "shop", "supermarket", "garage", "garages", "shed", "hut", "container"}
MARKET = {"retail", "kiosk", "shop", "supermarket", "commercial"}  # a tiny one of these wall to wall with others is a booth of a market
GOODS = 6  # kinds of shops in one row of a market at the most
SCRAP = 2  # squares: the least side of a house
TOWER = 32  # squares: the longest side of a block of flats with one stairwell or two


def _traders(homes: list, belts: list, scale: float) -> list:
    """The low buildings on the ground of a market, which the map calls garages or only buildings, as shops with the tag STALLS."""
    grounds = [(rings, outline._box([p for g in rings for p in g])) for rings, _, q in belts if q.get("amenity") == "marketplace" and 200 < _area(rings) * scale * scale < 300000]
    out = []
    for ring, t in homes:
        if grounds and t["building"] in TRADE and not any(t.get(k) for k in ("healthcare", "office", "craft", "leisure", "tourism", "man_made", "religion", "historic")) \
                and t.get("amenity", "marketplace") == "marketplace" and not re.fullmatch(r"[3-9]|\d\d+", t.get("building:levels", "")) and needs.of(t) not in needs.HEAVY:
            mid = outline._centre(ring)
            if any(b[0] <= mid[0] <= b[2] and b[1] <= mid[1] <= b[3] and any(_inside(mid, g) for g in rings) for rings, b in grounds):
                t = {**t, "building": "retail", STALLS: "yes"}
        out.append((ring, t))
    return out


def _market(homes: list, scale: float) -> list:
    """The booths of a market that stand wall to wall as trading rows a person can walk through (outline.market)."""
    some = [i for i, (r, t) in enumerate(homes) if len(r) > 3 and t["building"] in MARKET
            and _area([r]) * scale * scale <= (75 if STALLS in t and t.get("building:levels", "1") == "1" else outline.STALL)]
    rows, gone = [], set()
    for ring, which in outline.market([homes[i][0] for i in some]):
        which = [some[i] for i in which]
        gone |= set(which)
        sold = [q for q, _ in collections.Counter(needs.of(homes[i][1]) for i in which).most_common() if q and q not in needs.HEAVY][:3]
        rows.append((ring, {"building": "retail", "building:levels": "1", BOOTHS: ([(homes[i][1].get(WHOSE), homes[i][0]) for i in which], sold)}))
    return [q for i, q in enumerate(homes) if i not in gone] + rows


def _works(homes: list, pic, step: int, scale: float, notes: list) -> list:
    """Is a big building nobody has named one where people live? The satellites of the European Commission tell in most towns, but not in the old
    crowded ones, so they are asked first about the buildings of this place that are known; -> the homes, those told with the tag WORK."""
    from PIL import Image, ImageDraw, ImageStat

    def busy(ring) -> bool:
        pts = [(x / step, y / step) for x, y in ring]
        a, b = (math.floor(min(p[i] for p in pts)) for i in (0, 1))
        c, d = (math.ceil(max(p[i] for p in pts)) + 1 for i in (0, 1))
        m = Image.new("1", (c - a, d - b), 0)
        ImageDraw.Draw(m).polygon([(x - a, y - b) for x, y in pts], fill=1, outline=1)
        return ImageStat.Stat(pic.crop((a, b, c, d)), m).mean[0] > 5
    known = [(kind in ("home", "flats"), busy(ring)) for ring, t in homes if (kind := KIND_OF.get(t["building"])) and kind not in ("shed", "farm")
             and _area([ring]) * scale * scale >= 420]
    if len(known) >= 12:
        right, live = sum(a != b for a, b in known) / len(known), sum(a for a, _ in known) / len(known)
        if right < max(.75, live + .05, 1 - live + .05):
            return homes
    out, told = [], 0
    for ring, t in homes:
        if t["building"] == "yes" and "building:levels" not in t and not _use(t) and _area([ring]) * scale * scale >= 200:
            t, told = {**t, WORK: "yes" if busy(ring) else "no"}, told + 1
        out.append((ring, t))
    if told:
        notes.append(f"Призначення великих будинків без підпису звірено із супутником: {told}")
    return out


def _storeys(homes: list, scale: float, facts: dict | None = None, all_: bool = True) -> None:
    """Floors of the blocks of flats nobody has counted: as in the counted ones near by and of the same years (those of the seventies have
    five, those of the nineties nine). Measured by whole buildings, before they are cut into pieces."""
    seen = {} if facts is None else facts.setdefault("guess", {})
    known: dict = {}
    ask, whole = [], {}
    for ring, t in homes:  # a building of several parts is as high in all of them
        whole[t.get(WHOSE, id(t))] = whole.get(t.get(WHOSE, id(t)), 0) + _area([ring]) * scale * scale
    parts: dict = {}
    for i, (ring, t) in enumerate(homes):
        if t["building"] not in BUILDING["flats"] or t["building"] == "hotel":
            continue
        year = re.search(r"\d{4}", t.get("start_date", ""))
        x, y = (sum(p[k] for p in ring) / len(ring) * scale for k in (0, 1))
        n = int(t["building:levels"]) if re.fullmatch(r"\d{1,2}", t.get("building:levels", "")) else 0
        q = x, y, int(year[0]) if year else 0, n
        if n:
            known.setdefault((int(x) // 1000, int(y) // 1000), []).append(q)
        elif whole[v := t.get(WHOSE, id(t))] > (150 if t["building"] in ("apartments", "dormitory") else 260):
            if v not in parts:
                ask.append((v, q))
            parts.setdefault(v, []).append(i)
    every = [q for v in known.values() for q in v]
    usual = sorted(q[3] for q in every)[len(every) // 2] if every else 0
    for v, (x, y, year, _) in ask:
        close = [q for a in (-1, 0, 1) for b in (-1, 0, 1) for q in known.get((int(x) // 1000 + a, int(y) // 1000 + b), ())]
        like = [(math.dist((x, y), q[:2]) / 200 + abs(year - q[2]) / 5, q[3]) for q in close if year and q[2]]
        if len(like) < 5:
            like = [(e, q[3]) for q in close if (e := math.dist((x, y), q[:2])) < 400]
        some = sorted(n for _, n in sorted(like)[:5])
        n = some[len(some) // 2] if len(some) > 2 else usual
        if all_ and n:
            seen[v] = n
        n = n if all_ else seen.get(v, n)
        for i in parts[v] if n else ():
            homes[i] = homes[i][0], {**homes[i][1], GUESS: str(n)}


def _outside(m: dict, taken: list, n: int) -> None:
    """Nothing is put into the cells a town of a shape does not have: only a half of it would be there."""
    for j, row in enumerate(m.get("shape") or []):
        for i in (i for i, v in enumerate(row) if v != "1"):
            for y in range(j * C, min((j + 1) * C, n)):
                taken[y][i * C:(i + 1) * C] = [v or 3 for v in taken[y][i * C:(i + 1) * C]]


def _mid(box: tuple) -> tuple[float, float]:
    return box[0] + box[2] / 2, box[1] + box[3] / 2


def _beside(homes: list, use_at: list, far: int = 8) -> list:
    """The point of a kindergarten or a doctor is often put at the door, not in the building: it goes to the middle of the nearest one."""
    points = [q for q in use_at if q[1] in ("education", "medical")]
    boxes = [(min(p[0] for p in r), min(p[1] for p in r), max(p[0] for p in r), max(p[1] for p in r), r, t) for r, t in homes] if points else []
    moved = {}
    for q in points:
        x, y = q[0]
        near = [(max(0, a - x, x - c) + max(0, b - y, y - d), (a + c) / 2, (b + d) / 2, r, t) for a, b, c, d, r, t in boxes
                if a - far <= x <= c + far and b - far <= y <= d + far]
        if any(_inside(q[0], v[3]) for v in near):
            continue
        fit = [v for v in near if not _use(v[4]) and v[4]["building"] not in NOT_BUILT | {"garage", "garages", "shed"} and _area([v[3]]) > 60 and _inside(v[1:3], v[3])]
        if fit:
            moved[id(q)] = (min(fit, key=lambda v: v[0])[1:3], *q[1:])
    return [moved.get(id(q), q) for q in use_at]


def _grounds(homes: list, belts: list, use_at: list) -> list:
    """The grounds of a police station, a hospital or a petrol station are often marked, and its building is just a building: the largest
    one there is it. [(point in it, use, need)]"""
    lands = [(rings, need, t) for rings, _, t in belts if (need := needs.of(t)) in needs.MAIN]
    if not lands:
        return []
    mids = [((min(p[0] for p in r) + max(p[0] for p in r)) / 2, (min(p[1] for p in r) + max(p[1] for p in r)) / 2) for r, _ in homes]
    out = []
    for rings, need, t in lands:
        ring = max(rings, key=lambda g: _area([g]))
        x0, x1, y0, y1 = min(p[0] for p in ring), max(p[0] for p in ring), min(p[1] for p in ring), max(p[1] for p in ring)
        here = [i for i, p in enumerate(mids) if x0 <= p[0] <= x1 and y0 <= p[1] <= y1 and _inside(p, ring)]
        if any(needs.of(homes[i][1]) == need for i in here) or any(q[2] == need and x0 <= q[0][0] <= x1 and y0 <= q[0][1] <= y1 and _inside(q[0], ring) for q in use_at):
            continue
        fit = [i for i in here if homes[i][1]["building"] not in NOT_BUILT | {"garage", "garages", "shed"} and not needs.of(homes[i][1]) and _inside(mids[i], homes[i][0])]
        big = max(fit, key=lambda i: _area([homes[i][0]]), default=None)
        out.append((mids[big] if big is not None else ((x0 + x1) / 2, (y0 + y1) / 2), _use(t) or "services", need))
    return out


def _houses(out: dict, homes: list, use_at: list, belts: list, taken: list, m: dict, scale: float, x0: int, y0: int) -> None:
    """Houses of the game in place of the real buildings, the big ones first."""
    n, rnd, luck, pools, plans_ = m["size"], Dice(m["seed"]), Dice(m["seed"] + 1), {}, {}
    want, homely, spare, have = [], 0, [], []
    level = lambda t: int(t["building:levels"]) if re.fullmatch(r"\d{1,2}", t.get("building:levels", "")) else 0  # noqa: E731
    known = sorted(level(t) for _, t in homes if level(t) and (t["building"] in BUILDING["flats"] or level(t) > 3))
    usual = known[len(known) // 2] if known else 3  # floors of a block of flats nobody has counted
    blocks = [t for _, t in homes if t["building"] in BUILDING["flats"]]
    # is a big building nobody has said anything about a plain one (a workshop, a hall, a barn in a village) or a block of flats?
    village = len(blocks) < 5 and len(homes) < 3000
    said = [level(t) > 3 for r, t in homes if t["building"] == "yes" and level(t) and _area([r]) * scale * scale > 420]
    if len(said) >= 10:  # what the big ones are of which somebody has written the floors down
        plain = sum(said) < .5 * len(said)
    else:  # where the blocks are marked as blocks, the rest are none
        plain = village or len(blocks) >= 5
    seen = out.get("facts", {})
    if out.get("whole", True):
        seen |= {"usual": usual, "village": village, "plain": plain}
    else:
        usual, village, plain = seen.get("usual", usual), seen.get("village", village), seen.get("plain", plain)
    homes = _traders(homes, belts, scale)
    use_at = _beside(homes, use_at) + _grounds(homes, belts, use_at)
    done: set = set()
    at: dict = {}  # what lies near: a city has thousands of both
    for i, q in enumerate(use_at):
        at.setdefault((int(q[0][0]) // 64, int(q[0][1]) // 64), []).append((i, q))
    parks = [(rings, (min(p[0] for p in rings[0]), min(p[1] for p in rings[0]), max(p[0] for p in rings[0]), max(p[1] for p in rings[0])))
             for rings, _, q in belts if q.get("leisure") in ("park", "garden", "nature_reserve") and _area(rings) * scale * scale > 3000]
    belts = [(rings, (min(p[0] for g in rings for p in g), min(p[1] for g in rings for p in g), max(p[0] for g in rings for p in g), max(p[1] for g in rings for p in g)), q)
             for rings, _, q in belts if q.get("landuse") in ("industrial", "retail", "commercial", "farmyard") or q.get("amenity") in ("school", "hospital")]
    exact = m["real"].get("form", "game") == "map"
    homes = list(homes)
    _storeys(homes, scale, out.setdefault("facts", {}), out.get("whole", True))
    if exact:
        homes = _market(homes, scale)
    if exact:  # only its first piece has the shop, the school or the name of a bent building
        homes = [(r, t if not i else {**t, PIECE: "yes"}) for ring, t in homes for i, r in enumerate(sorted(outline.pieces(ring), key=lambda r: -_area([r])))]
    straight = outline.together([r for r, _ in homes], lambda x, y: 0 <= x < n and 0 <= y < n and not taken[y][x]) if exact else []
    for nth, (ring, t) in enumerate(homes):
        if not nth % 500:
            jobs.tell("shapes", nth, len(homes))
        a, b, c, d = min(p[0] for p in ring), min(p[1] for p in ring), max(p[0] for p in ring), max(p[1] for p in ring)
        if a < 6 or b < 6 or c > n - 7 or d > n - 7 or t["building"] in NOT_BUILT and t.get("amenity") != "fuel":
            continue
        near = [q for _, q in sorted((v for i in range(int(a) // 64, int(c) // 64 + 1) for j in range(int(b) // 64, int(d) // 64 + 1) for v in at.get((i, j), ())), key=lambda v: v[0])]
        inside = [q for q in near if a <= q[0][0] <= c and b <= q[0][1] <= d and _inside(q[0], ring)]
        serve = sorted(dict.fromkeys([q for q in (needs.of(t) if PIECE not in t else "", *(q[2] for q in inside)) if q]), key=lambda q: q not in needs.MAIN)
        spots = {q[2]: q[0] for q in inside}
        done |= {id(q) for q in inside}
        area = _area([ring])
        w, h = c - a, d - b
        t = {**t, TRUE: [ring]}
        shape, (booths, sold) = None, t.pop(BOOTHS, ((), ()))
        trade = bool(booths) or STALLS in t
        serve = sorted(dict.fromkeys([*serve, *sold]), key=lambda q: q not in needs.MAIN)[:GOODS] if trade else serve
        if exact:
            mx, my, w, h, shape = outline.fit(straight[nth], .2 if YARD in t else .4)
            a, b = mx - w / 2, my - h / 2
            if booths:  # each of them where it is in the row
                lie, old = outline._turn(ring)[1], outline._centre(ring)
                t[WHOSE] = [(v, (x + mx - old[0], y + my - old[1], u - x, v_ - y)) for v, r in booths if v for x, y, u, v_ in [outline._box(outline._turned(r, lie, old))]]
        elif w * h > 1.15 * area:  # a turned or bent building: a box of the same shape and of its own area
            k = max(.55, math.sqrt(area / (w * h)))
            a, b, w, h = a + w * (1 - k) / 2, b + h * (1 - k) / 2, w * k, h * k
        kind = _kind(ring, t, area * scale * scale, near, belts)
        fl = level(t)
        if fl > 2 and t["building"] in ("yes", "apartments", "residential", "dormitory") and not _use(t):
            kind = "flats"  # a shop on the ground floor does not make a block of flats a shop
        if t["building"] == "yes" and not fl and kind in ("flats", "home"):  # nobody has said what it is
            mid = (sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring))
            park = any(x <= mid[0] <= X and y <= mid[1] <= Y and any(_inside(mid, g) for g in rings) for rings, (x, y, X, Y) in parks)
            if park and (kind == "flats" or "addr:housenumber" not in t):  # a stage, a cafe, a pavilion: nobody lives in a park
                kind = "shed" if area * scale * scale < 60 else "services"
            elif kind == "flats" and (SIGHTS & set(t) or min(w, h) * scale > 24):  # a club, a castle, a hall
                kind = "services"
            elif (kind == "flats" or t.get(WORK) == "yes") and "addr:housenumber" not in t:
                kind = "farm" if village else "industry"
            elif kind == "flats" and t.get(WORK) == "no" and not village:
                pass  # it has an address and people live there
            elif kind == "flats" and plain:
                kind = "services"
        if t["building"] in ("apartments", "dormitory") and not _use(t):
            kind = "flats"
        if kind == "flats" and not fl and (GUESS in t or area * scale * scale > 260):
            fl = int(t.get(GUESS, usual))
        if trade:
            kind, fl = "shop", fl or 1
        own = kind in OWN and fl > 2 and min(w, h) > 6.5 and max(w, h) > 9
        longest = 70 if kind == "flats" or not exact and own else plangen.BIG if exact and kind != "home" else 26 if exact else {"home": 17, "flats": 30, "shed": 12}.get(kind, 45)
        k = max(1, round(max(w, h) / longest)) if max(w, h) > 1.4 * longest else 1  # a terrace: several houses in a row
        luck.at(a, b)
        rich = wealth(t, kind, fl, luck) if m["real"].get("wealth", True) else ""
        if trade and m["real"].get("supply", True):  # a market sells everything by turns
            many = max(1, min(GOODS, int(max(w, h)) // (plangen.STALL if min(w, h) < 5.5 else 10)))
            for _ in range(40):
                if len(serve) < many and (more := needs.usual(luck)) not in serve:
                    serve.append(more)
        elif kind == "shop" and not serve:
            serve = [needs.usual(luck)] if PIECE not in t and (t.get("shop") or t["building"] in BUILDING["shop"]) and m["real"].get("supply", True) else []
        if kind == "flats" and fl > 2:
            serve = [q for q in serve if q not in needs.HEAVY]
            homely += round(w * h * fl * scale * scale / 90)
        homely += k if kind == "home" else 0
        have += serve
        parts = _slices((a, b, w, h), shape, k) if k > 1 else [((a, b, w, h), shape)]
        rings = [[]] * len(parts)
        if exact and (kind == "flats" and fl > 2 or kind != "home" and area > 300 and not HALLS & set(serve)):
            rings = [ring] if len(parts) == 1 else outline.lengths(ring, k) if len(parts) == k else rings
        mine: dict = {}  # each in the part of a long building where it really is
        for q in serve:
            p = spots.get(q)
            mine.setdefault(min(range(len(parts)), key=lambda i: math.dist(p, _mid(parts[i][0]))) if p else 0, []).append(q)
        for i, (part, form) in enumerate(parts):
            want.append([part[2] * part[3], kind, fl, rich, part, mine.get(i, []), form, {**t, RING: rings[i]} if rings[i] else t])
            if not mine.get(i) and (kind in ("home", "shop", "office") and fl < 3) and t["building"] in ("yes", "retail", "commercial") and 60 <= w * h / k * scale * scale <= 500:
                spare.append(want[-1])
    # a shop of the data with no building round it: the nearest plain house is it
    lone = [q for q in use_at if id(q) not in done and q[2]]
    room: dict = {}
    for i, q in enumerate(spare):
        room.setdefault((int(q[4][0] + q[4][2] / 2) // 32, int(q[4][1] + q[4][3] / 2) // 32), []).append((i, q))
    gone: set = set()
    for p, _, need in sorted(lone, key=lambda q: q[2] not in needs.MAIN):  # a post office has the first choice, then the shops
        close = [q for i, q in sorted((v for i in (-1, 0, 1) for j in (-1, 0, 1) for v in room.get((int(p[0]) // 32 + i, int(p[1]) // 32 + j), ())), key=lambda v: v[0]) if id(q) not in gone]
        near = min(close, key=lambda q: math.dist(p, (q[4][0] + q[4][2] / 2, q[4][1] + q[4][3] / 2)), default=None)
        if near and math.dist(p, _mid(near[4])) < 30:
            near[1], near[5] = "shop", [need]
            gone.add(id(near))
            have.append(need)
        elif need in ("fuel", "police", "fire") and exact and 12 < p[0] < n - 12 and 12 < p[1] < n - 12:  # nobody has drawn its building: a small one of its own
            want.append([108, "shop", 1, "", (p[0] - 6, p[1] - 4.5, 12, 9), [need], None, {"building": "yes"}])
            have.append(need)
        elif need in needs.MAIN and need not in needs.HEAVY:  # a post office beside a shop: it has a room in the same house
            gap = lambda b: max(0, b[0] - p[0], p[0] - b[0] - b[2]) + max(0, b[1] - p[1], p[1] - b[1] - b[3])  # noqa: E731
            host = min((q for q in want if q[1] in ("shop", "food", "office", "services") and len(q[5]) < 3 and need not in q[5] and q[4][2] * q[4][3] > 80),
                       key=lambda q: gap(q[4]), default=None)
            if host and gap(host[4]) < 16:
                host[5] = [need, *host[5]]
                have.append(need)
    spare = [q for q in spare if id(q) not in gone]
    added = []
    piece, many = {}, Counter()  # a long building is several houses, and each of them sells its own
    for q in want:
        w = str(q[7].get(WHOSE))
        piece[id(q)] = f"{w}/{many[w]}"
        many[w] += 1
    if not out.get("whole", True):  # a part of a town: its extra shops are where the whole town has them
        for q in spare:
            if need := seen.get("shops", {}).get(piece[id(q)]):
                q[1], q[3], q[5] = "shop", "", [need]
    elif m["real"].get("supply", True) and spare:
        heart = [q[0] for q in use_at] or [(q[4][0], q[4][1]) for q in want]
        mx, my = (sorted(q[i] for q in heart)[len(heart) // 2] for i in (0, 1))
        spare.sort(key=lambda q: (q[1] == "home", math.hypot(q[4][0] - mx, q[4][1] - my) * luck.at(*q[4][:2]).uniform(.4, 1.6)))
        for need, q in zip(needs.missing(have, homely), spare[:max(1, len(want) // 8)]):
            q[1], q[3], q[5] = "shop", "", [need]
            added.append(need)
            seen.setdefault("shops", {})[piece[id(q)]] = need
    want = _rows(want)
    if added:
        out["notes"].append("Щоб у місті було що шукати, додано: " + ", ".join(f"{needs.NEEDS[q]['uk']} {added.count(q)}" for q in dict.fromkeys(added)))
    # places with loot of their own and blocks of flats first, then the biggest: a row of garages gives way to a home of a hundred families
    want.sort(key=lambda q: (0 if q[5] or q[1] == "flats" and q[2] > 3 else 2 if q[1] == "shed" else 1, -q[0]))
    if len(want) > (top := _most(HOUSES_MAX, n)):
        out["notes"].append(f"Будинків забагато для одного разу: поставлено {top} найбільших")
    at, grounds = {}, {}  # the buildings by place, and the ground in the middle of each
    for i, q in enumerate(want[:top] if exact else ()):
        x, y, w, h = q[4]
        for u in range(int(x) // 32, int(x + w) // 32 + 1):
            for v in range(int(y) // 32, int(y + h) // 32 + 1):
                at.setdefault((u, v), []).append(i)

    def later(i: int) -> list:
        """The ground of the neighbours of a building that are still to come."""
        x, y, w, h = want[i][4]
        rows = []
        for j in sorted({j for u in range(int(x - 6) // 32, int(x + w + 6) // 32 + 1) for v in range(int(y - 6) // 32, int(y + h + 6) // 32 + 1) for j in at.get((u, v), ()) if j > i}):
            a, b, c, d = want[j][4]
            if a < x + w + 6 and x < a + c + 6 and b < y + h + 6 and y < b + d + 6:
                if j not in grounds:
                    grounds[j] = [r for ring in want[j][7].get(TRUE, ()) for r in _ground(ring, want[j][4])]
                rows += grounds[j]
        return rows
    was, whose, need = "", None, []
    own = newmap.own_cells({"new_map": m}) if m.get("shape") else None
    if own is not None:  # a house may stand over the edge of a cell, but not over the edge of the town: the cell beyond is not its
        for cy in range(n // C):
            for cx in range(n // C):
                if (cx + x0 // C, cy + y0 // C) in own:
                    continue
                a, b = max(0, cx * C - 2), min(n, (cx + 1) * C + 2)
                for y in range(max(0, cy * C - 2), min(n, (cy + 1) * C + 2)):
                    taken[y][a:b] = b"\2" * (b - a)

    def ours(h: dict) -> bool:
        """Inside the border of the town: what lies beyond it is not on the map."""
        return own is None or (h["bbox"][0] // C, h["bbox"][1] // C) in own

    def note(mine: list) -> None:
        """What a building has given: whose it is, how rich, and what it sells, if it stands at all."""
        for h in mine:
            h["wealth"] = was
            if whose:
                x, y, w, h_ = h["bbox"]
                h["of"] = [v for v, b in whose if b[0] - 4 < x - x0 + w and x - x0 < b[0] + b[2] + 4 and b[1] - 4 < y - y0 + h_ and y - y0 < b[1] + b[3] + 4] \
                    if isinstance(whose, list) else whose
        for v in {v for h in mine if ours(h) for v in (h.get("need") or (need[0] if need else "")).split("+") if v}:
            out["needs"][v] = out["needs"].get(v, 0) + 1
            if v == "fuel":  # the first house of the station gets the pumps
                x, y, w, h_ = next((h for h in mine if ours(h) and "fuel" in (h.get("need") or "")),
                                     next(h for h in mine if ours(h)))["bbox"]
                out.setdefault("stations", []).append((x - x0, y - y0, w, h_))

    out["mids"] = [(q[4][0] + q[4][2] / 2, q[4][1] + q[4][3] / 2) for q in want]
    lists = [out[q] for q in LISTS]
    base, clear, given, settled = [len(q) for q in lists], [zlib.compress(row, 1) for row in taken] if exact else [], [], False  # clear: the ground without houses

    def spot(i: int) -> tuple | None:
        """The box and the outline a building gets, None when it is too small for a house."""
        _, _, _, _, box, serve, shape, _ = want[i]
        if serve:  # a kiosk of 3 x 3 has room for a fridge and a shelf, a police station needs more
            (x, y, w, h), (a, b) = box, (3, 3) if exact and not (needs.HEAVY | {"police", "theatre", "gym", "library"}) & set(serve) else (9, 8)
            box = (x - max(0, a - w) / 2, y - max(0, b - h) / 2, max(a, w), max(b, h))
            shape = shape if box[2:] == (w, h) else None
        if exact and min(box[2:]) < SCRAP:  # a booth, a transformer: the smallest house there is
            x, y, w, h = box
            box, shape = (x - max(0, SCRAP - w) / 2, y - max(0, SCRAP - h) / 2, max(SCRAP, w), max(SCRAP, h)), None
        elif not exact and min(box[2:]) < 3 and min(box[2:]) > 1.7 and box[2] * box[3] > 6:
            box = (*box[:2], max(3, box[2]), max(3, box[3]))
        if min(box[2:]) < (SCRAP if exact else 2.5):
            return None
        return box, shape

    def place(i: int) -> None:
        """Finds a place for a building, if there is one."""
        if not (here := spot(i)):
            return
        _, kind, fl, _, old, serve, _, t = want[i]
        (box, shape), tag = here, t["building"]
        rnd.at(*old[:2])
        if exact and _stand(out, pools, plans_, kind, fl, box, shape, serve, t.get(RING), tag, taken, n, x0, y0, rnd, [] if settled else later(i)):
            return
        if exact and kind == "flats" and tag != "garages":
            _narrow(out, plans_, fl, box, shape, serve, taken, n, x0, y0, rnd)
        if exact and (kind == "flats" or tag == "garages"):  # no room for even a small part of it
            return
        if fl > 2 and (kind in OWN or serve) and not HALLS & set(serve[:1]):
            if _own(out, plans_, "+".join([kind if kind in OWN else "shop", *serve]), fl, box, taken, n, x0, y0):
                return
        if serve:
            got = None
            if len(serve) == 1 or max(box[2:]) < 14:
                use = serve[0]
                if use not in pools:
                    pools[use] = [{**q, "used": Used()} for v in district._pool([(1, (use,), None, 30, 3000)], [1, 8], rnd.of(use), want=40, suits=needs.suits(use)).values() for q in v]
                got = _best(pools[use], fl, box, taken, n, rnd)
            if not got and _own(out, plans_, kind if kind in ("medical", "education") else "+".join(["shop", *serve]), 1, box, taken, n, x0, y0):
                return
            if got:
                _settle(out, got, taken, x0, y0, serve[0])
                return
        if kind not in pools:
            pools[kind] = [{**q, "used": Used()} for v in district._pool(POOLS[kind], [1, 8], rnd.of(kind), want=40).values() for q in v]
        got = _best(pools[kind], fl, box, taken, n, rnd)
        if not got and kind not in ("home", "shed"):  # nothing so big: a smaller house of any use is better than a bare field
            pools.setdefault("home", [{**q, "used": Used()} for v in district._pool(POOLS["home"], [1, 8], rnd.of("home"), want=40).values() for q in v])
            got = _best(pools["home"], fl, box, taken, n, rnd) if box[2] * box[3] < 500 else None
        if not got:
            if kind in OWN:
                _own(out, plans_, kind, fl or 1, box, taken, n, x0, y0)
            return
        _settle(out, got, taken, x0, y0)

    def boxed(h: dict, box: tuple) -> None:
        """Such a house as this one, but in just this box."""
        rnd.at(*box[:2])
        kind, paths = "flats" if h["own"][0].split("+")[0] in ("flats", OWN["flats"]) else h["type"], _paths_under(box, None, taken, n)
        for x, y in paths:
            taken[y][x] = 0
        if kind == "flats" and h["own"][0].startswith("flats") and h["floors"] > 1:  # its balconies take a row
            box = (*box[:2], box[2], box[3] - 1) if box[2] >= box[3] else (*box[:2], box[2] - 1, box[3])
        _own(out, plans_, "+".join([kind, *filter(None, h.get("need", "").split("+"))]), h["floors"], box, taken, n, x0, y0, None, rnd, False, 0)
        for x, y in paths:
            taken[y][x] = taken[y][x] or 4

    def formed(h: dict, box: tuple, shape: frozenset) -> None:
        """One house of just this outline; where the wings are too narrow for flats, rooms of another kind as high."""
        rnd.at(*box[:2])
        kind, paths = h["type"], _paths_under(box, shape, taken, n)
        for x, y in paths:
            taken[y][x] = 0
        for what in dict.fromkeys((kind, "home" if h["floors"] < 4 else "office")) if kind != "flats" else ("home" if h["floors"] < 4 else "office",):
            if _own(out, plans_, "+".join([what, *filter(None, h.get("need", "").split("+"))]), h["floors"], box, taken, n, x0, y0, shape, rnd, False, 0):
                break
        for x, y in paths:
            taken[y][x] = taken[y][x] or 4

    def small(i: int) -> None:
        """A smaller house as near as there is room for it. Only one that serves nothing may become a shed, and one that is drawn
        twice on the map stands already."""
        _, kind, fl, _, _, serve, _, t = want[i]
        (x, y, w, h), _ = spot(i)
        mid = outline._centre(t[TRUE][0]) if t.get(TRUE) else (x + w / 2, y + h / 2)
        if w * h >= 1000 or any(j != i and given[j][0] and math.dist(mid, (q[4][0] + q[4][2] / 2, q[4][1] + q[4][3] / 2)) < max(q[4][2:]) and any(_inside(mid, r) for r in q[7].get(TRUE, ()))
                                for j, q in enumerate(want[:len(given)])):
            return
        kind = "boxes" if t["building"] == "garages" else "home" if kind == "flats" else kind if kind in OWN else "shop"
        lo = SCRAP if not serve else 6 if (needs.HEAVY | {"police", "theatre", "gym", "library"}) & set(serve) else 3
        for what in ("+".join([kind, *serve]), *(() if serve else ("shed", ))):
            for less in (1, .85, .7, .55, .4):
                a, b = max(lo, w * less), max(lo, h * less)
                if _own(out, plans_, what, min(fl, 2) or 1, (x + (w - a) / 2, y + (h - b) / 2, a, b), taken, n, x0, y0, None, rnd, False, 12):
                    return

    for i in range(min(top, len(want))):
        if not i % 200:
            jobs.tell("houses", i, min(top, len(want)))
            _draw_soon(plans_)
        was = [len(q) for q in lists]
        place(i)
        given.append([q[k:] for q, k in zip(lists, was)])
    if exact:
        settled = True
        _again(out, plans_, given, [spot(i) for i in range(len(given))], place, small, clear, taken, n, x0, y0, frozenset(i for i, q in enumerate(want) if q[5]), boxed, formed)
        for k, q in enumerate(lists):
            q[base[k]:] = [v for g in given for v in g[k]]
    _draw_soon(plans_)
    paint = Dice(m["seed"] * 29 + 1)
    for i, (mine, _, _) in enumerate(given):
        was, whose, need = want[i][3], want[i][7].get(WHOSE), want[i][5]
        note(mine)
        facade.dress(mine, want[i][7], was, paint)
    for h in out["houses"]:
        for v, a, b in _spans(h, x0, y0, 1):
            if 0 <= v < n:
                taken[v][max(0, a):min(n, b)] = b"\2" * (min(n, b) - max(0, a))
    out["houses"] = [h for h in out["houses"] if ours(h)]
    out["count"]["needs"] = dict(sorted(out["needs"].items(), key=lambda q: -q[1]))
    out.pop("alike", None)
    out.pop("took", None)
    del out["mids"]
    out["count"] |= {"houses": len(out["houses"]), "tall": sum(h["floors"] > 2 for h in out["houses"]), "drawn": len(plans_),
                     "rich": sum(h.get("wealth") == "rich" for h in out["houses"]), "poor": sum(h.get("wealth") == "poor" for h in out["houses"])}


LISTS = ("houses", "lots", "yard")
GOOD = .3  # what a house in its place and of its own shape is worth beyond how alike it is
LOST = -.6  # and a building without a house
FINE = .86  # so much alike that no other way of placing it is tried
OUT = .9  # what a square of a house outside the building costs, when one inside is worth 1
FIRST = 2  # how often those that are still bad are placed before their neighbours


def _again(out: dict, plans_: dict, given: list, spots: list, place, small, clear: list, taken: list, n: int, x0: int, y0: int,
           main: frozenset = frozenset(), boxed=None, formed=None) -> None:
    """main: the buildings that serve something (a shop, a school), which must not be lost for others.
    Houses are placed one by one, so an early one may take the ground where the next belongs. Once all of them stand, the neighbours
    of each that is aside or unlike its building step SHOVE squares back at the most, as they are, and it is placed anew; what stood
    before comes back unless the new is better for all of them together.
    boxed(house, box), formed(house, box, shape): stands such a house in another box, or as one of this outline."""
    at: dict = {}

    def fields(spans: list) -> set:
        return {(u, j // 32) for j, a, b in (spans[0], *spans[7:-1:8], spans[-1]) for u in range(a // 32, b // 32 + 1)} | {
            (u, j // 32) for j, a, b in spans for u in (a // 32, b // 32)}

    def ground_of(h: dict) -> list:
        return _spans(h, x0, y0, 0 if h.get("own") else 1)

    def mark(i: int, more: bool) -> None:
        for h in given[i][0]:
            for q in fields(ground_of(h)):
                if more:
                    at.setdefault(q, {})[id(h)] = i, h
                else:
                    at[q].pop(id(h), None)

    def near(spans: list) -> dict:
        """{building: its houses} that stand on these squares or may."""
        some: dict = {}
        for q in fields(spans):
            for i, h in at.get(q, {}).values():
                if h not in some.setdefault(i, []):
                    some[i].append(h)
        return some

    def worth(i: int, houses: list | None = None) -> float:
        houses = given[i][0] if houses is None else houses
        if not houses:
            return LOST
        like = _like(houses, *spots[i], x0, y0)
        return like + GOOD * (like >= LIKE - .02)

    def lift(i: int) -> list:
        """Takes the houses of a building away and gives what they were."""
        was = given[i]
        mark(i, False)
        given[i] = [[], [], []]
        _count(out, plans_, was[0], -1)
        for h in was[0]:
            spans = ground_of(h)
            for j, a, b in spans:
                taken[j][a:b] = bytes(v if v != 2 else g for v, g in zip(taken[j][a:b], _row(clear[j])[a:b]))
            rows = {}
            for j, a, b in spans:
                rows.setdefault(j, []).append((a, b))
            for some in near(spans).values():
                for other in some:
                    for j, a, b in ground_of(other):
                        for c, d in rows.get(j, ()):
                            if max(a, c) < min(b, d):
                                taken[j][max(a, c):min(b, d)] = b"\2" * (min(b, d) - max(a, c))
        return was

    def give(i: int, mine: list, count: bool = True) -> None:
        given[i] = mine
        mark(i, True)
        if count:
            _count(out, plans_, mine[0], 1)
            for h in mine[0]:
                for j, a, b in ground_of(h):
                    taken[j][a:b] = b"\2" * (b - a)

    def moved(mine: list, dx: int, dy: int) -> list | None:
        """The same houses so many squares further, or None if a way of theirs would lie on something."""
        ways = []
        for q in mine[2]:
            if not (q := _led(q, mine[0], dx, dy)):
                continue  # the house stands at the street now
            (a, b), (c, d) = q["points"]
            path, r = q["kind"] == "road", (q.get("width") or 1) // 2
            e, f = (c > a) - (c < a) if path else 0, (d > b) - (d < b) if path else 0  # the last square of a path is the street itself
            us, vs = sorted((a, c - e)), sorted((b, d - f))
            if any(taken[v - y0][u - x0] not in (0, 4) for v in range(vs[0] - (r if e else 0), vs[1] + 1) for u in range(us[0] - (r if f else 0), us[1] + 1)):
                return None
            ways.append(q)
        new = [[{**h, "bbox": [h["bbox"][0] + dx, h["bbox"][1] + dy, *h["bbox"][2:]]} for h in mine[0]], [[x + dx, y + dy, w, h] for x, y, w, h in mine[1]], ways]
        for h, old in zip(new[0], mine[0]):
            if id(old) in out.get("took", ()):
                out["took"][id(h)] = h, *out["took"][id(old)][1:]
        return new

    def step_back(i: int, want: dict) -> bool:
        """A neighbour goes off the ground another one wants, if it can: as far as it must and not further. want: {y: squares as bits}"""
        was = lift(i)
        spans = [(j, a, b) for h in was[0] for j, a, b in _spans(h, x0, y0, 1)]
        own = [q for h in was[0] for q in _spans(h, x0, y0, 0)]
        best = None
        for dx, dy in SHOVES:
            over = sum((want.get(j + dy, 0) >> a + dx & (1 << b - a) - 1).bit_count() for j, a, b in own)
            if (best is None or over < best[0]) and all(2 < j + dy < n - 3 and a + dx > 2 and b + dx < n - 3 and not any(taken[j + dy][a + dx:b + dx]) for j, a, b in spans):
                if (new := was if not dx and not dy else moved(was, dx, dy)) is None:
                    continue
                best = over, new
                if not over:
                    break
        if best and best[1] is not was:
            give(i, best[1])
            return True
        give(i, was)
        return False

    def wanted(i: int) -> dict:
        """The ground of a building with a square round it: {y: squares as bits}."""
        (x, y, w, h), shape = spots[i]
        x, y, w, h = round(x), round(y), round(w), round(h)
        want: dict = {}
        if x < 9 or y < 9 or x + w > n - 9 or y + h > n - 9:
            return want
        for u, v in shape or ((u, v) for u in range(w) for v in range(h)):
            for k in (-1, 0, 1):
                want[y + v + k] = want.get(y + v + k, 0) | 7 << x + u - 1
        return want

    def on_its_ground(i: int, want: dict | None = None) -> list:
        want = wanted(i) if want is None else want
        if not want:
            return []
        x, y, w, h = (round(q) for q in spots[i][0])
        return [j for j, some in near([(v, x - 1, x + w + 1) for v in range(y - 1, y + h + 1)]).items() if j != i and spots[j]
                and any(want.get(v, 0) >> a & (1 << b - a) - 1 for q in some for v, a, b in _spans(q, x0, y0, 0))]

    for i in range(len(given)):
        mark(i, True)
    bad = {i: q for i in range(len(given)) if spots[i] and (q := worth(i)) < LIKE - .02}
    for turn in range(AGAIN):
        todo, better = sorted(bad, key=lambda i: (spots[i][0][1] // 256, spots[i][0][0] // 256, i)), set()
        for nth, i in enumerate(todo):
            if not nth % 200:
                jobs.tell("houses", nth, len(todo))
            want = wanted(i)
            there = on_its_ground(i, want)
            if not there or len(there) > 6:
                continue
            before, old = worth(i) + sum(map(worth, there)), {j: given[j] for j in there}
            mine = lift(i)
            if any([step_back(j, want) for j in there]):
                was = [len(out[q]) for q in LISTS]
                place(i)
                give(i, [out[q][k:] for q, k in zip(LISTS, was)], False)
                for q, k in zip(LISTS, was):
                    del out[q][k:]
                if worth(i) + sum(map(worth, there)) > before + .03:
                    better |= {i, *there}
                    continue
                lift(i)
                for j in there:
                    if given[j] is not old[j]:
                        lift(j)
                for j in there:
                    if not given[j][0]:
                        give(j, old[j])
            give(i, mine)
        bad = {i: q for i in {*bad, *better} if (q := worth(i)) < LIKE - .02}
        if len(better) < 10:
            break

    def anew(i: int, how) -> None:
        was = [len(out[q]) for q in LISTS]
        how(i)
        give(i, [out[q][k:] for q, k in zip(LISTS, was)], False)
        for q, k in zip(LISTS, was):
            del out[q][k:]

    def area(i: int) -> float:
        return len(spots[i][1] or ()) or spots[i][0][2] * spots[i][0][3]
    # who came late gets its own ground first now, and the neighbours that stood on it are placed after it
    for turn in range(FIRST):
        todo, changed = sorted((i for i in range(len(given)) if spots[i] and worth(i) < LIKE - .02), key=lambda i: (bool(given[i][0]), spots[i][0][1] // 256, spots[i][0][0] // 256, i)), 0
        for nth, i in enumerate(todo):
            if not nth % 200:
                jobs.tell("houses", nth, len(todo))
            there = on_its_ground(i)
            if not there or len(there) > 6:
                continue
            all_ = [i, *sorted(there, key=lambda j: (-area(j), j))]
            before, gone = sum(map(worth, all_)), sum(8 if j in main else 1 for j in all_ if not given[j][0])
            old = {j: lift(j) for j in all_}
            for j in all_:
                anew(j, place)
            if sum(map(worth, all_)) > before + .03 and sum(8 if j in main else 1 for j in all_ if not given[j][0]) <= gone:
                changed += 1
                continue
            for j in all_:
                lift(j)
            for j in all_:
                give(j, old[j])
        if changed < 10:
            break
    for i in range(len(given)):  # better a smaller house near by than none
        if spots[i] and not given[i][0]:
            anew(i, small)
    for i in range(len(given)):  # and as near to its own ground as the free ground lets it
        if not spots[i] or not given[i][0]:
            continue
        over, dx, dy = _over(given[i][0], *spots[i], x0, y0)
        if math.hypot(dx, dy) < 1.5:
            continue
        was = lift(i)
        spans, best = [q for h in was[0] for q in _spans(h, x0, y0, 1)], None
        for u, v in {(round(dx * k / 8), round(dy * q / 8)) for k in range(0, 9) for q in range(0, 9)} - {(0, 0)}:
            if (best is None or math.hypot(dx - u, dy - v) < best[0]) and all(2 < j + v < n - 3 and a + u > 2 and b + u < n - 3 and not any(taken[j + v][a + u:b + u]) for j, a, b in spans) \
                    and (new := moved(was, u, v)) and _over(new[0], *spots[i], x0, y0)[0] >= over - .01:
                best = math.hypot(dx - u, dy - v), new
        give(i, best[1] if best else was)

    def shifted(was: list, at: list):
        """The houses moved by the first of these steps that is free (a path gives way to a house), or None."""
        spans = [q for h in was[0] for q in _spans(h, x0, y0, 1)]
        for u, v in at:
            if all(2 < j + v < n - 3 and a + u > 2 and b + u < n - 3 and not taken[j + v][a + u:b + u].strip(b"\0\4") for j, a, b in spans) and (new := moved(was, u, v)):
                return new
        return None

    def steps(dx: float, dy: float, reach: float = 2.9) -> list:
        """The steps that bring a house so far from its place within reach of it, the nearest to the place first."""
        c, d = round(dx), round(dy)
        return sorted(((c + p, d + q) for p in range(-3, 4) for q in range(-3, 4) if math.hypot(dx - c - p, dy - d - q) < reach),
                      key=lambda s: (math.hypot(dx - s[0], dy - s[1]), s))
    # two that want the same ground share the way aside, so that both are in their place; and a path is no reason to stand aside
    for i in range(len(given)):
        if not spots[i] or not given[i][0]:
            continue
        _, dx, dy = _over(given[i][0], *spots[i], x0, y0)
        if not NEAR <= math.hypot(dx, dy) < 16:
            continue
        goal = [(v + round(dy), a + round(dx), b + round(dx)) for q in given[i][0] for v, a, b in _spans(q, x0, y0, 2)]
        want: dict = {}
        for v, a, b in goal:
            want[v] = want.get(v, 0) | (1 << b) - (1 << max(a, 0)) if b > 0 else 0
        there = [j for j, some in near(goal).items() if j != i and spots[j]
                 and any(want.get(v, 0) >> a & (1 << b - a) - 1 for q in some for v, a, b in _spans(q, x0, y0, 0))]
        if len(there) > 4:
            continue
        old = {j: lift(j) for j in (i, *there)}
        for step in steps(dx, dy):
            if not (mine := shifted(old[i], [step])):
                continue
            give(i, mine)
            put = [i]
            for j in there:
                _, ex, ey = _over(old[j][0], *spots[j], x0, y0)
                far = math.hypot(ex, ey)
                turns = [(0, 0), *(s for s in steps(ex, ey) if s != (0, 0))] if far < NEAR else [(0, 0)]
                if not (new := shifted(old[j], turns)):
                    break
                give(j, new)
                put.append(j)
            if len(put) > len(there):
                break
            for j in put:
                lift(j)
        else:
            for j, q in old.items():
                give(j, q)
    # what is still unlike its building takes the free ground that is its own: a wall goes out to the street, or in from it
    for i in range(len(given)) if boxed else ():
        if not spots[i] or not given[i][0] or not all(h.get("own") for h in given[i][0]) or (before := worth(i)) >= LIKE - .02:
            continue
        was = lift(i)
        boxes = [(h["bbox"][0] - x0, h["bbox"][1] - y0, *h["bbox"][2:]) for h in was[0]]
        flats = [h["own"][0].startswith("flats") for h in was[0]]
        (x, y, w, h), shape = spots[i]
        new = max((_grown(boxes, (x + u, y + v, w, h), shape, taken, n, flats) for u, v in ((0, 0), (-2, 0), (2, 0), (0, -2), (0, 2))),
                  key=lambda q: _like([{"bbox": (b[0] + x0, b[1] + y0, *b[2:])} for b in q], *spots[i], x0, y0))
        if new != boxes:
            anew(i, lambda i: [boxed(h, box) for h, box in zip(was[0], new)])
            if worth(i) > before + .03 and len(given[i][0]) == len(boxes):
                before, was = worth(i), lift(i)
            else:
                lift(i)
        if before < LIKE and (shape or len(was[0]) > 1) and max(w, h) <= plangen.BIG:
            x, y, w, h = round(x), round(y), round(w), round(h)
            ground_ = shape or {(u, v) for u in range(w) for v in range(h)}
            for lo in (5, 4):
                left = {(u, v) for u, v in ground_ if 4 < x + u < n - 5 and 4 < y + v < n - 5
                        and not any(k not in (0, 4) for d in (-1, 0, 1) for k in taken[y + v + d][x + u - 1:x + u + 2])}
                one, parts = _winged(left, lo, len(ground_))
                if not parts:
                    continue
                u, v = min(q[0] for q in one), min(q[1] for q in one)
                new = (x + u, y + v, max(q[0] for q in one) + 1 - u, max(q[1] for q in one) + 1 - v), frozenset((p - u, q - v) for p, q in one)
                anew(i, lambda i: formed(was[0][0], *new))
                if given[i][0] and worth(i) > before + .03:
                    before, was = worth(i), lift(i)
                    break
                lift(i)
        give(i, was)
    # the pieces of one building stand wall to wall: an L, a U or one long row, not several houses with a slit between them
    for i in range(len(given)):
        if not spots[i] or len(given[i][0]) < 2 or not all(h.get("own") for h in given[i][0]) or len(given[i][1]) != len(given[i][0]):
            continue
        before, was = _like(given[i][0], *spots[i], x0, y0), lift(i)
        new = _glued(was, taken, n, x0, y0, moved)
        give(i, new if new and _like(new[0], *spots[i], x0, y0) > min(before - .03, LIKE) else was)


SLIT = 3  # squares between two pieces of one building that are closed


def _doors(h: dict) -> tuple[str, list | None]:
    """The side of a house its entrance is on and the squares along it that must stay free (None: all of them)."""
    x, y, w, k = h["bbox"]
    side, flats = h["side"], h["own"][0].startswith("flats")
    if not flats or len(h["own"]) > 5:
        return side, None
    long = w if side in "ns" else k
    at = [s + left + 1 for s, left, _ in plangen.sections(h["own"][1])]
    return side, [q + d for u in at for q in ((u if side in "sw" else long - 1 - u),) for d in (-2, -1, 0, 1, 2)]


def _glued(was: list, taken: list, n: int, x0: int, y0: int, moved) -> list | None:
    """The houses of one building, [houses, lots, ways], pushed against each other from the biggest on; None when nothing could be closed.
    A house is never pushed against an entrance. "blind" of a house: the squares of its west and north side where the wall is shared."""
    houses, lots, ways = was
    cells = [{(a, j) for j, p, q in _spans(h, x0, y0) for a in range(p, q)} for h in houses]
    mine: list = [[] for _ in houses]
    for q in ways:  # each way goes with the house it leads to
        ends = (q["points"][0], q["points"][-1])
        mine[min(range(len(houses)), key=lambda k: min(max(houses[k]["bbox"][0] - u, u - houses[k]["bbox"][0] - houses[k]["bbox"][2] + 1, 0)
                                                       + max(houses[k]["bbox"][1] - v, v - houses[k]["bbox"][1] - houses[k]["bbox"][3] + 1, 0) for u, v in ends))].append(q)
    now = [[[h], [lot], way] for h, lot, way in zip(houses, lots, mine)]
    order = sorted(range(len(houses)), key=lambda k: -len(cells[k]))
    fixed, left, joined = [order[0]], order[1:], set()

    def shut(k: int, side: str, touch: set) -> bool:
        """Would a wall on these squares of the house close its entrance?"""
        front, free = _doors(now[k][0][0])
        x, y = now[k][0][0]["bbox"][0] - x0, now[k][0][0]["bbox"][1] - y0
        return front == side and (free is None or any((a - x if side in "ns" else b - y) in free for a, b in touch))

    def turned(k: int) -> bool:
        """The same house with its entrance on the other side, when there is room in front of it and no way leads to the old one."""
        h = now[k][0][0]
        if len(h["own"]) > 5 or now[k][2]:
            return False
        side, (x, y, w, d) = {"s": "n", "n": "s", "e": "w", "w": "e"}[h["side"]], h["bbox"]
        x, y = x - x0, y - y0
        front = [(a, y - 1 - u if side == "n" else y + d + u) for a in range(x, x + w) for u in (0, 1, 2)] if side in "ns" else \
                [(x - 1 - u if side == "w" else x + w + u, b) for b in range(y, y + d) for u in (0, 1, 2)]
        if any(not (0 <= a < n and 0 <= b < n) or taken[b][a] not in (0, 1, 4) or any((a, b) in cells[q] for q in order if q != k) for a, b in front):
            return False
        now[k][0][0] = {**h, "side": side, "own": (*h["own"][:4], (h["own"][4] + 2) % 4)}
        return True

    found = True
    while left and found:
        found = None
        for s, k, o, (dx, dy, side, back) in ((s, k, o, d) for s in range(SLIT + 1) for k in left for o in fixed
                                              for d in ((1, 0, "e", "w"), (-1, 0, "w", "e"), (0, 1, "s", "n"), (0, -1, "n", "s"))):
            there = {(a + dx * s, b + dy * s) for a, b in cells[k]}
            touch = {(a, b) for a, b in there if (a + dx, b + dy) in cells[o]}
            if len(touch) < 3 or any(there & cells[q] for q in order if q != k):
                continue
            if s and any(not (0 < a < n - 1 and 0 < b < n - 1) or any(v not in (0, 4) for c in (-1, 0, 1) for v in taken[b + c][a - 1:a + 2]) for a, b in there):
                continue
            was_k, was_o, at_k = now[k], now[o], {(a - dx * s, b - dy * s) for a, b in touch}
            now[k], now[o] = [[*q] for q in was_k], [[*q] for q in was_o]
            if (not shut(k, side, at_k) or turned(k)) and not (shut(o, back, {(a + dx, b + dy) for a, b in touch}) and (o in joined or not turned(o))) \
                    and (new := moved(now[k], dx * s, dy * s) if s else now[k]):
                joined |= {k, o}
                found = k, new, there
                break
            now[k], now[o] = was_k, was_o
        if found:
            k, now[k], cells[k] = found
            left.remove(k)
            fixed.append(k)
    if len(fixed) < 2:
        return None
    for k in order:  # all the walls that are shared now
        others = set().union(*(cells[q] for q in order if q != k))
        x, y = now[k][0][0]["bbox"][0] - x0, now[k][0][0]["bbox"][1] - y0
        west, north = (sorted((a - x, b - y) for a, b in cells[k] if (a - u, b - v) in others) for u, v in ((1, 0), (0, 1)))
        if west or north:
            now[k][0][0] = {**now[k][0][0], "blind": [[list(q) for q in west], [list(q) for q in north]]}
    return [[q[0][0] for q in now], [q[1][0] for q in now], [w for q in now for w in q[2]]]


OUTER = [(*((-k, 0, k, 0), (0, 0, k, 0), (0, -k, 0, k), (0, 0, 0, k))[i], ) for k in (1, 2, 4) for i in range(4)]
WALLS = [*OUTER, (1, 0, -1, 0), (0, 0, -1, 0), (0, 1, 0, -1), (0, 0, 0, -1), (1, 0, 0, 0), (-1, 0, 0, 0), (0, 1, 0, 0), (0, -1, 0, 0)]


def _grown(boxes: list, box: tuple, shape: frozenset | None, taken: list, n: int, flats: list) -> list:
    """These straight boxes with their walls moved, one wall at a time, so that together they cover the ground of a building better:
    never over what is taken. flats: which of them are blocks of flats, that cannot be as deep as one likes."""
    x, y, w, h = (round(q) for q in box)
    a, b = max(2, min(x, *(q[0] for q in boxes)) - 3), max(2, min(y, *(q[1] for q in boxes)) - 3)
    c, d = min(n - 2, max(x + w, *(q[0] + q[2] for q in boxes)) + 3), min(n - 2, max(y + h, *(q[1] + q[3] for q in boxes)) + 3)
    if c - a < 8 or d - b < 8:
        return boxes
    own = {(x + i, y + j) for i, j in shape} if shape else None
    big = len(shape) if shape else w * h
    full = _sums([[v not in (0, 4) for v in taken[j][a:c]] for j in range(b, d)])
    mine = _sums([[(i, j) in own if own else x <= i < x + w and y <= j < y + h for i in range(a, c)] for j in range(b, d)])

    def on(what: list, x: int, y: int, w: int, h: int) -> int:
        x, y = x - a, y - b
        return what[y + h][x + w] - what[y + h][x] - what[y][x + w] + what[y][x]

    def can(k: int, q: tuple, among: list) -> bool:
        x, y, w, h = q
        if x <= a or y <= b or x + w >= c or y + h >= d or min(w, h) < SCRAP or max(w, h) > plangen.BIG or on(full, x - 1, y - 1, w + 2, h + 2):
            return False
        if flats[k] and not (max(w, h) >= plangen.BLOCK_W[0] and plangen.BLOCK_H[0] < min(w, h) < plangen.BLOCK_H[1]):
            return False
        return all(i == k or x > o[0] + o[2] or o[0] > x + w or y > o[1] + o[3] or o[1] > y + h for i, o in enumerate(among))

    def climb(now: list) -> tuple:
        both, many = [on(mine, *q) for q in now], [q[2] * q[3] for q in now]
        worth = sum(both) / (big + sum(many) - sum(both))
        while True:
            best = None
            for k, q in enumerate(now):
                for step in WALLS:
                    new = tuple(u + v for u, v in zip(q, step))
                    if new[2] < 1 or new[3] < 1 or not can(k, new, now):
                        continue
                    its, more = on(mine, *new), new[2] * new[3] - many[k]
                    if more > 0 and its - both[k] < .5 * more:  # mostly ground of others: bigger, but not truer
                        continue
                    common = sum(both) - both[k] + its
                    much = common / (big + sum(many) - many[k] + new[2] * new[3] - common)
                    if much > (best[0] if best else worth) + 1e-9:
                        best = much, k, new
            if not best:
                return worth, now
            worth, k, new = best
            now = [*now[:k], new, *now[k + 1:]]
            both[k], many[k] = on(mine, *new), new[2] * new[3]
    starts = [boxes] if all(can(k, q, boxes) for k, q in enumerate(boxes)) else []
    if len(boxes) == 1:  # one house may as well begin somewhere else on its ground
        u, v = (11, 9) if flats[0] and w >= h else (9, 11) if flats[0] else (5, 5)
        starts += [[q] for i in range(5) for j in range(5) if can(0, q := (x + (w - u) * i // 4, y + (h - v) * j // 4, u, v), [])]
    return max(map(climb, starts), key=lambda q: q[0])[1] if starts else boxes


SHOVE = 3  # squares a house may step back for its neighbour
SHOVES = sorted(((i, j) for i in range(-SHOVE, SHOVE + 1) for j in range(-SHOVE, SHOVE + 1)), key=lambda q: (math.hypot(*q), q))


@lru_cache(maxsize=8192)
def _form(w: int, h: int, quarters: int, name: str, more: int) -> tuple:
    """(y, from, to) of the squares of an outline, grown by so many on every side."""
    rows: dict = {}
    for i, j in outline.turn(outline.cells(name), w, h, quarters):
        for k in range(-more, more + 1):
            rows[j + k] = rows.get(j + k, 0) | (1 << 2 * more + 1) - 1 << i
    out = []
    for j, v in sorted(rows.items()):
        at = 0
        while v >> at:
            at += (v >> at & -(v >> at)).bit_length() - 1
            far = (~(v >> at) & (v >> at) + 1).bit_length() - 1
            out.append((j, at - more, at - more + far))
            at += far
    return tuple(out)


def _spans(h: dict, x0: int, y0: int, more: int = 0) -> list[tuple[int, int, int]]:
    """(y, from, to) of the squares a house stands on, grown by so many on every side. One with a yard or a corner cut out leaves that
    to its neighbours."""
    x, y, w, k = h["bbox"]
    x, y, own = x - x0, y - y0, h.get("own", ())
    if len(own) > 5:
        return [(y + j, x + a, x + b) for j, a, b in _form(*own[1:3], *own[4:6], more)]
    return [(j, x - more, x + w + more) for j in range(y - more, y + k + more)]


@lru_cache(maxsize=1024)
def _row(packed: bytes) -> bytes:
    return zlib.decompress(packed)


def _common(a, b) -> float:
    """The share of the ground two boxes with one middle have in common: a square more is nothing for a house and a third of a shed."""
    both = min(a[0], b[0]) * min(a[1], b[1])
    return both / (a[0] * a[1] + b[0] * b[1] - both)


HOLD, LET_GO = (bytes(f(v) for v in range(256)) for f in (lambda v: v or HELD, lambda v: 0 if v == HELD else v))


def _ground(ring: list, box: tuple) -> list[tuple[int, int, int]]:
    """(y, from, to) of the squares of an outline that lie a square off its walls, inside its box: a neighbour may take no more than the edge."""
    west = math.floor(min(p[0] for p in ring)) - 2
    rows, out = outline.rows(ring, west), []
    left, right = math.floor(box[0]) - 1, math.ceil(box[0] + box[2]) + 1
    for y, v in rows.items():
        if not box[1] - 1 <= y < box[1] + box[3] + 1:
            continue
        v &= v << 1 & v >> 1 & rows.get(y - 1, 0) & rows.get(y + 1, 0)
        while v:
            i = (v & -v).bit_length() - 1
            k = (~(v >> i) & (v >> i) + 1).bit_length() - 1
            v &= ~(((1 << k) - 1) << i)
            if (a := max(west + i, left)) < (b := min(west + i + k, right)):
                out.append((y, a, b))
    return out


def _over(houses: list, box: tuple, shape: frozenset | None, x0: int, y0: int) -> tuple:
    """How much of the ground of a building and of its houses is the same (0 to 1), and how far its middle is from theirs, in x and y."""
    return _like(houses, box, shape, x0, y0, True)


def _like(houses: list, box: tuple, shape: frozenset | None, x0: int, y0: int, there: bool = False) -> float | tuple:
    """How good these houses are for a building: how much they have its shape and size (0 to 1), less when they stand aside."""
    x, y, w, h = round(box[0]), round(box[1]), round(box[2]), round(box[3])
    west, has, own = min(x, *(q["bbox"][0] - x0 for q in houses)) - 1, {}, {}
    for q in houses:
        X, Y, a, b = q["bbox"]
        if len(q.get("own", ())) > 5:
            _, u, v, _, quarters, name = q["own"]
            for i, j in outline.turn(outline.cells(name), u, v, quarters):
                has[Y - y0 + j] = has.get(Y - y0 + j, 0) | 1 << (X - x0 + i - west)
        else:
            for j in range(Y - y0, Y - y0 + b):
                has[j] = has.get(j, 0) | ((1 << a) - 1) << (X - x0 - west)
    for i, j in shape or ():
        own[y + j] = own.get(y + j, 0) | 1 << (x + i - west)
    own = own or dict.fromkeys(range(y, y + h), ((1 << w) - 1) << (x - west))
    big, *a = outline.middle(own, west)
    many, *b = outline.middle(has, west)
    a = a if shape else (box[0] + box[2] / 2 - .5, box[1] + box[3] / 2 - .5)  # middle() counts from the middle of a square
    dx, dy, far = round(b[0] - a[0]), round(b[1] - a[1]), math.dist(a, b)
    if there:
        both = sum((r & has.get(y, 0)).bit_count() for y, r in own.items())
        return both / (big + many - both), a[0] - b[0], a[1] - b[1]
    both = sum(((r << dx if dx >= 0 else r >> -dx) & has.get(y + dy, 0)).bit_count() for y, r in own.items())
    return both / (big + many - both) - (.02 * far if far < NEAR else .3 + .03 * min(far, 16))


def _count(out: dict, plans_: dict, houses: list, more: int) -> None:
    """Counts houses that are placed (1) or taken away again (-1): how often each drawing stands, and each house of the game in its part
    of the map. What no house has any more must not stay: it would be drawn for nothing."""
    alike = out.setdefault("alike", {})
    for h in houses:
        if (key := h.get("own")) is not None:
            if key not in plans_:
                plans_[key] = 0
                alike.setdefault((key[0], *key[3:5]), []).append(key)
            plans_[key] += more
            if plans_[key] <= 0:
                del plans_[key]
                alike[key[0], *key[3:5]].remove(key)
        elif id(h) in out.get("took", ()):
            _, used, cell = out["took"][id(h)]
            used[cell] += more


def _stand(out, pools, plans_, kind, fl, box, shape, serve, ring, tag, taken, n, x0, y0, rnd, others: list) -> bool:
    """Places a building. Turned straight it covers a part of the ground of its neighbours, and those that come later would have to go
    aside: so it first tries to leave them theirs (others), and takes it only when it is much worse off without. One with a yard or a
    corner cut out is tried in pieces along its outline before it becomes a plain box."""
    edge = [box[:2], (box[0] + box[2], box[1] + box[3]), *(ring or ())]
    a, b = (max(0, int(min(p[k] for p in edge)) - 60) for k in (0, 1))
    c, d = (min(n, int(max(p[k] for p in edge)) + 60) for k in (0, 1))
    lists = ("houses", "lots", "yard")
    was, before = [len(out[q]) for q in lists], [bytes(taken[y][a:c]) for y in range(b, d)]

    def put(home: bool, pieces: bool) -> bool:
        rnd.at(*box[:2])
        args = (tag, taken, n, x0, y0, rnd, home, pieces)
        return _block(out, pools, plans_, kind, fl, box, shape, serve, ring, *args) if ring else _exact(out, pools, plans_, kind, fl, box, shape, serve, *args)

    def good() -> float:
        return _like(out["houses"][was[0]:], box, shape, x0, y0)

    def back() -> None:
        _count(out, plans_, out["houses"][was[0]:], -1)
        for q, i in zip(lists, was):
            del out[q][i:]
        for y, row in zip(range(b, d), before):
            taken[y][a:c] = row
    notched = bool(shape) and 1.15 * len(shape) < box[2] * box[3]
    most, kept = -9, None
    for home, pieces in (*((True, True), (True, False))[not notched:], *([(True, None)] if shape and (ring or len(shape) > 150) else []), (False, True)):
        if not home and most >= LIKE - .02:  # good enough without the ground of the neighbours
            break
        for y, u, v in others if home else ():
            taken[y][u:v] = taken[y][u:v].translate(HOLD)
        if pieces is None:  # a block of flats with a yard or with sections set back: of houses wall by wall, turned straight as a whole
            own = {(round(box[0]) + i, round(box[1]) + j) for i, j in shape}
            done = _in_steps(out, plans_, "+".join(["boxes" if tag == "garages" else kind if kind in OWN else "shop", *serve]), max(1, fl), own, taken, n, x0, y0, rnd)
        else:
            done = put(home, pieces and notched)
        for y, u, v in others if home else ():
            taken[y][u:v] = taken[y][u:v].translate(LET_GO)
        like = good() if done else -9
        if like >= FINE:
            return True
        if done and like > most:
            most, kept = like, ([bytes(taken[y][a:c]) for y in range(b, d)], [out[q][i:] for q, i in zip(lists, was)])
        back()
    if not kept:
        return False
    for q, v in zip(lists, kept[1]):
        out[q] += v
    _count(out, plans_, kept[1][0], 1)
    for y, row in zip(range(b, d), kept[0]):
        taken[y][a:c] = row
    return True


def _exact(out, pools, plans_, kind, fl, box, shape, serve, tag, taken, n, x0, y0, rnd, home: bool = False, pieces: bool = False) -> bool:
    """A building as the map has it: a house of the game when one fits to a square, else one drawn after the outline.
    home: only where it stands on the map, not aside."""
    use = serve[0] if serve else kind
    small = fl < 3 or HALLS & set(serve[:1])
    if small and len(serve) < 2:
        if use not in pools:
            pools[use] = [{**q, "used": Used()} for v in (district._pool([(1, (use,), None, 30, 3000)], [1, 8], rnd.of(use), want=40, suits=needs.suits(use)) if serve else
                                                     district._pool(POOLS[kind], [1, 8], rnd.of(kind), want=40)).values() for q in v]
        share = len(shape) / (box[2] * box[3]) if shape else 1
        like = [q for q in pools[use] if abs(q["box"][2] - box[2]) <= 1 and abs(q["box"][3] - box[3]) <= 1 and _common(q["box"][2:], box[2:]) * min(1, share) > (.72 if box[2] * box[3] > 150 else .86) and q["used"][Used.cell(*box[:2])] < 6 and (q["floors"] == fl if fl else q["floors"] <= 2)
                and abs(q["area"] / max(1, q["floors"]) / (q["box"][2] * q["box"][3]) - share) < .14]
        if kind == "home" and not serve and like and rnd.random() > .2:  # the houses of the game have no cellar, ours nearly always do
            like = []
        if like and (got := _best(like, fl, box, taken, n, rnd, 2)):
            _settle(out, got, taken, x0, y0, serve[0] if serve else "")
            return True
    if min(box[2:]) < SCRAP:
        return False
    if not fl:
        fl = 2 if kind == "home" and box[2] * box[3] >= 90 and rnd.random() < .18 else 1
    if HALLS & set(serve[:1]):
        fl = 1
    if kind == "shed" and tag == "garages":
        kind = "boxes"
    name = "+".join([kind if kind in OWN else "shop", *serve])
    if kind == "flats" and min(box[2:]) < 7:  # a wing too narrow for flats: rooms of another house as high, not a block twice as wide
        name = "+".join(["home" if fl < 4 else "office", *serve])
    ways = [(box, shape)]
    if name.startswith("flats"):  # an outline too thin or too jagged for rooms: a plain block of the same length
        x, y, w, h = box
        a, b = (w, max(11, min(h, 18))) if w >= h else (max(11, min(w, 18)), h)
        ways.append(((x + (w - a) / 2, y + (h - b) / 2, a, b), None))
    for box, shape in ways:
        paths = _paths_under(box, shape, taken, n)  # a path or a driveway gives way to the building, a street does not
        for x, y in paths:
            taken[y][x] = 0
        put = _own(out, plans_, name, fl, box, taken, n, x0, y0, shape, rnd, False, AT_HOME) \
            or pieces and _carve(out, plans_, name, fl, box, shape, taken, n, x0, y0, rnd) \
            or _at_home(out, plans_, name, fl, box, shape, taken, n, x0, y0, rnd) \
            or not pieces and _carve(out, plans_, name, fl, box, shape, taken, n, x0, y0, rnd) \
            or not home and (_at_home(out, plans_, name, fl, box, shape, taken, n, x0, y0, rnd, .2) or _own(out, plans_, name, fl, box, taken, n, x0, y0, shape, rnd, False))
        for x, y in paths:
            taken[y][x] = taken[y][x] or 4
        if put:
            return True
    return not home and _aside(out, plans_, name, fl, box, taken, n, x0, y0, rnd)


def _block(out, pools, plans_, kind, fl, box, shape, serve, ring, tag, taken, n, x0, y0, rnd, home: bool = False, pieces: bool = False) -> bool:
    """A block of flats or a hall: turned straight when there is room for it, else as a row of houses wall by wall along its own outline,
    in steps, the way such blocks are built on a slanting street or round a yard."""
    own = outline.squares(ring)
    a, b = max(0, int(min(box[0], min(p[0] for p in ring))) - 60), max(0, int(min(box[1], min(p[1] for p in ring))) - 60)
    c, d = (min(n, int(v) + 60) for v in (max(box[0] + box[2], max(p[0] for p in ring)), max(box[1] + box[3], max(p[1] for p in ring))))
    lists = ("houses", "lots", "yard")
    was, before = [len(out[q]) for q in lists], [bytes(taken[y][a:c]) for y in range(b, d)]

    def back() -> list:
        """Takes away what has been placed since the start and gives it."""
        new = [out[q][i:] for q, i in zip(lists, was)]
        for q, i in zip(lists, was):
            del out[q][i:]
        _count(out, plans_, new[0], -1)
        for y, row in zip(range(b, d), before):
            taken[y][a:c] = row
        return new

    def size() -> int:
        return sum(len(outline.cells(h["own"][5])) if len(h.get("own", ())) > 5 else h["bbox"][2] * h["bbox"][3] for h in out["houses"][was[0]:])

    def covers() -> int:
        """How many squares of its own ground the building stands on."""
        got = 0
        for h in out["houses"][was[0]:]:
            x, y, w, k = h["bbox"]
            form = outline.cells(h["own"][5]) if len(h.get("own", ())) > 5 else ((i, j) for i in range(w) for j in range(k))
            got += sum((x - x0 + i, y - y0 + j) in own for i, j in form)
        return got
    good = _exact(out, pools, plans_, kind, fl, box, shape, serve, tag, taken, n, x0, y0, rnd, home, pieces)
    first, stands = size(), covers()
    slant = not shape and max(box[2:]) >= LONG and stands < .62 * len(own) and outline.slant(ring) >= SLANT
    if first >= .7 * len(own) and not slant:
        return good
    rows, had = [bytes(taken[y][a:c]) for y in range(b, d)], back()
    name = "boxes" if tag == "garages" else kind if kind in OWN else "shop"
    if slant and name not in ("flats", "boxes"):  # one building with its walls in steps
        for less in (0, 2, 4):
            if (q := outline.stepped(ring, less)) and max(q[2:4]) <= plangen.BIG \
                    and sum(abs(x - q[0]) < q[2] / 2 + 2 and abs(y - q[1]) < q[3] / 2 + 2 for x, y in out["mids"]) < 2 \
                    and _exact(out, pools, plans_, kind, fl, (q[0] - q[2] / 2, q[1] - q[3] / 2, *q[2:4]), q[4], serve, tag, taken, n, x0, y0, rnd, home, pieces) \
                    and size() > .7 * first and covers() > 1.25 * stands:
                return True
            back()
    if first < .7 * len(own) and _in_steps(out, plans_, "+".join([name, *serve]), max(1, fl), own, taken, n, x0, y0, rnd) and size() > 1.15 * first:
        return True
    back()
    for q, v in zip(lists, had):
        out[q] += v
    _count(out, plans_, had[0], 1)
    for y, row in zip(range(b, d), rows):
        taken[y][a:c] = row
    return good


def _sums(rows: list[list[int]]) -> list[list[int]]:
    out = [[0] * (len(rows[0]) + 1)]
    for r in rows:
        s, line = 0, [0]
        for v, up in zip(r, out[-1][1:]):
            s += v
            line.append(s + up)
        out.append(line)
    return out


def _in_steps(out: dict, plans_: dict, name: str, fl: int, own: set, taken: list, n: int, x0: int, y0: int, rnd: random.Random) -> bool:
    """Houses side by side that cover the squares own as well as straight boxes can: each time the one that covers the most of what is
    left and the least of what lies outside."""
    kind, *serve = name.split("+")
    a, b = max(4, min(x for x, _ in own) - 8), max(4, min(y for _, y in own) - 8)
    c, d = min(n - 4, max(x for x, _ in own) + 9), min(n - 4, max(y for _, y in own) + 9)
    if c - a < 12 or d - b < 12:
        return False
    paths = [(x, y) for x, y in own if 0 <= x < n and 0 <= y < n and taken[y][x] == 4]
    for x, y in paths:  # a path gives way to the building
        taken[y][x] = 0
    left, done = set(own), 0
    flats = kind == "flats"
    long, deep = ((80, 64, 52, 42, 34, 26, 20, 16, 12), (16, 14, 12, 10)) if flats else ((50, 36, 26, 18, 12), (24, 18, 13, 9, 6) if fl < 4 else (24, 18, 13, 9))
    ways = [(kind, long, deep)]
    if flats:  # a wing too narrow for flats: offices or shops as high as the rest
        ways.append(("shop", (26, 20, 16, 12, 9, 7), (9, 7) if fl > 5 else (9, 7, 5)))
    for what, long, deep in ways:
        flats = what == "flats"
        for _ in range(14):
            full = _sums([[1 if v else 0 for v in taken[y][a:c]] for y in range(b, d)])
            mine = _sums([[1 if (x, y) in left else 0 for x in range(a, c)] for y in range(b, d)])
            best = None
            for w, h in ((u, v) if flat else (v, u) for u in long for v in deep if v <= u for flat in ((True, False) if u != v else (True,))):
                if best is not None and w * h <= best[0] or min(w * h, len(left)) * (1 + OUT) - OUT * w * h <= .25 * w * h:
                    continue  # not even a full one is good enough
                for y in range(1, d - b - h - 1, 2):
                    most = min(w * h, mine[y + h][-1] - mine[y][-1])  # no more than lies in these rows
                    much = most - OUT * (w * h - most)
                    if not much > .25 * w * h or best is not None and not much > best[0]:
                        continue
                    col = list(map(sub, mine[y + h], mine[y]))
                    gots = list(map(sub, col[1 + w:c - a - 1:2], col[1:c - a - w - 1:2]))
                    most = max(gots, default=0)
                    much = most - OUT * (w * h - most)
                    if not much > .25 * w * h or best is not None and not much > best[0]:
                        continue  # the best of this row is not good enough
                    f0, f1 = full[y - 1], full[y + h + 1]
                    for x, got in zip(range(1, c - a - w - 1, 2), gots):
                        much = got - OUT * (w * h - got)
                        if much > .25 * w * h and (best is None or much > best[0]) and f1[x + w + 1] - f1[x - 1] - f0[x + w + 1] + f0[x - 1] == 0:
                            best = much, x + a, y + b, w, h
            if not best:
                break
            much, x, y, w, h = best
            x, y = x - a, y - b
            for _ in range(12):  # its walls go where those of the building are
                better = None
                for e, f, g, i in ((1, 0, -1, 0), (-1, 0, 1, 0), (0, 0, 1, 0), (0, 0, -1, 0), (0, 1, 0, -1), (0, -1, 0, 1), (0, 0, 0, 1), (0, 0, 0, -1), (1, 0, 0, 0), (-1, 0, 0, 0), (0, 1, 0, 0), (0, -1, 0, 0)):
                    u, v, p, q = x + e, y + f, w + g, h + i
                    if u < 1 or v < 1 or u + p > c - a - 2 or v + q > d - b - 2 or min(p, q) < deep[-1] or max(p, q) < long[-1] or flats and min(p, q) > plangen.BLOCK_H[1] \
                            or full[v + q + 1][u + p + 1] - full[v + q + 1][u - 1] - full[v - 1][u + p + 1] + full[v - 1][u - 1]:
                        continue
                    got = mine[v + q][u + p] - mine[v + q][u] - mine[v][u + p] + mine[v][u]
                    if (now := got - OUT * (p * q - got)) > (better[0] if better else much):
                        better = now, u, v, p, q
                if not better:
                    break
                much, x, y, w, h = better
            x, y = x + a, y + b
            if _own(out, plans_, "+".join([what, *(serve if not done or _shops(serve) else [])]), fl, (x, y, w, h) if not flats else (x, y, w, h - 1) if w >= h else (x, y, w - 1, h), taken, n, x0, y0, None, rnd, False, 1.5):
                done += 1
            left -= {(u, v) for u in range(x - 1, x + w + 1) for v in range(y - 1, y + h + 1)}
    for x, y in paths:
        taken[y][x] = taken[y][x] or 4
    return done > 0


def _paths_under(box: tuple, shape: frozenset | None, taken: list, n: int) -> list:
    x, y, w, h = round(box[0]), round(box[1]), round(box[2]), round(box[3])
    if x < 1 or y < 1 or x + w >= n or y + h >= n:
        return []
    near = {(x + i + a, y + j + b) for i, j in shape for a in (-3, 0, 3) for b in (-3, 0, 3)} if shape else {(i, j) for i in range(x - 3, x + w + 3) for j in range(y - 3, y + h + 3)}
    return [(i, j) for i, j in near if 0 <= i < n and 0 <= j < n and taken[j][i] == 4]


ASIDE = [(i, j) for _, i, j in sorted((i * i + j * j, i, j) for i in range(-16, 17) for j in range(-16, 17) if i * i + j * j <= 256)]


def _aside(out: dict, plans_: dict, name: str, fl: int, box: tuple, taken: list, n: int, x0: int, y0: int, rnd: random.Random) -> bool:
    """A small house under a road (the streets of a game are wider, and the two maps differ by some metres) moves to the nearest free
    ground. One that another house covers is the same house drawn twice."""
    x, y, w, h = round(box[0]), round(box[1]), round(box[2]), round(box[3])
    if min(w, h) > 40 or x < 20 or y < 20 or x + w > n - 20 or y + h > n - 20:
        return False
    far, flats = 16 if max(w, h) <= 30 else 9, name.startswith("flats")
    if sum(v == 2 for j in range(y, y + h) for v in taken[j][x:x + w]) > .4 * w * h:
        return False
    for less in (1, .8, .6) if flats else (1, .8):
        a, b = max(3, round(w * less)), max(3, round(h * less))
        if flats:  # a block may lose of its length, not of its rooms
            a, b = (a, max(9, min(h, 18))) if w > h else (max(9, min(w, 18)), b)
        for i, j in ASIDE:
            if i * i + j * j > far * far:
                break
            u, v = x + i, y + j
            if not any(any(taken[k][u - 1:u + a + 1]) for k in range(v - 1, v + b + 1)):
                if _own(out, plans_, name, fl, (u, v, a, b), taken, n, x0, y0, None, rnd, False):
                    return True
                break
    return False


def _winged(left: set, lo: int, all_: int) -> tuple[set, list]:
    """(squares, wings): one building of up to five straight wings grown into each other that covers the most of these squares."""
    fits = [q for q in roofs.wings(left) if min(q[2:]) >= lo]
    one, parts = set(), []
    while fits and len(parts) < 5:
        i, j, a, b = max(fits, key=lambda q: sum((u, v) not in one for u in range(q[0], q[0] + q[2]) for v in range(q[1], q[1] + q[3])))
        new = {(u, v) for u in range(i, i + a) for v in range(j, j + b)} - one
        if parts and len(new) < max(12, .05 * all_):
            break
        one |= new
        parts.append((i, j, a, b))
        fits = [q for q in fits if any(min(q[0] + q[2], i + a) - max(q[0], i) >= 3 and min(q[1] + q[3], j + b) - max(q[1], j) >= 3 for i, j, a, b in parts)]
    return one, parts


def _carve(out: dict, plans_: dict, name: str, fl: int, box: tuple, shape: frozenset | None, taken: list, n: int, x0: int, y0: int, rnd: random.Random) -> bool:
    """A building that has no room as a whole (a lane goes under it, a neighbour stands closer than on the map): as much of its own ground as is free, in rectangles, the biggest first."""
    x, y, w, h = round(box[0]), round(box[1]), round(box[2]), round(box[3])
    kind, *serve = name.split("+")
    lo = 9 if kind == "flats" else SCRAP if min(w, h) < 4 else 3 if kind in ("boxes", "shed") or min(w, h) < 5 or w * h < 40 else 5
    ground_ = shape or {(i, j) for i in range(w) for j in range(h)}
    left = {(i, j) for i, j in ground_ if 4 < x + i < n - 5 and 4 < y + j < n - 5
            and not any(taken[y + j + b][x + i - 1:x + i + 2] != b"\0\0\0" for b in (-1, 0, 1))}
    done, all_ = 0, len(ground_)
    if kind not in ("flats", "boxes", "shed") and lo >= 5 and all_ >= 80 and max(w, h) <= plangen.BIG:  # one building with a corner cut off rather than several with lanes between them
        one, parts = _winged(left, lo, all_)
        if len(parts) > 1:
            i, j = min(u for u, _ in one), min(v for _, v in one)
            a, b = max(u for u, _ in one) + 1 - i, max(v for _, v in one) + 1 - j
            if _own(out, plans_, name, fl, (x + i, y + j, a, b), taken, n, x0, y0, frozenset((u - i, v - j) for u, v in one), rnd, False, 1):
                return True
    for _ in range(8):
        fits = [(i, j, min(a, plangen.BIG), min(b, plangen.BIG)) for i, j, a, b in roofs.wings(left) if min(a, b) >= lo and (kind != "flats" or max(a, b) >= plangen.BLOCK_W[0])]
        if not fits:
            break
        i, j, a, b = max(fits, key=lambda q: min(q[2:]) * max(q[2:]) ** (1.5 if max(w, h) > 6 * min(w, h) else 1) if kind != "flats" else min(20, min(q[2:])) * max(q[2:]))
        if done and a * b < max(20, .06 * all_):
            break
        left -= {(u, v) for u in range(i - 2, i + a + 2) for v in range(j - 2, j + b + 2)}
        spot = (x + i, y + j, a, b - 1) if kind == "flats" and a >= b else (x + i, y + j, a - 1, b) if kind == "flats" else (x + i, y + j, a, b)  # room for the balconies
        if _own(out, plans_, "+".join([kind, *(serve if not done or _shops(serve) else [])]), fl, spot, taken, n, x0, y0, None, rnd, False, 1.5):  # where it was found free, in line with the others
            done += a * b
    return done > 0


def _at_home(out, plans_, name, fl, box, shape, taken, n, x0, y0, rnd, least: float = .45) -> bool:
    """The biggest box free of streets and neighbours whose middle is the middle of the building, AT_HOME squares more or less.
    least: how much of the two must be the same."""
    x, y, w, h = round(box[0]), round(box[1]), round(box[2]), round(box[3])
    kind, edge = name.split("+")[0], 3
    lo = 9 if kind == "flats" else SCRAP if min(w, h) < 4 else 3 if kind in ("boxes", "shed") or min(w, h) < 5 or w * h < 40 else 4 if w * h < 90 else 5
    if fl > 3:
        lo = max(lo, 7 if fl > 5 or kind in ("flats", "home") else 5)
    if min(x, y) < 8 or x + w > n - 8 or y + h > n - 8 or max(w, h) > plangen.BIG or min(w, h) < lo:
        return False
    a, b, wide, tall = x - edge, y - edge, w + 2 * edge, h + 2 * edge
    size = len(shape) if shape else w * h
    mx, my = (sum(q[k] for q in shape) / size + .5 + edge if shape else (w, h)[k] / 2 + edge for k in (0, 1))
    lines = [0] * tall  # a byte for each square, so that bytes can look for the next wall
    full = (1 << 8 * (wide + 2)) - 1
    for i, j in shape or ():
        lines[j + edge] |= 1 << i + edge
    hit = [int.from_bytes(taken[j][a - 1:a + wide + 1].translate(ANY), "big") for j in range(b - 1, b + tall + 1)]
    hit = [v | v << 8 & full | v >> 8 for v in hit]
    hit = [p | q | r for p, q, r in zip(hit, hit[1:], hit[2:])]  # a square of room on each side
    best = None
    for high in range(h, lo - 1, -1):
        if best and high * w / max(size, high * w) < best[0]:
            break  # a lower one is no better
        for t in range(max(0, math.ceil(my - high / 2 - AT_HOME)), min(tall - high, math.floor(my - high / 2 + AT_HOME)) + 1):
            busy = 0
            for v in hit[t:t + high]:
                busy |= v
            row = busy.to_bytes(wide + 2, "big")[1:-1]
            off = abs(t + high / 2 - my)
            dx = math.sqrt(max(0, AT_HOME ** 2 - off * off))
            for m in sorted({int(mx), int(mx - dx), int(mx + dx)}):
                if not 0 <= m < wide or row[m]:
                    continue
                l, r = row.rfind(1, 0, m) + 1, row.find(1, m)
                r = wide if r < 0 else r
                if (l + r) / 2 - mx > dx:  # the longer end gives way until the middle is where it has to be
                    r = math.floor(2 * (mx + dx) - l)
                elif mx - (l + r) / 2 > dx:
                    l = math.ceil(2 * (mx - dx) - r)
                if r - l > w:
                    l = min(max(round(mx - w / 2), l), r - w)
                    r = l + w
                if r - l < lo:
                    continue
                if shape:
                    both = sum((v & ((1 << r - l) - 1) << l).bit_count() for v in lines[t:t + high])
                else:
                    both = max(0, min(r, edge + w) - max(l, edge)) * max(0, min(t + high, edge + h) - max(t, edge))
                like = both / (size + (r - l) * high - both) - .02 * math.hypot((l + r) / 2 - mx, off)
                if best is None or like > best[0]:
                    best = like, a + l, b + t, r - l, high
    if not best or best[0] < least:
        return False
    _, x, y, w, h = best
    if kind == "flats":  # room for the balconies
        if max(w, h) < plangen.BLOCK_W[0]:
            return False
        w, h = (w, h - 1) if w >= h else (w - 1, h)
    return _own(out, plans_, name, fl, (x, y, w, h), taken, n, x0, y0, None, rnd, False, AT_HOME)


ANY = bytes([0]) + bytes([1]) * 255


def _narrow(out, plans_, fl, box, shape, serve, taken, n, x0, y0, rnd) -> bool:
    """Between the walls of an old town only a strip is often left of a block of flats, too thin for a stairwell with flats on both sides:
    a house of up to three floors stands there, not a hole in the street."""
    paths = _paths_under(box, shape, taken, n)
    for x, y in paths:
        taken[y][x] = 0
    put = _carve(out, plans_, "+".join(["home", *serve]), max(1, min(fl, 3)), box, shape, taken, n, x0, y0, rnd)
    for x, y in paths:
        taken[y][x] = taken[y][x] or 4
    return put


def _slices(box: tuple, shape: frozenset | None, k: int) -> list[tuple]:
    """A long building as k shorter ones, each with its own part of the outline."""
    a, b, w, h = box
    long, out = 0 if w >= h else 1, []
    if not shape:
        return [((a + w * i / k, b, w / k, h) if w >= h else (a, b + h * i / k, w, h / k), None) for i in range(k)]
    side = max(q[long] for q in shape) + 1
    for i in range(k):
        some = [q for q in shape if side * i // k <= q[long] < side * (i + 1) // k]
        if not some:
            continue
        x, y = min(q[0] for q in some), min(q[1] for q in some)
        u, v = max(q[0] for q in some) - x + 1, max(q[1] for q in some) - y + 1
        out.append(((a + x, b + y, u, v), frozenset((p - x, q - y) for p, q in some) if len(some) < .97 * u * v else None))
    return out


def _rows(want: list) -> list:
    """Sheds and garages that stand wall to wall as one long building: between two buildings of the game there is always a gap, and a row
    of twenty narrow ones would lose every other."""
    out, small = [], []
    for q in want:
        t = q[7]  # a little building of no known use is a shed here, a house is never one
        plain = q[1] == "shed" or q[1] == "home" and q[0] < 45 and t["building"] == "yes" and not (t.get("addr:housenumber") or t.get("building:levels"))
        (small if plain and q[0] < 75 and not q[5] and not q[6] else out).append(q)
    rows = [[list(q[4]), [q]] for q in small]
    for _ in range(12):
        at: dict = {}
        for i, (b, _) in enumerate(rows):
            for u in range(int(b[0]) // 16, int(b[0] + b[2]) // 16 + 1):
                for v in range(int(b[1]) // 16, int(b[1] + b[3]) // 16 + 1):
                    at.setdefault((u, v), []).append(i)
        gone: set = set()
        for i, (b, some) in enumerate(rows):
            if i in gone:
                continue
            best = None
            for j in {j for u in range(int(b[0] - 2) // 16, int(b[0] + b[2] + 2) // 16 + 1) for v in range(int(b[1] - 2) // 16, int(b[1] + b[3] + 2) // 16 + 1) for j in at.get((u, v), ())}:
                c = rows[j][0]
                if j == i or j in gone or max(b[0], c[0]) - min(b[0] + b[2], c[0] + c[2]) > 1.5 or max(b[1], c[1]) - min(b[1] + b[3], c[1] + c[3]) > 1.5:
                    continue
                x, y = min(b[0], c[0]), min(b[1], c[1])
                w, h = max(b[0] + b[2], c[0] + c[2]) - x, max(b[1] + b[3], c[1] + c[3]) - y
                waste = w * h / sum(q[0] for q in some + rows[j][1])
                if waste < 1.3 and max(w, h) < 90 and (best is None or waste < best[0]):
                    best = (waste, j, [x, y, w, h])
            if best:
                rows[i] = [best[2], some + rows[best[1]][1]]
                gone.add(best[1])
        if not gone:
            break
        rows = [r for i, r in enumerate(rows) if i not in gone]
    for b, some in rows:
        if len(some) == 1:
            out.append(some[0])
        else:
            t = {TRUE: [r for q in some for r in q[7].get(TRUE, ())], "building": "garages" if len(some) > 2 or any(q[7]["building"] in ("garage", "garages") for q in some) else "shed", **({WHOSE: [(q[7][WHOSE], q[4]) for q in some]} if WHOSE in some[0][7] else {})}
            out.append([b[2] * b[3], "shed", 0, some[0][3], tuple(b), [], None, t])
    return out


def _settle(out: dict, got: tuple, taken: list, x0: int, y0: int, need: str = "") -> None:
    """A house of the game takes its place."""
    q, x, y, side, far = got
    w, h = q["box"][2:]
    for j in range(y - 1, y + h + 1):
        taken[j][x - 1:x + w + 1] = b"\2" * (w + 2)
    out["houses"].append({"src": q["src"], "bbox": [x + x0, y + y0, w, h], "side": side, "type": q["type"], "floors": q["floors"], "rooms": q["rooms"],
                          **({"need": need} if need else {})})
    out.setdefault("took", {})[id(out["houses"][-1])] = out["houses"][-1], q["used"], Used.cell(x, y)
    _count(out, {}, out["houses"][-1:], 1)
    out["lots"].append([x + x0 - 1, y + y0 - 1, w + 2, h + 2])
    if far is not None:
        _way(out, q, x, y, side, far, taken, x0, y0)


@lru_cache(maxsize=4096)
def _tries(losses: tuple, reach: int = 7) -> list[tuple[int, int, int]]:
    """(which size, squares aside) in the order a building tries them: a square aside is as bad as a twelfth of the building lost.
    losses: how much smaller each of its sizes is, in parts of 24."""
    return [q[1:] for q in sorted((math.hypot(i, j) + v / 2, nth, i, j) for nth, v in enumerate(losses) for i, j in ASIDE if i * i + j * j <= reach * reach)]


def _shops(serve: list) -> bool:
    """Several shops: each part of their building has them. A post office or a school is only in one."""
    return len(serve) > 1 and set(serve) <= set(needs.USUAL)


def _own(out: dict, plans_: dict, kind: str, fl: int, box: tuple, taken: list, n: int, x0: int, y0: int,
         shape: frozenset | None = None, rnd: random.Random | None = None, halves: bool = True, reach: float = 7) -> bool:
    """A building drawn to the size of the real one, its front to the nearest street. Here only its size and place; make() draws it.
    reach: so many squares it may go aside."""
    x, y, w, h = box
    wide, alike = w >= h, out.setdefault("alike", {})
    if shape and kind.split("+")[0] == "flats" and len(shape) > .6 * w * h and max(w, h) <= TOWER:  # a tower with cut corners: a plain one of its area
        k = math.sqrt(len(shape) / (w * h))
        mx, my = (sum(q[i] for q in shape) / len(shape) + .5 for i in (0, 1))
        for less in (1, .9, .8, .7):  # a little smaller rather than in two halves
            a, b = round(w * k * less), round(h * k * less)
            if _own(out, plans_, kind, fl, (x + min(max(mx - a / 2, 0), w - a), y + min(max(my - b / 2, 0), h - b), a, b), taken, n, x0, y0, None, rnd, False, reach):
                return True
        return False
    if shape and kind.split("+")[0] == "flats":  # a block of flats round a corner: _carve makes one for each side of it
        return False
    free = rnd is not None and kind.split("+")[0] not in ("flats", "boxes")  # its front may be any side
    what, *sells = kind.split("+")
    if free and _in_a_row(OWN.get(what, what), len(sells), round(max(w, h)), round(min(w, h)), fl):
        free = False  # each shop of a row has its door on the long side, even when the end is nearer to the street
    may = "snew" if free else "sn" if wide else "ew"
    if (told := _told(out, box)) and told in may:
        may = told
    far = {s: _far(box, s, taken, n) for s in may}
    side = min(far, key=lambda s: (far[s] is None, far[s] or 0))
    wide = side in "sn"
    front, deep = (w, h) if wide else (h, w)
    kind, *serve = kind.split("+")
    if shape and (kind == "boxes" or "church" not in serve[:1] and _in_a_row(OWN.get(kind, kind), len(serve), round(front), round(deep), fl)):
        if len(shape) < .75 * w * h:  # drawn as a box it would fill the yard
            return False
        shape = None
    more = "".join(f"+{q}" for q in serve)
    flats = kind == "flats" and front >= plangen.BLOCK_W[0] and deep < plangen.BLOCK_H[1] + 3
    least = SCRAP if rnd and round(min(w, h)) < 3 and kind != "boxes" else 3
    lo, hi = (plangen.BLOCK_H if flats else (least if rnd else 5, plangen.BIG))
    sizes = []
    for less in (0, 1, 2, 3, 4) if rnd else (0, 2, 4):
        if rnd:  # to the square
            a, b = round(min(front, plangen.BIG)) - less, max(lo, min(hi, round(deep) - less // 2))
            if kind in ("shed", "boxes") and not shape and a >= 8:  # a few sizes do for all of them
                a -= a % (4 if kind == "boxes" else 2)
        else:
            a, b = int(min(front, plangen.BIG) - less) // 3 * 3, max(lo, min(hi, int(deep - less / 2)) // 2 * 2)
        if a < (plangen.BLOCK_W[0] if flats else least if rnd else 6):
            break
        if fl > 3 and not flats and min(a, b) < (7 if fl > 5 or kind in ("flats", "home") else 5):  # a scrap of a block as high as the block: a pole
            break
        if shape and (a, b) != (round(front), round(deep)):  # another size than the outline has
            if len(shape) < .75 * w * h:  # its box would fill the yard
                break
            shape = None
        # each different drawing takes time: enough of them (the small ones are quick, and there are few kinds of them)
        full = n <= 2048 and kind not in ("shed", "boxes") and sum(len(v) for q, v in alike.items() if q[0][:5] not in ("shed", "boxes", "house")) >= PLANS_MAX
        if full and shape and kind == "home":
            shape = None
        key = ((kind if flats else OWN[kind]) + more, a, b, min(fl, plans.MAX_Z + 1), TURN[side],
               *([outline.text(outline.turn(shape, round(w), round(h), -TURN[side]), b)] if shape else []))
        if kind == "home":
            key = (f"house{rnd.randrange(3) if rnd else 0}", *key[1:])
        if key not in plans_ and full and kind != "home":  # the nearest that is not bigger
            near = [q for q in alike.get((key[0], *key[3:5]), ()) if (q[0], *q[3:]) == (key[0], *key[3:5]) and q[1] <= a and q[2] <= b and q[1] > .6 * a]
            if near:
                key = max(near, key=lambda q: q[1] * q[2])
                a, b = key[1:3]
            else:  # none yet: a plain box, there are few kinds of them
                shape, key = None, key[:5]
        bh = b + (flats and fl > 1)  # a row of balconies
        bw, bh = (a, bh) if wide else (bh, a)
        sizes.append((key, a, bw, bh, round(x + (w - bw) / 2), round(y + (h - bh) / 2)))
    whole = max((q[2] * q[3] for q in sizes), default=1)
    for nth, i, j in _tries(tuple(round(24 * (1 - q[2] * q[3] / whole)) for q in sizes), max(7, math.ceil(reach))):
        if i * i + j * j > reach * reach:
            continue
        key, a, bw, bh, X, Y = sizes[nth]
        i, j, k = X + i, Y + j, 3
        if i < k or j < k or i + bw + k > n or j + bh + k > n:
            continue
        if len(key) > 5:
            if any(any(taken[j + v][i + p:i + q]) for v, p, q in _form(*key[1:3], *key[4:6], 1)):
                continue
            for v, p, q in _form(*key[1:3], *key[4:6], 0):
                taken[j + v][i + p:i + q] = b"\2" * (q - p)
        else:
            if any(any(taken[v][i - 1:i + bw + 1]) for v in range(j - 1, j + bh + 1)):
                continue
            for v in range(j, j + bh):  # a square between two houses is enough; _houses() closes the ring round them at the end
                taken[v][i:i + bw] = b"\2" * bw
        out["houses"].append({"own": key, "bbox": [i + x0, j + y0, bw, bh], "side": side, "type": "home" if kind == "flats" else kind, "floors": fl, "rooms": 0,
                              **({"need": "+".join(serve)} if serve else {})})
        _count(out, plans_, out["houses"][-1:], 1)
        out["lots"].append([i + x0 - 1, j + y0 - 1, bw + 2, bh + 2])
        away = _far((i, j, bw, bh), side, taken, n)
        if flats and away and away <= 16:
            for sx, left, _ in plangen.sections(a):
                u = sx + left + 1
                u = u if side in "sw" else a - 1 - u
                ends = [((i + u + x0, (j - 1 - v if side == "n" else j + bh + v) + y0) if wide else ((i - 1 - v if side == "w" else i + bw + v) + x0, j + u + y0))
                        for v in (0, away)]
                out["yard"].append({"kind": "road", "surface": "asphalt_light", "width": 2, "points": [list(q) for q in ends]})
        return True
    wide = w >= h
    if halves and not rnd and (wide and w > 30 or not wide and h > 30) or halves and rnd and max(w, h) > 30:  # too long for what is free here: in two parts
        p, size = (x, w) if wide else (y, h)
        cut = p + size / 2
        halves = [(p, cut - p - 3), (cut + 3, p + size - cut - 3)]
        done = [_own(out, plans_, kind + (more if not i else ""), fl, (q, y, s, h) if wide else (x, q, w, s), taken, n, x0, y0, None, rnd) for i, (q, s) in enumerate(halves)]
        return any(done)
    return False


def _drawn(kind: str, a: int, b: int, fl: int, area, seed: int, basements: int = 0, **more) -> dict:
    """plangen.design without the cellar, with fewer floors, or without the outline, where the building is too small or too odd for them:
    the outline is the last to go."""
    last = None
    for cells, floors, under in ((q, f, u) for q, f in ((area, fl), (area, 1), (_inner(area), fl), (_inner(area), 1))
                                for u in sorted({basements, 0}, reverse=True)):
        try:
            p = plangen.design(kind, a, b, floors, under, seed=seed, furniture=False, cells=cells, **more)
            if not plans.check(p)["warnings"]:
                return p if (cells, floors) == (area, fl) else {**p, "less": True}
            last = ValueError("a room no door leads to")
        except ValueError as e:
            last = e
    raise last


def own_shelf() -> Path:
    """Where the drawn buildings are kept on this computer (shelf.py)."""
    return planstore.CACHE / f"own-{__version__}-{MADE}.db"


def own_name(key: tuple, furniture: bool = True) -> str:
    name = "-".join(map(str, key if len(key) < 6 else (*key[:5], hashlib.md5(key[5].encode()).hexdigest()[:12])))
    return name + ("" if furniture else "-bare")


_drew: dict[str, bool] = {}  # what this run of the program has drawn: {own_name(): is it simpler than the real building}
_lost: set[str] = set()  # those of them there was no place for on the disk


def _shelve(name: str, p: dict, less_: bool = False) -> None:
    _drew[name] = less_
    (_lost.discard if shelf.put(own_shelf(), name, p, less_) else _lost.add)(name)


def own_news(key: tuple, furniture: bool = True) -> list:
    """What a helper tells the program after own_plan(): [[name, is it simpler, was there no place for it]]"""
    return [[n, _drew[n], n in _lost] for n in dict.fromkeys((own_name(key, furniture), own_name((*key[:4], 0, *key[5:]), furniture))) if n in _drew]


def own_jobs(keys) -> list[list]:
    """Jobs for the helpers (workers.py: plan). A building that stands looking several ways is drawn once and then turned: all its ways are one job,
    or two helpers would draw the same thing at the same time."""
    jobs_: dict[tuple, list] = {}
    for k in keys:
        jobs_.setdefault((*k[:4], *k[5:]), []).append(list(k))
    return list(jobs_.values())


def own_heard(news: list) -> None:
    for name, less_, lost in news:
        _drew[name] = less_
        (_lost.add if lost else _lost.discard)(name)


def less(key: tuple, kept: dict | None = None) -> bool:
    """The building of this key of _own could not be drawn as it is. kept: shelf.names()"""
    name = own_name((*key[:4], 0, *key[5:]))
    return bool(_drew.get(name) or (shelf.names(own_shelf()) if kept is None else kept).get(name))


def simpler(uses: list, known=()) -> list[str]:
    """What to tell of the buildings that could not be drawn with all their floors or with their outline. uses: [(a key of _own, how many)];
    known: keys that are known to be such though their plans are not kept any more."""
    kept = shelf.names(own_shelf())
    n = sum(k for key, k in uses if key in known or less(key, kept))
    notes = [f"Простіше, ніж насправді, намальовано будинків: {n}. Вони замалі або надто незвичні для своїх поверхів чи форми"] if n else []
    if lost := sum(own_name(key) in _lost for key, _ in uses):
        notes.append(f"Не збережено на диску намальованих будинків: {lost}. На диску бракує місця або він захищений від запису. На карті вони є, "
                     f"але наступна побудова триватиме довше. Звільніть місце на диску з текою {own_shelf().parent}")
    return notes


def own_plan(key: tuple, furniture: bool = True) -> dict:
    """The building of a key of _own: always the same, so it is kept for the next town."""
    kind, a, b, fl, turn, *shape = key
    f, name = own_shelf(), own_name(key, furniture)
    if p := shelf.get(f, name):
        return p
    if turn:  # the same building looking another way
        p = _crowned(kind, plans.clean(planparts.turned(own_plan((*key[:4], 0, *shape), furniture), turn)))
        _shelve(name, p)
        return p
    seed = a * 7 + b * 3 + fl + (1009 * int(kind[5:]) if kind[:5] == "house" else 0)
    try:
        p = _own_bare(kind, a, b, fl, shape, seed)
    except ValueError:  # one odd building must not stop a whole town: a plain one of the same size
        p = {**plangen.design("shop" if kind.split("+")[0] == "flats" else "house" if kind[:5] == "house" else "warehouse", a, b, 1, seed=seed, furniture=False, cells=_inner(outline.cells(shape[0]) if shape else None)), "less": True}
    less_ = bool(p.pop("less", False))
    p = _crowned(kind, plangen.finish(p, seed, furniture, plangen.copied_floors(0, max(map(int, p["levels"])))))
    _shelve(name, p, less_)
    return p


def _crowned(kind: str, p: dict) -> dict:
    return churches.crown(p) if "+church" in kind and kind[:5] != "flats" and "church" in {r["name"] for r in p["rooms"]} else p


def _inner(area) -> frozenset | None:
    """The largest rectangle of an outline: what a building that cannot be drawn along it stands on, for its corners may be somebody else's."""
    if not area:
        return None
    x, y, w, h = max(roofs.wings(area), key=lambda q: (q[2] * q[3], q))
    return frozenset((i, j) for i in range(x, x + w) for j in range(y, y + h))


def _in_a_row(kind: str, rooms: int, a: int, b: int, fl: int) -> bool:
    """Is it a row of shops (plangen.row)?"""
    return rooms > 1 and fl == 1 and (a >= 14 and b >= 6 or a >= 2 * plangen.STALL and b < 6 and kind == "shop") and kind in ("shop", "office", "warehouse", "industrial")


def _own_bare(kind: str, a: int, b: int, fl: int, shape: list, seed: int) -> dict:
    """The walls and rooms of own_plan."""
    area = outline.cells(shape[0]) if shape else None
    kind, *serve = kind.split("+")
    if serve[:1] == ["church"] and kind != "flats":
        p = churches.design(a, b, seed, area)
        return p if not plans.check(p)["warnings"] else churches.design(a, b, seed, _inner(area))
    rooms = [(needs.NEEDS[q]["main"], needs.NEEDS[q]["back"][0]) for q in serve]
    if kind == "boxes":
        return plangen.boxes(a, b, ("brick", "panel")[seed % 2], seed)
    elif kind[:5] == "house":
        return _drawn("house", a, b, fl, area, seed, basements=int(seed % 8 > 0 and a * b >= 40))  # nearly every house has a cellar
    elif kind == "shed":
        use = {"main": ("shed", "garagestorage", "shed")[seed % 3], "back": ("storage",)}
        return _drawn("shop", a, b, 1, area, seed, **use) if area else plangen.design("shop", a, b, 1, seed=seed, furniture=False, **use)
    elif kind == "flats":
        return plangen.block(a, b, fl, ("panel", "brick", "panel", "stone")[seed % 4], seed, stores=rooms)
    elif _in_a_row(kind, len(rooms), a, b, fl):
        return plangen.row(a, b, rooms, ("commercial", "brick", "modern")[seed % 3], seed)
    elif rooms:
        if kind == "office" and fl == 1:  # a church, a bank, a post office: the whole house is for that
            kind = "shop"
        return _serving(_drawn(kind, a, b, fl, area, seed, main=rooms[0][0], back=rooms[0][1:]), [r[0] for r in rooms])
    return _drawn(kind, a, b, fl, area, seed)


def _serving(p: dict, mains: list[str]) -> dict:
    """An office, a school or a clinic is drawn after its own plan, which knows nothing of the bank or the library in it:
    those get the largest rooms of the ground floor."""
    ground = Counter(v for row in p["levels"]["0"] for v in row if v)
    above = {v for z, rows in p["levels"].items() if z != "0" for row in rows for v in row}
    names = {r["name"] for r in p["rooms"]}
    free = [i for i, _ in ground.most_common() if not p["rooms"][i - 1]["name"].startswith(("hall", "bathroom", "lobby", "stair", "empty"))]
    for main, i in zip([q for q in dict.fromkeys(mains) if q not in names], free):
        room = {**p["rooms"][i - 1], "name": main}
        if i in above:
            p["rooms"].append(room)
            p["levels"]["0"] = [[len(p["rooms"]) if v == i else v for v in row] for row in p["levels"]["0"]]
        else:
            p["rooms"][i - 1] = room
    return p


def wealth(t: dict, kind: str, fl: int, rnd: random.Random) -> str:
    """rich, poor or "" (ordinary): by the year when the data has it, else high new-looking blocks are rich and those of 3-6 floors
    poor, and houses of a village as luck will have it."""
    if kind not in ("home", "flats"):
        return ""
    luck = rnd.random()
    year = next((int(q[0]) for k in ("start_date", "construction_date", "building:year") if (q := re.findall(r"(?:1[5-9]|20)\d\d", t.get(k, "")))), 0)
    if year:
        return "rich" if year >= 1996 else "poor" if year <= 1991 else ""
    if fl >= 7:
        return "rich"
    if kind == "flats" and fl >= 3:
        return "poor"
    return "rich" if luck < .2 else "poor" if luck < .5 else ""


def _told(out: dict, box: tuple) -> str | None:
    """The side a person wants the entrance of this building on."""
    x, y = box[0] + box[2] / 2, box[1] + box[3] / 2
    return next((s for a, b, r, s in out.get("fronts", ()) if math.dist((a, b), (x, y)) <= r), None)


def _far(box, side: str, taken: list, n: int, reach: int = 40) -> int | None:
    """Squares from this side of a box to the first way in front of its middle."""
    x, y, w, h = (round(v) for v in box)
    i, j = district.OUT[side]
    X, Y = (x + w // 2, y - 1 if j < 0 else y + h) if j else (x - 1 if i < 0 else x + w, y + h // 2)
    for k in range(reach):
        a, b = X + i * k, Y + j * k
        if not (0 <= a < n and 0 <= b < n):
            return None
        if taken[b][a] and taken[b][a] != HELD:
            return k if taken[b][a] in (1, 4) else None
    return None


def _best(pool: list, fl: int, box: tuple, taken: list, n: int, rnd: random.Random, reach: int = 8):
    """(house, x, y, side, squares to the street) most like the box, or None. reach: so far it may stand from its place."""
    x, y, w, h = box
    far = {s: _far(box, s, taken, n) for s in district.OUT}
    order = sorted((s for s in far if far[s] is not None), key=lambda s: far[s])
    rows, spot = [], Used.cell(x, y)
    for i, q in enumerate(pool):
        bw, bh = q["box"][2:]
        cost = abs(math.log(bw / w)) + abs(math.log(bh / h)) + .06 * q["used"][spot] + .1 * rnd.random()
        cost += (.6 if fl < 3 else .15) * min(3, abs(q["floors"] - fl)) if fl else 0
        if order:
            cost += 0 if q["side"] == order[0] else .3 if q["side"] in order else .8
        if cost < 2.2 and bw * bh < 2.6 * w * h + 30:
            rows.append((cost, i, q))
    k = district.MARGIN + district.CLEAR
    for _, _, q in sorted(rows, key=lambda r: r[:2])[:14]:
        bw, bh = q["box"][2:]
        X, Y = round(x + (w - bw) / 2), round(y + (h - bh) / 2)
        for i, j in ASIDE:
            if i * i + j * j > reach * reach:
                break
            a, b = X + i, Y + j
            if a < k or b < k or a + bw + k > n or b + bh + k > n:
                continue
            if any(any(taken[v][a - 1:a + bw + 1]) for v in range(b - 1, b + bh + 1)):
                continue
            return q, a, b, q["side"], _far((a, b, bw, bh), q["side"], taken, n)
    return None


def _led(q: dict, houses: list, dx: int, dy: int) -> dict | None:
    """A way of houses that go so many squares aside: it goes along, yet ends at the street where it did. None: nothing is left of it."""
    (a, b), (c, d) = q["points"][0], q["points"][-1]
    x, y, w, h = houses[0]["bbox"]
    if q["kind"] != "road":  # a driveway: the side away from the house stays
        up = q.get("dir") in ("N", "S")
        far = (c if a >= x + w else a) if not up else (d if b >= y + h else b)
        box = [a + dx, b + dy, c + dx, d + dy]
        k = (1 if up else 0) + (2 if far == (d if up else c) else 0)
        box[k] = far
        return {**q, "points": [box[:2], box[2:]]} if min(box[2] - box[0], box[3] - box[1]) >= 2 and max(box[2] - box[0], box[3] - box[1]) >= 4 else None
    off = lambda u, v: max(x - u, u - x - w + 1, 0) + max(y - v, v - y - h + 1, 0)  # noqa: E731
    flip = off(a, b) > off(c, d)
    (a, b), (c, d) = ((c, d), (a, b)) if flip else ((a, b), (c, d))
    near, end = [a + dx, b + dy], [c, d + dy] if b == d else [c + dx, d]
    if (end[0] - near[0]) * (c - a) + (end[1] - near[1]) * (d - b) <= 0:
        return None
    return {**q, "points": [near, end]}


def _way(out: dict, q: dict, x: int, y: int, side: str, far: int, taken: list, x0: int, y0: int) -> None:
    """A path from the front door to the street, a driveway from the garage."""
    w, h = q["box"][2:]
    door, porch = q["door"]
    i, j = district.OUT[side]

    def at(u, v):  # u along the front, v squares away from the wall
        return (x + u + x0, (y - 1 - v if j < 0 else y + h + v) + y0) if j else ((x - 1 - v if i < 0 else x + w + v) + x0, y + u + y0)
    if far > 16:
        return
    if far - porch >= 1:
        out["yard"].append({"kind": "road", "surface": "gravel", "width": 1, "points": [at(door, porch), at(door, far)]})
    if q["garage"] and far >= 5:
        a, b = q["garage"][0], max(q["garage"][1], q["garage"][0] + 2)
        p, e = at(a, 0), at(b, far - 1)
        out["yard"].append({"kind": "parking", "surface": "asphalt_light", "dir": side.upper(), "color": "", "zone": True,
                            "points": [[min(p[0], e[0]), min(p[1], e[1])], [max(p[0], e[0]), max(p[1], e[1])]]})


TREADS = (9, 6, 4)  # squares of a slanting fence between its corners, the best first
GAP, ALONE = 6, 24  # a gate or a path between two parts of one fence; the least that may stand on its own


def _aslant(a: list, b: list, free) -> list[tuple[int, int]]:
    """The corners a slanting part of a fence passes, in long steps: a step at every other square looks like a saw. Shorter ones only
    where something stands in the way of the long."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    far, less = max(abs(dx), abs(dy)), min(abs(dx), abs(dy))
    best = None
    for tread in TREADS if less else (far or 1, ):
        k = min(less, max(1, round(far / tread)))
        line, u, v = [tuple(a)], 0, 0
        for j in range(1, k + 1):  # along, then aside, the last time along to the end
            for u, v in ((round(far * (j - .5) / k), v), (round(far * (j - .5) / k), round(less * j / k))):
                x, y = (u, v) if abs(dx) >= abs(dy) else (v, u)
                line.append((a[0] + (x if dx >= 0 else -x), a[1] + (y if dy >= 0 else -y)))
        way = _steps([*line, tuple(b)])
        shut = sum(not free(*p) for p in way)
        if best is None or shut < best[0] - 1:
            best = shut, way
    return best[1]


ASIDE_BY = (0, -1, 1, -2, 2, -3, 3, -4, 4)  # how far a fence may move to go past the edge of a street


def _past_the_edge(part: list, free) -> list:
    """A fence along a street stands at its very edge, and the edge of a slanting street has teeth: they would cut the fence into
    bits. Such a stretch moves a little aside, as a whole, so that its steps stay long. Where it crosses a street it gains nothing."""
    pts = [part[0]]
    for a, b in zip(part, part[1:]):
        k = max(1, round(math.dist(a, b) / 32))
        pts += [(a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k) for i in range(1, k + 1)]
    sides, costs = [], []
    for a, b in zip(pts, pts[1:]):
        d = math.dist(a, b) or 1
        nx, ny = (a[1] - b[1]) / d, (b[0] - a[0]) / d
        k, far = max(1, round(d)), max(ASIDE_BY) + 1
        shut = {s: sum(not free(round(a[0] + (b[0] - a[0]) * i / k + nx * s), round(a[1] + (b[1] - a[1]) * i / k + ny * s)) for i in range(k + 1))
                for s in ((-1, 0, 1) if min(abs(nx), abs(ny)) > .05 else (0, ))}
        if any(shut.values()):
            shut = {s: sum(not free(round(a[0] + (b[0] - a[0]) * i / k + nx * s), round(a[1] + (b[1] - a[1]) * i / k + ny * s)) for i in range(k + 1))
                    for s in range(-far, far + 1)}
        sides.append((nx, ny))
        room = .5 if min(abs(nx), abs(ny)) > .05 else 0  # the steps of a slanting fence need a square on both sides
        costs.append([shut.get(s, 0) + room * (shut.get(s - 1, 0) + shut.get(s + 1, 0)) + .04 * d * abs(s) for s in ASIDE_BY])
    if not any(c[0] for c in costs):
        return part
    best, back = costs[0], []
    for row in costs[1:]:  # the cheapest way along, where a change of the side costs too
        from_ = [min(range(len(best)), key=lambda j: best[j] + 1.5 * abs(ASIDE_BY[j] - s)) for s in ASIDE_BY]  # noqa: B023
        back.append(from_)
        best = [v + best[j] + 1.5 * abs(ASIDE_BY[j] - s) for v, j, s in zip(row, from_, ASIDE_BY)]
    i = min(range(len(best)), key=best.__getitem__)
    way = [i]
    for from_ in reversed(back):
        way.append(i := from_[i])
    way.reverse()
    if not any(way):
        return part
    by = [ASIDE_BY[i] for i in way]
    out = []
    for i, p in enumerate(pts):
        near = [(sides[j], by[j]) for j in (i - 1, i) if 0 <= j < len(by)]
        out.append((p[0] + sum(s[0] * d for s, d in near) / len(near), p[1] + sum(s[1] * d for s, d in near) / len(near)))
    if part[0] == part[-1]:
        out[0] = out[-1] = ((out[0][0] + out[-1][0]) / 2, (out[0][1] + out[-1][1]) / 2)
    return simple(out, .5)


def _across(a: tuple, b: tuple, taken: list, walk: set, n: int) -> list[tuple[int, int]] | None:
    """A short fence that shuts the way between two houses, straight and from wall to wall, as near to its own place as it can be."""
    along = abs(b[0] - a[0]) >= abs(b[1] - a[1])
    for flat in (along, not along):  # the longer way of it first
        (u0, v0), (u1, v1) = sorted(((p[0], p[1]) if flat else (p[1], p[0])) for p in (a, b))
        if not (30 < min(u0, v0, v1) and max(u1, v0, v1) < n - 30):
            return None
        at = lambda u, v: taken[v][u] if flat else taken[u][v]  # noqa: E731, B023
        open_ = lambda u, v: not at(u, v) and not at(u, v - 1) and ((u, v) if flat else (v, u)) not in walk  # noqa: E731, B023
        mid, v = (u0 + u1) // 2, (v0 + v1) // 2
        for w in sorted(range(min(v0, v1), max(v0, v1) + 1), key=lambda w: abs(w - v)):
            lo = hi = mid
            while lo > u0 - 5 and open_(lo - 1, w):
                lo -= 1
            while hi < u1 + 5 and open_(hi, w):
                hi += 1
            if hi - lo >= 2 and all(2 in (at(u, w), at(u, w - 1)) for u in (lo - 1, hi)):
                return [(u, w) if flat else (w, u) for u in range(lo, hi + 1)]
    return None


def _fences(out: dict, fences: list, gates: list, taken: list, n: int, x0: int, y0: int) -> int:
    """Fences stop at what stands in their way; a gate of the data becomes a gate or a gap. A short one, drawn so or left of a
    longer by a street, stays only between two houses or other fences: alone it shuts nothing."""
    count, most, at = 0, _most(800, n), {}
    for g in gates:
        for i in range(int(g[0] - 2) // 16, int(g[0] + 2) // 16 + 1):
            for j in range(int(g[1] - 2) // 16, int(g[1] + 2) // 16 + 1):
                at.setdefault((i, j), []).append(g)
    walk: set = set()  # the paths and driveways of the houses: a fence leaves a gap there
    for q in out["yard"]:
        (a, b), (c, d) = q["points"][0], q["points"][-1]
        r = (q.get("width") or 1) // 2
        walk |= {(u - x0, v - y0) for u in range(min(a, c) - r, max(a, c) + r + 1) for v in range(min(b, d) - r, max(b, d) + r + 1)}
    free = lambda x, y: (x, y) not in walk and 0 < x < n and 0 < y < n and not taken[y][x] and not taken[y - 1][x] and not taken[y][x - 1]  # noqa: E731
    parts: list = []  # [(style, the squares of its runs)]
    for style, pts in join([(style, pts) for pts, style in fences]):
        for part in clip(simple(pts, 2), 2, n - 3):
            q = [[round(a), round(b)] for a, b in _past_the_edge(part, free)]
            way = [tuple(q[0])]
            for a, b in zip(q, q[1:]):
                for p in _aslant(a, b, free)[1:]:
                    if len(way) > 1 and way[-2] == p:  # back along itself after a sharp turn
                        way.pop()
                    else:
                        way.append(p)
            runs: list = []  # [where it begins, where it ends] in way
            for i, p in enumerate(way):
                if free(*p):
                    if runs and runs[-1][1] == i:
                        runs[-1][1] = i + 1
                    else:
                        runs.append([i, i + 1])
            whole_: list = []  # the runs with only gates and paths between them
            for v in (v for v in runs if v[1] - v[0] >= 5):
                if whole_ and v[0] - whole_[-1][-1][1] <= GAP:
                    whole_[-1].append(v)
                else:
                    whole_.append([v])
            parts += [(style, [way[i:j] for i, j in vs]) for vs in whole_]
    on: dict = {}  # {square: the parts on it}
    for i, (_, runs) in enumerate(parts):
        for p in (p for now in runs for p in now):
            on.setdefault(p, set()).add(i)

    def held(i: int, p: tuple) -> bool:
        return any(taken[y][x] == 2 or on.get((x, y), {i}) != {i} for y in range(max(0, p[1] - 3), min(n, p[1] + 4)) for x in range(max(0, p[0] - 3), min(n, p[0] + 4)))
    for i, (style, runs) in enumerate(parts):
        if sum(map(len, runs)) < ALONE and runs[0][0] != runs[-1][-1] and (way := _across(runs[0][0], runs[-1][-1], taken, walk, n)):
            runs = [way]
        elif sum(map(len, runs)) < ALONE and runs[0][0] != runs[-1][-1] and not (held(i, runs[0][0]) and held(i, runs[-1][-1])):
            continue
        for now in runs:
            if len(runs) > 1 and len(now) < ALONE // 2 and not held(i, now[0]) and not held(i, now[-1]):  # a bit between two gaps that touches nothing
                continue
            if count < most and len(out["lines"]) + len(out["yard"]) + count < (roads.LINES_MAX if n <= 2048 else _most(LINES_MAX, n) * 3) - 100:
                line = [now[0]] + [b for a, b, c in zip(now, now[1:], now[2:]) if (b[0] - a[0], b[1] - a[1]) != (c[0] - b[0], c[1] - b[1])] + [now[-1]]
                single = roads.FENCES[style][5] is not None
                near = [i for i, p in enumerate(now[:-1]) if single and any(abs(p[0] - g[0]) + abs(p[1] - g[1]) < 2 for g in at.get((p[0] // 16, p[1] // 16), ()))]
                for k in range(0, len(line) - 1, roads.POINTS_MAX - 1):
                    whole = len(line) <= roads.POINTS_MAX
                    out["lines"].append(roads.make({"kind": "fence", "style": style, "group": "map", "points": [[a + x0, b + y0] for a, b in line[k:k + roads.POINTS_MAX]],
                                                    "gates": [{"at": near[0], "kind": "single"}] if near and whole else []}))
                    count += 1
    return count


YARDS = {"poultry": ((8, 8), "chain_low"), "chickensmall": ((8, 8), "wood_low"), "rabbitsmall": ((7, 7), "wood_low"), "pigonlyone": ((9, 9), "wood_high"), "turkeysmall": ((9, 9), "chain_low"),
         "sheepsmall": ((14, 10), "wood_low"), "cow": ((30, 24), "wire"), "pig": ((24, 20), "wood_high"), "sheep": ((30, 24), "wood_low"), "chicken": ((16, 16), "chain_low")}


def _gardens(im, houses: list, belts: list, sky: dict, taken: list, scale: float, x0: int, y0: int, rnd: random.Random) -> int:
    """Ploughland the satellite sees between small houses: kitchen gardens."""
    from PIL import Image, ImageDraw
    step, k = satellite.step(im.width), sky["cover"].width
    lived = Image.new("L", (k, k), 0)
    pen = ImageDraw.Draw(lived)
    for rings, _, t in belts:
        if t.get("landuse") in ("residential", "allotments"):
            for ring in rings:
                pen.polygon([(x / step, y / step) for x, y in ring], fill=255)
    box = lambda h: (h["bbox"][0] - x0, h["bbox"][1] - y0, *h["bbox"][2:])  # noqa: E731
    small = [h["floors"] < 3 and h["type"] in ("home", "shed", "outbuilding") for h in houses]
    field = sky["cover"].point([255 if v == satellite.CROP else 0 for v in range(256)])
    return village.gardens(im, field, [box(h) for h, s in zip(houses, small) if s], [box(h) for h, s in zip(houses, small) if not s], lived, taken,
                           step, scale, rnd, {c: q[0] for c, q in ground.KINDS.items()})


def _paint(kind: str) -> str:
    """The colour of a building on the picture of the town: homes, sheds and garages, all others."""
    return "#b9795a" if kind in ("home", "flats") else "#9c958c" if kind in ("shed", "outbuilding", "boxes") else "#a08bb8"


def _yards(out: dict, belts: list, taken: list, n: int, x0: int, y0: int, rnd: random.Random) -> int:
    """Yards for livestock, fenced, with a gate: by the houses of villages and on the land of farms. Whether there are animals in one
    the game decides when it is first seen (sandbox: animals on ranches)."""
    homes = [h for h in out["houses"] if h["type"] == "home" and h["floors"] < 3]
    share = .3 if len(homes) < village.TOWN / 2 else .05  # a village or the outskirts of a town
    if out.get("whole", True):
        out.setdefault("facts", {})["yards"] = share
    else:
        share = out["facts"].get("yards", share)
    town: set = set()  # squares of 64 with blocks, shops and offices in them or beside them
    for h in out["houses"]:
        if h["floors"] > 2 or h["type"] not in ("home", "shed", "outbuilding", "farm", "boxes", "industry"):
            u, v = (h["bbox"][0] - x0) // 64, (h["bbox"][1] - y0) // 64
            town.update((u + a, v + b) for a in (-1, 0, 1) for b in (-1, 0, 1))
    want = [((h["bbox"][0] - x0 + h["bbox"][2] / 2, h["bbox"][1] - y0 + h["bbox"][3] / 2), max(h["bbox"][2:]) / 2 + 16, rnd.choice(("poultry", "chickensmall", "chickensmall", "rabbitsmall", "pigonlyone", "turkeysmall", "sheepsmall")))
            for h in homes if rnd.at(*h["bbox"][:2]).random() < (.02 if ((h["bbox"][0] - x0) // 64, (h["bbox"][1] - y0) // 64) in town else share)]
    for rings, _, t in belts:
        if t.get("landuse") == "farmyard" or t.get("landuse") == "animal_keeping":
            for g in rings:
                xs, ys = [p[0] for p in g], [p[1] for p in g]
                rnd.at(min(xs), min(ys))
                want.append((((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2), max(max(xs) - min(xs), max(ys) - min(ys)) / 2 + 12, rnd.choice(("cow", "cow", "pig", "sheep", "chicken"))))
    count = 0
    for (cx, cy), far, name in want:
        if count >= _most(200, n):
            break
        (w, h), style = YARDS[name]
        rnd.at(cx, cy)
        if rnd.random() < .5:
            w, h = h, w
        spots = [(round(cx + a * far - w / 2), round(cy + b * far - h / 2)) for r in (.6, 1) for a, b in ((r, r), (-r, r), (r, -r), (-r, -r), (0, r), (0, -r), (r, 0), (-r, 0))]
        rnd.shuffle(spots)
        for x, y in spots:
            if x < 4 or y < 4 or x + w + 4 > n or y + h + 4 > n or any(any(taken[j][x - 2:x + w + 3]) for j in range(y - 2, y + h + 3)):
                continue
            X, Y = x + x0, y + y0
            out["lines"].append(roads.make({"kind": "fence", "style": style, "group": "map", "points": [[X, Y], [X + w, Y], [X + w, Y + h], [X, Y + h], [X, Y]], "gates": [{"at": w // 2, "kind": "single"}] if roads.FENCES[style][5] is not None else [{"at": w // 2, "kind": "wide"}]}))
            out["zones"].append({**zones.make(zones.RANCH, name, rect=[X, Y, w, h]), "group": "map"})
            for j in range(y - 1, y + h + 2):
                taken[j][x - 1:x + w + 2] = b"\2" * (w + 3)
            count += 1
            break
    return count


def _steps(pts: list) -> list[tuple[int, int]]:
    """The corners a line passes, one step along an axis at a time."""
    out = [tuple(pts[0])]
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        x, y, dx, dy = ax, ay, abs(bx - ax), abs(by - ay)
        while (x, y) != (bx, by):
            if y == by or x != bx and (abs(x - ax) + 1) * dy <= (abs(y - ay) + 1) * dx:
                x += 1 if bx > ax else -1
            else:
                y += 1 if by > ay else -1
            out.append((x, y))
    return out


def _zones(belts: list, n: int, x0: int, y0: int) -> list[dict]:
    """What the land is for the game: towns, farms, woods (foraging, animals, stories)."""
    out = []
    for rings, holes, t in sorted(belts, key=lambda q: -_area(q[0])):
        kind = _tag(t, ZONES)
        for ring in rings if kind else ():
            pts = simple([(min(n, max(0, x)), min(n, max(0, y))) for x, y in ring[:-1]], 4)
            pts = [[round(x) + x0, round(y) + y0] for x, y in pts]
            pts = [p for i, p in enumerate(pts) if p != pts[i - 1]]
            if _area([pts + pts[:1]]) < 400 or len(out) >= _most(ZONES_MAX, n):
                continue
            try:
                out.append({**zones.make(kind, points=pts), "group": "map"})
            except ValueError:  # an outline that crosses itself after the cut
                continue
    return out


# ---------------------------------------------------------------- into the project

def _data_box(m: dict) -> list[float]:
    r = m["real"]
    if m.get("shape"):  # its rectangle, not the square
        f, (w, h) = frame_of(m), (v * C + 20 for v in m["cells"][2:])
        return f.round(-20, -20, w, h)
    if r["turn"] is not None:
        return frame_of(m).box(20)
    return Frame(r["lat"], r["lon"], math.ceil(m["size"] * math.sqrt(2)), r["scale"], 0).box(20)  # the turn is not known yet: a circle round the square holds any


def data(m: dict, agree: bool = False) -> dict:
    r, box = m["real"], _data_box(m)
    if r["file"]:
        return osm.from_file(r["file"], box)
    return overture.fill(footprints.fill(_from_net(box, agree), box, agree), box, agree)


def _from_net(box: list[float], agree: bool) -> dict:
    small = (box[2] - box[0]) * (box[3] - box[1]) <= SMALL * osm.PIECE[0] * osm.PIECE[1]
    if small:
        def files() -> bool:  # the files of the regions have it too
            try:
                some = regions.find(box, agree)
            except (ValueError, OSError):
                return False
            return bool(some) and sum(q["size"] for q in some if not q["have"]) <= (0 if first else 200e6)
        first = True
        if not (regions.any_here() and files()):  # not on this computer yet: ask the servers, but not for long
            first = False
            try:
                return osm.fetch(box, agree, lambda i, k: jobs.tell("data", i, k), 60)
            except osm.NoAnswer:
                if not files():
                    return osm.fetch(box, agree, lambda i, k: jobs.tell("data", i, k))
    return region_data(box, agree)


SMALL = 12  # pieces of osm.PIECE: a place bigger than this comes from the file of its region


def region_data(box: list[float], agree: bool) -> dict:
    some = regions.find(box, agree)
    items: dict = {}
    for i, q in enumerate(some):
        f = regions.download(q, agree, lambda a, b: jobs.tell("download", a, b))
        for v in osm.pbf_file(f, box, lambda a, b: jobs.tell("read", a, b)):
            if v["id"] not in items or osm._points(v) > osm._points(items[v["id"]]):
                items[v["id"]] = v
    day = max(time.strftime("%Y-%m-%d", time.gmtime(regions.file(q["key"]).stat().st_mtime)) for q in some)
    return {"items": list(items.values()), "date": day, "requests": len(some), "credit": osm.CREDIT}


def any_size() -> None:
    """Pillow refuses to cut or open a picture of more than 179 million points, and a town wider than 13 km is one. Pictures that a person
    gives are measured where they are opened (photos, owntiles)."""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None


def _made(opts: dict, agree: bool, draw: bool = False) -> tuple[dict, dict, dict]:
    m, d = settle(opts, agree)
    if not d["items"]:
        raise ValueError("Тут немає даних OpenStreetMap: виберіть інше місце")
    return m, d, (_all_ahead if draw and m["size"] > bigmap.RECORDS else _all_of)(m, d, agree)


_ahead: workers.Ahead | None = None


def _all_ahead(m: dict, d: dict, agree: bool) -> dict:
    """_all_of, and the helpers draw the houses while the rest of them is being placed: nearly all that are chosen at first stay.
    What they have not drawn by then is waited for by drawn_ahead()."""
    global _ahead
    drawn_ahead(stop=True)
    if workers.count() > 1:
        _ahead = workers.Ahead("plan")
        _ahead.have = set(shelf.names(own_shelf()))
        _ahead.start()
    try:
        return _all_of(m, d, agree)
    except BaseException:
        drawn_ahead(stop=True)
        raise
    finally:
        if _ahead:
            _ahead.close()


def _draw_soon(plans_: dict) -> None:
    if _ahead and not _ahead.closed:
        fresh = [k for k in plans_ if k not in _ahead.seen]
        _ahead.seen.update(fresh)
        _ahead.feed({tuple(map(tuple, v)): v for v in own_jobs(k for k in fresh if own_name(k) not in _ahead.have)})


def drawn_ahead(tell=None, stop: bool = False) -> None:
    """Wait until the helpers have drawn what _all_ahead() gave them, or stop them."""
    global _ahead
    now, _ahead = _ahead, None
    if now and stop:
        now.halt()
    elif now:
        now.rest(tell)


def _all_of(m: dict, d: dict, agree: bool, only: tuple | None = None, facts: dict | None = None) -> dict:
    """What stands on the map of a place, for its data. only: see convert()."""
    any_size()
    if fix := m["real"].get("fix"):
        d["items"] = [w for v in d["items"] if (w := mended(v, fix.get(v["id"])))]
    m["real"] |= {"date": d["date"], "credit": d["credit"]}
    items = [{**v, "tags": {**v["tags"], WHOSE: v["id"]}} if v["tags"].get("building", "no") != "no" else v for v in d["items"]]
    q = convert(items, m, (lambda f: satellite.on_map(f, True)) if agree else None, only, facts)
    if n := sum(v["id"][:5] == "seen/" for v in d["items"]):
        q["notes"].append(f"Будинків, яких немає в OpenStreetMap, додано за знімками згори: {n}")
    elif d.get("bare"):
        q["notes"].append("В OpenStreetMap тут майже немає будинків, а сервер із будинками за знімками згори не відповів: спробуйте пізніше")
    if d.get("places"):
        q["notes"].append(f"Крамниць, закладів і лікарів, яких немає в OpenStreetMap, взято з Overture Maps: {d['places']}")
    if seen := m["real"].pop("seen", ""):
        m["real"]["credit"] = d["credit"] = f"{d['credit']}; {seen}"
    if m.get("shape"):
        own = newmap.own_cells({"new_map": m})
        q["houses"] = [h for h in q["houses"] if (h["bbox"][0] // C, h["bbox"][1] // C) in own]
        q["decor"] = [v for v in q["decor"] if (v["x"] // C, v["y"] // C) in own]
    _tally(m, near(d["items"], frame_of(m), only) if only else d["items"], q)
    f, x0, y0, own = frame_of(m), m["cells"][0] * C, m["cells"][1] * C, newmap.own_cells({"new_map": m})
    m["real"]["places"] = services.places(d["items"], f.put, m["size"], lambda x, y: (int(x + x0) // C, int(y + y0) // C) in own)  # compared with the finished map
    return q


# what a person can make of a building that is not right: {"gone": True} or any of {"kind", "floors", "front"}
KINDS_OF = {"house": "house", "flats": "apartments", "shop": "retail", "office": "office", "works": "industrial", "school": "school", "hospital": "hospital",
            "church": "church", "garages": "garages", "shed": "shed", "barn": "barn"}


def fixed(q: dict) -> dict:
    """A correction that holds; ValueError says what is wrong."""
    if q.get("gone"):
        return {"gone": True}
    out = {}
    if q.get("kind"):
        if q["kind"] not in KINDS_OF:
            raise ValueError("Немає такого виду будівлі")
        out["kind"] = q["kind"]
    if q.get("floors"):
        if not 1 <= int(q["floors"]) <= plans.MAX_Z:
            raise ValueError(f"Поверхів може бути від 1 до {plans.MAX_Z}")
        out["floors"] = int(q["floors"])
    if q.get("front"):
        if q["front"] not in TURN:
            raise ValueError("Сторона входу: n, e, s або w")
        out["front"] = q["front"]
    return out


def mended(v: dict, fix: dict | None) -> dict | None:
    """A building of the data as a person has corrected it; None: it is not there at all."""
    if not fix or "rings" not in v:
        return v
    if fix.get("gone"):
        return None
    t = dict(v["tags"])
    if fix.get("kind"):
        t = {k: w for k, w in t.items() if k.startswith(("building:", "roof:", "addr:", "name"))} | {"building": KINDS_OF[fix["kind"]]}
    if fix.get("floors"):
        t = {k: w for k, w in t.items() if k not in ("height", "building:height", "est_height", "building:min_level", "min_height")} | {"building:levels": str(fix["floors"])}
    if fix.get("front"):
        t[FRONT] = fix["front"]
    return {**v, "tags": t}


def near(items: list[dict], f: Frame, box: tuple, more: int = 64) -> list[dict]:
    """Those of the data that lie in a box of the map, or more squares from it."""
    a, b, c, d = box[0] - more, box[1] - more, box[2] + more, box[3] + more
    out = []
    for q in items:
        pts = [f.put(p) for p in ([q["at"]] if "at" in q else q["line"] if "line" in q else [p for r in q["rings"] for p in r])]
        if pts and min(p[0] for p in pts) <= c and max(p[0] for p in pts) >= a and min(p[1] for p in pts) <= d and max(p[1] for p in pts) >= b:
            out.append(q)
    return out


def _tally(m: dict, items: list[dict], q: dict) -> None:
    """How many buildings of the data stand on the map: the numbers a person can check."""
    own, f = newmap.own_cells({"new_map": m}), frame_of(m)
    x0, y0 = m["cells"][0] * C, m["cells"][1] * C
    stand: list = [(h, of if isinstance(of, list) else [of]) for h in q["houses"] for of in [h.pop("of", None)] if of]
    there, real, fixed = {v for _, of in stand for v in of}, {}, q.pop("fixed", {})
    given = lost = 0
    if not m["real"].get("houses", True):
        items = []
    n = m["size"]
    for v in items:
        if "rings" not in v or v["tags"].get("building", "no") in NOT_BUILT | {"no"}:
            continue
        ring = [f.put(p) for p in v["rings"][0][:-1]]
        if ring and min(min(p) for p in ring) >= 6 and max(max(p) for p in ring) <= n - 7 and (int(x0 + sum(p[0] for p in ring) / len(ring)) // C, int(y0 + sum(p[1] for p in ring) / len(ring)) // C) in own:
            given += 1
            lost += v["id"] not in there
            real[v["id"]] = {**v, "tags": {**v["tags"], "building:levels": str(fixed[v["id"]])}} if v["id"] in fixed else v
    lost_, twice = lost, set()
    if lost and (twice := _twice(real, there, f)):
        given, lost = given - len(twice), lost - len(twice)
        q["notes"].append(f"Будівель, чиє місце в даних уже займає інша (намальовані двічі або одна всередині одної): {len(twice)}")
    q["count"] |= {"houses": len(q["houses"]), "tall": sum(h["floors"] > 2 for h in q["houses"]), "given": given, "lost": lost}
    if given:
        q["notes"].append(f"Будівель у даних: {given}, з них на карті: {given - lost} ({100 * (given - lost) / given:.1f} %). Решта менша за найменший будинок гри, стоїть просто на дорозі або зрослася із сусідньою")
        q["stand"], q["each"] = stand, {}
        q["real"] = {k: [f.whole(r) for r in v["rings"][:1]][0] for k, v in real.items() if k not in (twice if lost_ else ())}
        if t := _truth(m, real, stand, x0, y0, q["each"]):
            q["count"]["truth"] = t
            q["notes"].append(f"Точність: на своєму місці (до {NEAR} квадратів) стоять {t['place']} % будинків, форму й розмір мають {t['shape']} %")
            if not t["floors"]:
                q["notes"].append("Скільки поверхів у будинках, у даних не сказано: програма здогадалася сама. Виправити можна в «Чого немає на карті»")
            elif t["floors"] < .9 * t["all"]:
                q["notes"].append(f"Поверхи відомі для {t['floors']} будинків із {t['all']}, для решти програма здогадалася сама. Виправити можна в «Чого немає на карті»")
            if t["worst"]:
                q["notes"].append("Найбільше відрізняються від справжніх (x, y): " + "; ".join(f"{v['x']}, {v['y']}" for v in t["worst"][:6]))


TWICE = .9  # a building with so much of its ground under another one is the same ground drawn twice: only one of them can stand there


def _twice(real: dict, there: set, f: Frame) -> set:
    """The buildings of the data that do not stand on the map because one that does has their ground in the data as well."""
    at: dict[tuple, list] = {}
    flat = {v: [f._flat(p) for p in q["rings"][0]] for v, q in real.items()}
    for v in flat:
        if v in there:
            a, b, c, d = outline._box(flat[v])
            for i in range(int(a // C), int(c // C) + 1):
                for j in range(int(b // C), int(d // C) + 1):
                    at.setdefault((i, j), []).append(v)
    out = set()
    for v in flat.keys() - there:
        a, b, c, d = outline._box(flat[v])
        west, mine = math.floor(a) - 2, outline.rows(flat[v], math.floor(a) - 2)
        big = sum(r.bit_count() for r in mine.values())
        for o in at.get((int((a + c) / 2 // C), int((b + d) / 2 // C)), ()) if big else ():
            e, g, h, k = outline._box(flat[o])
            if e >= c or h <= a or g >= d or k <= b:
                continue
            low = min(west, math.floor(e) - 2)
            his = outline.rows(flat[o], low)
            for hole in real[o].get("holes") or []:
                ring = [f._flat(p) for p in hole]
                for y, gone in outline.rows(ring, min(low, math.floor(outline._box(ring)[0]))).items():
                    his[y] = his.get(y, 0) & ~gone
            if sum(((r << (west - low)) & his.get(y, 0)).bit_count() for y, r in mine.items()) >= TWICE * big:
                out.add(v)
                break
    return out


NEAR, LIKE = 3, .7  # a building is in its place within so many squares, and has its shape when so much of the two is the same


def _truth(m: dict, real: dict, stand: list, x0: int, y0: int, each: dict | None = None) -> dict:
    """How true the town is, building by building: the shares (%) that stand in their place and have their shape and size (each turned
    straight, as the game wants it), how many floors the data knows, and those that differ most: [{x, y, far, like, size}].
    each: gets {number of a building: (how far it stands, how alike it is)}."""
    f, group, sets = frame_of(m), {}, {}  # a row of garages is one house of several buildings, a long block several houses of one
    for h, of in stand:
        ids = [v for v in of if v in real]
        if not ids:
            continue
        one = {"ids": set(ids), "houses": [h]}
        for old in {id(group[v]): group[v] for v in ids if v in group}.values():
            one["ids"] |= old["ids"]
            one["houses"] += old["houses"]
            sets.pop(id(old))
        sets[id(one)] = one
        group |= dict.fromkeys(one["ids"], one)
    rows, known, same, n = [], 0, 0, 0
    for g in sets.values():
        rings = [f.whole(real[v]["rings"][0]) for v in g["ids"]]
        _, turn, ring = outline._turn(rings[0])
        west = math.floor(min(*(p[0] for r in (*rings, ring) for p in r), *(h["bbox"][0] - x0 for h in g["houses"]))) - 2
        own: dict[int, int] = {}  # {y: a bit for each square from west on}
        for r in rings:
            for y, v in outline.rows(r, west).items():
                own[y] = own.get(y, 0) | v
        has: dict[int, int] = {}
        for h in g["houses"]:
            x, y, w, k = h["bbox"]
            if len(h.get("own", ())) > 5:
                _, a, b, _, quarters, shape = h["own"]
                for i, j in outline.turn(outline.cells(shape), a, b, quarters):
                    has[y - y0 + j] = has.get(y - y0 + j, 0) | 1 << (x - x0 + i - west)
            else:
                for j in range(y - y0, y - y0 + k):
                    has[j] = has.get(j, 0) | ((1 << w) - 1) << (x - x0 - west)
        big, *a = outline.middle(own, west)
        many, *b = outline.middle(has, west)
        if not big or not many:
            continue
        far = math.dist(a, b)
        if len(rings) > 1:
            like = min(big, many) / max(big, many)
        else:
            v = real[next(iter(g["ids"]))]
            mid = tuple(sum(q) / 2 for q in zip(outline._box(rings[0])[:2], outline._box(rings[0])[2:]))
            straight = outline.rows(ring, west)
            for q in v.get("holes") or []:
                hole = f.whole(q)
                for s, r in ((own, hole), (straight, outline._turned(hole, turn, mid))):
                    first = min(west, math.floor(outline._box(r)[0]) - 2)
                    for y, gone in outline.rows(r, first).items():
                        s[y] = s.get(y, 0) & ~(gone >> (west - first))
            like = 0.0
            for q in (straight, own):
                big_, *c = outline.middle(q, west)
                if not big_:
                    continue
                dx, dy = round(b[0] - c[0]), round(b[1] - c[1])
                both = sum(((r << dx if dx >= 0 else r >> -dx) & has.get(y + dy, 0)).bit_count() for y, r in q.items())
                like = max(like, both / (big_ + many - both))
            if like < .95 and not v.get("holes"):
                like = max(like, outline.alike(rings[0], has))
            big = sum(r.bit_count() for r in own.values())
            if re.fullmatch(r"\d{1,2}", v["tags"].get("building:levels", "")) and int(v["tags"]["building:levels"]):
                known += 1
                same += max(h["floors"] for h in g["houses"]) == int(v["tags"]["building:levels"])
        n += 1
        rows.append((big, far, like, round(b[0]) + x0, round(b[1]) + y0))
        if each is not None:
            each |= dict.fromkeys(g["ids"], (round(far, 1), round(like, 2)))
    if not n:
        return {}
    bad = sorted((r for r in rows if r[0] >= 60 and (r[1] > 8 or r[2] < .5)), key=lambda r: -math.sqrt(r[0]) * (min(1, r[1] / 20) + 1 - r[2]))[:12]
    return {"place": round(100 * sum(r[1] <= NEAR for r in rows) / n), "shape": round(100 * sum(r[2] >= LIKE for r in rows) / n), "all": n, "floors": known, "floors_same": same,
            "worst": [{"x": x, "y": y, "far": round(far), "like": round(100 * like), "size": size} for size, far, like, x, y in bad]}


def preview(agree: bool = False, **opts) -> dict:
    """A picture of the map and what it has; writes nothing."""
    import base64
    import io

    from PIL import Image, ImageDraw
    m, d, q = _made(opts, agree)
    r = m["real"]
    im = _bare(_picture(m, q), m)
    if r.get("town"):
        f = frame_of(m)
        ImageDraw.Draw(im).line([f.put(p) for p in [*r["town"], r["town"][0]]], fill="#ffb02e", width=max(2, m["size"] // 340))
    for v in q["count"].get("truth", {}).get("worst", ()):  # those that differ most from the real ones
        x, y, k = v["x"] - m["cells"][0] * C, v["y"] - m["cells"][1] * C, max(math.sqrt(v["size"]), m["size"] / 90)
        ImageDraw.Draw(im).ellipse((x - k, y - k, x + k, y + k), outline="#ff4d4d", width=max(2, m["size"] // 400))
    if m["size"] > 1024:
        im = im.resize((round(1024 * im.width / max(im.size)), round(1024 * im.height / max(im.size))), Image.LANCZOS if m["size"] <= 4096 else Image.BOX)
    out = io.BytesIO()
    im.save(out, "PNG")
    return {"cells": m["cells"], "png": base64.b64encode(out.getvalue()).decode("ascii"), "turn": m["real"]["turn"], "count": q["count"], "notes": q["notes"],
            "credit": d["credit"], "date": d["date"], "estimate": bigmap.estimate(m["size"], q["count"]["buildings"], m["alone"], len(newmap.own_cells({"new_map": m}))),
            "lat": r["lat"], "lon": r["lon"], "size": m["size"], "outside": outside(d["items"], m),
            "side": [v * C for v in m["cells"][2:]], "extra": r.get("extra") or [],
            "grid": _grid(m)}


GRID = 32  # the picture of a preview knows the latitude and longitude of so many steps each way


def _grid(m: dict) -> list:
    """Rows of [lat, lon] over the picture: where quarters are straightened, three corners do not tell a point any more."""
    f, w, h = frame_of(m), m["cells"][2] * C, m["cells"][3] * C
    return [[[round(v, 6) for v in f.back(w * i / GRID, h * k / GRID)[::-1]] for i in range(GRID + 1)] for k in range(GRID + 1)]


def _bare(im, m: dict):
    """The picture of a map cut to its cells; what is not in it is dark."""
    if not m.get("shape"):
        return im
    im = im.crop((0, 0, *(v * C for v in m["cells"][2:])))
    for j, row in enumerate(m["shape"]):
        for i, v in enumerate(row):
            if v == "0":
                im.paste((34, 36, 38), (i * C, j * C, i * C + C, j * C + C))
    return im


def _picture(m: dict, q: dict):
    from PIL import ImageDraw
    x0, y0 = (v * C for v in m["cells"][:2])
    im = q["raster"].copy()
    im.putpalette(newmap._palette(m["ground"]))
    im = im.convert("RGB")
    pen = ImageDraw.Draw(im)
    for r in q["lines"] + q["yard"]:
        pts = [(x - x0, y - y0) for x, y in r["points"]]
        if r["kind"] == "parking":
            pen.rectangle([*pts[0], *pts[1]], fill="#8d8b87")
        elif r["kind"] == "fence":
            pen.line(pts, fill="#6d5a40")
        else:
            pen.line(pts, fill="#3a3330" if r["kind"] == "rail" else ground.KINDS[r["surface"]][2], width=max(1, r.get("width", 3)), joint="curve")
    for h in q["houses"]:
        x, y, w, k = h["bbox"]
        if len(h.get("own", ())) > 5:  # not a plain rectangle
            _, a, b, _, turn, shape = h["own"]
            pen.point([(x - x0 + i, y - y0 + j) for i, j in outline.turn(outline.cells(shape), a, b, turn)], fill=_paint(h["type"]))
            continue
        pen.rectangle([x - x0, y - y0, x - x0 + w - 1, y - y0 + k - 1], fill=_paint(h["type"]), outline="#4a2f26")
    return im


def _fewer(before: str, now: str) -> list[str]:
    """What to tell when a town is made again without some of the data it had: the floors of many houses come from them. Both are credits."""
    lost = [q.split(" (")[0].strip() for q in before.split("; ") if q not in now.split("; ")]
    return ["Цього разу немає частини даних, з якими це місце будувалося раніше: " + "; ".join(lost)
            + ". Висота й призначення деяких будинків можуть змінитися"] if lost else []


def again(p: dict, agree: bool = False) -> dict:
    """The big map of the project made anew at the same place, with what the data and the program know today. What a person has added
    (buildings, lines, zones, starting points) stays; the road to the game's world is laid anew by the caller."""
    from . import history, link
    m = json.loads(json.dumps(p.get("new_map") or {}))
    if not m.get("city") or not m.get("real"):
        raise ValueError("Зробити заново можна лише карту справжнього міста чи села")
    old = placement.MODS_DIR / p["mod_id"] / bigmap.DIR / m.pop("city")
    m.pop("road", None)
    if town := bigmap._load(old / "town.json") if (old / "town.json").exists() else None:
        m["real"]["town"] = town
    if m.get("shape"):
        m["shape"] = _no_holes(m["shape"])
    d = data(m, agree)
    if not d["items"]:
        raise ValueError("Тут немає даних OpenStreetMap: виберіть інше місце")
    before = m["real"].get("credit", "")
    q = _all_ahead(m, _town_only(d, m) if town else d, agree)
    q["notes"] += _fewer(before, m["real"]["credit"])
    m["real"].pop("town", None)
    link.drop(p)
    out = _big(p, m, q, town)
    history.clean_bases(p["mod_id"], old, m["city"])
    return out


def _big(p: dict, m: dict, q: dict, town: list | None) -> dict:
    """Write a big map down for the helpers that make its parts."""
    big = _bare(_picture(m, q), m)
    name = bigmap.split(p, m, q)
    d = placement.MODS_DIR / p["mod_id"] / bigmap.DIR / name
    if town:
        bigmap._save(d / "town.json", town)
    bigmap._save(d / services.FILE, m["real"].pop("places", []))
    bigmap._save(d / streetnames.NAMES, q["names"])
    quarter.save(d, quarter.record(m, q))
    k = min(1, 4096 / max(big.size))
    big.resize((round(big.width * k), round(big.height * k))).save(d / "map.png")
    bigmap.pictures(d, big, m.get("shape"))
    at = _start(m, q)
    out = {"count": q["count"], "notes": q["notes"]}
    q.clear()
    m["city"] = name
    p["new_map"] = m
    if not p.get("spawn_points"):
        p["spawn_points"] = [{"x": at[0], "y": at[1], "z": 0, "room": ""}]
    return {"cells": m["cells"], "squares": len(newmap.own_cells(p)) * C * C, "spawn": list(at), "turn": m["real"]["turn"], **out, "credit": m["real"]["credit"], "base": name}


def make(p: dict, agree: bool = False, **opts) -> dict:
    """Give an empty project the map of a real place."""
    if p.get("new_map"):
        raise ValueError("У цьому проєкті вже є нова карта")
    if not opts.get("fit") and (m := options(**{k: v for k, v in opts.items() if k != "fit"}))["alone"]:
        newmap._only_own(p, m)  # before a long download
    m, _, q = _made(opts, agree, True)
    if m["alone"]:
        newmap._only_own(p, m)
    town = m["real"].pop("town", None)
    n = m["size"]
    if n > bigmap.RECORDS:
        return _big(p, m, q, town)
    n //= C
    g = {}
    for i in range(n):
        for j in range(n):
            raw = q["raster"].crop((i * C, j * C, i * C + C, j * C + C)).tobytes()
            if any(raw):
                g[f"{m['cells'][0] + i},{m['cells'][1] + j}"] = ground.pack(raw)
    if g:
        p.setdefault("ground", {}).setdefault("cells", {}).update(g)
    m["names"] = q["names"]
    m["kept"] = {k: v if k in ("fix", "real") else [] for k, v in quarter.record(m, q).items()}
    p["new_map"] = m
    at = _start(m, q)
    if q["houses"]:
        drawn: dict = {}
        uses = Counter(tuple(h["own"]) for h in q["houses"] if h.get("own"))
        for h in q["houses"]:
            if key := h.pop("own", None):
                if key not in drawn:
                    drawn[key] = planstore.add(p, own_plan(key))
                r, b = drawn[key]
                _where(h, b)
                h |= {"src": h["bbox"][:2], "source": planstore.source(r), "type": b["type"], "floors": b["floors"], "rooms": r["rooms"]}
        q["notes"] += simpler(list(uses.items()))
    lay(p, q)
    if q["zones"]:
        p["game_zones"] = p.get("game_zones", []) + q["zones"]
    p.setdefault("spawn_points", []).append({"x": at[0], "y": at[1], "z": 0, "room": ""})
    return {"cells": m["cells"], "squares": m["size"] ** 2, "spawn": list(at), "turn": m["real"]["turn"], "count": q["count"], "notes": q["notes"], "credit": m["real"]["credit"]}


def _where(h: dict, b: dict) -> None:
    """A house h that could not be drawn along its whole outline stands where its rooms are in it, not in the corner of its box."""
    x, y, w, l = b["bbox"]  # noqa: E741
    if x or y:
        h["bbox"] = [h["bbox"][0] + x, h["bbox"][1] + y, w, l]


def _start(m: dict, q: dict) -> tuple[int, int]:
    """Where the player appears: in the open, among the homes, not far from the middle."""
    n, raw, (x0, y0) = m["size"], q["raster"].tobytes(), (v * C for v in m["cells"][:2])
    busy = [bytearray(n) for _ in range(n)]
    for h in q["houses"]:
        x, y, w, k = h["bbox"]
        for j in range(max(0, y - y0 - 1), min(n, y - y0 + k + 1)):
            busy[j][max(0, x - x0 - 1):x - x0 + w + 1] = b"\1" * len(busy[j][max(0, x - x0 - 1):x - x0 + w + 1])

    class Taken:
        def __contains__(self, at):
            return bool(busy[at[1]][at[0]])
    homes = [(h["bbox"][0] - x0 + h["bbox"][2] // 2, h["bbox"][1] - y0 + h["bbox"][3] // 2) for h in q["houses"] if h["type"] == "home"]
    near = Counter((x // 128, y // 128) for x, y in homes)
    best = max(homes, key=lambda v: (min(8, near[v[0] // 128, v[1] // 128]) - 16 * math.dist(v, (n / 2, n / 2)) / n, v), default=None)
    return newmap.start(m, [raw[j * n:(j + 1) * n] for j in range(n)], Taken(), best)


def lay(p: dict, q: dict) -> None:
    """Put the streets, trees and houses of a plan into a project whose ground is painted already."""
    m = p["new_map"]
    p["lines"] = p.get("lines", []) + q["lines"]
    if q["lines"]:
        roads.clear_way(p, q["lines"])
    if q["decor"]:
        p["decor"] = p.get("decor", []) + q["decor"]
    if q["houses"]:
        district.settle(p, {"houses": q["houses"], "lines": q["yard"], "decor": [], "lots": q.get("lots", []), "rect": [v * C for v in m["cells"]], "rules": {}}, real=True)
    if not p["lines"]:
        p.pop("lines")


def credit(p: dict) -> str:
    return ((p.get("new_map") or {}).get("real") or {}).get("credit", "")
