"""English titles and info lines for the basement catalog: the same rules as catalog_names.py
(kind · size · shape · feature · without furniture · type N), for players of the English game."""
from __future__ import annotations

import re

from . import catalog_names as U

KINDS_EN = {  # Ukrainian kind -> English kind (same regex order as catalog_names.KINDS)
    "Бункер холодної війни": "Cold War bunker", "Бункер у Джеймітоні": "Jamieton bunker",
    "Секретний урядовий бункер": "Secret government bunker", "Тунель санаторію": "Sanatorium tunnel",
    "Трюм пароплава": "Paddle steamer hold", "Підвал-пасхалка Spiffo": "Spiffo easter-egg basement",
    "Підвал Дейла (пасхалка)": "Dale's basement (easter egg)", "Підвал садиби Водсворт": "Wadsworth manor basement",
    "Зразковий підвал (з посібника)": "Example basement (from the guide)",
    "Підвал ізолятора": "Detention center basement", "Підвал в'язниці": "Prison basement",
    "Підвал поліції": "Police basement", "Підвал пожежної частини": "Fire station basement",
    "Сховище банку": "Bank vault", "Підвал школи": "School basement", "Підвал церкви": "Church basement",
    "Підвал бару": "Bar basement", "Підвал ресторану": "Restaurant basement", "Підвал АЗС": "Gas station basement",
    "Підвал стрілецького клубу": "Gun club basement", "Підвал крамниці": "Store basement",
    "Підвал торгового центру": "Mall basement", "Підвал офісу": "Office basement", "Підвал заводу": "Factory basement",
    "Підвал зруйнованого будинку": "Ruined house basement", "Підвал фермерського будинку": "Farmhouse basement",
    "Підвал багатоквартирного будинку": "Apartment building basement", "Підвал будинку": "House basement",
    "Підвал": "Basement",
}
GROUPS_EN = {"Бункери й спецоб'єкти": "Bunkers and special sites", "Підвали інших будівель": "Basements of other buildings",
             "Підвали житла": "House basements", "Інше": "Other"}
FEATURES_EN = {
    "з баром": "with a bar", "з музичною студією": "with a music studio", "зі спортзалом": "with a gym",
    "з теплицею": "with a grow room", "зі зброярнею": "with a gun room", "з медпунктом": "with a medical room",
    "з бібліотекою": "with a library", "з кінозалом": "with a home theater", "з фотолабораторією": "with a darkroom",
    "з майстернею": "with a workshop", "з пивоварнею": "with a brewery", "зі спальнею": "with a bedroom",
    "з вітальнею": "with a living room", "з кухнею": "with a kitchen", "з кабінетом": "with an office",
    "з пральнею": "with a laundry", "з ванною": "with a bathroom", "зі складом крамниці": "with store storage",
    "занедбаний": "derelict", "комора": "storage",
}
SIZE_EN = {"крихітний": "tiny", "малий": "small", "середній": "medium", "великий": "large", "величезний": "huge"}
SHAPE_EN = {"фігурний": "irregular", "квадратний": "square", "довгий": "long", "прямокутний": "rectangular"}
ROOM_EN = {
    "storage": "storage room", "hall": "hall", "bedroom": "bedroom", "kidsbedroom": "kids' bedroom",
    "livingroom": "living room", "bathroom": "bathroom", "laundry": "laundry", "musicroom": "music room",
    "bar": "bar", "kitchen": "kitchen", "gym": "gym", "office": "office", "medical": "medical room",
    "growroom": "grow room", "library": "library", "garage": "garage", "studio": "studio",
    "hunterstorage": "hunting storage", "gunstorestorage": "gun storage", "armysurplus": "army storage",
    "derelict": "derelict room", "empty": "empty room", "theatre": "home theater", "photoroom": "darkroom",
    "potter": "pottery", "brewery": "brewery", "oldarmy": "army room", "oldmedical": "medical room",
    "gunstore": "gun room", "shed": "shed", "toolstore": "workshop", "paintershop": "painter's workshop",
    "prisoncells": "cell", "technical": "technical room", "morgue": "morgue", "elevator": "elevator",
    "kennels": "kennel", "grocerystorage": "food storage", "prisonstorage": "storage", "garbage": "garbage room",
    "janitor": "janitor's room", "laboratory": "laboratory", "showers": "shower room",
    "cafeteriakitchen": "cafeteria kitchen", "cafeteria": "cafeteria", "toolstorestorage": "tool storage",
    "medicalstorage": "medical storage", "armystorage": "army storage", "decontamination": "decontamination room",
    "cave": "cave", "electronicsstorage": "electronics storage", "communications": "communications room",
    "dining": "dining room", "security": "security post", "generator": "generator room",
}


