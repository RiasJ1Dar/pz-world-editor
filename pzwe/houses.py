"""Catalog of the game's own above-ground buildings: every building of the map, read straight from the
compiled .lotheader files, grouped into designs (same rooms and size) with Ukrainian descriptive names."""
from __future__ import annotations

import json
import struct
import threading
from functools import lru_cache
from pathlib import Path

from . import worldmap
from .config import GAME_DIR, RUNS_DIR
from .room_words import word

CACHE_DIR = RUNS_DIR / "_worlded-cache"
PREVIEWS = CACHE_DIR / "house_previews"
CELL = 256
_lock = threading.Lock()


# ------------------------------------------------------------------ .lotheader (binary)

def read_header(data: bytes) -> tuple[list, list]:
    """Rooms [(name, level, [(x, y, w, h)])] in cell coords and buildings [[room index]].
    Layout: optional "LOTH", version 0|1, tile names, chunk size, levels, rooms, buildings."""
    pos = 4 if data[:4] == b"LOTH" else 0

    def i32():
        nonlocal pos
        v = struct.unpack_from("<i", data, pos)[0]
        pos += 4
        return v

    def line():
        nonlocal pos
        end = data.index(b"\n", pos)
        s = data[pos:end].decode("utf-8", "replace").strip()
        pos = end + 1
        return s

    version = i32()
    for _ in range(i32()):
        end = data.index(b"\n", pos)
        pos = end + 1
    if version == 0:
        pos += 1
    i32(), i32()  # chunk size 8x8
    if version == 0:
        i32()
    else:
        i32(), i32()
    rooms = []
    for _ in range(i32()):
        name = line()
        level = i32()
        rects = [(i32(), i32(), i32(), i32()) for _ in range(i32())]
        nobj = i32()
        pos += nobj * 12  # room objects (type, x, y)
        rooms.append((name, level, rects))
    buildings = [[i32() for _ in range(i32())] for _ in range(i32())]
    return rooms, buildings


# ------------------------------------------------------------------ names

KIND_BY_ROOM = [  # (room-name substrings, Ukrainian kind); first match on the building's main rooms
    (("policestorage", "policeoffice", "police"), "Поліцейська дільниця"),
    (("firestorage", "fire"), "Пожежна частина"), (("church",), "Церква"), (("classroom",), "Школа"),
    (("gasstore", "gasstation"), "Заправка"), (("motelroom",), "Мотель"), (("pharmacy",), "Аптека"),
    (("bank",), "Банк"), (("spiffo",), "Ресторан Spiffo's"), (("pizza",), "Піцерія"),
    (("restaurant", "dining"), "Ресторан"), (("bar",), "Бар"), (("cafe", "coffee"), "Кафе"),
    (("grocery",), "Продуктовий магазин"), (("liquorstore",), "Алкогольна крамниця"),
    (("clothesstore", "clothingstore"), "Магазин одягу"), (("gunstore",), "Збройова крамниця"),
    (("toolstore", "hardware"), "Господарський магазин"), (("electronicsstore",), "Магазин електроніки"),
    (("bookstore",), "Книгарня"), (("barber",), "Перукарня"), (("laundromat",), "Пральня"),
    (("medical", "hospital"), "Медзаклад"), (("warehouse",), "Склад"), (("factory",), "Фабрика"),
    (("mechanic",), "Автомайстерня"), (("barn", "farmstorage"), "Хлів"), (("garage",), "Гараж"),
    (("shed",), "Сарай"), (("office",), "Офіс"),
    (("traincar",), "Вагон"), (("loggingtruck",), "Лісовоз"), (("armytent",), "Армійський намет"),
    (("picnic",), "Альтанка"), (("storageunit",), "Бокс складу"), (("producestorage",), "Овочесховище"),
    (("derelict",), "Занедбана будівля"), (("construction",), "Будова"), (("security",), "Пост охорони"),
    (("agriworkerdorm",), "Гуртожиток робітників"), (("railroadrepair",), "Залізнична майстерня"),
    (("boathouse",), "Човнярня"), (("drugshack",), "Нарколабораторія"), (("hunting",), "Мисливський будиночок"),
    (("bathroom",), "Вбиральня"), (("janitor",), "Підсобка"), (("empty",), "Порожня будівля"),
]
KIND_BY_TYPE = {
    "home": "Будинок", "shop": "Крамниця", "food": "Заклад харчування", "office": "Офіс",
    "medical": "Медзаклад", "services": "Службова будівля", "education": "Громадська будівля",
    "industry": "Промислова будівля", "farm": "Ферма", "outbuilding": "Господарська будівля",
    "motel": "Мотель", "other": "Будівля",
}
_GENERIC = {"hall", "bathroom", "storage", "closet", "emptyoutside", "empty", "kitchen", "livingroom",
            "bedroom", "kidsbedroom", "diningroom", "laundry", "office"}
