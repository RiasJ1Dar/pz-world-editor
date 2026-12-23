"""A new map made of a real place: OpenStreetMap data (osm.py) becomes ground, streets, rails, fences and houses of the game.

The place is a square round a centre: size squares of the map, scale metres in each. Houses and streets of the game stand
along the axes of the map, so the place is turned until most of its streets do too, and streets that are nearly straight
are straightened (never by more than SHIFT squares). A real building gives way to a house of the game that is most like it
in size, use and floors and looks at the nearest street. Everything goes into the usual layers of the project; the houses
are a district of their own ("real": true). project["new_map"]["real"] remembers where the data comes from.
"""
from __future__ import annotations

import math
import random
import re

from . import basecell, decor, district, ground, newmap, osm, roads, zones

C = 256
SHIFT, HOUSES_MAX, LINES_MAX, TREES_MAX, ZONES_MAX = 8, 700, 2200, 2500, 300
DEFAULTS = {"size": 512, "scale": 1.0, "turn": None, "look": "mixed", "zombies": 90, "houses": True, "paths": True, "fences": True, "seed": 1}
CLASS_WIDTH = {"motorway": 24, "trunk": 16, "primary": 12, "secondary": 9, "tertiary": 7, "service": 3.5, "track": 3, "pedestrian": 9, "steps": 2}
WALK = {"footway", "path", "cycleway", "bridleway", "pedestrian", "steps", "corridor"}
NO_ROAD = {"proposed", "construction", "elevator", "platform", "corridor", "razed", "abandoned", "raceway", "bus_stop", "rest_area", "services"}
SOFT = {"unpaved": "dirt", "dirt": "dirt", "earth": "dirt", "ground": "dirt", "mud": "dirt", "grass": "dirt_grass", "sand": "sand", "gravel": "gravel",
        "fine_gravel": "gravel", "compacted": "gravel", "pebblestone": "gravel", "wood": "gravel"}
WATER_WIDTH = {"river": 14, "canal": 9, "stream": 3, "ditch": 1.5, "drain": 1.5}
LAND = {("natural", "wood"): ground.FOREST, ("landuse", "forest"): ground.FOREST, ("natural", "scrub"): "grass_dark", ("natural", "heath"): "grass_light",
        ("natural", "grassland"): "grass", ("landuse", "meadow"): "grass", ("landuse", "grass"): "grass", ("landuse", "village_green"): "grass",
        ("landuse", "recreation_ground"): "grass", ("leisure", "park"): "grass", ("leisure", "garden"): "grass", ("leisure", "pitch"): "grass",
        ("leisure", "golf_course"): "grass", ("landuse", "cemetery"): "grass", ("landuse", "farmland"): "dirt_grass", ("landuse", "orchard"): "grass",
        ("landuse", "vineyard"): "dirt_grass", ("landuse", "farmyard"): "dirt_grass", ("natural", "beach"): "sand", ("natural", "sand"): "sand",
        ("leisure", "playground"): "sand", ("landuse", "quarry"): "gravel", ("landuse", "construction"): "dirt", ("landuse", "brownfield"): "dirt",
        ("landuse", "railway"): "gravel", ("natural", "bare_rock"): "gravel", ("natural", "scree"): "gravel"}
WET = {("natural", "water"), ("natural", "wetland"), ("natural", "bay"), ("landuse", "reservoir"), ("landuse", "basin"), ("waterway", "riverbank"), ("waterway", "dock"),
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
KIND_OF = {v: k for k, vs in BUILDING.items() for v in vs}
USE_OF = {v: k for k, vs in AMENITY.items() for v in vs}


# ---------------------------------------------------------------- where a point of the Earth lies on the map

class Frame:
    def __init__(self, lat: float, lon: float, size: int, scale: float, turn: float):
        self.lat, self.lon, self.size, self.scale, self.turn = lat, lon, size, scale, turn
        a = math.radians(lat)
        self.ky = 111132.92 - 559.82 * math.cos(2 * a) + 1.175 * math.cos(4 * a)  # metres in a degree
        self.kx = 111412.84 * math.cos(a) - 93.5 * math.cos(3 * a)
        self.c, self.s = math.cos(math.radians(turn)), math.sin(math.radians(turn))

    def put(self, p) -> tuple[float, float]:
        x, y = (p[0] - self.lon) * self.kx, (self.lat - p[1]) * self.ky
        return (x * self.c - y * self.s) / self.scale + self.size / 2, (x * self.s + y * self.c) / self.scale + self.size / 2

    def back(self, x: float, y: float) -> tuple[float, float]:
        x, y = (x - self.size / 2) * self.scale, (y - self.size / 2) * self.scale
        return self.lon + (x * self.c + y * self.s) / self.kx, self.lat - (y * self.c - x * self.s) / self.ky

    def box(self, more: float = 0) -> list[float]:
        n = self.size + more
        q = [self.back(x, y) for x in (-more, n) for y in (-more, n)]
        return [min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q)]


