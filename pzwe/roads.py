"""Lines drawn on the map: roads with curbs and markings, bridges, railways, fences with gates, parking, crossings.

project["lines"] = [{"kind", "points": [[x, y], ...], ...}] in squares of the world; a point is the middle of the line.
A line stays a line: its squares are counted anew at every build, so it can be moved, changed or taken out, and what was
under it comes back. Ground painted by hand lies above the lines, houses and water stay (a bridge goes over water).

How the tiles go together was counted on the game's own map: the twelve curbs by which of four squares are road, a double
yellow line between the two middle squares of a road eight wide, a track three squares wide, a post in every second
piece of a fence, the four leaves of a wide gate.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from itertools import repeat

from . import basecell, ground, house_copy, lotbin, power, tileprops

C = 256
MAP = "Muldraugh, KY"
LINES_MAX, POINTS_MAX, SQUARES_MAX, CELLS_MAX = 200_000, 4096, 1_000_000, 256
CURB, LINE, FENCE, GATE, RAIL = "street_curbs_01_", "street_trafficlines_01_", "fencing_01_", "fixtures_doors_fences_01_", "industry_railroad_01_"
# is road: the square itself, east, south, south-east -> the curb on the square
CURBS = {(0, 1, 1, 1): 0, (0, 0, 0, 1): 1, (1, 0, 0, 0): 2, (1, 1, 1, 0): 3, (1, 0, 1, 1): 4, (1, 1, 0, 1): 5, (0, 1, 0, 0): 6,
         (0, 0, 1, 0): 7, (0, 0, 1, 1): 8, (0, 1, 0, 1): 9, (1, 1, 0, 0): 10, (1, 0, 1, 0): 11}
ASPHALT = {(ground.S, b) for b in (0, 32, 64, 80, 96)}
MIDDLE = {"floors_exterior_street_01_16", "floors_exterior_street_01_17"}  # asphalt too: between the two yellow lines of a highway
W, N, E, S = 0, 2, 4, 6  # a marking along a side of a square: first tile of the colour + side
DOUBLE = "double"  # the middle of the game's highways: two yellow lines two squares apart
COLOURS = {"white": 0, "white_new": 8, "yellow": 16, "yellow_new": 24}
DECK = "blends_street_01_80"
GUARD = {"N": FENCE + "1", "W": FENCE + "2"}
TUNNEL = {"N": "walls_exterior_house_01_1", "W": "walls_exterior_house_01_0"}
PIER = FENCE + "42"
LAMP, LAMP_TOP = "lighting_outdoor_01_16", {"N": 8, "E": 9, "S": 10, "W": 11}
RAMP = {"N": 0, "S": 24, "W": 48, "E": 72}  # the first of the 20 tiles that climb this way
RAMP_LEN = 20
STALL = {"N": (3, 5), "S": (3, 5), "E": (5, 3), "W": (5, 3)}

# id: (names, pieces of a north side west to east, pieces of a west side north to south, corner, post, gate, wide gate)
FENCES = {
    "picket": (("Білий штахетник", "White picket"), [5], [4], 6, 7, 8, None),
    "wood_low": (("Низький дерев'яний", "Low wooden"), [32, 33], [35, 34], 36, 37, 4, None),
    "wood_high": (("Високий дерев'яний", "High wooden"), [8, 9], [11, 10], 12, 13, 12, 48),
    "boards": (("Суцільні дошки", "Solid boards"), [(73, 74), 73, 73, 73], [(72, 74), 72, 72, 72], 75, 74, 12, 48),
    "stakes": (("Кілки", "Stakes"), [120], [121], 122, 123, 28, 80),
    "chain_low": (("Низька сітка", "Low chain link"), [24, 25], [27, 26], 28, 29, 16, None),
    "chain_high": (("Висока сітка", "High chain link"), [56, 57], [59, 58], 60, 61, 128, 64),
    "wire": (("Дріт на стовпах", "Wire on posts"), [17, 21, 21, 21], [16, 20, 20, 20], 18, 19, None, 112),
    "iron_low": (("Низька кована", "Low iron"), [(1, 0), 1, 1, 1], [(2, 0), 2, 2, 2], 3, 0, 0, None),
    "iron_high": (("Висока кована", "High iron"), [64, 65], [67, 66], 68, 69, 20, 32),
    "concrete": (("Бетонна", "Concrete"), [41], [40], 42, 43, 128, 64),
    "military": (("Військова", "Military"), [48, 49], [51, 50], 52, 53, 128, 64),
    "site": (("Будівельна", "Building site"), [80, 81], [83, 82], 84, None, None, None),
    "site_wire": (("Будівельна з колючим дротом", "Building site, barbed"), [88, 89], [91, 90], 92, None, None, None),
    "balustrade": (("Балюстрада", "Balustrade"), [104], [105], 106, 107, None, None),
    "barrier": (("Переносний бар'єр", "Crowd barrier"), [114, 115], [113, 112], None, None, None, None),
}
WIDE = {"N": (2, 3, 10, 11), "W": (1, 0, 9, 8)}  # leaves of a closed wide gate, west to east and north to south
GATES = {"single": 1, "wide": 4}

GLADE = 9  # squares without trees on both sides of a power line
_TREES = ("vegetation_trees", "e_", "jumbo_tree")
KINDS = {"road": ("Дорога", "Road"), "rail": ("Колія", "Railway"), "fence": ("Паркан", "Fence"), "parking": ("Парковка", "Parking"),
         "zebra": ("Перехід", "Crossing"), "power": ("Лінія електропередачі", "Power line")}
_ROAD = {"kind": "road", "surface": "asphalt", "width": 8}
PRESETS = [
    ("street", "Вулиця", "Street", {**_ROAD, "curb": True, "center": "yellow", "walk": 2, "drains": True}),
    ("street_lit", "Вулиця з ліхтарями", "Street with lamps", {**_ROAD, "curb": True, "center": "yellow", "walk": 2, "drains": True, "lamps": 20}),
    ("lane", "Провулок", "Side street", {**_ROAD, "surface": "asphalt_dark", "width": 6, "curb": True}),
    ("highway", "Шосе", "Highway", {**_ROAD, "center": "yellow", "edge": "white"}),
    ("trunk", "Траса, 4 смуги", "Highway, 4 lanes", {**_ROAD, "width": 14, "center": DOUBLE, "curb": True, "walk": 1, "walk_surface": "floors_exterior_tilesandstone_01_3"}),
    ("drive", "Заїзд", "Driveway", {**_ROAD, "surface": "asphalt_light", "width": 4}),
    ("dirt", "Ґрунтова дорога", "Dirt road", {**_ROAD, "surface": "dirt", "width": 4, "curve": True}),
    ("path", "Стежка", "Path", {**_ROAD, "surface": "gravel", "width": 2, "curve": True}),
    ("river", "Річка", "River", {**_ROAD, "surface": "water", "width": 10, "curve": True}),
    ("bridge", "Міст через воду", "Bridge over water", {**_ROAD, "center": "yellow", "bridge": True, "guard": True}),
    ("flyover", "Естакада зі сходами", "Raised bridge with stairs", {**_ROAD, "width": 4, "level": 1, "access": "stairs", "guard": True, "piers": 12}),
    ("ramp", "Естакада для авто", "Raised bridge with ramps", {**_ROAD, "width": 6, "level": 1, "access": "ramps", "guard": True, "piers": 12}),
    ("rail", "Залізниця", "Railway", {"kind": "rail", "surface": "gravel", "width": 5}),
    ("parking", "Парковка", "Parking", {"kind": "parking", "surface": "asphalt", "dir": "N", "color": "white", "zone": True}),
    ("zebra", "Пішохідний перехід", "Crossing", {"kind": "zebra", "width": 2}),
    ("power", "Лінія електропередачі", "Power line", {"kind": "power", "span": 300}),
]
DEFAULTS = {
    "road": {"surface": "asphalt", "width": 8, "narrow": 0, "curve": False, "curb": False, "center": "", "edge": "", "walk": 0, "walk_surface": "gravel",
             "lamps": 0, "drains": False, "bridge": False, "level": 0, "access": "", "guard": False, "piers": 0},
    "rail": {"surface": "gravel", "width": 5},
    "fence": {"style": "picket", "gates": []},
    "parking": {"surface": "asphalt", "dir": "N", "color": "white", "zone": True, "cars": "parkingstall"},
    "zebra": {"width": 2},
    "power": {"span": 300},
}


def catalog() -> dict:
    def fence(k):
        names, n, w, corner, post, gate, wide = FENCES[k]
        first = n[0] if isinstance(n[0], int) else n[0][0]
        return {"id": k, "uk": names[0], "en": names[1], "tile": f"{FENCE}{first}", "gates": [g for g, v in (("single", gate), ("wide", wide)) if v is not None]}
    return {"kinds": [{"id": k, "uk": uk, "en": en} for k, (uk, en) in KINDS.items()], "fences": [fence(k) for k in FENCES],
            "presets": [{"id": k, "uk": uk, "en": en, "line": {**DEFAULTS[q["kind"]], **q}} for k, uk, en, q in PRESETS],
            "surfaces": ground.catalog(), "templates": [{"id": k, "uk": uk, "en": en} for k, (uk, en) in TEMPLATES.items()]}


# ---------------------------------------------------------------- one line

def _bad(cond, text: str) -> None:
    if cond:
        raise ValueError(text)


def make(line: dict) -> dict:
    """A checked line with every field of its kind; ValueError says what is wrong. Does not look at the map (see check)."""
    kind = line.get("kind")
    _bad(kind not in KINDS, "Невідомий вид лінії")
    out = {"kind": kind, **{k: line.get(k, v) for k, v in DEFAULTS[kind].items()}}
    if line.get("name"):
        out["name"] = str(line["name"]).strip()[:60]
    if line.get("group"):
        out["group"] = str(line["group"])[:40]
    pts = []
    for q in line.get("points") or []:
        q = [int(round(float(q[0]))), int(round(float(q[1])))]
        if not pts or q != pts[-1]:
            pts.append(q)
    _bad(len(pts) < 2, "Лінії потрібні щонайменше дві точки")
    _bad(len(pts) > POINTS_MAX, f"Забагато точок: найбільше {POINTS_MAX}")
    _bad(any(min(q) < 0 or max(q) >= C * 1000 for q in pts), "Лінія виходить за край карти")
    straight = all(a[0] == b[0] or a[1] == b[1] for a, b in zip(pts, pts[1:]))
    if "width" in out:
        out["width"] = int(out["width"])
        _bad(not 1 <= out["width"] <= 32, "Ширина: від 1 до 32")
    if "narrow" in out:
        out["narrow"] = int(out["narrow"] or 0)
        _bad(not 0 <= out["narrow"] <= 32, "Ширина в кінці: від 0 до 32 (0 — така сама)")
        out["narrow"] = 0 if out["narrow"] == out["width"] or line.get("level") else out["narrow"]
    if "surface" in out:
        s = out["surface"]
        _bad(s not in ground.KINDS and not (tileprops.exists(s) and tileprops.is_floor(s)), "Це не покриття землі: виберіть підлогу з каталогу")
    if kind == "road":
        _road(out, pts, straight)
    elif kind == "rail":
        _bad(not straight, "Колія йде лише рівно на північ, південь, схід чи захід: додайте точку на повороті")
        out["width"] = max(3, out["width"])
    elif kind == "fence":
        _bad(out["style"] not in FENCES, "Немає такого паркану")
        out["gates"] = _gates(out, pts)
    elif kind == "parking":
        _bad(out["dir"] not in STALL, "Напрям місць: N, E, S або W")
        _bad(out["color"] and out["color"] not in COLOURS, "Немає такого кольору розмітки")
        (x0, y0), (x1, y1) = (min(q[i] for q in pts) for i in (0, 1)), (max(q[i] for q in pts) for i in (0, 1))
        pts, (w, h) = [[x0, y0], [x1, y1]], STALL[out["dir"]]
        _bad(x1 - x0 + 1 < w or y1 - y0 + 1 < h, "Тут не вміщується жодне місце для машини: потрібно 3×5 клітинок (на північ чи південь) "
                                                 "або 5×3 (на схід чи захід)")
        _bad((x1 - x0 + 1) * (y1 - y0 + 1) > SQUARES_MAX, "Завелика лінія: зробіть її коротшою або вужчою")
        out["zone"] = bool(out["zone"])
    elif kind == "power":
        _bad(not straight, "Лінія електропередачі йде лише рівно на північ, південь, схід чи захід: додайте точку на повороті")
        _bad(any(math.dist(a, b) < 12 for a, b in zip(pts, pts[1:])), "Між опорами має бути щонайменше 12 квадратів")
        out["span"] = int(out["span"])
        _bad(not 40 <= out["span"] <= 2000, "Відстань між опорами: від 40 до 2000")
    else:
        _bad(len(pts) != 2 or not straight, "Перехід — це одна пряма лінія впоперек дороги")
    out["points"] = pts
    return out


def _road(out: dict, pts: list, straight: bool) -> None:
    for k in ("curve", "curb", "drains", "bridge", "guard"):
        out[k] = bool(out[k])
    for k in ("walk", "lamps", "level", "piers"):
        out[k] = int(out[k] or 0)
    _bad(not 0 <= out["walk"] <= 8, "Ширина тротуару: від 0 до 8")
    _bad(out["lamps"] and not 6 <= out["lamps"] <= 80, "Відстань між ліхтарями: від 6 до 80")
    _bad(out["piers"] and not 4 <= out["piers"] <= 64, "Відстань між опорами: від 4 до 64")
    _bad(not -4 <= out["level"] <= 7, "Поверх моста: від -4 до 7")
    for k in ("center", "edge"):
        out[k] = out[k] or ""
        _bad(out[k] and out[k] not in COLOURS and (k, out[k]) != ("center", DOUBLE), "Немає такого кольору розмітки")
    w = out["walk_surface"]
    _bad(w not in ground.KINDS and not (tileprops.exists(w) and tileprops.is_floor(w)), "Це не покриття землі: виберіть підлогу з каталогу")
    lv, acc = out["level"], out["access"] or ""
    out["access"] = acc
    _bad(acc not in ("", "stairs", "ramps"), "Невідомий вид підйому на міст")
    if out["surface"] == ground.WATER:
        _bad(lv or out["bridge"], "Річка тече лише по землі")
    if not lv:
        out["access"], out["piers"] = "", 0
        out["guard"] = out["guard"] and out["bridge"]
        return
    out.update(bridge=False, curb=False, walk=0, lamps=0, drains=False)
    _bad(out["surface"] == "forest", "Ліс не росте на мосту")
    if lv < 0:
        out["piers"] = 0
    if acc == "ramps":
        out["curve"] = False
        _bad(not 1 <= lv <= 2, "Заїзд для машин буває лише на перший або другий поверх")
        _bad(len(pts) != 2 or not straight, "Естакада з заїздами — це одна пряма лінія з двох точок")
        n = abs(pts[0][0] - pts[1][0]) + abs(pts[0][1] - pts[1][1]) + 1
        _bad(n < 2 * RAMP_LEN * lv + 2, f"Естакада закоротка: з заїздами потрібно щонайменше {2 * RAMP_LEN * lv + 2} квадратів")


def pieces(line: dict) -> list[list]:
    """The pieces of a fence in the order gates count them: [side, x, y]."""
    out = []
    for side, x, y, n, back in _runs(line["points"]):
        out += [[side, x + u * (side == "N"), y + u * (side == "W")] for u in (range(n - 1, -1, -1) if back else range(n))]
    return out


def _gates(line: dict, pts: list) -> list[dict]:
    _, _, _, _, _, single, wide = FENCES[line["style"]]
    runs, out, busy = _runs(pts), [], set()
    total = sum(n for *_, n, _ in runs)
    for g in line.get("gates") or []:
        kind, at = g.get("kind", "single"), int(g["at"])
        _bad(kind not in GATES or (single if kind == "single" else wide) is None, "До цього паркану немає таких воріт")
        _bad(not 0 <= at < total, "Ворота мають стояти на лінії паркану")
        n, start = GATES[kind], 0
        for *_, size, _ in runs:
            if at < start + size:
                break
            start += size
        _bad(size < n, "Ворота ширші за цю пряму частину паркану")
        at = min(at, start + size - n)
        mine = set(range(at, at + n))
        _bad(mine & busy, "Ворота накладаються одні на одні")
        busy |= mine
        out.append({"at": at, "kind": kind})
    return sorted(out, key=lambda q: q["at"])


def _smooth(pts: list) -> list[tuple[float, float]]:
    """A curve through all the points (Catmull–Rom)."""
    out = []
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(0, i - 1)], pts[i], pts[i + 1], pts[min(len(pts) - 1, i + 2)]
        n = max(4, min(256, math.ceil((abs(p2[0] - p1[0]) + abs(p2[1] - p1[1])) / 2)))
        for k in range(n):
            t = k / n
            out.append(tuple(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (3 * b - a - 3 * c + d) * t ** 3)
                             for a, b, c, d in zip(p0, p1, p2, p3)))
    return out + [tuple(pts[-1])]


def strip(pts: list, width: int, curve: bool = False, narrow: int = 0) -> set[tuple[int, int]]:
    """The squares of a line. A straight piece has square ends, turns and slants are rounded. narrow: the width at its last point,
    which the road comes to little by little."""
    if narrow and narrow != width:
        return _wedge(_smooth(pts) if curve and len(pts) > 2 else pts, width, narrow)
    out: set = set()
    for q in _pieces(pts, width, curve):
        if q is None:
            _bad(len(out) > SQUARES_MAX, "Завелика лінія: зробіть її коротшою або вужчою")
        elif len(q) == 4:
            x0, x1, y0, y1 = q
            out |= {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}
        else:
            j, a, b = q
            out.update(zip(range(a, b + 1), repeat(j)))
    return out


def runs(pts: list, width: int, curve: bool = False, narrow: int = 0) -> list[tuple[int, int, int]]:
    """The same squares as rows [(y, from x, to x)]: for a town with thousands of streets."""
    rows: dict[int, int] = {}  # y: a bit for each square from x0 on
    if narrow and narrow != width:
        some = strip(pts, width, curve, narrow)
        x0 = min(x for x, _ in some)
        for x, y in some:
            rows[y] = rows.get(y, 0) | 1 << (x - x0)
    else:
        x0 = math.floor(min(p[0] for p in pts)) - width - 4
        if curve:  # a smooth line may go out of its points
            x0 -= math.ceil(max(p[0] for p in pts) - min(p[0] for p in pts))
        for q in _pieces(pts, width, curve):
            if q is None:
                _bad(sum(r.bit_count() for r in rows.values()) > SQUARES_MAX, "Завелика лінія: зробіть її коротшою або вужчою")
            elif len(q) == 4:
                r = ((1 << (q[1] - q[0] + 1)) - 1) << (q[0] - x0)
                for j in range(q[2], q[3] + 1):
                    rows[j] = rows.get(j, 0) | r
            elif q[2] >= q[1]:
                rows[q[0]] = rows.get(q[0], 0) | ((1 << (q[2] - q[1] + 1)) - 1) << (q[1] - x0)
    out = []
    for y, r in rows.items():
        x = x0
        while r:
            k = (r & -r).bit_length() - 1
            r >>= k
            x += k
            k = (~r & r + 1).bit_length() - 1  # so many squares without a gap
            out.append((y, x, x + k - 1))
            r >>= k
            x += k
    return out


def _pieces(pts: list, width: int, curve: bool):
    """What the squares of a line are put together from: boxes (x0, x1, y0, y1) and rows (y, from x, to x); None: a stretch is ready."""
    lo, hi = width // 2, (width - 1) // 2
    if curve and len(pts) > 2:
        path = _smooth(pts)
    else:
        path = pts
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            if a[0] != b[0] and a[1] != b[1]:
                continue
            # a turn between two straight pieces is a full corner
            back = lo if i and _axis(pts[i - 1], a) else 0
            on = lo if i + 2 < len(pts) and _axis(b, pts[i + 2]) else 0
            x0, x1, y0, y1 = min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])
            first, last = (back, on) if (a[0], a[1]) <= (b[0], b[1]) else (on, back)
            if a[1] == b[1]:
                x0, x1, y0, y1 = x0 - first, x1 + (last and hi), y0 - lo, y1 + hi
            else:
                x0, x1, y0, y1 = x0 - lo, x1 + hi, y0 - first, y1 + (last and hi)
            _bad((x1 - x0 + 1) * (y1 - y0 + 1) > SQUARES_MAX, "Завелика лінія: зробіть її коротшою або вужчою")
            yield x0, x1, y0, y1
    r, mid = width / 2, 0.5 if width % 2 else 0.0
    for a, b in zip(path, path[1:]):
        if path is pts and (a[0] == b[0] or a[1] == b[1]):
            continue
        n = max(1, math.ceil(2 * max(abs(b[0] - a[0]), abs(b[1] - a[1]))))
        for k in range(n + 1):
            x, y = a[0] + (b[0] - a[0]) * k / n + mid, a[1] + (b[1] - a[1]) * k / n + mid
            for j in range(math.floor(y - r), math.ceil(y + r) + 1):
                d = r * r + 1e-9 - (j + .5 - y) ** 2
                if d >= 0:
                    d = math.sqrt(d)
                    yield j, math.ceil(x - d - .5), math.floor(x + d - .5)
        yield None


def _wedge(path: list, wide: float, last: float) -> set[tuple[int, int]]:
    out: set = set()
    whole, gone, mid = sum(math.dist(a, b) for a, b in zip(path, path[1:])) or 1, 0.0, 0.5 if wide % 2 else 0.0
    for a, b in zip(path, path[1:]):
        long = math.dist(a, b)
        n = max(1, math.ceil(2 * long))
        for k in range(n + 1):
            u = (gone + long * k / n) / whole
            r = (wide + (last - wide) * u * u * (3 - 2 * u)) / 2  # slow at both ends
            x, y = a[0] + (b[0] - a[0]) * k / n + mid, a[1] + (b[1] - a[1]) * k / n + mid
            for j in range(math.floor(y - r), math.ceil(y + r) + 1):
                d = r * r + 1e-9 - (j + .5 - y) ** 2
                if d >= 0:
                    d = math.sqrt(d)
                    out.update(zip(range(math.ceil(x - d - .5), math.floor(x + d - .5) + 1), repeat(j)))
        gone += long
        _bad(len(out) > SQUARES_MAX, "Завелика лінія: зробіть її коротшою або вужчою")
    return out


def _axis(a, b) -> bool:
    return a[0] == b[0] or a[1] == b[1]


def _heading(a, b) -> str:
    return ("E" if b[0] > a[0] else "W") if abs(b[0] - a[0]) >= abs(b[1] - a[1]) else "S" if b[1] > a[1] else "N"


def _runs(pts: list) -> list[tuple[str, int, int, int, bool]]:
    """The straight sides a fence is made of, in the order of drawing: (side N | W, x, y of its first square, length, drawn backwards).
    A slant goes in steps."""
    steps = []
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        x, y, sx, sy = ax, ay, 1 if bx > ax else -1, 1 if by > ay else -1
        dx, dy = abs(bx - ax), abs(by - ay)
        while (x, y) != (bx, by):
            # the step that stays nearer to the straight line
            go_x = y == by or x != bx and abs((abs(x - ax) + 1) * dy - abs(y - ay) * dx) <= abs(abs(x - ax) * dy - (abs(y - ay) + 1) * dx)
            steps.append(("N", sx, min(x, x + sx), y) if go_x else ("W", sy, x, min(y, y + sy)))
            x, y = (x + sx, y) if go_x else (x, y + sy)
    out: list = []
    for side, d, x, y in steps:
        if out and out[-1][0] == side and out[-1][4] == (d < 0):
            s, X, Y, n, back = out[-1]
            out[-1] = (s, min(X, x), min(Y, y), n + 1, back)
        else:
            out.append((side, x, y, 1, d < 0))
    return out


# ---------------------------------------------------------------- what all the lines of a project put on the map

def _new() -> dict:
    return {"road": {}, "soft": {}, "curb": set(), "drains": set(), "marks": [], "rails": {}, "fence": {}, "deck": {}, "holes": set(), "glade": [], "things": []}


@lru_cache(maxsize=8)
def _plan(text: str) -> dict:
    out = _new()
    lines = json.loads(text)
    strips = [strip(q["points"], q["width"], q.get("curve", False), q.get("narrow", 0)) if q["kind"] in ("road", "rail") else set() for q in lines]
    low = [i for i, q in enumerate(lines) if not q.get("level")]
    for i in low:  # pavements first, any road lies above them
        q = lines[i]
        if q.get("walk"):
            for s in strip(q["points"], q["width"] + 2 * q["walk"], q["curve"], q.get("narrow", 0) and q["narrow"] + 2 * q["walk"]) - strips[i]:
                out["road"][s], out["soft"][s] = q["walk_surface"], 2
        if q["kind"] == "rail":
            out["road"].update(dict.fromkeys(strips[i], q["surface"]))
            out["soft"].update(dict.fromkeys(strips[i], 2))
        if q["kind"] == "parking":
            (x0, y0), (x1, y1) = q["points"]
            box = {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}
            out["road"].update(dict.fromkeys(box, q["surface"]))
            out["soft"].update(dict.fromkeys(box, 1))
    river = [i for i in low if lines[i].get("surface") == ground.WATER]
    # rivers under roads, narrow roads under wide ones: a side street does not cut the main one
    for i in river + sorted((i for i in low if i not in river), key=lambda i: lines[i].get("width", 0)):
        q = lines[i]
        if q["kind"] != "road":
            continue
        out["road"].update(dict.fromkeys(strips[i], q["surface"]))
        out["soft"].update(dict.fromkeys(strips[i], 3 if q["bridge"] else 1))
        if q["bridge"]:
            out["deck"].update({(*s, 0): q["surface"] for s in strips[i]})
        if q["curb"]:
            out["curb"] |= strips[i]
        if q["drains"]:
            out["drains"] |= strips[i]
    near: dict = {}
    for i in low:
        if lines[i]["kind"] == "road":
            for t in {(x // 64, y // 64) for x, y in strips[i]}:
                near.setdefault(t, []).append(i)
    for i, q in enumerate(lines):
        if q["kind"] == "road":
            others = set()
            if i in low and (q["center"] or q["edge"]) and not (q["curve"] and len(q["points"]) > 2):  # only the markings ask for them
                for j in {j for a, b in {(x // 64, y // 64) for x, y in strips[i]} for j in near.get((a, b), ())}:
                    if j != i and lines[j]["width"] >= q["width"] and strips[j] & strips[i]:
                        others |= strips[j]
            _markings(out, q, others)
            if q["level"]:
                _raised(out, q, strips[i])
            elif q["guard"]:
                _guards(out, strips[i], 0)
            if q["lamps"]:
                _lamps(out, q, set(out["road"]))
        elif q["kind"] == "rail":
            _rails(out, q["points"])
        elif q["kind"] == "fence":
            _fence(out, q)
        elif q["kind"] == "parking":
            _stalls(out, q)
        elif q["kind"] == "zebra":
            _zebra(out, q)
        elif q["kind"] == "power":
            out["glade"] += [(min(a[0], b[0]) - GLADE, min(a[1], b[1]) - GLADE, max(a[0], b[0]) + GLADE, max(a[1], b[1]) + GLADE)
                             for a, b in zip(q["points"], q["points"][1:])]
            out["things"] += [(*s, t, "power") for s, ts in power.squares(q["points"], q["span"]).items() for t in ts]
    return out


def plan(p: dict) -> dict:
    return _plan(json.dumps(p["lines"], sort_keys=True)) if p.get("lines") else _new()


def _markings(out: dict, q: dict, others: set) -> None:
    """Lines along the straight pieces; they stop where another road crosses."""
    if q["curve"] and len(q["points"]) > 2 or not (q["center"] or q["edge"]):
        return
    w, z = q["width"], q["level"]
    thin = min(w, q.get("narrow") or w)  # a road that narrows keeps its middle line only
    lo, hi = w // 2, (w - 1) // 2
    climb = RAMP_LEN * z if q["access"] == "ramps" else 0
    for i, (a, b) in enumerate(zip(q["points"], q["points"][1:])):
        if not _axis(a, b):
            continue
        down = a[0] == b[0]
        k = 1 if down else 0
        c, u0, u1 = a[1 - k], min(a[k], b[k]), max(a[k], b[k])
        turn = {u for u, near in ((a[k], i > 0), (b[k], i + 2 < len(q["points"]))) if near}
        across = []
        if q["center"] and thin >= 4:
            two = q["center"] == DOUBLE and thin >= 8
            t = COLOURS["yellow" if q["center"] == DOUBLE else q["center"]]
            # between the two middle squares; an odd road has one line in its middle square
            across += [(c - 2, t + E), (c + 1, t + W)] if two else [(c - 1, t + E), (c, t + W)] if w % 2 == 0 else [(c, t + W)]
        if q["edge"] and thin == w >= 4:
            t = COLOURS[q["edge"]]
            across += [(c - lo, t + W), (c + hi, t + E)]
        for u in range(u0 + climb, u1 + 1 - climb):
            if any(u - hi - 1 <= v <= u + lo for v in turn):  # the corner itself has no lines
                continue
            for v, t in across:
                s = (v, u) if down else (u, v)
                if s in others:
                    continue
                side = {W: N, E: S}[(t % 8)] - t % 8 if not down else 0
                beside = [(c - lo - 2, u), (c + hi + 2, u)] if down else [(u, c - lo - 2), (u, c + hi + 2)]
                out["marks"].append((*s, z, f"{LINE}{t + side}", beside))


def _guards(out: dict, squares: set, z: int, free=frozenset(), tiles=None) -> None:
    """Railings on the open sides of a deck."""
    g = tiles or GUARD
    for x, y in squares - free:
        for side, s, beyond in (("N", (x, y), (x, y - 1)), ("W", (x, y), (x - 1, y)), ("N", (x, y + 1), (x, y + 1)), ("W", (x + 1, y), (x + 1, y))):
            if beyond not in squares and beyond not in free:
                out["fence"].setdefault((*s, z), {})[side] = (g[side], "deck")


def _raised(out: dict, q: dict, squares: set) -> None:
    lv, pts = q["level"], q["points"]
    tile = surface_tile(q["surface"])
    if q["access"] == "ramps":
        return _ramps(out, q, tile)
    free: set = set()
    if q["access"] == "stairs":
        free = _stairs(out, q, squares, tile)
    out["deck"].update({(*s, lv): tile for s in squares})
    if lv < 0:
        _guards(out, squares, lv, free, TUNNEL)
    elif q["guard"]:
        _guards(out, squares, lv, free)
    if q["piers"]:
        lo, hi = q["width"] // 2, (q["width"] - 1) // 2
        for a, b in zip(pts, pts[1:]):
            k = 0 if abs(b[0] - a[0]) >= abs(b[1] - a[1]) else 1
            n = abs(b[k] - a[k])
            for d in range(q["piers"] // 2, n, q["piers"]):
                m = [round(a[j] + (b[j] - a[j]) * d / n) for j in (0, 1)]
                for off in {-lo, hi}:
                    s = (m[0], m[1] + off) if k == 0 else (m[0] + off, m[1])
                    out["things"] += [(*s, z, PIER, "pier") for z in range(lv)]


def _stairs(out: dict, q: dict, squares: set, tile: str) -> set:
    """Flights from the first point of a raised road down to the ground, or up to it from a tunnel. The game's stairs climb
    north or west only, so they go straight on where they can and to the side where they cannot. -> squares beside the
    deck that get no railing."""
    from . import plans
    lv, (x, y) = q["level"], q["points"][0]
    head = _heading(q["points"][0], q["points"][1])
    lo, hi = q["width"] // 2, (q["width"] - 1) // 2
    steps = plans.stair_sets()[plans.STAIRS]
    if lv > 0:  # the way up is N or W, so the foot lies south or east of the deck
        way = {"N": "N", "W": "W", "E": "N", "S": "W"}[head]
        if head == "E":
            y += hi
        elif head == "S":
            x += hi
    else:  # from the tunnel up: the top lies north or west of it
        way = {"S": "N", "E": "W", "N": "W", "W": "N"}[head]
        if head == "N":
            x -= lo
        elif head == "W":
            y -= lo
    broad = [(d, 0) if way == "N" else (0, d) for d in range(2 if q["width"] >= 3 else 1)]
    dx, dy = (0, 1) if way == "N" else (1, 0)
    free = set()
    for i, z in enumerate(range(lv - 1, -1, -1) if lv > 0 else range(lv, 0)):
        for bx, by in broad:
            # top landing, three steps, foot
            top = (x + bx + dx * 4 * i, y + by + dy * 4 * i) if lv > 0 else (x + bx - dx * 4 * (i + 1), y + by - dy * 4 * (i + 1))
            way5 = [(top[0] + dx * k, top[1] + dy * k) for k in range(5)]
            for k, t in enumerate(steps[way], 1):
                out["things"].append((*way5[k], z, t, "stair"))
                out["holes"].add((*way5[k], z + 1))
            if z + 1:
                out["deck"].setdefault((*way5[0], z + 1), tile)
            if z:
                out["deck"].setdefault((*way5[4], z), tile)
            free |= {way5[1], way5[3], way5[0], way5[4]}
    return free


def _ramps(out: dict, q: dict, tile: str) -> None:
    """A slope of 20 squares for every floor, a flat deck between, a slope down."""
    (ax, ay), (bx, by) = q["points"]
    lv, w, n = q["level"], q["width"], abs(ax - bx) + abs(ay - by) + 1
    head = _heading((ax, ay), (bx, by))
    back = {"E": "W", "W": "E", "N": "S", "S": "N"}[head]
    dx, dy = {"E": (1, 0), "W": (-1, 0), "N": (0, -1), "S": (0, 1)}[head]
    flat = set()
    for at in range(n):
        for off in range(-(w // 2), (w - 1) // 2 + 1):
            s = (ax + dx * at + (off if dy else 0), ay + dy * at + (off if dx else 0))
            up, down = at, n - 1 - at
            if min(up, down) >= RAMP_LEN * lv:
                out["deck"][(*s, lv)] = tile
                flat.add(s)
            else:
                run, way = (up, head) if up < down else (down, back)
                out["deck"][(*s, run // RAMP_LEN)] = f"ramps_01_{RAMP[way] + run % RAMP_LEN}"
    if q["guard"]:
        ends = {(x + dx * k, y + dy * k) for x, y in flat for k in (-1, 1)} - flat
        _guards(out, flat, lv, ends)
    if q["piers"]:
        for x, y in flat:
            if (x if dx else y) % q["piers"] == 0 and ((x, y - 1) not in flat if dx else (x - 1, y) not in flat):
                out["things"] += [(x, y, z, PIER, "pier") for z in range(lv)]


def _lamps(out: dict, q: dict, road: set) -> None:
    """Street lamps by turns on both sides, the arm over the road."""
    lo, hi = q["width"] // 2, (q["width"] - 1) // 2
    side = 0
    for a, b in zip(q["points"], q["points"][1:]):
        if not _axis(a, b):
            continue
        down = a[0] == b[0]
        k = 1 if down else 0
        u0, u1 = sorted((a[k], b[k]))
        for u in range(u0 + q["lamps"] // 2, u1, q["lamps"]):
            v, arm = (a[1 - k] - lo - 1, "E" if down else "S") if side % 2 == 0 else (a[1 - k] + hi + 1, "W" if down else "N")
            s = (v, u) if down else (u, v)
            side += 1
            if out["soft"].get(s) not in (1, 3):  # not on another road
                out["things"] += [(*s, 0, LAMP, "lamp"), (*s, 1, f"lighting_outdoor_01_{LAMP_TOP[arm]}", "lamp")]


def _rails(out: dict, pts: list) -> None:
    for a, b in zip(pts, pts[1:]):
        down = a[0] == b[0]
        k = 1 if down else 0
        for u in range(min(a[k], b[k]), max(a[k], b[k]) + 1):
            for off, n in ((-1, 0), (0, 1), (1, 2)) if down else ((-1, 5), (0, 4), (1, 3)):
                s = (a[0] + off, u) if down else (u, a[1] + off)
                out["rails"].setdefault(s, f"{RAIL}{n}")


def _fence(out: dict, q: dict) -> None:
    _, north, west, corner, post, single, wide = FENCES[q["style"]]
    laid, start = {}, 0
    for side, x, y, n, back in _runs(q["points"]):
        gate = {}
        for g in q["gates"]:
            size, at = GATES[g["kind"]], g["at"] - start
            if 0 <= at < n:
                first = n - at - size if back else at
                tiles = [single + (1 if side == "N" else 0)] if g["kind"] == "single" else [wide + v for v in WIDE[side]]
                gate.update({first + i: t for i, t in enumerate(tiles)})
        pieces, i = north if side == "N" else west, 0
        for u in range(n):
            s = (x + u, y) if side == "N" else (x, y + u)
            if u in gate:
                laid.setdefault(s, {})[side] = (f"{GATE}{gate[u]}", "gate")
                i = 0
                continue
            v = pieces[i % len(pieces)]
            v, extra = v if isinstance(v, tuple) else (v, None)
            laid.setdefault(s, {})[side] = (f"{FENCE}{v}", q["style"])
            if extra is not None:
                laid[s]["post"] = (f"{FENCE}{extra}", "post")
            i += 1
        start += n
    for side, x, y, n, _ in _runs(q["points"]) if post is not None else ():
        end = (x + n, y) if side == "N" else (x, y + n)
        if end not in laid:
            laid[end] = {"post": (f"{FENCE}{post}", "post")}
    for s, v in laid.items():
        if corner is not None and v.get("N", "")[1:] == v.get("W", "-")[1:] == (q["style"],):
            v = {"N": (f"{FENCE}{corner}", q["style"]), "W": None}
        have = out["fence"].setdefault((*s, 0), {})
        for k, t in v.items():
            if not (have.get(k) and have[k][1] == "gate"):  # a gate stays where two fences meet
                have[k] = t


def _stalls(out: dict, q: dict) -> None:
    if not q["color"]:
        return
    (x0, y0), (x1, y1) = q["points"]
    w, h = STALL[q["dir"]]
    t = COLOURS[q["color"]]
    for bx in range(x0, x1 - w + 2, w):
        for by in range(y0, y1 - h + 2, h):
            if q["dir"] in "NS":
                out["marks"] += [(bx, by + i, 0, f"{LINE}{t + W}", None) for i in range(h)]
                if bx + 2 * w > x1 + 1:
                    out["marks"] += [(bx + w - 1, by + i, 0, f"{LINE}{t + E}", None) for i in range(h)]
            else:
                out["marks"] += [(bx + i, by, 0, f"{LINE}{t + N}", None) for i in range(w)]
                if by + 2 * h > y1 + 1:
                    out["marks"] += [(bx + i, by + h - 1, 0, f"{LINE}{t + S}", None) for i in range(w)]


def _zebra(out: dict, q: dict) -> None:
    a, b = q["points"]
    down = a[0] == b[0]
    for x, y in strip(q["points"], q["width"]):
        out["marks"].append((x, y, 0, f"{LINE}{34 if down else 32}", "zebra"))


def surface_tile(s: str) -> str:
    return s if s not in ground.KINDS else "{}{}".format(*ground.KINDS[s][1])


def zones_of(p: dict) -> list[dict]:
    """Places for cars of the project's parkings, as game zones."""
    from . import zones
    return [zones.make(zones.VEHICLE, q.get("cars", ""), rect=[*q["points"][0], *(q["points"][1][i] - q["points"][0][i] + 1 for i in (0, 1))],
                       dir=q["dir"]) for q in p.get("lines", []) if q["kind"] == "parking" and q["zone"]]