ROOMS_UK = {
    "bedroom": ("спальня", "спальні", "спалень"), "kidsbedroom": ("дитяча", "дитячі", "дитячих"),
    "bathroom": ("ванна", "ванні", "ванних"), "kitchen": ("кухня", "кухні", "кухонь"),
    "livingroom": ("вітальня", "вітальні", "віталень"), "diningroom": ("їдальня", "їдальні", "їдалень"),
    "hall": ("коридор", "коридори", "коридорів"), "closet": ("шафа-кімната", "шафи-кімнати", "шаф-кімнат"),
    "garage": ("гараж", "гаражі", "гаражів"), "laundry": ("пральня", "пральні", "пралень"),
    "storage": ("комора", "комори", "комор"), "office": ("кабінет", "кабінети", "кабінетів"),
    "garagestorage": ("гараж-комора", "гаражі-комори", "гаражів-комор"), "shed": ("сарай", "сараї", "сараїв"),
}


def _plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} {one}"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} {few}"
    return f"{n} {many}"


def _size_word(area: int) -> str:
    return ("крихітний" if area <= 60 else "малий" if area <= 120 else "середній" if area <= 250
            else "великий" if area <= 600 else "величезний")


def _kind(btype: str, room_area: dict) -> str:
    main = [n for n, _ in sorted(room_area.items(), key=lambda kv: -kv[1]) if n not in _GENERIC]
    if btype == "home":
        if any("mobile" in n or "trailer" in n for n in room_area):
            return "Трейлер"
        return "Будинок"
    if btype == "other" and set(room_area) <= {"bathroom", "hall", "storage", "empty"} and "bathroom" in room_area:
        return "Вбиральня"
    for n in main[:3] or list(room_area)[:3]:
        for keys, word in KIND_BY_ROOM:
            if any(k in n for k in keys):
                return word
    return KIND_BY_TYPE.get(btype, "Будівля")


# ------------------------------------------------------------------ scan

def _map_dir(map_folder: str) -> Path:
    return GAME_DIR / "media" / "maps" / map_folder


def scan(map_folder: str = "Muldraugh, KY") -> dict:
    """All designs of the map (cached by the folder's newest header time)."""
    d = _map_dir(map_folder)
    files = sorted(d.glob("*.lotheader"))
    stamp = int(max(f.stat().st_mtime for f in files))
    cache = CACHE_DIR / f"houses_{map_folder.replace(',', '').replace(' ', '_')}_{stamp}_v5.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    designs: dict[str, dict] = {}
    for f in files:
        try:
            cx, cy = (int(v) for v in f.stem.split("_"))
            rooms, buildings = read_header(f.read_bytes())
        except Exception:
            continue
        for ridx in buildings:
            rs = [rooms[i] for i in ridx if 0 <= i < len(rooms)]
            ground = [(cx * CELL + x, cy * CELL + y, w, h) for (n, lv, rects) in rs if lv == 0 and n != "emptyoutside"
                      for (x, y, w, h) in rects]
            if not ground:
                continue
            x0 = min(r[0] for r in ground); y0 = min(r[1] for r in ground)
            x1 = max(r[0] + r[2] for r in ground); y1 = max(r[1] + r[3] for r in ground)
            area = sum(r[2] * r[3] for r in ground)
            levels = [lv for (_, lv, _) in rs]
            room_area: dict[str, int] = {}
            counts: dict[str, int] = {}
            for (n, lv, rects) in rs:
                if n == "emptyoutside":
                    continue
                room_area[n] = room_area.get(n, 0) + sum(w * h for (_, _, w, h) in rects)
                counts[n] = counts.get(n, 0) + 1
            garage = sum(w * h for (n, lv, rects) in rs if lv == 0 and n in ("garage", "garagestorage")
                         for (_, _, w, h) in rects)
            sig = json.dumps([x1 - x0, y1 - y0, area, sorted((n, lv) for (n, lv, _) in rs)])
            dsg = designs.get(sig)
            if dsg is None:
                btype = worldmap.building_type([n for (n, _, _) in rs])
                dsg = designs[sig] = {
                    "type": btype, "w": x1 - x0, "h": y1 - y0, "area": area,
                    "floors": max(0, max(levels)) + 1, "basement": min(levels) < 0,
                    "rooms": counts, "room_area": room_area, "garage": garage, "places": []}
            dsg["places"].append([x0, y0])
    items = []
    for i, dsg in enumerate(sorted(designs.values(), key=lambda d: (d["type"], d["area"], d["w"], d["h"]))):
        dsg["id"] = f"h{i}"
        items.append(dsg)
    _name(items)
    out = {"map": map_folder, "items": items, "buildings": sum(len(d["places"]) for d in items)}
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