def options(lat, lon, size=512, scale=1.0, turn=None, look="mixed", zombies=90, houses=True, paths=True, fences=True, seed=1, alone=False, at=None,
            file=None, place="") -> dict:
    lat, lon, scale = float(lat), float(lon), float(scale)
    if not (-84 <= lat <= 84 and -179 <= lon <= 179):
        raise ValueError("Ділянка має лежати між 179° заходу й сходу та 84° півдня й півночі")
    if not .5 <= scale <= 4:
        raise ValueError("Масштаб: від 0,5 до 4 метрів у квадраті")
    if turn is not None and not -45 <= float(turn) <= 45:
        raise ValueError("Поворот: від -45 до 45 градусів")
    m = newmap.options(size=size, base="blank", look=look, seed=int(seed), forest=0, zombies=zombies, alone=alone, at=at)
    m["density"] = round(m["zombies"] / 12)
    m["real"] = {"lat": lat, "lon": lon, "scale": scale, "turn": None if turn is None else float(turn), "place": " ".join(str(place or "").split())[:120],
                 "houses": bool(houses), "paths": bool(paths), "fences": bool(fences), "file": file or None}
    return m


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
    return (3 if big else 1 if kind in ("service", "track") else 2), q


# ---------------------------------------------------------------- the place becomes a map

def _tag(t: dict, table) -> object:
    return next((table[k, t[k]] for k in ("landuse", "natural", "leisure", "waterway") if (k, t.get(k)) in table), None)


def _area(rings: list) -> float:
    return sum(abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:]))) / 2 for r in rings)