# ---------------------------------------------------------------- the ground under the lines

def merged(p: dict) -> dict:
    """The project with the squares of its lines in the painted ground; what is painted by hand lies above."""
    if not p.get("lines"):
        return p
    g = p.get("ground", {})
    cells, tiles, soft = _merged(json.dumps(p["lines"], sort_keys=True), json.dumps(g, sort_keys=True))
    return {**p, "ground": {"cells": cells, "tiles": tiles}, "_soft": soft}


@lru_cache(maxsize=8)
def _merged(lines: str, painted: str) -> tuple[dict, list, dict]:
    g = json.loads(painted)
    pl, tiles = _plan(lines), list(g.get("tiles", []))
    codes = {}
    for s in dict.fromkeys(pl["road"].values()):
        if s in ground.KINDS:
            codes[s] = ground.KINDS[s][0]
        else:
            if s not in tiles:
                _bad(len(tiles) >= 256 - ground.OWN, "Забагато різних покриттів у проєкті: найбільше 224")
                tiles.append(s)
            codes[s] = ground.OWN + tiles.index(s)
    cells = {tuple(map(int, k.split(","))): bytearray(ground.unpack(t)) for k, t in g.get("cells", {}).items()}
    soft: dict = {}
    for (x, y), s in pl["road"].items():
        c, i = (x // C, y // C), y % C * C + x % C
        r = cells.get(c)
        if r is None:
            r = cells[c] = bytearray(C * C)
        if not r[i]:
            r[i] = codes[s]
            soft.setdefault(c, bytearray(C * C))[i] = pl["soft"][x, y]
    return {f"{x},{y}": ground.pack(r) for (x, y), r in sorted(cells.items())}, tiles, {c: bytes(v) for c, v in soft.items()}


@lru_cache(maxsize=16)
def _game(cx: int, cy: int, map_folder: str = MAP) -> bytes | None:
    """The game's own ground: 1 asphalt, 2 water, 4 inside a house, 8 nothing."""
    d = basecell.folder(map_folder, cx, cy)
    if d is None:
        return None
    h, pk = lotbin.load(d, cx, cy)
    out = bytearray([8]) * (C * C)
    base = -pk.min_level * 64
    for ci, ch in enumerate(pk.chunks):
        for i in range(64):
            v = ch.get(base + i)
            if v and v[1]:
                t = v[1][0]
                out[(ci % 32 * 8 + i % 8) * C + ci // 32 * 8 + i // 8] = 1 if _street(t) else 2 if tileprops.is_water(t) else 0
    for x, y in ground.indoors(h):
        if 0 <= x < C and 0 <= y < C:
            out[y * C + x] |= 4
    return bytes(out)


def _street(t: str) -> bool:
    return ground.ground_of(t) in ASPHALT or t in MIDDLE


def game_tile(x: int, y: int, map_folder: str = MAP) -> str | None:
    """The lowest tile of a square of the game's map."""
    d = basecell.folder(map_folder, x // C, y // C)
    v = house_copy._get(lotbin.load(d, x // C, y // C)[1], x % C, y % C, 0) if d else None
    return v[1][0] if v and v[1] else None


def game_at(x: int, y: int, map_folder: str = MAP) -> int:
    r = _game(x // C, y // C, map_folder) if x >= 0 and y >= 0 else None
    return r[y % C * C + x % C] if r else 8


# ---------------------------------------------------------------- the cells of the mod

def touched(p: dict) -> dict[tuple[int, int], set]:
    """Squares of the lines by cell, with the squares beside them whose curbs may change."""
    return _touched(json.dumps(p.get("lines", []), sort_keys=True))


@lru_cache(maxsize=8)
def _touched(lines: str) -> dict[tuple[int, int], set]:
    pl = _plan(lines)
    out: dict = {}
    for x, y in pl["road"]:
        for i, j in ((0, 0), (-1, 0), (0, -1), (-1, -1)):
            out.setdefault(((x + i) // C, (y + j) // C), set()).add((x + i, y + j))
    for x, y, *_ in [*pl["deck"], *pl["fence"], *pl["things"], *pl["marks"], *pl["rails"], *pl["holes"]]:
        out.setdefault((x // C, y // C), set()).add((x, y))
    return out


def cells(p: dict) -> dict[tuple[int, int], list]:
    """Cells to build, with what the lines put there."""
    if not p.get("lines"):
        return {}
    return {c: list(v) for c, v in _cells(json.dumps(p["lines"], sort_keys=True), basecell.world(p)).items()}


@lru_cache(maxsize=8)
def _cells(lines: str, world: str) -> dict[tuple[int, int], list]:
    import zlib
    pl, out = _plan(lines), {}
    parts: dict = {}
    for k in ("deck", "fence", "rails"):
        for s, v in pl[k].items():
            parts.setdefault((s[0] // C, s[1] // C), []).append((k, s, str(v)))
    for k in ("curb", "drains", "holes", "things", "marks"):
        for s in pl[k]:
            parts.setdefault((s[0] // C, s[1] // C), []).append((k, tuple(map(str, s))))
    for c, sq in _touched(lines).items():
        if basecell.has(world, *c):
            sign = sorted(map(str, parts.get(c, []))) + sorted(f"{s}{pl['road'].get(s)}{(s[0] + 1, s[1]) in pl['curb']}{(s[0], s[1] + 1) in pl['curb']}" for s in sq)
            out[c] = [["lines", zlib.crc32("|".join(sign).encode())]]
    return out


def apply(h, pk, p: dict, cx: int, cy: int, map_folder: str = MAP) -> dict:
    """Curbs, markings, tracks, fences, decks and lamps of a cell; the ground under them is laid already (merged)."""
    pl, mine = plan(p), touched(p).get((cx, cy))
    if not mine:
        return {"lines": 0}
    land, house = merged(p), ground.indoors(h)
    rasters = ground.rasters(land)
    x0, y0 = cx * C, cy * C

    def get(x, y, z=0):
        return house_copy._get(pk, x - x0, y - y0, z)

    def put(x, y, ts, z=0, room=None):
        old = get(x, y, z)
        house_copy._set(pk, x - x0, y - y0, z, (old[0] if old else -1, ts) if ts else None)

    def here(x, y):
        return x // C == cx and y // C == cy

    def is_road(x, y):
        if pl["soft"].get((x, y)) in (1, 3) and pl["road"][x, y] != ground.WATER:
            return True  # no curb across a side road, of whatever ground
        if here(x, y):
            v = get(x, y)
            return bool(v and v[1] and (x - x0, y - y0) not in house and _street(v[1][0]))
        r = rasters.get((x // C, y // C))
        code = r[y % C * C + x % C] if r else 0
        return ground._kind(land, code) in ASPHALT if code else game_at(x, y, map_folder) == 1

    levels = [s[2] for k in ("deck", "fence", "holes", "things") for s in pl[k] if here(*s[:2])]
    if levels and (min(levels) < pk.min_level or max(levels) > pk.max_level):
        house_copy._relevel(pk, min(pk.min_level, *levels), max(pk.max_level, *levels))
    n = 0
    # decks first: a floor over water or over nothing
    for (x, y, z), t in pl["deck"].items():
        if not here(x, y) or z == 0 and (x - x0, y - y0) in house:
            continue
        ts = (get(x, y, z) or (-1, []))[1]
        slope = t.startswith("ramps_01_")
        if z == 0 and not slope and not any(tileprops.is_water(v) for v in ts):
            continue  # the way to a bridge is common road
        rest = [v for v in ts if not tileprops.is_floor(v) and not ground._is_edge(v) and not tileprops.is_water(v)
                and not (slope and v.startswith(ground._PLANTS + ground._COVER))]
        put(x, y, [surface_tile(t)] + rest, z)
        n += 1
    for x, y, z in pl["holes"]:
        if here(x, y):
            put(x, y, None, z)
    # curbs around the roads that have them; old curbs beside any new road are set right
    for x, y in mine:
        v = get(x, y)
        if not v or not v[1] or (x - x0, y - y0) in house:
            continue
        four = ((x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1))
        old = [t for t in v[1] if _plain_curb(t)]
        curbed = any(s in pl["curb"] for s in four)
        if not old and not curbed:
            continue
        k = CURBS.get(tuple(int(is_road(*s)) for s in four))
        ts = [t for t in v[1] if not _plain_curb(t)]
        if k is not None and not tileprops.is_water(ts[0] if ts else ""):
            ts.append(f"{CURB}{k}")
            if (x, y) in pl["drains"] and k in (10, 11) and (x if k == 10 else y) % 24 == 12:
                ts.append(f"street_decoration_01_{31 if k == 10 else 30}")
            elif k in (8, 9) and (x if k == 8 else y) % 24 == 12 and four[2 if k == 8 else 1] in pl["drains"]:
                ts.append(f"street_decoration_01_{19 if k == 8 else 18}")
        put(x, y, ts)
        n += 1
    for (x, y) in pl["drains"] & mine:  # the grate on the road beside the opening in the curb
        for a, tile in (((x, y - 1), 14), ((x - 1, y), 13)):
            if (x if tile == 14 else y) % 24 == 12 and a not in pl["curb"] and is_road(x, y) and not is_road(*a):
                put(x, y, [*get(x, y)[1], f"street_decoration_01_{tile}"])
    for x, y, z, t, beside in pl["marks"]:
        v = get(x, y, z) if here(x, y) else None
        if not v or not v[1] or z == 0 and (x - x0, y - y0) in house or tileprops.is_water(v[1][0]):
            continue
        if z == 0 and isinstance(beside, (list, tuple)) and game_at(x, y, map_folder) == 1 and all(game_at(*s, map_folder) == 1 for s in beside):
            continue  # a road of the game crosses here
        ts = [u for u in v[1] if not u.startswith("street_trafficlines")] if beside == "zebra" else v[1]
        put(x, y, _both(ts, t), z)
    for (x, y), t in pl["rails"].items():
        v = get(x, y) if here(x, y) else None
        if v and v[1] and (x - x0, y - y0) not in house and not tileprops.is_water(v[1][0]):
            put(x, y, [u for u in v[1] if not u.startswith(ground._PLANTS + (RAIL,)) and not _plain_curb(u)] + [t])
            n += 1
    for (x, y, z), sides in pl["fence"].items():
        if not here(x, y) or z == 0 and (x - x0, y - y0) in house:
            continue
        ts = list((get(x, y, z) or (-1, []))[1])
        if z == 0 and (not ts or tileprops.is_water(ts[0])) and not any(q and q[1] == "deck" for q in sides.values()):
            continue
        for k in ("W", "N", "post"):
            q = sides.get(k)
            if not q or k != "post" and _walled(ts, k):
                continue
            if q[1] == "deck" and z == 0 and not _over_water(x, y, k, map_folder):
                continue
            ts = [v for v in ts if not v.startswith(("vegetation_trees", "e_", "jumbo_tree"))] + [q[0]]
        put(x, y, ts, z)
        n += 1
    for x1, y1, x2, y2 in pl["glade"]:  # no trees under the wires, as in the game
        for x in range(max(x1, x0), min(x2, x0 + C - 1) + 1):
            for y in range(max(y1, y0), min(y2, y0 + C - 1) + 1):
                if (v := get(x, y)) and any(t.startswith(_TREES) for t in v[1]):
                    put(x, y, [t for t in v[1] if not t.startswith(_TREES)])
    for x, y, z, t, what in pl["things"]:
        if not here(x, y) or z == 0 and (x - x0, y - y0) in house:
            continue
        ts = list((get(x, y, z) or (-1, []))[1])
        if what == "pier" and z == 0 and (is_road(x, y) or any(tileprops.blocks(v) for v in ts)) or what == "lamp" and any(
                tileprops.blocks(v) and not v.startswith(ground._PLANTS) for v in ts):
            continue
        if what == "power" and (t in ts or z and any(not v.startswith(power.SHEET) for v in ts)):  # a high house stops the wires
            continue
        ts = [v for v in ts if not v.startswith(("vegetation_trees", "e_", "jumbo_tree", "f_bushes"))]
        put(x, y, [*ts, t], z)
        n += 1
    return {"lines": n}


def _plain_curb(t: str) -> bool:
    return t.startswith(CURB) and t[len(CURB):].isdigit() and int(t[len(CURB):]) < 12


def _both(ts: list[str], t: str) -> list[str]:
    """Two lines on one square that meet in a corner are one tile of the sheet."""
    n = int(t[len(LINE):])
    if n < 32:
        for i, u in enumerate(ts):
            if u == t:
                return ts
            if u.startswith(LINE) and u[len(LINE):].isdigit() and (m := int(u[len(LINE):])) // 8 == n // 8 and m % 2 == n % 2 == 0:
                pair = {frozenset((W, N)): 1, frozenset((N, E)): 3, frozenset((E, S)): 5, frozenset((S, W)): 7}.get(frozenset((m % 8, n % 8)))
                if pair:
                    return [*ts[:i], f"{LINE}{n // 8 * 8 + pair}", *ts[i + 1:]]
    return [*ts, t]


def _walled(ts: list[str], side: str) -> bool:
    keys = (f"Wall{side}", "WallNW", f"Wall{side}Trans", "WallNWTrans", f"DoorWall{side}", f"door{side}", f"Window{side}")
    return any(k in tileprops.props(t) for t in ts for k in keys)


def _over_water(x: int, y: int, side: str, map_folder: str) -> bool:
    return any(game_at(*s, map_folder) & 2 for s in ((x, y), (x, y - 1) if side == "N" else (x - 1, y)))


# ---------------------------------------------------------------- the list of the project

def _check(line: dict, p: dict | None = None, roads_: set = frozenset()) -> dict:
    """What the line meets on the map: -> {status, problems, warnings, line, squares, cells}"""
    problems, warnings = [], []
    q = make(line)
    one = {"lines": [q]}
    pl, sq = plan(one), touched(one)
    m = basecell.world(p)
    own = {(s[0] // C, s[1] // C) for k in ("road", "deck", "fence", "things", "marks", "rails") for s in pl[k]}
    off = {c for c in own if not basecell.has(m, *c)}  # the curbs of a road at the very edge may look beyond it
    if off:
        from . import link
        if q["kind"] in ("road", "rail", "power") and (p or {}).get("new_map") and not any(min(c) < 0 or max(c) >= link.newmap.ROOM for c in off):
            on = [r["name"] for r in link.newmap._own_maps(p.get("mod_id", "")) if not off.isdisjoint(r["cells"])]
            if on:
                problems.append(f"Лінія заходить на іншу вашу карту: {', '.join(on)}.")
            else:
                warnings.append("Тут порожньо: під лінію програма додасть клітинки рівної землі.")
        else:
            problems.append("Лінія виходить за край карти.")
    if len(sq) > CELLS_MAX:
        problems.append(f"Завелика лінія: зачіпає {len(sq)} клітинок карти, найбільше {CELLS_MAX}.")
    if problems:
        return {"status": "block", "problems": problems, "warnings": [], "line": q, "squares": 0, "cells": len(sq)}
    flat = set(pl["road"]) | {s[:2] for s in pl["fence"]} | {s[:2] for s in pl["marks"]} | set(pl["rails"])
    seen = {s: game_at(*s, m) for s in flat | {s[:2] for s in pl["deck"]} | {s[:2] for s in pl["things"] if s[4] != "power" or not s[2]}}
    if q["kind"] == "power" and any(seen[s[:2]] & 6 or seen[s[:2]] == 1 or s[:2] in roads_ for s in pl["things"] if not s[2]):
        warnings.append("Опора стоїть на дорозі, у воді чи в будинку: пересуньте точку.")
    houses = {s for s, v in seen.items() if v & 4}
    if q.get("level"):
        if houses:
            problems.append("Міст проходить через будинок.")
        if any(z == 0 and seen[x, y] & 2 for x, y, z, _, what in pl["things"] if what == "stair") or any(
                z == 0 and t.startswith("ramps") and seen[x, y] & 2 for (x, y, z), t in pl["deck"].items()):
            problems.append("Підйом на міст стоїть у воді: почніть його на березі.")
    elif houses and q["kind"] != "power":
        warnings.append("На шляху будинок: у ньому лінія переривається.")
    wet = sum(1 for s in flat if seen[s] & 2)
    if wet and not q.get("bridge") and not q.get("level") and q.get("surface") != ground.WATER:
        warnings.append("На шляху вода: там лінія переривається. Для дороги виберіть міст.")
    if q.get("bridge") and not wet:
        warnings.append("Під мостом немає води: буде звичайна дорога.")
    if q["kind"] == "zebra" and not any(seen[s] == 1 or s in roads_ for s in flat):
        warnings.append("Тут немає асфальту для переходу.")
    if p:
        mine = {tuple(s) for k in ("placements", "spawn_points") for o in p.get(k, []) if "x" in o and "y" in o for s in [(int(o["x"]), int(o["y"]))]}
        if q.get("surface") == ground.WATER and set(pl["road"]) & ground.occupied(p):
            problems.append("Річка затопила б ваші предмети чи будинки.")
        elif mine & flat and q["kind"] == "fence":
            warnings.append("На лінії паркану стоїть щось ваше.")
    return {"status": "block" if problems else "warn" if warnings else "ok", "problems": problems, "warnings": warnings, "line": q,
            "squares": len(flat) or len(pl["deck"]), "cells": len(sq)}


def check(lines: list[dict] | dict, p: dict | None = None) -> dict:
    lines = lines if isinstance(lines, list) else [lines]
    laid = set()
    if any(q.get("kind") in ("zebra", "power") for q in lines):
        laid = {s for q in ({"lines": [make(v) for v in lines]}, p or {}) for s in plan(q)["road"]}
    all_ = [_check(q, p, laid) for q in lines]
    out = {"problems": list(dict.fromkeys(t for r in all_ for t in r["problems"])), "warnings": list(dict.fromkeys(t for r in all_ for t in r["warnings"])),
           "lines": [r["line"] for r in all_], "pieces": pieces(all_[0]["line"]) if len(all_) == 1 and all_[0]["line"]["kind"] == "fence" else [], "squares": sum(r["squares"] for r in all_), "cells": max((r["cells"] for r in all_), default=0)}
    return {"status": "block" if out["problems"] else "warn" if out["warnings"] else "ok", **out}


def add(p: dict, lines: list[dict]) -> int:
    """Put lines down together: all of them or none."""
    _bad(not lines, "Намалюйте лінію на карті")
    have = p.setdefault("lines", [])
    _bad(len(have) + len(lines) > LINES_MAX, f"Забагато ліній у проєкті: найбільше {LINES_MAX}")
    r = check(lines, p)
    _bad(r["problems"], " ".join(r["problems"]))
    have.extend(r["lines"])
    clear_way(p, r["lines"])
    return len(lines)


def clear_way(p: dict, lines: list[dict], old: dict | None = None) -> None:
    """New roads go through a painted wood or field; what is painted over them later lies above."""
    was = plan({"lines": [old]})["road"] if old else ()
    for wet in (False, True):
        some = [q for q in lines if (q.get("surface") == ground.WATER) == wet]
        if some:
            ground.bare(p, [s for s in plan({"lines": some})["road"] if s not in was], wet)


def _chosen(p: dict, index) -> list[int]:
    ids = sorted({int(i) for i in (index if isinstance(index, (list, tuple)) else [index])})
    _bad(not ids or ids[0] < 0 or ids[-1] >= len(p.get("lines", [])), "Немає такої лінії в проєкті")
    return ids


def edit(p: dict, index: int, fields: dict) -> int:
    i, = _chosen(p, index)
    r = check({**p["lines"][i], **fields}, p)
    _bad(r["problems"], " ".join(r["problems"]))
    old, p["lines"][i] = p["lines"][i], r["lines"][0]
    clear_way(p, r["lines"], old)
    return 1


def remove(p: dict, index, group: bool = False) -> int:
    ids = set(_chosen(p, index))
    if group:
        names = {p["lines"][i].get("group") for i in ids} - {None}
        ids |= {i for i, q in enumerate(p["lines"]) if q.get("group") in names}
        if p.get("decor"):
            p["decor"] = [q for q in p["decor"] if q.get("group") not in names]
    p["lines"] = [q for i, q in enumerate(p["lines"]) if i not in ids]
    return len(ids)


def tidy(p: dict) -> None:
    if not p.get("lines"):
        p.pop("lines", None)


def has_any(p: dict) -> bool:
    return bool(p.get("lines"))


def length(q: dict) -> int:
    return round(sum(math.dist(a, b) for a, b in zip(q["points"], q["points"][1:])))


def summary(p: dict) -> list[str]:
    out = []
    for q in p.get("lines", []):
        x, y = q["points"][0]
        what = FENCES[q["style"]][0][0] if q["kind"] == "fence" else KINDS[q["kind"]][0]
        out.append(f"{what}{' «' + q['name'] + '»' if q.get('name') else ''} від {x},{y}: {length(q)} кв.")
    return out


# ---------------------------------------------------------------- ready sets of lines

TEMPLATES = {"cross": ("Перехрестя", "Crossroads"), "tee": ("Т-подібне перехрестя", "T-junction"), "round": ("Кругове перехрестя", "Roundabout"),
             "over": ("Розв'язка: міст над дорогою", "Overpass"), "rails": ("Переїзд через колію", "Level crossing"),
             "fuel": ("Заправка", "Gas station"), "yard": ("Подвір'я з парканом", "Fenced yard")}


def template(what: str, x: int, y: int, size: int = 48, turn: int = 0, preset: str = "street", style: str = "picket") -> dict:
    """A ready set round the middle x, y: {"lines": [...], "decor": [...]}; turn = quarter turns clockwise."""
    _bad(what not in TEMPLATES, "Немає такої заготовки")
    _bad(not 16 <= int(size) <= 200, "Розмір заготовки: від 16 до 200")
    r, name = int(size) // 2, f"{what}-{x}-{y}"
    road = next((q[3] for q in PRESETS if q[0] == preset and q[3]["kind"] == "road" and not q[3].get("level")), PRESETS[0][3])
    w = road["width"]

    def at(i, j):
        for _ in range(turn % 4):
            i, j = -j, i
        return [x + i, y + j]

    def way(d):
        return "NESW"[("NESW".index(d) + turn) % 4]

    lines, things = [], []

    def lay(line, *pts):
        lines.append({**line, "points": [at(*q) for q in pts], "group": name})

    if what in ("cross", "tee"):
        lay(road, (-r, 0), (r, 0))
        lay(road, (0, -r if what == "cross" else 0), (0, r))
        if road.get("curb"):
            z = {"kind": "zebra", "width": 2}
            lo, hi, e = w // 2, (w - 1) // 2, w // 2 + 2
            lay(z, (-e, -lo), (-e, hi)), lay(z, (e, -lo), (e, hi)), lay(z, (-lo, e), (hi, e))
            if what == "cross":
                lay(z, (-lo, -e), (hi, -e))
    elif what == "round":
        ring = max(10, min(r - 6, w * 2))
        pts = [(round(ring * math.cos(math.pi * k / 8)), round(ring * math.sin(math.pi * k / 8))) for k in range(17)]
        lay({**road, "center": "", "edge": "", "curve": True, "lamps": 0}, *pts)
        for a in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            lay(road, (a[0] * ring, a[1] * ring), (a[0] * r, a[1] * r))
    elif what == "over":
        r = max(r, RAMP_LEN + w)
        lay(road, (0, -r), (0, r))
        lay({**road, "level": 1, "access": "ramps", "guard": True, "curb": False, "walk": 0, "lamps": 0}, (-r, 0), (r, 0))
    elif what == "rails":
        lay(next(q[3] for q in PRESETS if q[0] == "rail"), (0, -r), (0, r))
        lay(road, (-r, 0), (r, 0))
    elif what == "yard":
        lay({"kind": "fence", "style": style, "gates": [{"at": r - 1, "kind": "single"}] if FENCES.get(style, [None] * 7)[5] is not None else []},
            (-r, -r), (r, -r), (r, r), (-r, r), (-r, -r))
    else:
        lay({**_ROAD, "surface": "asphalt_light", "width": 14, "curb": True, "walk": 1}, (-10, 0), (10, 0))
        lay({**_ROAD, "surface": "asphalt_light", "width": 6}, (-7, 6), (-7, max(r, 10)))
        lay({**_ROAD, "surface": "asphalt_light", "width": 6}, (7, 6), (7, max(r, 10)))
        pump = {"N": 14, "S": 14, "E": 12, "W": 12}[way("S")]
        things = [{"tile": f"location_shop_fossoil_01_{pump}", "x": q[0], "y": q[1], "z": 0} for q in (at(-5, 0), at(5, 0))]
    return {"lines": lines, "decor": things}