@lru_cache(maxsize=1)
def kept() -> tuple[dict, ...]:
    """The designs of the game's own map, read once: only to look at, they are shared."""
    return tuple(scan()["items"])


def _cars(garage: int) -> int:
    return 0 if garage < 12 else max(1, round(garage / 24))


def _name(items: list[dict]) -> None:
    for d in items:
        kind = _kind(d["type"], d["room_area"])
        c = d["rooms"]
        flats = c.get("kitchen", 0)
        if kind == "Будинок" and flats >= 3:
            kind = "Багатоквартирний будинок"
        elif kind == "Будинок" and flats == 2:
            kind = "Будинок на дві сім'ї"
        parts = [kind, _plural(d["floors"], "поверх", "поверхи", "поверхів"), _size_word(d["area"])]
        ratio = max(d["w"], d["h"]) / max(1, min(d["w"], d["h"]))
        fill = d["area"] / max(1, d["w"] * d["h"])
        parts.append("фігурний" if fill < 0.8 else "квадратний" if ratio <= 1.25 else "довгий" if ratio >= 2.5
                     else "прямокутний")
        if kind == "Багатоквартирний будинок":
            parts.append(_plural(flats, "квартира", "квартири", "квартир"))
        beds = c.get("bedroom", 0) + c.get("kidsbedroom", 0)
        if d["type"] == "home" and beds and kind != "Багатоквартирний будинок":
            parts.append(_plural(beds, "спальня", "спальні", "спалень"))
        rooms = sum(v for n, v in c.items() if n not in ("hall", "closet"))
        if d["type"] == "home" and rooms > 1:
            parts.append(_plural(rooms, "кімната", "кімнати", "кімнат"))
        for n, word in (("office", "з кабінетом"), ("diningroom", "з їдальнею"), ("laundry", "з пральнею")):
            if d["type"] == "home" and c.get(n):
                parts.append(word)
                break
        if _cars(d["garage"]) and kind != "Гараж":
            parts.append("з гаражем на " + _plural(_cars(d["garage"]), "машину", "машини", "машин"))
        elif kind == "Гараж" and _cars(d["garage"]):
            parts.append("на " + _plural(_cars(d["garage"]), "машину", "машини", "машин"))
        if d["basement"]:
            parts.append("з підвалом")
        d["kind"] = kind
        d["group"] = worldmap.TYPES.get(d["type"], ("Інше",))[0]
        d["title"] = " · ".join(parts)
        d["info"] = _info(d)
    same: dict[str, list[dict]] = {}
    for d in items:
        same.setdefault(d["title"], []).append(d)
    for t, ds in same.items():
        if len(ds) > 1:
            ds.sort(key=lambda d: (-len(d["places"]), d["area"]))   # the most common one is «вид 1»
            for i, d in enumerate(ds, 1):
                d["title"] = f"{t} · вид {i}"
                d["variant"] = i
    from .houses_en import info_en, title_en  # the same names in English (the window shows them for ?lang=en)
    for d in items:
        cars = _cars(d["garage"])
        d["title_en"], d["info_en"] = title_en(d, cars), info_en(d, cars)
        d["kind_en"] = title_en({**d, "variant": 0}, cars).split(" · ")[0]
        d["group_en"] = worldmap.TYPES_EN.get(d["type"], "Other")


def _info(d: dict) -> list[str]:
    c = d["rooms"]
    total = sum(v for n, v in c.items() if n not in ("hall", "closet"))
    lines = [f"Площа на землі: {d['area']} кв., {d['w']} × {d['h']} клітинок; " +
             _plural(d["floors"], "поверх", "поверхи", "поверхів") + (" і підвал" if d["basement"] else "")]
    parts = []
    for n, v in sorted(c.items(), key=lambda kv: -kv[1]):
        if n in ("hall", "closet"):
            continue
        uk = ROOMS_UK.get(n)
        parts.append((uk[0] if v == 1 else _plural(v, *uk)) if uk else (word(n) if v == 1 else f"{v} × {word(n)}"))
    lines.append(_plural(total, "кімната", "кімнати", "кімнат") + (": " + ", ".join(parts[:10]) if parts else "")
                 + (f" та ще {len(parts) - 10}" if len(parts) > 10 else ""))
    if _cars(d["garage"]):
        n = _cars(d["garage"])
        lines.append(f"Гараж: {d['garage']} кв., вміщує ≈ " + _plural(n, "машину", "машини", "машин"))
    lines.append(f"Таких на карті: {len(d['places'])}")
    return lines