def convert(items: list[dict], m: dict) -> dict:
    """The data on the squares of the map m; writes nothing."""
    from PIL import Image, ImageDraw
    n, r = m["size"], m["real"]
    x0, y0 = (v * C for v in m["cells"][:2])
    f = Frame(r["lat"], r["lon"], n, r["scale"], 0)
    share = None
    if r["turn"] is None:
        r["turn"], share = street_turn(items, f)
        if share < .3:  # no street grid to follow
            r["turn"] = 0.0
    f = Frame(r["lat"], r["lon"], n, r["scale"], r["turn"])
    notes: list[str] = []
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

    land, wet, lots, homes, use_at, lines_, rails, fences, trees, belts, gates = [], [], [], [], [], [], [], [], [], [], []
    for q in items:
        t = q["tags"]
        if "at" in q:
            p = f.put(q["at"])
            if 0 <= p[0] < n and 0 <= p[1] < n:
                if t.get("natural") == "tree":
                    trees.append(p)
                elif t.get("barrier") in ("gate", "swing_gate", "lift_gate", "sliding_gate", "wicket_gate", "entrance"):
                    gates.append(p)
                elif use := _use(t):
                    use_at.append((p, use))
            continue
        if "rings" in q:
            rings, holes = ([[f.put(p) for p in ring] for ring in q[k]] for k in ("rings", "holes"))
            rings = [ring for ring in rings if inside(ring)]
            if not rings:
                continue
            if t.get("building", "no") != "no":
                homes += [(ring, t) for ring in rings]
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
        elif look := _look(t, r["scale"], m["look"]):
            if look[0] or r["paths"]:
                lines_.append((look, pts))
        elif t.get("barrier") in ("fence", "wall", "city_wall", "retaining_wall"):
            fences.append((pts, "concrete" if "wall" in t["barrier"] else {"chain_link": "chain_high", "metal": "iron_low", "wire": "wire", "barbed_wire": "wire"}.get(
                t.get("fence_type", ""), "wood_low")))
        elif t.get("natural") == "tree_row":
            for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                k = max(1, round(math.hypot(bx - ax, by - ay) / 6))
                trees += [(ax + (bx - ax) * i / k, ay + (by - ay) * i / k) for i in range(k)]

    for rings, holes, what in sorted(land, key=lambda q: -_area(q[0])):
        fill(rings, holes, ground.KINDS[what][0])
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
    if len(streets) > LINES_MAX:
        notes.append("Доріг забагато для одного проєкту: найдрібніші стежки пропущено")
        streets = streets[-LINES_MAX:]
    lines = [roads.make(q) for _, q in streets]
    taken = [bytearray(n) for _ in range(n)]  # 1: a way, 2: a house or its yard, 3: water
    way = roads.plan({"lines": lines})["road"] if lines else {}
    for y in range(n):
        for x in range(n):
            if raw[x, y] == water:
                taken[y][x] = 3
    for x, y in way:
        if x0 <= x < x0 + n and y0 <= y < y0 + n:
            taken[y - y0][x - x0] = 1
    for ring in lots:
        lines += _stalls(ring, taken, n, x0, y0)

    out = {"lines": lines, "houses": [], "lots": [], "yard": [], "decor": [], "zones": [], "notes": notes, "raster": im, "share": share,
           "count": {"streets": len(streets), "buildings": len(homes), "houses": 0, "fences": 0, "trees": 0}}
    if r["houses"] and homes:
        _houses(out, homes, use_at, belts, taken, m, r["scale"], x0, y0)
    if r["fences"]:
        out["count"]["fences"] = _fences(out, fences, gates, taken, n, x0, y0)
    spots = {(int(x), int(y)) for x, y in trees}
    for x, y in sorted(spots)[:TREES_MAX]:
        if 0 <= x < n and 0 <= y < n and not taken[y][x]:
            out["decor"].append({**decor.make(ground.TREES[(x + y) % len(ground.TREES)], x + x0, y + y0), "group": "map"})
    out["count"]["trees"] = len(out["decor"])
    out["zones"] = _zones(belts, n, x0, y0)
    return out


def _along(pts: list) -> list[tuple[int, int]]:
    out = []
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        k = max(abs(ax - bx), abs(ay - by), 1)
        out += [(round(ax + (bx - ax) * i / k), round(ay + (by - ay) * i / k)) for i in range(k + 1)]
    return out


def _stalls(ring: list, taken: list, n: int, x0: int, y0: int) -> list[dict]:
    """Rows of places for cars in a car park whose sides go along the axes."""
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
            if e - u < 5 or any(taken[y][x] for x in range(q[0], q[2] + 1) for y in range(q[1], q[3] + 1)):
                continue
            out.append(roads.make({"kind": "parking", "surface": "asphalt_light", "dir": "NW"[not wide], "group": "map",
                                   "points": [[q[0] + x0, q[1] + y0], [q[2] + x0, q[3] + y0]]}))
            for y in range(q[1], q[3] + 1):
                for x in range(q[0], q[2] + 1):
                    taken[y][x] = 1
    return out


def _use(t: dict) -> str | None:
    if t.get("shop"):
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
    if own in ("home", "shed", "farm", "industry", "education", "medical"):
        return own
    x0, x1, y0, y1 = min(p[0] for p in ring), max(p[0] for p in ring), min(p[1] for p in ring), max(p[1] for p in ring)
    for p, use in use_at:
        if x0 <= p[0] <= x1 and y0 <= p[1] <= y1 and _inside(p, ring):
            if use != "medical" or area > 200:  # a chemist's is a shop
                return use
            return "shop"
    if own:
        return own
    mid = ((x0 + x1) / 2, (y0 + y1) / 2)
    for rings, _, q in belts:
        if q.get("landuse") in ("industrial", "retail", "commercial", "farmyard") or q.get("amenity") in ("school", "hospital"):
            if any(_inside(mid, g) for g in rings):
                k = {"industrial": "industry", "retail": "shop", "commercial": "office", "farmyard": "farm"}.get(q.get("landuse")) or USE_OF[q["amenity"]]
                return "shed" if area < 35 else k
    levels = int(t["building:levels"]) if re.fullmatch(r"\d{1,2}", t.get("building:levels", "")) else 0
    return "shed" if area < 35 else "flats" if levels > 3 or area > 420 else "home"