def _n(n: int, word: str) -> str:
    if n == 1:
        return f"1 {word}"
    if word.endswith(("s", "sh", "ch", "x")):
        return f"{n} {word}es"
    if word.endswith("y") and word[-2:-1] not in "aeiou":
        return f"{n} {word[:-1]}ies"
    return f"{n} {word}s"


def title_en(uk_title: str, kind_uk: str) -> str:
    """Turn the Ukrainian title into English part by part (the parts come from fixed word lists)."""
    out = []
    for part in uk_title.split(" · "):
        if part == kind_uk:
            out.append(KINDS_EN.get(kind_uk, kind_uk))
        elif part in SIZE_EN:
            out.append(SIZE_EN[part])
        elif part in SHAPE_EN:
            out.append(SHAPE_EN[part])
        elif part in FEATURES_EN:
            out.append(FEATURES_EN[part])
        elif part == "без меблів":
            out.append("no furniture")
        elif m := re.fullmatch(r"вид (\d+)", part):
            out.append(f"type {m.group(1)}")
        else:
            out.append(part)
    return " · ".join(out)


def info_en(s: dict, name: str) -> list[str]:
    if s.get("real_levels", 1) > 1:
        lines = [f"Largest floor: {s['w']} × {s['h']} squares; rooms total {s['squares']} sq. "
                 f"on {s['real_levels']} floors"]
    else:
        lines = [f"Floor: {s['w']} × {s['h']} squares, {s['squares']} sq." +
                 (" (size from the game only, no plan)" if s.get("from") else "")]
    counts: dict[str, int] = {}
    for rn in (s.get("rooms_list") or []):
        counts[rn] = counts.get(rn, 0) + 1
    if not counts:
        counts = {rn: 1 for rn in (s.get("room_area") or {})}
    parts = []
    for rn, c in sorted(counts.items(), key=lambda kv: -kv[1]):
        if rn == "emptyoutside":
            continue
        word = ROOM_EN.get(rn, f"“{rn}” room")
        parts.append(word if c == 1 else _n(c, word))
    total = sum(c for rn, c in counts.items() if rn != "emptyoutside")
    if total and not s.get("from"):
        more = f" and {len(parts) - 8} more kinds" if len(parts) > 8 else ""
        lines.append(_n(total, "room") + ": " + ", ".join(parts[:8]) + more)
    if s["real_levels"] > 1:
        lines.append(f"Floors with rooms: {s['real_levels']}" +
                     (f", {s['levels'] - s['real_levels']} more " + ("is" if s["levels"] - s["real_levels"] == 1 else "are") +
                      " only the stair shaft" if s["levels"] > s["real_levels"] else ""))
    elif s["levels"] > 1:
        lines.append(f"One floor with rooms, {s['levels'] - 1} more " + ("is" if s["levels"] == 2 else "are") +
                     " only the stair shaft")
    if s["furniture"] == 0 or "empty" in name.lower():
        lines.append("No furniture: bare walls to furnish yourself")
    elif s["furniture"] > 0:
        lines.append(f"Furniture and equipment: {s['furniture']} items")
    return lines


def add_english(out: dict[str, dict]) -> None:
    """Fill title_en, kind_en, group_en and info_en into the result of catalog_names.titles()."""
    for n, v in out.items():
        v["title_en"] = title_en(v["title"], v["kind"])
        v["kind_en"] = KINDS_EN.get(v["kind"], v["kind"])
        v["group_en"] = GROUPS_EN.get(v["group"], v["group"])
        v["info_en"] = info_en(v["shape"], n) if v.get("shape") else []


assert set(KINDS_EN) >= {k for _, k, _ in U.KINDS}, "every Ukrainian kind needs an English one"
assert set(FEATURES_EN) >= {p for _, p in U.FEATURES}, "every feature needs an English one"