# ------------------------------------------------------------------ queries

SIZES = {"small": (0, 120), "medium": (120, 250), "large": (250, 10 ** 9)}


def catalog(search: str = "", group: str = "", sort: str = "", size: str = "", floors: int = 0,
            garage: bool = False, limit: int = 400) -> dict:
    """Designs of buildings: search in title/kind/room names, group = Ukrainian type label, sort size|size_desc|
    common|name, size small|medium|large (ground squares), floors = exact number, garage = only with a garage."""
    data = scan()
    items = data["items"]
    q = search.strip().lower()
    out = []
    for d in items:
        if group and d["group"] != group:
            continue
        if size in SIZES and not SIZES[size][0] < d["area"] <= SIZES[size][1]:
            continue
        if floors and d["floors"] != floors:
            continue
        if garage and not d["garage"]:
            continue
        if q and q not in d["title"].lower() and not any(q in n for n in d["rooms"]):
            continue
        out.append(d)
    key = {"size": lambda d: (d["area"], d["title"]), "size_desc": lambda d: (-d["area"], d["title"]),
           "common": lambda d: (-len(d["places"]), d["title"]), "name": lambda d: d["title"]}.get(sort)
    out.sort(key=key or (lambda d: (d["group"], d["title"])))
    groups: dict[str, int] = {}
    for d in items:
        groups[d["group"]] = groups.get(d["group"], 0) + 1
    short = [{k: d[k] for k in ("id", "title", "kind", "group", "type", "w", "h", "area", "floors", "basement",
                               "garage", "info", "title_en", "kind_en", "group_en", "info_en")} | {"count": len(d["places"]), "example": d["places"][0]}
             for d in out[:limit]]
    return {"total": len(out), "designs": len(items), "buildings": data["buildings"], "groups": groups,
            "items": short}


def design(design_id: str) -> dict:
    for d in scan()["items"]:
        if d["id"] == design_id:
            return d
    raise KeyError(f"немає будинку {design_id}")


def preview(design_id: str) -> Path:
    """The first copy of the design on the map, drawn with the game's tiles (cached PNG)."""
    from . import render
    d = design(design_id)
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    old = PREVIEWS / f"{design_id}_{d['places'][0][0]}_{d['places'][0][1]}.png"  # up to 0.5.4: with the place written on it
    out = old.with_stem(old.stem + "_p")
    if not out.exists():
        x, y = d["places"][0]
        m = 3
        with _lock:
            render.render_world_area(x - m, y - m, min(140, d["w"] + 2 * m), min(140, d["h"] + 2 * m),
                                     levels=list(range(0, min(d["floors"], 4))), rooms=False, scale=0.35,
                                     out=str(out), title="")
        old.unlink(missing_ok=True)
    return out


# ------------------------------------------------------------------ underground parts built into the map

def underground(map_folder: str = "Muldraugh, KY") -> list[dict]:
    """Every building of the map that has rooms below z=0 (basements and bunkers drawn straight into the map,
    not added by the Basements API): bbox of the underground part, area, depth, room names (cached)."""
    d = _map_dir(map_folder)
    files = sorted(d.glob("*.lotheader"))
    stamp = int(max(f.stat().st_mtime for f in files))
    cache = CACHE_DIR / f"underground_{map_folder.replace(',', '').replace(' ', '_')}_{stamp}_v1.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    out = []
    for f in files:
        try:
            cx, cy = (int(v) for v in f.stem.split("_"))
            rooms, buildings = read_header(f.read_bytes())
        except Exception:
            continue
        for ridx in buildings:
            under = [rooms[i] for i in ridx if 0 <= i < len(rooms) and rooms[i][1] < 0]
            if not under:
                continue
            rects = [(cx * CELL + x, cy * CELL + y, w, h) for (_, _, rs) in under for (x, y, w, h) in rs]
            x0 = min(r[0] for r in rects); y0 = min(r[1] for r in rects)
            x1 = max(r[0] + r[2] for r in rects); y1 = max(r[1] + r[3] for r in rects)
            names: dict[str, int] = {}
            for (n, _, _) in under:
                names[n] = names.get(n, 0) + 1
            out.append({"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0,
                        "area": sum(r[2] * r[3] for r in rects), "depth": -min(r[1] for r in under),
                        "rooms": names})
    out.sort(key=lambda r: -r["area"])
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out