def _houses(out: dict, homes: list, use_at: list, belts: list, taken: list, m: dict, scale: float, x0: int, y0: int) -> None:
    """Houses of the game in place of the real buildings, the big ones first."""
    n, rnd, pools = m["size"], random.Random(m["seed"]), {}
    want = []
    for ring, t in homes:
        a, b, c, d = min(p[0] for p in ring), min(p[1] for p in ring), max(p[0] for p in ring), max(p[1] for p in ring)
        if a < 6 or b < 6 or c > n - 7 or d > n - 7:
            continue
        area = _area([ring])
        w, h = c - a, d - b
        if w * h > 1.15 * area:  # a turned or bent building: a box of the same shape and of its own area
            k = max(.55, math.sqrt(area / (w * h)))
            a, b, w, h = a + w * (1 - k) / 2, b + h * (1 - k) / 2, w * k, h * k
        kind = _kind(ring, t, area * scale * scale, use_at, belts)
        fl = int(t["building:levels"]) if re.fullmatch(r"\d{1,2}", t.get("building:levels", "")) else 0
        longest = {"home": 17, "flats": 30, "shed": 12}.get(kind, 45)
        k = max(1, round(max(w, h) / longest)) if max(w, h) > 1.4 * longest else 1  # a terrace: several houses in a row
        for i in range(k):
            want.append((w * h / k, kind, fl, (a + w * i / k, b, w / k, h) if w >= h else (a, b + h * i / k, w, h / k)))
    want.sort(key=lambda q: -q[0])
    if len(want) > HOUSES_MAX:
        out["notes"].append(f"Будинків забагато для одного разу: поставлено {HOUSES_MAX} найбільших")
    lost = 0
    for _, kind, fl, box in want[:HOUSES_MAX]:
        if min(box[2:]) < 2.5:
            continue
        if kind not in pools:
            pools[kind] = [{**q, "used": 0} for v in district._pool(POOLS[kind], [1, 8], rnd, want=40).values() for q in v]
        got = _best(pools[kind], fl, box, taken, n, rnd)
        if not got and kind not in ("home", "shed"):  # nothing so big: a smaller house of any use is better than a bare field
            pools.setdefault("home", [{**q, "used": 0} for v in district._pool(POOLS["home"], [1, 8], rnd, want=40).values() for q in v])
            got = _best(pools["home"], fl, box, taken, n, rnd) if box[2] * box[3] < 500 else None
        if not got:
            lost += 1
            continue
        q, x, y, side, far = got
        q["used"] += 1
        w, h = q["box"][2:]
        for j in range(y - 1, y + h + 1):
            taken[j][x - 1:x + w + 1] = b"\2" * (w + 2)
        out["houses"].append({"src": q["src"], "bbox": [x + x0, y + y0, w, h], "side": side, "type": q["type"], "floors": q["floors"], "rooms": q["rooms"]})
        out["lots"].append([x + x0 - 1, y + y0 - 1, w + 2, h + 2])
        if far is not None:
            _way(out, q, x, y, side, far, taken, x0, y0)
    out["count"]["houses"] = len(out["houses"])
    if lost:
        out["notes"].append(f"Без місця або без схожого будинку в грі лишилося будівель: {lost}")


