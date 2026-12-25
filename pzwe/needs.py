"""What a real shop, workshop or office gives a player. The game puts loot by the name of the room and the furniture in it, so a chemist's of
the data has to become a house with a room "pharmacy", a garage one with "mechanic".

A need: words for the notes, the rooms by which a house of the game is known, the rooms of a building drawn here (the front one, those
behind it), how many homes there are for one of them in a place that has enough (0: only where the data says so), and the tags."""
from __future__ import annotations

import random

NEEDS: dict[str, dict] = {
    "food": {"uk": "продукти", "en": "groceries", "rooms": ("grocery", "gigamart", "conveniencestore", "cornerstore", "generalstore", "zippeestore"), "main": "grocery",
             "back": ("grocerystorage",), "homes": 300,
             "shop": "convenience supermarket greengrocer general food grocery kiosk deli dairy frozen_food farm health_food mall department_store variety_store wholesale tea coffee"},
    "pharmacy": {"uk": "аптека", "en": "pharmacy", "rooms": ("pharmacy",), "main": "pharmacy", "back": ("pharmacystorage",), "homes": 900,
                 "shop": "chemist medical_supply cosmetics perfumery", "amenity": "pharmacy", "healthcare": "pharmacy"},
    "tools": {"uk": "інструменти", "en": "tools", "rooms": ("toolstore",), "main": "toolstore", "back": ("toolstorestorage",), "homes": 700,
              "shop": "hardware doityourself trade paint building_materials tools glaziery electrical bathroom_furnishing tiles flooring doors lighting security",
              "craft": "carpenter builder plumber electrician painter"},
    "mechanic": {"uk": "автомайстерня", "en": "car repair", "rooms": ("mechanic",), "main": "mechanic", "back": ("garagestorage",), "homes": 800,
                 "shop": "car_repair car tyres motorcycle motorcycle_repair truck", "amenity": "car_wash vehicle_inspection", "craft": "car_repair"},
    "carparts": {"uk": "автозапчастини", "en": "car parts", "rooms": ("carsupply",), "main": "carsupply", "back": ("garagestorage",), "homes": 2500, "shop": "car_parts"},
    "fuel": {"uk": "заправка", "en": "petrol station", "rooms": ("gasstore", "fossoil", "gas2go", "gasstation"), "main": "gasstore", "back": ("gasstorage",), "homes": 1500,
             "shop": "fuel gas", "amenity": "fuel"},
    "clothes": {"uk": "одяг", "en": "clothes", "rooms": ("clothesstore", "clothingstore", "leatherclothesstore"), "main": "clothesstore", "back": ("clothingstorage",), "homes": 900,
                "shop": "clothes fashion boutique second_hand charity fashion_accessories bag leather"},
    "shoes": {"uk": "взуття", "en": "shoes", "rooms": ("shoestore",), "main": "shoestore", "back": ("storage",), "homes": 0, "shop": "shoes"},
    "electronics": {"uk": "техніка", "en": "electronics", "rooms": ("electronicsstore", "electronicstore"), "main": "electronicsstore", "back": ("electronicsstorage",), "homes": 1500,
                    "shop": "electronics computer mobile_phone appliance hifi telecommunication radiotechnics camera photo video_games", "craft": "electronics_repair"},
    "furniture": {"uk": "меблі", "en": "furniture", "rooms": ("furniturestore",), "main": "furniturestore", "back": ("furniturestorage",), "homes": 0,
                  "shop": "furniture bed kitchen interior_decoration carpet"},
    "house": {"uk": "посуд", "en": "housewares", "rooms": ("housewarestore",), "main": "housewarestore", "back": ("storage",), "homes": 0, "shop": "houseware household_linen curtain"},
    "butcher": {"uk": "м'ясо", "en": "butcher's", "rooms": ("butcher", "knoxbutcher"), "main": "butcher", "back": ("storage",), "homes": 0, "shop": "butcher seafood"},
    "bakery": {"uk": "хліб", "en": "bakery", "rooms": ("bakery",), "main": "bakery", "back": ("bakerykitchen",), "homes": 0, "shop": "bakery pastry confectionery chocolate", "craft": "bakery"},
    "liquor": {"uk": "алкоголь", "en": "liquor", "rooms": ("liquorstore",), "main": "liquorstore", "back": ("storage",), "homes": 0, "shop": "alcohol wine beverages"},
    "tobacco": {"uk": "тютюн", "en": "tobacco", "rooms": ("tobaccostore", "cornerstore", "conveniencestore"), "main": "conveniencestore", "back": ("storage",), "homes": 0,
                "shop": "tobacco e-cigarette newsagent lottery"},
    "guns": {"uk": "зброя", "en": "guns", "rooms": ("gunstore",), "main": "gunstore", "back": ("gunstorestorage",), "homes": 4000, "shop": "weapons hunting military_surplus"},
    "camping": {"uk": "риболовля й туризм", "en": "fishing and camping", "rooms": ("camping", "outdoorsupply", "sportstore", "hunting"), "main": "sportstore", "back": ("sportstorage",),
                "homes": 0, "shop": "fishing outdoor sports bicycle scuba_diving ski"},
    "garden": {"uk": "сад і город", "en": "garden", "rooms": ("gardenstore",), "main": "gardenstore", "back": ("gardeningstorage",), "homes": 1500,
               "shop": "garden_centre florist agrarian pet pet_food garden_furniture"},
    "books": {"uk": "книжки", "en": "books", "rooms": ("bookstore", "comicstore"), "main": "bookstore", "back": ("storage",), "homes": 2500, "shop": "books stationery copyshop"},
    "toys": {"uk": "іграшки", "en": "toys", "rooms": ("toystore",), "main": "toystore", "back": ("storage",), "homes": 0, "shop": "toys baby_goods games"},
    "gifts": {"uk": "подарунки", "en": "gifts", "rooms": ("giftstore",), "main": "giftstore", "back": ("storage",), "homes": 0, "shop": "gift art craft antiques religion party frame"},
    "jewelry": {"uk": "прикраси", "en": "jewellery", "rooms": ("jewelrystore",), "main": "jewelrystore", "back": ("jewelrystorage",), "homes": 0, "shop": "jewelry watches gold_buyer"},
    "pawn": {"uk": "ломбард", "en": "pawnshop", "rooms": ("pawnshop",), "main": "pawnshop", "back": ("storage",), "homes": 0, "shop": "pawnbroker"},
    "music": {"uk": "музика й відео", "en": "music and video", "rooms": ("musicstore", "movierental"), "main": "musicstore", "back": ("storage",), "homes": 0,
              "shop": "music musical_instrument video"},
    "sewing": {"uk": "тканини", "en": "fabrics", "rooms": ("sewingstore", "tailoringworkshop"), "main": "sewingstore", "back": ("storage",), "homes": 0,
               "shop": "sewing fabric tailor wool", "craft": "tailor dressmaker shoemaker"},
    "beauty": {"uk": "салон краси", "en": "beauty salon", "rooms": ("aesthetic",), "main": "aesthetic", "back": ("storage",), "homes": 0, "shop": "hairdresser beauty massage nails"},
    "optician": {"uk": "оптика", "en": "optician", "rooms": ("glassesstore", "optometrist"), "main": "glassesstore", "back": ("storage",), "homes": 0, "shop": "optician hearing_aids"},
    "laundry": {"uk": "пральня", "en": "laundry", "rooms": ("laundry",), "main": "laundry", "back": ("storage",), "homes": 0, "shop": "laundry dry_cleaning"},
    "bank": {"uk": "банк", "en": "bank", "rooms": ("bank",), "main": "bank", "back": ("office",), "homes": 0, "shop": "money_lender", "amenity": "bank bureau_de_change"},
    "post": {"uk": "пошта", "en": "post office", "rooms": ("post",), "main": "post", "back": ("poststorage",), "homes": 0, "shop": "outpost", "amenity": "post_office post_depot"},
    "library": {"uk": "бібліотека", "en": "library", "rooms": ("library",), "main": "library", "back": ("storage",), "homes": 0, "amenity": "library"},
    "police": {"uk": "поліція", "en": "police", "rooms": ("policelocker", "policeoffice", "policestorage", "prisoncells"), "main": "policeoffice", "back": ("policelocker",), "homes": 2500,
               "amenity": "police prison"},
    "fire": {"uk": "пожежна частина", "en": "fire station", "rooms": ("firegarage", "firestorage"), "main": "firegarage", "back": ("firestorage",), "homes": 5000,
             "amenity": "fire_station rescue_station ambulance_station"},
    "church": {"uk": "церква", "en": "church", "rooms": ("church",), "main": "church", "back": ("officechurch",), "homes": 0, "amenity": "place_of_worship"},
    "restaurant": {"uk": "ресторан", "en": "restaurant", "rooms": ("restaurant", "restaurantdining", "diner", "dining", "spiffo_dining", "pizzawhirled"), "main": "restaurantdining",
                   "back": ("restaurantkitchen",), "homes": 1500, "amenity": "restaurant food_court fast_food canteen"},
    "cafe": {"uk": "кафе", "en": "cafe", "rooms": ("cafe", "cafeteria"), "main": "cafe", "back": ("cafekitchen",), "homes": 0, "amenity": "cafe ice_cream internet_cafe"},
    "bar": {"uk": "бар", "en": "bar", "rooms": ("bar",), "main": "bar", "back": ("barkitchen",), "homes": 0, "amenity": "bar pub nightclub biergarten casino"},
    "dentist": {"uk": "стоматолог", "en": "dentist", "rooms": ("dentist",), "main": "dentist", "back": ("medicalstorage",), "homes": 0, "amenity": "dentist", "healthcare": "dentist"},
    "medical": {"uk": "лікар", "en": "doctor", "rooms": ("medical", "medclinic", "clinic", "hospitalroom", "medicaloffice"), "main": "medical", "back": ("medicalstorage",), "homes": 2500,
                "amenity": "clinic doctors hospital", "healthcare": "clinic doctor centre hospital laboratory"},
    "theatre": {"uk": "кіно й театр", "en": "cinema", "rooms": ("theatre",), "main": "theatre", "back": ("theatrestorage",), "homes": 0, "amenity": "cinema theatre arts_centre"},
    "gym": {"uk": "спортзал", "en": "gym", "rooms": ("gym",), "main": "gym", "back": ("gymstorage",), "homes": 0, "leisure": "fitness_centre sports_centre sports_hall"},
    "metal": {"uk": "зварювання", "en": "metal shop", "rooms": ("weldingworkshop", "metalshop"), "main": "weldingworkshop", "back": ("factorystorage",), "homes": 3000,
              "craft": "metal_construction blacksmith welder"},
}
KEYS = ("amenity", "shop", "healthcare", "craft", "leisure")
BY_TAG = {(k, v): need for need, q in NEEDS.items() for k in KEYS for v in q.get(k, "").split()}
BY_BUILDING = {**dict.fromkeys(("church", "chapel", "cathedral", "mosque", "temple", "synagogue", "kingdom_hall"), "church"), "fire_station": "fire"}
# a shop about which the data says nothing more: what such shops of a town are, by how often
USUAL = {"food": 8, "clothes": 4, "tools": 3, "pharmacy": 2, "electronics": 2, "house": 2, "furniture": 1, "bakery": 2, "butcher": 1, "liquor": 1, "shoes": 1, "books": 1,
         "gifts": 1, "garden": 1, "beauty": 1, "camping": 1, "toys": 1, "carparts": 1, "music": 1, "pawn": 1}
