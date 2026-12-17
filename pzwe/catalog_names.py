"""Human names for the game's basements and bunkers, built from what each one actually is.

Title = kind · size · shape [· N рівні] [· N кімнат] [· без меблів] [· вид N]
- kind: from the technical name (house -> «Підвал будинку», school -> «Підвал школи», ...); one-off places keep
  their own name («Бункер холодної війни»).
- size, shape, rooms, levels, furniture: from the source .tbx (BuildingEd) of the basement: the rooms grid of
  every floor (real floor squares), tiles (furniture_* / appliances_* / location_* ...).
- «вид N» only when several items would get the same title (numbered from the smallest).
All texts here are our own (not the game's translation), so they can be published with the tool.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .config import EDITOR_ROOT, RUNS_DIR

CACHE = RUNS_DIR / "_worlded-cache" / "basement_shapes_v5.json"

# (regex on the technical name without lot_basement_, kind, unique?)  First match wins.
KINDS = [
    (r"coldwar_bunker", "Бункер холодної війни", True),
    (r"jamieton_bunker", "Бункер у Джеймітоні", True),
    (r"government_.*secret", "Секретний урядовий бункер", True),
    (r"sanatorium_tunnel", "Тунель санаторію", True),
    (r"paddlewheeler", "Трюм пароплава", True),
    (r"easteregg_spiffo", "Підвал-пасхалка Spiffo", True),
    (r"kingofthehill", "Підвал Дейла (пасхалка)", True),
    (r"wadsworth", "Підвал садиби Водсворт", True),
    (r"example_for_guide", "Зразковий підвал (з посібника)", True),
    (r"detentioncenter", "Підвал ізолятора", False),
    (r"prison", "Підвал в'язниці", False),
    (r"police", "Підвал поліції", False),
    (r"firestation", "Підвал пожежної частини", False),
    (r"bank", "Сховище банку", False),
    (r"school", "Підвал школи", False),
    (r"church", "Підвал церкви", False),
    (r"bar_", "Підвал бару", False),
    (r"restaurant", "Підвал ресторану", False),
    (r"gas_", "Підвал АЗС", False),
    (r"gunclub", "Підвал стрілецького клубу", False),
    (r"generalstore|storefront", "Підвал крамниці", False),
    (r"plaza", "Підвал торгового центру", False),
    (r"offices", "Підвал офісу", False),
    (r"factory|construction", "Підвал заводу", False),
    (r"buildingdestroyed", "Підвал зруйнованого будинку", False),
    (r"farmhouse", "Підвал фермерського будинку", False),
    (r"apartment", "Підвал багатоквартирного будинку", False),
    (r"house|basement", "Підвал будинку", False),
]
GROUP_OF = {"Бункер": "Бункери й спецоб'єкти", "Секретний": "Бункери й спецоб'єкти", "Тунель": "Бункери й спецоб'єкти",
            "Трюм": "Інше", "Підвал ізолятора": "Бункери й спецоб'єкти", "Підвал в'язниці": "Бункери й спецоб'єкти",
            "Підвал поліції": "Бункери й спецоб'єкти", "Сховище банку": "Бункери й спецоб'єкти",
            "Підвал будинку": "Підвали житла", "Підвал фермерського": "Підвали житла",
            "Підвал багатоквартирного": "Підвали житла", "Підвал зруйнованого": "Підвали житла",
            "Підвал-пасхалка": "Інше", "Підвал Дейла": "Інше", "Підвал садиби": "Підвали житла",
            "Зразковий": "Інше"}
_FURNITURE = ("furniture_", "appliances_", "location_", "fixtures_bathroom", "fixtures_sinks", "recreational_",
              "industry_", "crafted_", "trashcontainers", "carpentry_", "vegetation_indoor", "construction_",
              "security_", "lighting_indoor", "military_")


def kind_of(name: str) -> tuple[str, bool]:
    n = re.sub(r"^lot_basement_", "", name.lower())
    for rx, kind, unique in KINDS:
        if re.search(rx, n):
            return kind, unique
    return "Підвал", False


def group_of(kind: str) -> str:
    for k, g in GROUP_OF.items():
        if kind.startswith(k):
            return g
    return "Підвали інших будівель"


def shape(tbx: Path) -> dict:
    """Real floor of a basement from its .tbx: per floor the room squares; the main floor = the biggest."""
    from . import xmlio
    root = xmlio.load(tbx).getroot()
    w, h = int(root.get("width")), int(root.get("height"))
    ut = root.find("user_tiles")
    names = [t.get("tile") or "" for t in (ut.findall("tile") if ut is not None else [])]
    room_names = [r.get("InternalName") or r.get("Name") or "" for r in root.findall("room")]
    floors = []
    furniture = 0
    for f in root.findall("floor"):
        rg = f.find("rooms")
        vals = [int(v) for v in (rg.text or "").replace("\n", "").split(",") if v.strip()] if rg is not None else []
        # "emptyoutside" covers the concrete ceiling slab over a bunker: not a room, so not a floor either
        sq = [(i % w, i // w, v) for i, v in enumerate(vals) if v and not (0 < v <= len(room_names)
                                                                          and room_names[v - 1] == "emptyoutside")]
        floors.append(sq)
        for layer in f.findall("tiles"):
            for v in (layer.text or "").replace("\n", "").split(","):
                v = v.strip()
                if v and v != "0" and 0 < int(v) <= len(names) and names[int(v) - 1].startswith(_FURNITURE):
                    furniture += 1
    main = max(floors, key=len) if floors else []
    real = [s for s in floors if len(s) >= max(12, len(main) // 5)]   # rooms, not just the stair shaft
    if not main:
        return {"squares": 0, "w": 0, "h": 0, "fill": 0, "rooms": 0, "levels": len(floors), "real_levels": 0,
                "furniture": furniture}
    xs, ys = [s[0] for s in main], [s[1] for s in main]
    bw, bh = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    area: dict[str, int] = {}
    for fl in (real or [main]):
        for s in fl:
            n = room_names[s[2] - 1] if 0 < s[2] <= len(room_names) else ""
            area[n] = area.get(n, 0) + 1
    return {"squares": sum(len(s) for s in real) or len(main), "w": bw, "h": bh,
            "fill": round(len(main) / (bw * bh), 2), "rooms": len({s[2] for s in main}),
            "levels": len(floors), "real_levels": max(1, len(real)), "furniture": furniture,
            "room_area": dict(sorted(area.items(), key=lambda kv: -kv[1])),
            "rooms_list": [room_names[v - 1] for v in sorted({sq[2] for fl in (real or [main]) for sq in fl})
                           if 0 < v <= len(room_names)]}


# What the basement is used for, by its rooms (first match by priority, among rooms on the floor).
FEATURES = [
    (("bar",), "з баром"), (("musicroom", "studio", "recordingstudio"), "з музичною студією"),
    (("gym",), "зі спортзалом"), (("growroom",), "з теплицею"),
    (("hunterstorage", "gunstorestorage", "armysurplus", "gunstore"), "зі зброярнею"),
    (("medical", "pharmacy"), "з медпунктом"), (("library",), "з бібліотекою"),
    (("theatre", "theatrestorage"), "з кінозалом"), (("photoroom",), "з фотолабораторією"),
    (("potter", "paintershop", "toolstore", "construction", "garage"), "з майстернею"),
    (("brewery",), "з пивоварнею"), (("bedroom", "kidsbedroom"), "зі спальнею"),
    (("livingroom",), "з вітальнею"), (("kitchen",), "з кухнею"), (("office",), "з кабінетом"),
    (("laundry",), "з пральнею"), (("bathroom",), "з ванною"),
    (("comicstore", "clothingstore", "shoestore", "leatherclothesstore", "grocerystorage", "electronicsstorage"),
     "зі складом крамниці"),
    (("derelict",), "занедбаний"), (("storage",), "комора"),
]


def feature(room_area: dict) -> str | None:
    present = {n for n, a in room_area.items() if a >= 4}
    for keys, phrase in FEATURES:
        if present & set(keys):
            return phrase
    return None


def _size_word(sq: int) -> str:
    if sq <= 40:
        return "крихітний"
    if sq <= 150:
        return "малий"
    if sq <= 600:
        return "середній"
    if sq <= 2000:
        return "великий"
    return "величезний"


def _shape_word(s: dict) -> str:
    if s["fill"] < 0.8:
        return "фігурний"          # L-shapes, several wings, corridors
    long_, short = max(s["w"], s["h"]), max(1, min(s["w"], s["h"]))
    r = long_ / short
    if r <= 1.25:
        return "квадратний"
    if r >= 2.5:
        return "довгий"
    return "прямокутний"


def _plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} {one}"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return f"{n} {few}"
    return f"{n} {many}"


ROOM_UK = {
    "storage": ("комора", "комори", "комор"), "hall": ("коридор", "коридори", "коридорів"),
    "bedroom": ("спальня", "спальні", "спалень"), "kidsbedroom": ("дитяча", "дитячі", "дитячих"),
    "livingroom": ("вітальня", "вітальні", "віталень"), "bathroom": ("ванна", "ванні", "ванних"),
    "laundry": ("пральня", "пральні", "пралень"), "musicroom": ("музична кімната", "музичні кімнати", "музичних кімнат"),
    "bar": ("бар", "бари", "барів"), "kitchen": ("кухня", "кухні", "кухонь"), "gym": ("спортзал", "спортзали", "спортзалів"),
    "office": ("кабінет", "кабінети", "кабінетів"), "medical": ("медпункт", "медпункти", "медпунктів"),
    "growroom": ("теплиця", "теплиці", "теплиць"), "library": ("бібліотека", "бібліотеки", "бібліотек"),
    "garage": ("гараж", "гаражі", "гаражів"), "studio": ("студія", "студії", "студій"),
    "hunterstorage": ("мисливська комора", "мисливські комори", "мисливських комор"),
    "gunstorestorage": ("склад зброї", "склади зброї", "складів зброї"),
    "armysurplus": ("армійський склад", "армійські склади", "армійських складів"),
    "derelict": ("занедбана кімната", "занедбані кімнати", "занедбаних кімнат"),
    "empty": ("порожнє приміщення", "порожні приміщення", "порожніх приміщень"),
    "emptyoutside": None, "theatre": ("кінозал", "кінозали", "кінозалів"),
    "photoroom": ("фотолабораторія", "фотолабораторії", "фотолабораторій"),
    "potter": ("гончарня", "гончарні", "гончарень"), "brewery": ("пивоварня", "пивоварні", "пивоварень"),
    "oldarmy": ("армійське приміщення", "армійські приміщення", "армійських приміщень"),
    "oldmedical": ("медичне приміщення", "медичні приміщення", "медичних приміщень"),
    "gunstore": ("збройова кімната", "збройові кімнати", "збройових кімнат"),
    "shed": ("сарай", "сараї", "сараїв"), "toolstore": ("майстерня", "майстерні", "майстерень"),
    "paintershop": ("майстерня художника", "майстерні художника", "майстерень художника"),
    "room1": ("кімната", "кімнати", "кімнат"), "room2": ("кімната", "кімнати", "кімнат"),
    "prisoncells": ("камера", "камери", "камер"), "technical": ("технічне приміщення", "технічні приміщення", "технічних приміщень"),
    "morgue": ("морг", "морги", "моргів"), "elevator": ("ліфт", "ліфти", "ліфтів"), "kennels": ("вольєр", "вольєри", "вольєрів"),
    "grocerystorage": ("склад продуктів", "склади продуктів", "складів продуктів"),
    "prisonstorage": ("склад", "склади", "складів"), "garbage": ("сміттєва", "сміттєві", "сміттєвих"),
    "janitor": ("підсобка", "підсобки", "підсобок"), "laboratory": ("лабораторія", "лабораторії", "лабораторій"),
    "showers": ("душова", "душові", "душових"), "cafeteriakitchen": ("кухня їдальні", "кухні їдальні", "кухонь їдальні"),
    "cafeteria": ("їдальня", "їдальні", "їдалень"), "toolstorestorage": ("склад інструментів", "склади інструментів", "складів інструментів"),
    "medicalstorage": ("медичний склад", "медичні склади", "медичних складів"),
    "armystorage": ("армійський склад", "армійські склади", "армійських складів"),
    "decontamination": ("дезактивація", "кімнати дезактивації", "кімнат дезактивації"), "cave": ("печера", "печери", "печер"),
    "electronicsstorage": ("склад електроніки", "склади електроніки", "складів електроніки"),
    "communications": ("вузол зв'язку", "вузли зв'язку", "вузлів зв'язку"), "dining": ("їдальня", "їдальні", "їдалень"),
    "security": ("пост охорони", "пости охорони", "постів охорони"), "generator": ("генераторна", "генераторні", "генераторних"),
}


def info(s: dict, name: str) -> list[str]:
    """A few short lines for the ⓘ: size, rooms by kind, levels, furniture."""
    if s.get("real_levels", 1) > 1:
        lines = [f"Найбільший поверх: {s['w']} × {s['h']} клітинок; приміщень разом {s['squares']} кв. "
                 f"на {s['real_levels']} поверхах"]
    else:
        lines = [f"Підлога: {s['w']} × {s['h']} клітинок, {s['squares']} кв." +
                 (" (лише розмір з гри, плану немає)" if s.get("from") else "")]
    counts: dict[str, int] = {}
    for rn in (s.get("rooms_list") or []):
        counts[rn] = counts.get(rn, 0) + 1
    if not counts:
        counts = {rn: 1 for rn in (s.get("room_area") or {})}
    parts = []
    for rn, c in sorted(counts.items(), key=lambda kv: -kv[1]):
        uk = ROOM_UK.get(rn, (f"приміщення «{rn}»", f"приміщення «{rn}»", f"приміщень «{rn}»"))
        if uk is None:
            continue
        parts.append(uk[0] if c == 1 else _plural(c, *uk))
    total = sum(c for rn, c in counts.items() if ROOM_UK.get(rn, 1) is not None)
    if total and not s.get("from"):
        more = f" та ще {len(parts) - 8} видів" if len(parts) > 8 else ""
        lines.append(_plural(total, "приміщення", "приміщення", "приміщень") + ": " + ", ".join(parts[:8]) + more)
    if s["real_levels"] > 1:
        lines.append(f"Поверхів із приміщеннями: {s['real_levels']}" + (f", ще {s['levels'] - s['real_levels']} — лише шахта сходів" if s['levels'] > s['real_levels'] else ""))
    elif s["levels"] > 1:
        lines.append(f"Один поверх із приміщеннями, ще {s['levels'] - 1} — лише шахта сходів")
    if s["furniture"] == 0 or "empty" in name.lower():
        lines.append("Без меблів: порожні стіни, щоб облаштувати самому")
    elif s["furniture"] > 0:
        lines.append(f"Меблі й обладнання: {s['furniture']} предм.")
    return lines


def titles(names: list[str], dims: dict[str, tuple[int, int]] | None = None) -> dict[str, dict]:
    """{technical name: {title, kind, group, shape fields}} for all given basements (cached).
    dims: {name: (width, height)} from basements.lua, used when there is no .tbx to read the floor from."""
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    src = EDITOR_ROOT / "pzby_tbx" / "binmap"
    changed = False
    for n in names:
        if n not in cache:
            t = src / f"{n}.tbx"
            cache[n] = shape(t) if t.exists() else None
            changed = True
    if changed:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    out: dict[str, dict] = {}
    for n in names:
        kind, unique = kind_of(n)
        s = cache.get(n)
        if (not s or not s["squares"]) and dims and n in dims:   # no .tbx: the footprint is all we know
            w, h = dims[n]
            s = {"squares": w * h, "w": w, "h": h, "fill": 1.0, "rooms": 1, "levels": 1, "real_levels": 1,
                 "furniture": -1, "room_area": {}, "from": "basements.lua"}
        parts = [kind]
        if s and s["squares"]:
            if not unique:
                parts.append(_size_word(s["squares"]))
                parts.append(_shape_word(s))
                f = feature(s.get("room_area") or {})
                if f and not (f == "комора" and kind != "Підвал будинку"):
                    parts.append(f)
            if s["furniture"] == 0 or "empty" in n.lower():
                parts.append("без меблів")
        out[n] = {"title": " · ".join(parts), "kind": kind, "group": group_of(kind), "shape": s, "unique": unique,
                  "info": info(s, n) if s else []}
    # «вид N» for equal titles, numbered from the smallest
    same: dict[str, list[str]] = {}
    for n, v in out.items():
        same.setdefault(v["title"], []).append(n)
    for t, ns in same.items():
        if len(ns) > 1:
            ns.sort(key=lambda n: ((out[n]["shape"] or {}).get("squares", 0), n))
            for i, n in enumerate(ns, 1):
                out[n]["title"] = f"{t} · вид {i}"
    from .catalog_names_en import add_english
    add_english(out)
    return out