def _far(box, side: str, taken: list, n: int, reach: int = 40) -> int | None:
    """Squares from this side of a box to the first way in front of its middle."""
    x, y, w, h = (round(v) for v in box)
    i, j = district.OUT[side]
    X, Y = (x + w // 2, y - 1 if j < 0 else y + h) if j else (x - 1 if i < 0 else x + w, y + h // 2)
    for k in range(reach):
        a, b = X + i * k, Y + j * k
        if not (0 <= a < n and 0 <= b < n):
            return None
        if taken[b][a]:
            return k if taken[b][a] == 1 else None
    return None


def _best(pool: list, fl: int, box: tuple, taken: list, n: int, rnd: random.Random):
    """(house, x, y, side, squares to the street) most like the box, or None."""
    x, y, w, h = box
    far = {s: _far(box, s, taken, n) for s in district.OUT}
    order = sorted((s for s in far if far[s] is not None), key=lambda s: far[s])
    rows = []
    for q in pool:
        bw, bh = q["box"][2:]
        cost = abs(math.log(bw / w)) + abs(math.log(bh / h)) + .06 * q["used"] + .1 * rnd.random()
        cost += .15 * min(3, abs(q["floors"] - fl)) if fl else 0
        if order:
            cost += 0 if q["side"] == order[0] else .3 if q["side"] in order else .8
        if cost < 2.2 and bw * bh < 2.6 * w * h + 30:
            rows.append((cost, id(q), q))
    k = district.MARGIN + district.CLEAR
    for _, _, q in sorted(rows, key=lambda r: r[:2])[:14]:
        bw, bh = q["box"][2:]
        X, Y = round(x + (w - bw) / 2), round(y + (h - bh) / 2)
        for i, j in ((0, 0), (0, 2), (0, -2), (2, 0), (-2, 0), (3, 3), (-3, -3), (3, -3), (-3, 3), (0, 5), (5, 0), (0, -5), (-5, 0), (0, 8), (8, 0), (0, -8), (-8, 0)):
            a, b = X + i, Y + j
            if a < k or b < k or a + bw + k > n or b + bh + k > n or a - k >> 8 != a + bw + k - 1 >> 8 or b - k >> 8 != b + bh + k - 1 >> 8:
                continue  # a house lies in one cell of the map
            if any(any(taken[v][a - 1:a + bw + 1]) for v in range(b - 1, b + bh + 1)):
                continue
            return q, a, b, q["side"], _far((a, b, bw, bh), q["side"], taken, n)
    return None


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


def _fences(out: dict, fences: list, gates: list, taken: list, n: int, x0: int, y0: int) -> int:
    """Fences go round what stands in their way; a gate of the data becomes a gate or a gap."""
    count = 0
    free = lambda x, y: 0 < x < n and 0 < y < n and not taken[y][x] and not taken[y - 1][x] and not taken[y][x - 1]  # noqa: E731
    for pts, style in fences:
        for part in clip(simple(pts, 1.2), 2, n - 3):
            q = [[round(a), round(b)] for a, b in part]
            now: list = []

            def end():
                nonlocal now, count
                if len(now) >= 5 and count < 800 and len(out["lines"]) + len(out["yard"]) + count < roads.LINES_MAX - 100:
                    line = [now[0]] + [b for a, b, c in zip(now, now[1:], now[2:]) if (b[0] - a[0], b[1] - a[1]) != (c[0] - b[0], c[1] - b[1])] + [now[-1]]
                    single = roads.FENCES[style][5] is not None
                    near = [i for i, p in enumerate(now[:-1]) if single and any(abs(p[0] - g[0]) + abs(p[1] - g[1]) < 2 for g in gates)]
                    for k in range(0, len(line) - 1, roads.POINTS_MAX - 1):
                        whole = len(line) <= roads.POINTS_MAX
                        out["lines"].append(roads.make({"kind": "fence", "style": style, "group": "map", "points": [[a + x0, b + y0] for a, b in line[k:k + roads.POINTS_MAX]],
                                                        "gates": [{"at": near[0], "kind": "single"}] if near and whole else []}))
                        count += 1
                now = []
            for p in _steps(q):
                if free(*p):
                    now.append(p)
                else:
                    end()
            end()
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
            if _area([pts + pts[:1]]) < 400 or len(out) >= ZONES_MAX:
                continue
            try:
                out.append({**zones.make(kind, points=pts), "group": "map"})
            except ValueError:  # an outline that crosses itself after the cut
                continue
    return out


# ---------------------------------------------------------------- into the project

def data(m: dict, agree: bool = False) -> dict:
    r = m["real"]
    box = Frame(r["lat"], r["lon"], m["size"], r["scale"], r["turn"] or 0).box(20) if r["turn"] is not None else None
    if box is None:  # the turn is not known yet: a circle round the square holds any
        k = 1 / math.sqrt(2)
        f = Frame(r["lat"], r["lon"], math.ceil(m["size"] / k), r["scale"], 0)
        box = f.box(20)
    return osm.from_file(r["file"], box) if r["file"] else osm.fetch(box, agree)


def _made(m: dict, agree: bool) -> tuple[dict, dict]:
    d = data(m, agree)
    if not d["items"]:
        raise ValueError("Тут немає даних OpenStreetMap: виберіть інше місце")
    m["real"] |= {"date": d["date"], "credit": d["credit"]}
    return d, convert(d["items"], m)


def preview(agree: bool = False, **opts) -> dict:
    """A picture of the map and what it has; writes nothing."""
    import base64
    import io

    from PIL import ImageDraw
    m = options(**opts)
    d, q = _made(m, agree)
    im, (x0, y0) = q["raster"].convert("P"), (v * C for v in m["cells"][:2])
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
        pen.rectangle([x - x0, y - y0, x - x0 + w - 1, y - y0 + k - 1], fill="#b9795a" if h["type"] == "home" else "#a08bb8", outline="#4a2f26")
    if m["size"] > 1024:
        im = im.resize((1024, 1024))
    out = io.BytesIO()
    im.save(out, "PNG")
    return {"cells": m["cells"], "png": base64.b64encode(out.getvalue()).decode("ascii"), "turn": m["real"]["turn"], "count": q["count"], "notes": q["notes"],
            "credit": d["credit"], "date": d["date"]}


def make(p: dict, agree: bool = False, **opts) -> dict:
    """Give an empty project the map of a real place."""
    if p.get("new_map"):
        raise ValueError("У цьому проєкті вже є нова карта")
    m = options(**opts)
    if m["alone"]:
        newmap._only_own(p, m)
    _, q = _made(m, agree)
    n = m["size"] // C
    g = p.setdefault("ground", {}).setdefault("cells", {})
    for i in range(n):
        for j in range(n):
            raw = q["raster"].crop((i * C, j * C, i * C + C, j * C + C)).tobytes()
            if any(raw):
                g[f"{m['cells'][0] + i},{m['cells'][1] + j}"] = ground.pack(raw)
    if not g:
        p.pop("ground")
    p["new_map"] = m
    p["lines"] = p.get("lines", []) + q["lines"]
    if q["lines"]:
        roads.clear_way(p, q["lines"])
    if q["decor"]:
        p["decor"] = p.get("decor", []) + q["decor"]
    if q["zones"]:
        p["game_zones"] = p.get("game_zones", []) + q["zones"]
    if q["houses"]:
        district.settle(p, {"houses": q["houses"], "lines": q["yard"], "decor": [], "lots": q["lots"], "rect": [v * C for v in m["cells"]], "rules": {}}, real=True)
    if not p["lines"]:
        p.pop("lines")
    busy = {(x - m["cells"][0] * C, y - m["cells"][1] * C) for h in q["houses"] for a, b, w, k in [h["bbox"]] for x in range(a - 1, a + w + 1) for y in range(b - 1, b + k + 1)}
    px = q["raster"].load()
    x, y = newmap.start(m, [bytes(px[i, j] for i in range(m["size"])) for j in range(m["size"])], busy)
    p.setdefault("spawn_points", []).append({"x": x, "y": y, "z": 0, "room": ""})
    return {"cells": m["cells"], "squares": m["size"] ** 2, "spawn": [x, y], "turn": m["real"]["turn"], "count": q["count"], "notes": q["notes"], "credit": m["real"]["credit"]}


def credit(p: dict) -> str:
    return ((p.get("new_map") or {}).get("real") or {}).get("credit", "")
