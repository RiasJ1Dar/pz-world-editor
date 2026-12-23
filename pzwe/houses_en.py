"""English titles and info lines for the game's houses (houses.py makes the Ukrainian ones by the same rules):
kind · floors · size · shape · flats/bedrooms/rooms · feature · garage · basement · type N."""
from __future__ import annotations

from .room_words import word

KIND_EN = {
    "Поліцейська дільниця": "Police station", "Пожежна частина": "Fire station", "Церква": "Church", "Школа": "School",
    "Заправка": "Gas station", "Мотель": "Motel", "Аптека": "Pharmacy", "Банк": "Bank",
    "Ресторан Spiffo's": "Spiffo's restaurant", "Піцерія": "Pizzeria", "Ресторан": "Restaurant", "Бар": "Bar",
    "Кафе": "Cafe", "Продуктовий магазин": "Grocery", "Алкогольна крамниця": "Liquor store",
    "Магазин одягу": "Clothing store", "Збройова крамниця": "Gun store", "Господарський магазин": "Hardware store",
    "Магазин електроніки": "Electronics store", "Книгарня": "Bookstore", "Перукарня": "Barbershop",
    "Пральня": "Laundromat", "Медзаклад": "Medical building", "Склад": "Warehouse", "Фабрика": "Factory",
    "Автомайстерня": "Mechanic's garage", "Хлів": "Barn", "Гараж": "Garage", "Сарай": "Shed", "Офіс": "Office",
    "Вагон": "Train car", "Лісовоз": "Logging truck", "Армійський намет": "Army tent", "Альтанка": "Gazebo",
    "Бокс складу": "Storage unit", "Овочесховище": "Produce storage", "Занедбана будівля": "Derelict building",
    "Будова": "Construction site", "Пост охорони": "Security post", "Гуртожиток робітників": "Workers' dorm",
    "Залізнична майстерня": "Railroad workshop", "Човнярня": "Boathouse", "Нарколабораторія": "Drug shack",
    "Мисливський будиночок": "Hunting cabin", "Вбиральня": "Restroom", "Підсобка": "Janitor's room",
    "Порожня будівля": "Empty building", "Будинок": "House", "Крамниця": "Shop", "Заклад харчування": "Eatery",
    "Службова будівля": "Service building", "Громадська будівля": "Public building",
    "Промислова будівля": "Industrial building", "Ферма": "Farm", "Господарська будівля": "Outbuilding",
    "Будівля": "Building", "Трейлер": "Trailer", "Багатоквартирний будинок": "Apartment building",
    "Будинок на дві сім'ї": "Duplex",
}
ROOMS_EN = {
    "bedroom": ("bedroom", "bedrooms"), "kidsbedroom": ("kids' bedroom", "kids' bedrooms"),
    "bathroom": ("bathroom", "bathrooms"), "kitchen": ("kitchen", "kitchens"),
    "livingroom": ("living room", "living rooms"), "diningroom": ("dining room", "dining rooms"),
    "hall": ("hall", "halls"), "closet": ("walk-in closet", "walk-in closets"), "garage": ("garage", "garages"),
    "laundry": ("laundry", "laundries"), "storage": ("storeroom", "storerooms"), "office": ("study", "studies"),
    "garagestorage": ("garage storeroom", "garage storerooms"), "shed": ("shed", "sheds"),
}


def _n(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _size(area: int) -> str:
    return ("tiny" if area <= 60 else "small" if area <= 120 else "medium" if area <= 250
            else "large" if area <= 600 else "huge")


def title_en(d: dict, cars: int) -> str:
    kind, c = d["kind"], d["rooms"]
    parts = [KIND_EN.get(kind, kind), _n(d["floors"], "floor", "floors"), _size(d["area"])]
    ratio = max(d["w"], d["h"]) / max(1, min(d["w"], d["h"]))
    fill = d["area"] / max(1, d["w"] * d["h"])
    parts.append("irregular" if fill < 0.8 else "square" if ratio <= 1.25 else "long" if ratio >= 2.5
                 else "rectangular")
    flats = c.get("kitchen", 0)
    if kind == "Багатоквартирний будинок":
        parts.append(_n(flats, "apartment", "apartments"))
    beds = c.get("bedroom", 0) + c.get("kidsbedroom", 0)
    if d["type"] == "home" and beds and kind != "Багатоквартирний будинок":
        parts.append(_n(beds, "bedroom", "bedrooms"))
    rooms = sum(v for n, v in c.items() if n not in ("hall", "closet"))
    if d["type"] == "home" and rooms > 1:
        parts.append(_n(rooms, "room", "rooms"))
    for n, word in (("office", "with a study"), ("diningroom", "with a dining room"), ("laundry", "with a laundry")):
        if d["type"] == "home" and c.get(n):
            parts.append(word)
            break
    if cars and kind != "Гараж":
        parts.append("with a garage for " + _n(cars, "car", "cars"))
    elif kind == "Гараж" and cars:
        parts.append("for " + _n(cars, "car", "cars"))
    if d["basement"]:
        parts.append("with a basement")
    t = " · ".join(parts)
    return f"{t} · type {d['variant']}" if d.get("variant") else t


def info_en(d: dict, cars: int) -> list[str]:
    c = d["rooms"]
    total = sum(v for n, v in c.items() if n not in ("hall", "closet"))
    lines = [f"Ground area: {d['area']} sq., {d['w']} × {d['h']} squares; " + _n(d["floors"], "floor", "floors")
             + (" and a basement" if d["basement"] else "")]
    parts = []
    for n, v in sorted(c.items(), key=lambda kv: -kv[1]):
        if n in ("hall", "closet"):
            continue
        en = ROOMS_EN.get(n)
        parts.append((en[0] if v == 1 else f"{v} {en[1]}") if en else (word(n, "en") if v == 1 else f"{v} × {word(n, 'en')}"))
    lines.append(_n(total, "room", "rooms") + (": " + ", ".join(parts[:10]) if parts else "")
                 + (f" and {len(parts) - 10} more" if len(parts) > 10 else ""))
    if cars:
        lines.append(f"Garage: {d['garage']} sq., fits ≈ " + _n(cars, "car", "cars"))
    lines.append(f"On the map: {len(d['places'])}")
    return lines