HEAVY = {"fire", "mechanic", "fuel", "metal"}  # not on the ground floor of a block of flats
# what a person looks for by name: on the map before any shop
MAIN = ("church", "school", "medical", "fuel", "police", "fire", "library", "bank", "post", "pharmacy", "theatre")
SHARE = .22  # how much of a house of the game the rooms of the need take at least


def of(t: dict) -> str | None:
    """The need a thing of the data serves, by its tags."""
    for k in KEYS:
        if t.get(k):
            if got := BY_TAG.get((k, t[k])):
                return got
    return "food" if t.get("shop") == "yes" else BY_BUILDING.get(t.get("building"))  # a church may have no other tag


def usual(rnd: random.Random) -> str:
    return rnd.choices(list(USUAL), list(USUAL.values()))[0]


def suits(need: str):
    """A test for houses of the game (houses.scan): is this one a chemist's, a garage…"""
    rooms = NEEDS[need]["rooms"]

    def test(d: dict) -> bool:
        a = d["room_area"]
        return d["type"] != "home" and sum(a.get(r, 0) for r in rooms) >= SHARE * max(1, sum(a.values()))
    return test


def missing(have: list[str], homes: int) -> list[str]:
    """What a place of so many homes lacks for the game to be played there, the most needed first."""
    out = []
    for need, q in NEEDS.items():
        if not q["homes"]:
            continue
        want = homes / q["homes"]
        if need == "food":
            want = min(want, 20 * (want / 20) ** .7)
        elif want > 4:  # a city has more of everything, but not eighty police stations
            want = 2 * want ** .5
        want = round(want) if want >= 1 else int(homes >= 40 and need in ("food", "tools", "pharmacy", "mechanic", "fuel") or homes >= 200 and need == "medical" or homes >= 400 and want > .15)
        out += [need] * max(0, want - have.count(need))
    first = list(NEEDS)
    seen: dict = {}
    rows = []
    for need in out:  # one of each kind before a second one of any
        seen[need] = seen.get(need, 0) + 1
        rows.append((seen[need] + have.count(need), first.index(need), need))
    return [need for *_, need in sorted(rows)]
