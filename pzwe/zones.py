"""Game zones of a project: parking (cars), zombie outfits (police, army, a farm…) and terrain (forest, town, farm).

Project field: game_zones [{type, name, z, rect: [x, y, w, h] | points: [[x, y], …], dir, face, rects}].
`rect` or `points` is what the user drew; `rects` is what the game gets: whole parking stalls, 8x8 chunks for
terrain, a polygon cut into rectangles.

How the game reads zones (42.23): its own metazoneHandler.lua registers the zones of every map's objects.lua on
OnLoadMapZones and wipes ALL zones of the cells of a mod map that has such a file. So the mod does not ship an
objects.lua; it adds its zones in 42/media/lua/server/<mod id>/WorldEdZones.lua, which is loaded after the
game's handler: what is registered last wins for zombie outfits. Terrain zones follow the 8x8 chunks because the
game fills a chunk from the biome map only when the chunk has no such zone yet.
A save keeps its zombie and terrain zones, and cars appear only in chunks not visited yet: new worlds only.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from .basements import _lua_str
from .config import GAME_DIR

LUA_NAME = "WorldEdZones.lua"
MAX_ZONES, MAX_POINTS, MAX_NAME = 32000, 2048, 100
EDGE = 250 * 256  # squares: the world of the game goes to cell 250 (newmap.ROOM)
PARK_MAX = 512 * 512  # squares of a parking zone: each of them is looked at
RECT_SIDE = 1200  # what one registerZone() of the game takes; a bigger zone is written as several
CHUNK = 8
DIRS = ("N", "E", "S", "W")
VEHICLE, ZOMBIES = "ParkingStall", "ZombiesType"

TERRAIN = {  # type -> (Ukrainian, English)
    "TownZone": ("Місто", "Town"), "TrailerPark": ("Трейлерний парк", "Trailer park"), "Farm": ("Ферма", "Farm"),
    "FarmLand": ("Поля ферми", "Farmland"), "Forest": ("Ліс", "Forest"), "DeepForest": ("Глухий ліс", "Deep forest"),
    "Vegitation": ("Зарості", "Vegetation"), "Nav": ("Дорога", "Road"),
}
# Animals. Ranch: a yard where the game may put livestock when it is first seen (sandbox: AnimalRanchChance). AnimalPath: the
# line round the zone is a path wild animals walk (the game's type "Animal", Action = Follow); a path gets a place to eat and one
# to sleep at its corners unless such places are drawn next to it. The game makes paths by itself in cells of forest without any.
RANCH, PATH, EAT, SLEEP = "Ranch", "AnimalPath", "AnimalEat", "AnimalSleep"
ANIMALS = {RANCH: ("Загін для худоби", "Livestock yard"), PATH: ("Стежка тварин", "Animal path"),
           EAT: ("Де тварини їдять", "Animals eat here"), SLEEP: ("Де тварини сплять", "Animals sleep here")}
TYPES = {VEHICLE: ("Паркінг", "Parking"), ZOMBIES: ("Тип зомбі", "Zombie type"), **ANIMALS, **TERRAIN}
LAYERS = {"vehicles": (VEHICLE,), "zombies": (ZOMBIES,), "animals": tuple(ANIMALS), "terrain": tuple(TERRAIN)}

CARS_NAMES = {  # common names first in the list; the rest of the game's names follow as they are
    "parkingstall": ("Звичайна стоянка", "Ordinary car park"), "bad": ("Старі машини", "Old cars"),
    "medium": ("Середні машини", "Average cars"), "good": ("Хороші машини", "Good cars"),
    "sport": ("Спорткари", "Sports cars"), "junkyard": ("Звалище", "Junkyard"),
    "trailerpark": ("Трейлерний парк", "Trailer park"), "farm": ("Ферма", "Farm"), "police": ("Поліція", "Police"),
    "fire": ("Пожежники", "Fire department"), "ambulance": ("Швидка", "Ambulance"), "ranger": ("Рейнджери", "Rangers"),
    "prison": ("В'язниця", "Prison"), "postal": ("Пошта", "Postal service"), "mccoy": ("Лісоруби McCoy", "McCoy logging"),
    "spiffo": ("Spiffo", "Spiffo"), "fossoil": ("Fossoil", "Fossoil"), "carpenter": ("Теслі", "Carpenters"),
    "radio": ("Радіостанція", "Radio station"), "racecar": ("Перегони", "Race cars"),
    "normalburnt": ("Згорілі машини", "Burnt cars"), "specialburnt": ("Згорілі службові", "Burnt service cars"),
    "trafficjamn": ("Затор на північ", "Traffic jam north"), "trafficjams": ("Затор на південь", "Traffic jam south"),
    "trafficjame": ("Затор на схід", "Traffic jam east"), "trafficjamw": ("Затор на захід", "Traffic jam west"),
}
RANCH_NAMES = {
    "chicken": ("Кури", "Chickens"), "chickensmall": ("Кури, маленьке подвір'я", "Chickens, small yard"), "chickenbig": ("Кури, велика ферма", "Chickens, big farm"),
    "cow": ("Корови", "Cows"), "cowlarge": ("Корови, велике стадо", "Cows, big herd"), "pig": ("Свині", "Pigs"), "pigsmall": ("Свині, кілька", "Pigs, a few"),
    "piglarge": ("Свині, велика ферма", "Pigs, big farm"), "pigonlyone": ("Одна свиня", "One pig"), "sheep": ("Вівці", "Sheep"), "sheepsmall": ("Вівці, кілька", "Sheep, a few"),
    "sheeplarge": ("Вівці, велика отара", "Sheep, big flock"), "turkey": ("Індики", "Turkeys"), "turkeysmall": ("Індики, кілька", "Turkeys, a few"),
    "turkeylarge": ("Індики, велика ферма", "Turkeys, big farm"), "rabbit": ("Кролі", "Rabbits"), "rabbitsmall": ("Кролі, кілька", "Rabbits, a few"),
    "poultry": ("Якась птиця", "Some poultry"), "poultrylarge": ("Багато птиці", "Much poultry"), "notchicken": ("Якась худоба", "Some livestock"),
    "notchickenlarge": ("Багато худоби", "Much livestock"),
}
PATH_NAMES = {"deer": ("Олені", "Deer"), "rabbit": ("Кролики", "Rabbits"), "large": ("Великі: олені", "Large: deer"),
              "small": ("Малі: кролики й подібні", "Small: rabbits and the like"), "predator": ("Хижаки", "Predators")}
ZOMBIE_NAMES = {
    "Police": ("Поліція", "Police"), "PoliceState": ("Поліція штату", "State police"), "Army": ("Армія", "Army"),
    "Prison": ("В'язниця", "Prison"), "FireDept": ("Пожежники", "Fire department"), "Doctor": ("Лікарі", "Doctors"),
    "Pharmacist": ("Аптекарі", "Pharmacists"), "Farm": ("Фермери", "Farmers"), "School": ("Школа", "School"),
    "University": ("Університет", "University"), "Survivalist": ("Виживальники", "Survivalists"),
    "SecretBase": ("Секретна база", "Secret base"), "SecretLab": ("Секретна лабораторія", "Secret lab"),
    "Offices": ("Офіс", "Offices"), "Factory": ("Завод", "Factory"), "ConstructionSite": ("Будмайданчик", "Construction site"),
    "CarRepair": ("Автомайстерня", "Car repair"), "Restaurant": ("Ресторан", "Restaurant"), "Bar": ("Бар", "Bar"),
    "Bank": ("Банк", "Bank"), "Rich": ("Багатії", "Rich people"), "TrailerPark": ("Трейлерний парк", "Trailer park"),
    "Rocker": ("Рокери", "Rockers"), "Cowboy": ("Ковбої", "Cowboys"), "Mob": ("Мафія", "Mobsters"),
    "Wedding": ("Весілля", "Wedding"), "Beach": ("Пляж", "Beach"), "Swimmer": ("Плавці", "Swimmers"),
    "Athletic": ("Спортсмени", "Athletes"), "NursingHome": ("Будинок літніх", "Nursing home"),
}


# ------------------------------------------------------------------ names the game knows

def _lua_text(rel: str) -> str:
    f = GAME_DIR / "media" / "lua" / "shared" / rel
    if not f.is_file():
        return ""
    s = f.read_text(encoding="utf-8", errors="replace")
    s = re.sub(r"--\[(=*)\[.*?\]\1\]", "", s, flags=re.S)
    return re.sub(r"--[^\n]*", "", s)


@lru_cache(maxsize=1)
def names() -> dict[str, tuple[str, ...]]:
    """{type: names the game has a definition for}; empty tuples without the game."""
    cars = set(re.findall(r"^\s*VehicleZoneDistribution\.([A-Za-z]\w*)\s*=", _lua_text("VehicleZoneDefinition.lua"), re.M))
    zombies = set(re.findall(r"^\s*ZombiesZoneDefinition\.([A-Za-z]\w*)\s*=", _lua_text("NPCs/ZombiesZoneDefinition.lua"), re.M))
    # the game looks a car list up by the lower-case zone name: names with capitals are never found
    ranch = set(re.findall(r'^\s*RanchZoneDefinitions\.type\["(\w+)"\]\s*=', _lua_text("Definitions/animal/RanchZoneDefinitions.lua"), re.M))
    wild = _lua_text("Definitions/animal/MigrationGroupDefinitions.lua")
    paths = set(re.findall(r'^\s*MigrationGroupDefinitions\["(\w+)"\]\s*=', wild, re.M))
    return {VEHICLE: tuple(sorted(n for n in cars if n == n.lower())), ZOMBIES: tuple(sorted(zombies - {"Default"})), RANCH: tuple(sorted(ranch)), PATH: tuple(sorted(paths))}


@lru_cache(maxsize=1)
def common_cars() -> dict[str, int]:
    """{special car zone: on how many of 100 places the game puts an ordinary car all the same}"""
    s = _lua_text("VehicleZoneDefinition.lua")
    share = dict(re.findall(r"^\s*VehicleZoneDistribution\.(\w+)\.chanceToSpawnNormal\s*=\s*(\d+)", s, re.M))
    return {n: int(share.get(n, 80)) for n in re.findall(r"^\s*VehicleZoneDistribution\.(\w+)\.specialCar\s*=\s*true", s, re.M)}


def _name_list(known: tuple[str, ...], titles: dict) -> list[dict]:
    first = [n for n in titles if n in known or not known]
    rest = [n for n in known if n not in titles]
    return [{"id": n, "uk": titles[n][0], "en": titles[n][1]} for n in first] + [{"id": n, "uk": n, "en": n} for n in rest]


def catalog() -> dict:
    """For the window and MCP: zone types, their names, directions and limits."""
    k = names()
    return {"types": [{"id": t, "uk": uk, "en": en, "layer": layer(t)} for t, (uk, en) in TYPES.items()],
            "names": {VEHICLE: [{**q, "common": common_cars().get(q["id"], 0)} for q in _name_list(k[VEHICLE], CARS_NAMES)], ZOMBIES: _name_list(k[ZOMBIES], ZOMBIE_NAMES), RANCH: _name_list(k[RANCH], RANCH_NAMES), PATH: _name_list(k[PATH], PATH_NAMES)},
            "dirs": list(DIRS), "max_points": MAX_POINTS, "max_side": EDGE}


def layer(type_: str) -> str:
    return next(k for k, v in LAYERS.items() if type_ in v)


# ------------------------------------------------------------------ geometry (whole numbers only)

def _cross(a, b, c) -> int:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on(a, b, p) -> bool:
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def _touch(a, b, c, d) -> bool:
    """Do the segments ab and cd have a common point?"""
    s = lambda v: (v > 0) - (v < 0)
    o1, o2, o3, o4 = s(_cross(a, b, c)), s(_cross(a, b, d)), s(_cross(c, d, a)), s(_cross(c, d, b))
    if o1 != o2 and o3 != o4:
        return True
    return (o1 == 0 and _on(a, b, c)) or (o2 == 0 and _on(a, b, d)) or (o3 == 0 and _on(c, d, a)) \
        or (o4 == 0 and _on(c, d, b))


def check_polygon(points) -> list[tuple[int, int]]:
    """The corners (on tile corners) as whole numbers, or ValueError with what is wrong with the outline."""
    try:
        if any(float(v) != int(v) for p in points for v in p):
            raise ValueError
        pts = [(int(x), int(y)) for x, y in points]
    except (TypeError, ValueError):
        raise ValueError("Вершини багатокутника мають бути парами цілих чисел") from None
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    if not 3 <= len(pts) <= MAX_POINTS:
        raise ValueError(f"Багатокутник має мати від 3 до {MAX_POINTS} вершин")
    if len(set(pts)) != len(pts):
        raise ValueError("Вершини багатокутника повторюються")
    n = len(pts)
    if sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)) == 0:
        raise ValueError("Багатокутник не має площі")
    for i in range(n):
        a, b, c = pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
        if _cross(a, b, c) == 0 and (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < 0:
            raise ValueError("Сторона багатокутника повертає назад по собі")
        for j in range(i + 2, n):
            if (j + 1) % n != i and _touch(a, b, pts[j], pts[(j + 1) % n]):
                raise ValueError("Сторони багатокутника перетинаються або торкаються")
    return pts


def polygon_rows(pts) -> dict[int, list[tuple[int, int]]]:
    """{y: [(x0, x1), …)} — the tiles whose centre is inside (even-odd rule)."""
    rows, n = {}, len(pts)
    for y in range(min(p[1] for p in pts), max(p[1] for p in pts)):
        xs = []
        for i in range(n):
            (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
            if y0 > y1:
                x0, y0, x1, y1 = x1, y1, x0, y0
            if y0 <= y < y1:  # the centre line y + 1/2 crosses this side; first tile with its centre at or past it
                dy = y1 - y0
                xs.append(-((-((2 * x0 - 1) * dy + (2 * y + 1 - 2 * y0) * (x1 - x0))) // (2 * dy)))
        xs.sort()
        spans = [(a, b) for a, b in zip(xs[::2], xs[1::2]) if a < b]
        if spans:
            rows[y] = _join(spans)
    return rows


def _join(spans) -> list[tuple[int, int]]:
    out = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def rows_to_rects(rows) -> list[list[int]]:
    """Rows of spans -> rectangles [x, y, w, h] that do not overlap: equal spans of neighbouring rows are joined."""
    done, live = [], {}
    for y in sorted(rows):
        now = {}
        for sp in rows[y]:
            r = live.get(sp)
            if r and r[1] + r[3] == y:
                r[3] += 1
            else:
                r = [sp[0], y, sp[1] - sp[0], 1]
                done.append(r)
            now[sp] = r
        live = now
    return sorted(done, key=lambda r: (r[1], r[0]))


def stalls(x: int, y: int, w: int, h: int, dir: str = "N") -> list[int] | None:  # noqa: A002
    """The part of a rectangle that whole parking places fill (3x5 facing N/S, 5x3 facing E/W), in its middle."""
    sw, sh = (3, 5) if dir in ("N", "S") else (5, 3)
    nw, nh = w // sw * sw, h // sh * sh
    return [x + (w - nw) // 2, y + (h - nh) // 2, nw, nh] if nw and nh else None


def chunk_rects(rects) -> list[list[int]]:
    """Whole 8x8 chunks at least half covered by the rectangles (or the most covered one, for a small zone)."""
    n: dict[tuple[int, int], int] = {}
    for x, y, w, h in rects:
        for cy in range(y // CHUNK, (y + h - 1) // CHUNK + 1):
            dy = min(y + h, (cy + 1) * CHUNK) - max(y, cy * CHUNK)
            for cx in range(x // CHUNK, (x + w - 1) // CHUNK + 1):
                n[cx, cy] = n.get((cx, cy), 0) + dy * (min(x + w, (cx + 1) * CHUNK) - max(x, cx * CHUNK))
    keep = [c for c, k in n.items() if 2 * k >= CHUNK * CHUNK] or [max(sorted(n), key=lambda c: n[c])]
    rows: dict[int, list] = {}
    for cx, cy in keep:
        rows.setdefault(cy, []).append((cx, cx + 1))
    return [[v * CHUNK for v in r] for r in rows_to_rects({y: _join(s) for y, s in rows.items()})]


def _overlap(a, b) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def bounds(rects) -> list[int]:
    x, y = min(r[0] for r in rects), min(r[1] for r in rects)
    return [x, y, max(r[0] + r[2] for r in rects) - x, max(r[1] + r[3] for r in rects) - y]


# ------------------------------------------------------------------ a zone

def area(rect=None, points=None) -> tuple[dict, list[list[int]]]:
    """A drawn place: ({"rect"} or {"points"}, its rectangles of squares). ValueError says what is wrong."""
    if (rect is None) == (points is None):
        raise ValueError("Зона має бути або прямокутником, або багатокутником")
    if rect is not None:
        x, y, w, h = (int(v) for v in rect)
        if w < 1 or h < 1:
            raise ValueError("Зона порожня")
        shape, rects = {"rect": [x, y, w, h]}, [[x, y, w, h]]
    else:
        pts = check_polygon(points)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        x, y, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
        shape = {"points": [list(p) for p in pts]}
    if x < 0 or y < 0 or x + w > EDGE or y + h > EDGE:
        raise ValueError("Зона виходить за карту")
    if rect is None:
        rects = rows_to_rects(polygon_rows(pts))
        if not rects:
            raise ValueError("Багатокутник не накриває жодної клітинки")
    return shape, rects


def make(type: str, name: str = "", rect=None, points=None, dir: str = "N", face: bool = True,  # noqa: A002
         z: int = 0) -> dict:
    """A checked zone record; ValueError says what is wrong. Does not look at the map (see check)."""
    if type not in TYPES:
        raise ValueError(f"невідомий тип зони: {type}")
    name, z = str(name or "").strip(), int(z)
    if len(name) > MAX_NAME or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError(f"Назва зони: до {MAX_NAME} символів, без керівних")
    if not -32 <= z <= 31:
        raise ValueError("Рівень зони має бути від -32 до 31")
    zone: dict = {"type": type, "name": name, "z": z}
    if type == VEHICLE:
        if z:
            raise ValueError("Паркінг можливий лише на рівні землі")
        if dir not in DIRS:
            raise ValueError(f"напрям: {', '.join(DIRS)}")
        zone.update(name=name or "parkingstall", dir=dir, face=bool(face))
    elif type == ZOMBIES and not name:
        raise ValueError("Виберіть, які зомбі тут будуть")
    elif type in (RANCH, PATH) and not name:
        raise ValueError("Виберіть, які тварини тут будуть")
    elif type in ANIMALS and z:
        raise ValueError("Тварини живуть лише на рівні землі")
    shape, rects = area(rect, points)
    zone.update(shape)
    if type == VEHICLE:
        rects = [s for s in (stalls(*r, dir) for r in rects) if s]
        if not rects:
            raise ValueError("Тут не вміщується жодне місце для машини: потрібно 3×5 клітинок (на північ чи південь) "
                             "або 5×3 (на схід чи захід)")
    elif type in TERRAIN:
        rects = chunk_rects(rects)
    zone["rects"] = rects
    return zone


def outline(zone: dict) -> list[list[int]]:
    """The corners of a zone; of a path: what the animals walk along."""
    if "points" in zone:
        return zone["points"]
    x, y, w, h = zone["rect"]
    return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]


def _middle(zone: dict) -> tuple[int, int]:
    x, y, w, h = bounds(zone["rects"])
    return x + w // 2, y + h // 2


def _near_path(place: dict, path: dict, far: int = 40) -> tuple | None:
    """(distance, x, y): the nearest point of a path to a place where animals eat or sleep."""
    (px, py), pts, best = _middle(place), outline(path), None
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        dx, dy = bx - ax, by - ay
        k = max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / ((dx * dx + dy * dy) or 1)))
        x, y = round(ax + dx * k), round(ay + dy * k)
        q = (((x - px) ** 2 + (y - py) ** 2) ** .5, x, y)
        best = min(best or q, q)
    return best if best and best[0] <= far + max(bounds(place["rects"])[2:]) / 2 else None


def animal_lines(p: dict) -> list[tuple[list, str, str]]:
    """What the game gets for the paths: [(points, Action, AnimalType)]: closed lines, short branches to eat and to sleep."""
    zs, out = p.get("game_zones", []), []
    paths = [q for q in zs if q["type"] == PATH]
    for q in paths:
        pts = outline(q)
        out.append((pts + pts[:1], "Follow", q["name"]))
        n, (mx, my) = len(pts), _middle(q)
        for type_, action, i in ((EAT, "Eat", 0), (SLEEP, "Sleep", n // 2)):
            own = [(near[1:], _middle(v)) for v in zs if v["type"] == type_ and (near := _near_path(v, q))]
            if not own:  # 12 squares from a corner towards the middle
                x, y = pts[i]
                d = max(1, ((mx - x) ** 2 + (my - y) ** 2) ** .5)
                own = [((x, y), (round(x + (mx - x) * min(12, d) / d), round(y + (my - y) * min(12, d) / d)))]
            out += [([list(a), list(b)], action, "") for a, b in own if tuple(a) != tuple(b)]
    return out


def places(zone: dict) -> int:
    """How many cars fit."""
    return sum(w * h for _, _, w, h in zone["rects"]) // 15 if zone["type"] == VEHICLE else 0


@lru_cache(maxsize=1)
def game_parking(map_folder: str = "Muldraugh, KY") -> tuple:
    """Parking zones of the game's own map: ((x, y, w, h), …)."""
    from . import basecell
    f = basecell.game_dir(map_folder) / "objects.lua"
    if not f.is_file():
        return ()
    rx = re.compile(r'type = "(?:ParkingStall|Vehicle)", x = (-?\d+), y = (-?\d+), z = 0, width = (\d+), height = (\d+)')
    return tuple(tuple(map(int, m.groups())) for m in rx.finditer(f.read_text(encoding="utf-8", errors="replace")))


def check(zone: dict, project: dict | None = None, skip: int | None = None, map_folder: str = "Muldraugh, KY") -> dict:
    """Can the zone be there? -> {status: ok|warn|block, problems, warnings, zone, places}. skip: its own index
    in the project when it is being edited."""
    from . import basecell, lotsrc, placement
    C = lotsrc.CELL
    problems, warnings = [], []
    known = names().get(zone["type"], ())
    if known and zone["name"] not in known:
        warnings.append(f"Назви «{zone['name']}» у файлах гри немає: зона діятиме лише з модом, який її додає.")
    for i, o in enumerate((project or {}).get("game_zones", [])):
        if i != skip and layer(o["type"]) == layer(zone["type"]) and (zone["type"] not in ANIMALS or zone["type"] == o["type"] == RANCH) and o.get("z", 0) == zone["z"] \
                and any(_overlap(a, b) for a in zone["rects"] for b in o["rects"]):
            problems.append(f"Перетинається із зоною {i + 1} того самого виду.")
    need = {(cx, cy) for x, y, w, h in zone["rects"]
            for cx in range(x // C, (x + w - 1) // C + 1) for cy in range(y // C, (y + h - 1) // C + 1)}
    if any(not basecell.has(basecell.world(project, map_folder), cx, cy) for cx, cy in need):
        problems.append("Частина зони лежить поза картою гри.")
    elif zone["type"] == VEHICLE and sum(w * h for _, _, w, h in zone["rects"]) > PARK_MAX:
        problems.append("Завелика стоянка: зробіть її меншою або поділіть на кілька.")
    elif zone["type"] == VEHICLE:
        cells = {c: placement._cell(*c, map_folder, (project or {}).get("mod_id")) for c in need}
        _check_parking(zone, cells, problems, warnings)
        n = sum(any(_overlap(r, g) for r in zone["rects"]) for g in game_parking(map_folder))
        if n:
            warnings.append(f"Тут уже є стоянка гри (зон: {n}): машин може стати більше, ніж місць.")
    elif zone["type"] == RANCH and min(bounds(zone["rects"])[2:]) < 5:
        warnings.append("Загін замалий: тваринам потрібно хоча б 5×5 клітинок.")
    elif zone["type"] in (EAT, SLEEP) and not any(_near_path(zone, o) for o in (project or {}).get("game_zones", []) if o["type"] == PATH):
        warnings.append("Поруч немає стежки тварин: це місце діятиме, коли стежка проходитиме ближче ніж за 40 клітинок.")
    elif zone["type"] in TERRAIN and [zone.get("rect")] != zone["rects"]:
        warnings.append("Природну зону вирівняно по квадратах 8×8: так її читає гра.")
    return {"status": "block" if problems else "warn" if warnings else "ok", "problems": problems,
            "warnings": warnings, "zone": zone, "places": places(zone)}


def _check_parking(zone: dict, cells: dict, problems: list, warnings: list) -> None:
    from . import lotsrc, placement
    C, rooms = lotsrc.CELL, set()
    for (cx, cy), data in cells.items():
        for room in data[0].rooms if data else ():
            if room.level >= 0 and room.name != "emptyoutside" and any(
                    _overlap((cx * C + a, cy * C + b, w, h), r) for a, b, w, h in room.rects for r in zone["rects"]):
                rooms.add(room.name)
    if rooms:
        problems.append("Паркінг заходить на будівлю (" + ", ".join(sorted(rooms)[:4]) + ").")
    water = busy = 0
    for x, y, w, h in zone["rects"]:
        for X in range(x, x + w):
            for Y in range(y, y + h):
                tiles = placement._square_tiles(cells, X, Y, 0)
                if any(t.startswith("blends_natural_02") for t in tiles):
                    water += 1
                elif any(not t.startswith(placement._FREE_PREFIXES + ("floors_", "street_")) for t in tiles):
                    busy += 1
    if water:
        problems.append("Паркінг заходить на воду.")
    if busy and not rooms:
        warnings.append(f"На стоянці є дерева чи інші перешкоди (клітинок: {busy}): там машини можуть не з'явитися.")


# ------------------------------------------------------------------ the project

def has_any(p: dict) -> bool:
    return bool(_all(p))


def _all(p: dict) -> list[dict]:
    """The zones drawn by hand, the car places of the project's parkings, rich and poor homes."""
    from . import bigmap, roads
    return [*p.get("game_zones", []), *roads.zones_of(p), *wealth_zones(p), *bigmap.zones_of(p)]


WEALTH = {"rich": "Rich", "poor": "TrailerPark"}  # the names the loot lists of the game ask for (forceForZones)


def wealth_zones(p: dict) -> list[dict]:
    """What the game puts into the furniture of a home depends on the loot zone it stands in."""
    return [{"type": "LootZone", "name": WEALTH[m["wealth"]], "z": 0, "rects": [m["bbox"]]} for m in p.get("moved", []) if m.get("wealth") in WEALTH]


def _put(p: dict, zone: dict, index: int | None) -> dict:
    r = check(zone, p, skip=index)
    if r["problems"]:
        raise ValueError(" ".join(r["problems"]))
    if index is None:
        if len(p.get("game_zones", [])) >= MAX_ZONES:
            raise ValueError(f"У проєкті вже {MAX_ZONES} зон, більше не можна")
        p.setdefault("game_zones", []).append(zone)
    else:
        p["game_zones"][index] = zone
    return r


def add(p: dict, **fields) -> dict:
    """Add a zone (fields of make) to the project; returns its check."""
    return _put(p, make(**fields), None)


def _index(p: dict, index: int) -> int:
    i = int(index)
    if not 0 <= i < len(p.get("game_zones", [])):
        raise ValueError(f"Немає зони {i + 1}")
    return i


def edit(p: dict, index: int, **fields) -> dict:
    """Change some fields of zone #index; a new rect replaces points and the other way round."""
    i = _index(p, index)
    old = {k: v for k, v in p["game_zones"][i].items() if k != "rects"}
    new = {k: v for k, v in fields.items() if v is not None}
    if "rect" in new or "points" in new:
        old.pop("rect", None)
        old.pop("points", None)
    if new.get("type", old["type"]) != old["type"] and "name" not in new:
        old.pop("name")
    return _put(p, make(**{**old, **new}), i)


def remove(p: dict, index: int) -> dict:
    i = _index(p, index)
    p["game_zones"].pop(i)
    if not p["game_zones"]:
        p.pop("game_zones")
    return p


def summary(p: dict) -> list[str]:
    out = []
    for q in p.get("game_zones", []):
        x, y, w, h = bounds(q["rects"])
        t = TYPES[q["type"]][0]
        if q["type"] == VEHICLE:
            out.append(f"{t} «{q['name']}» на {x},{y}: місць для машин {places(q)}")
        else:
            out.append(f"{t}{' «' + q['name'] + '»' if q['name'] else ''} на {x},{y}: {w}×{h}")
    return out


def inside(zone: dict) -> list[int]:
    """A square in the middle of the zone's biggest rectangle."""
    x, y, w, h = max(zone["rects"], key=lambda r: r[2] * r[3])
    return [x + w // 2, y + h // 2, zone.get("z", 0)]


def test_result(p: dict, vals: dict) -> dict:
    """What the in-game check found of the zones, in plain words."""
    lines, ok = [], True
    for i, q in enumerate(p.get("game_zones", [])):
        if q["type"] in (PATH, EAT, SLEEP):  # lines, not squares: the check by a square does not see them
            continue
        got = vals.get("zones " + ",".join(map(str, inside(q))))
        t = TYPES[q["type"]][0]
        if got is None:
            lines.append(f"Зону {i + 1} не перевірено: вона далеко від гравця.")
        elif f"{q['type']}={q['name']}" in got.split(" "):
            lines.append(f"Зона {i + 1} ({t}) є в грі.")
        else:
            ok = False
            lines.append(f"Зони {i + 1} ({t}) у грі не видно.")
    return {"ok": ok, "lines": lines}


# ------------------------------------------------------------------ the mod file

_lstr = _lua_str


def _pieces(rects) -> list[tuple]:
    return [(a, b, min(RECT_SIDE, x + w - a), min(RECT_SIDE, y + h - b)) for x, y, w, h in rects for a in range(x, x + w, RECT_SIDE) for b in range(y, y + h, RECT_SIDE)]


def lua(p: dict, mod_id: str = "") -> str:
    rows = []
    for q in _all(p):
        if q["type"] in (PATH, EAT, SLEEP):
            continue
        car = f', dir = "{q["dir"]}", face = {"true" if q.get("face", True) else "false"}' if q["type"] == VEHICLE else ""
        for x, y, w, h in q["rects"] if q["type"] == VEHICLE else _pieces(q["rects"]):
            rows.append(f'    {{ name = {_lstr(q["name"])}, type = "{q["type"]}", x = {x}, y = {y}, z = {q.get("z", 0)}, '
                        f"w = {w}, h = {h}{car} }},")
    walks = [f'    {{ action = "{a}", animal = {_lstr(t)}, points = {{ {", ".join(str(v) for q in pts for v in q)} }} }},' for pts, a, t in animal_lines(p)]
    text = LUA_TEMPLATE.replace("%ZONES%", "\n".join(rows)).replace("%KEPT%", _lstr(f"WorldEdZones.{mod_id}"))
    return text + PATHS_TEMPLATE.replace("%PATHS%", "\n".join(walks)) if walks else text


LUA_TEMPLATE = r'''-- World Editor: game zones of this mod (parking, zombie types, terrain).
-- Generated by the editor (Редактор світу): change them there, not here.
-- Not in objects.lua on purpose: with that file the game wipes every zone in the cells of the mod's map.
local ZONES = {
%ZONES%
}

Events.OnLoadMapZones.Add(function()
    local world, cars = getWorld(), false
    for _, q in ipairs(ZONES) do
        if q.type == "ParkingStall" then
            cars = true
            world:registerVehiclesZone(q.name, q.type, q.x, q.y, q.z, q.w, q.h,
                { Direction = q.dir, FaceDirection = q.face })
        else
            world:registerZone(q.name, q.type, q.x, q.y, q.z, q.w, q.h)
        end
    end
    if cars then world:checkVehiclesZones() end
end)

-- A world made before this mod, or before this zone, brings its own list of zones and drops the ones above (all but the
-- parking, which is not in it): what is missing is added once more, and the world keeps it from then on.
local function known(q)
    local all = getZones(q.x, q.y, q.z)
    for i = 0, (all and all:size() or 0) - 1 do
        local v = all:get(i)
        if v:getType() == q.type and v:getName() == q.name and v:getX() == q.x and v:getY() == q.y
            and v:getWidth() == q.w and v:getHeight() == q.h then return v end
    end
    return nil
end

-- The world remembers the zones it has from this mod. One that is no longer in the list above leaves the world too.
Events.OnLoadedMapZones.Add(function()
    if isClient() then return end
    local kept, now, gone = ModData.getOrCreate(%KEPT%), {}, {}
    for _, q in ipairs(ZONES) do
        if q.type ~= "ParkingStall" then
            now[table.concat({ q.type, q.x, q.y, q.z, q.w, q.h, q.name }, "|")] =
                { name = q.name, type = q.type, x = q.x, y = q.y, z = q.z, w = q.w, h = q.h }
            if not known(q) then getWorld():registerZone(q.name, q.type, q.x, q.y, q.z, q.w, q.h) end
        end
    end
    for k in pairs(kept) do
        if not now[k] then gone[#gone + 1] = k end
    end
    for _, k in ipairs(gone) do
        local v = known(kept[k])
        if v then getWorld():getMetaGrid():removeZone(v) end
        kept[k] = nil
    end
    for k, q in pairs(now) do kept[k] = q end
end)
'''


PATHS_TEMPLATE = r'''
-- Paths of wild animals, places where they eat and sleep.
local PATHS = {
%PATHS%
}

Events.OnLoadMapZones.Add(function()
    local grid = getWorld():getMetaGrid()
    for _, q in ipairs(PATHS) do
        local more = { Action = q.action }
        if q.animal ~= "" then more.AnimalType = q.animal end
        grid:registerGeometryZone("", "Animal", 0, "polyline", q.points, more)
    end
end)

-- The same for a world made earlier: its own list of paths took the place of the one above.
Events.OnLoadedMapZones.Add(function()
    if isClient() then return end
    local grid = getWorld():getMetaGrid()
    for _, q in ipairs(PATHS) do
        local x, y, u, v = q.points[1], q.points[2], q.points[1], q.points[2]
        for i = 3, #q.points, 2 do
            x, y = math.min(x, q.points[i]), math.min(y, q.points[i + 1])
            u, v = math.max(u, q.points[i]), math.max(v, q.points[i + 1])
        end
        local cell = grid:getCellData(math.floor(q.points[1] / 256), math.floor(q.points[2] / 256))
        local there = cell == nil
        for i = 0, (cell and cell:getAnimalZonesSize() or 0) - 1 do
            local a = cell:getAnimalZone(i)
            if a:getX() == x and a:getY() == y and a:getWidth() == u - x + 1 and a:getHeight() == v - y + 1 then there = true end
        end
        if not there then
            local more = { Action = q.action }
            if q.animal ~= "" then more.AnimalType = q.animal end
            grid:registerGeometryZone("", "Animal", 0, "polyline", q.points, more)
        end
    end
end)
'''


def file_of(root: Path, mod_id: str) -> Path:
    return Path(root) / "42" / "media" / "lua" / "server" / mod_id / LUA_NAME


def write(root: Path, mod_id: str, p: dict) -> str | None:
    """Write the zones Lua of a mod folder (none for a project that never had zones)."""
    f = file_of(root, mod_id)
    if not has_any(p) and not f.exists():
        return None  # once written it stays, empty: worlds played with the old zones take them out by it
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(lua(p, mod_id), encoding="utf-8", newline="\n")
    return str(f)
