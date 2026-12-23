"""Ready buildings (24 plans drawn for this editor) and parts of buildings: wings, stair towers, annexes that are cut out of
one building and put to another (cut, turned, attach). All of it is made of the plans of plans.py."""
from __future__ import annotations

from . import decor, plangen, plans, tileprops
from .plangen import Sheet, flatbox

P = plans.PORCH
CATS = {"village": ("Село", "Village"), "settlement": ("Селище", "Town"), "urban": ("Місто", "City")}


# ---------------------------------------------------------------- ready buildings

def _draw(s: Sheet, z: int, rooms: str, doors: str = "", gates: str = "") -> None:
    """rooms "key x y w h; …", doors "a-b …", gates "key:S …"."""
    for q in rooms.split(";"):
        key, *n = q.split()
        s.room(z, P + key[5:] if key.startswith("porch") else key, *map(int, n))
    for q in doors.replace("porch", P).split():
        s.door(z, *q.split("-"))
    for q in gates.split():
        s.gate(z, *q.split(":"))


def _cabin():
    s = Sheet(14, 12)
    _draw(s, -1, "hall 0 7 8 5; basement 8 7 6 5", "hall-basement")
    _draw(s, 0, "livingroom 0 0 8 7; bedroom 8 0 6 7; hall 0 7 8 5; kitchen 8 7 6 5", "hall-livingroom hall-kitchen livingroom-bedroom", "hall:S")
    s.stair(-1, 1, 7, "W")
    return s


def _veranda():
    s = Sheet(16, 13)
    _draw(s, 0, "livingroom 0 0 7 6; kitchen 0 6 7 4; hall 7 0 2 10; bedroom 9 0 7 4; bathroom 9 4 4 2; closet 13 4 3 2; kidsbedroom 9 6 7 4; porch 0 10 16 3",
          "hall-livingroom hall-kitchen hall-bedroom hall-bathroom bedroom-closet hall-kidsbedroom hall-porch")
    return s


def _longhouse():
    s = Sheet(24, 12)
    _draw(s, 0, "livingroom 0 0 9 9; bedroom 9 0 6 9; kitchen 15 0 5 9; storage 20 0 4 4; bathroom 20 4 4 5; hall 0 9 24 3",
          "hall-livingroom hall-bedroom hall-kitchen hall-bathroom kitchen-storage", "hall:S")
    return s


def _attic():
    s = Sheet(16, 14)
    _draw(s, 0, "hall 6 0 4 14; livingroom 0 0 6 8; office 0 8 6 6; kitchen 10 0 6 7; bathroom 10 7 6 3; diningroom 10 10 6 4",
          "hall-livingroom hall-office hall-kitchen hall-bathroom hall-diningroom", "hall:S")
    _draw(s, 1, "hall 6 0 4 14; bedroom 0 0 6 7; kidsbedroom 0 7 6 7; bedroom#2 10 0 6 7; bathroom 10 7 6 3; closet 10 10 6 4",
          "hall-bedroom hall-kidsbedroom hall-bedroom#2 hall-bathroom hall-closet")
    s.stair(0, 7, 1)
    return s


def _homestead():
    s = Sheet(26, 18)
    _draw(s, 0, "livingroom 0 0 8 7; kitchen 8 0 7 7; hall 0 7 15 3; bedroom 0 10 7 6; bathroom 7 10 4 6; storage 15 0 5 10; mechanic 11 10 9 8; porch 20 10 6 8",
          "hall-livingroom hall-kitchen hall-bedroom hall-bathroom hall-mechanic kitchen-storage storage-mechanic mechanic-porch", "hall:W")
    return s


def _bathhouse():
    s = Sheet(12, 10)
    _draw(s, 0, "changeroom 0 0 5 7; showers 5 0 4 7; storage 9 0 3 7; hall 0 7 12 3", "hall-changeroom hall-showers hall-storage", "hall:S")
    return s


def _barn():
    s = Sheet(22, 16)
    _draw(s, 0, "warehouse 0 0 14 16; storage 14 0 8 5; shed 14 5 8 6; porch 14 11 8 5", "warehouse-storage warehouse-shed warehouse-porch", "warehouse:S")
    return s


def _garage():
    s = Sheet(16, 12)
    _draw(s, 0, "mechanic 0 0 11 12; storage 11 0 5 5; bathroom 11 5 5 3; office 11 8 5 4", "mechanic-storage mechanic-bathroom mechanic-office", "mechanic:S")
    return s


def _block(w, h, core, floors, flats, first=None):
    """A stairwell in the middle and flats on every floor; first = another ground floor."""
    def draw():
        s = Sheet(w, h)
        for z in range(floors):
            s.room(z, "hall", *core)
            if z == 0:
                s.gate(0, "hall", "S")
            if z < floors - 1:
                s.stair(z, core[0] + 1, core[1] + 1)
            if z == 0 and first:
                first(s)
                continue
            for i, q in enumerate(flats):
                flatbox(s, z, str(i), *q, mix=(i * 3 + z % 2) % 8)
        return s
    return draw


def _shop():
    s = Sheet(20, 16)
    _draw(s, 0, "storage 0 0 8 5; bathroom 8 0 3 5; office 11 0 9 5; conveniencestore 0 5 20 11",
          "conveniencestore-storage storage-bathroom conveniencestore-office", "conveniencestore:S")
    return s


def _school():
    s = Sheet(34, 20)
    north = "hall 0 8 34 4; classroom 0 0 9 8; classroom#2 9 0 9 8; bathroom 18 0 4 8; bathroom#2 22 0 4 8; classroom#3 26 0 8 8; "
    nd = "hall-classroom hall-classroom#2 hall-bathroom hall-bathroom#2 hall-classroom#3 "
    _draw(s, 0, north + "classroom#4 0 12 9 8; office 9 12 5 8; lobby 14 12 6 8; breakroom 20 12 5 8; classroom#5 25 12 9 8",
          nd + "hall-classroom#4 hall-office hall-lobby hall-breakroom hall-classroom#5", "lobby:S")
    _draw(s, 1, north + "classroom#4 0 12 9 8; janitor 9 12 5 8; classroom#6 14 12 11 8; classroom#5 25 12 9 8",
          nd + "hall-classroom#4 hall-janitor hall-classroom#6 hall-classroom#5")
    s.stair(0, 28, 9, "W")
    return s


def _row(units, w, d, floors):
    """Houses in a row, each with its own stairs and door."""
    def draw():
        s = Sheet(units * w, d)
        for u in range(units):
            x, a = u * w, w - 3
            for z in range(floors):
                s.room(z, f"hall#{u}", x + a, 0, 3, d)
                top, mid = (d - 4) * 3 // 5, (d - 4) - (d - 4) * 3 // 5
                names = ("livingroom", "kitchen", "bathroom") if z == 0 else ("bedroom", "kidsbedroom" if z == 1 else "bedroom#b", "bathroom")
                y = 0
                for n, size in zip(names, (top, mid, 4)):
                    n = f"{n}{'' if '#' in n else '#'}{u}"
                    s.room(z, n, x, y, a, size)
                    s.door(z, f"hall#{u}", n)
                    y += size
                if z == 0:
                    s.gate(0, f"hall#{u}", "S")
                if z < floors - 1:
                    s.stair(z, x + a + 1, 1)
        return s
    return draw


def _clinic():
    s = Sheet(28, 22)
    _draw(s, 0, "hall 12 0 4 22; office 0 0 12 5; medical 0 5 12 6; medical#2 0 11 12 6; medicalstorage 0 17 5 5; bathroom 5 17 7 5; "
                "hospitalroom 16 0 12 6; hospitalroom#2 16 6 12 6; medicaloffice 16 12 12 5; breakroom 16 17 12 5",
          "hall-office hall-medical hall-medical#2 medical#2-medicalstorage hall-bathroom hall-hospitalroom hall-hospitalroom#2 hall-medicaloffice hall-breakroom", "hall:S")
    _draw(s, 1, "hall 12 0 4 22; hospitalroom#3 0 0 12 6; hospitalroom#4 0 6 12 6; medical#3 0 12 12 5; bathroom 0 17 12 5; "
                "hospitalroom#5 16 0 12 6; hospitalroom#6 16 6 12 6; medicaloffice 16 12 12 5; janitor 16 17 12 5",
          "hall-hospitalroom#3 hall-hospitalroom#4 hall-medical#3 hall-bathroom hall-hospitalroom#5 hall-hospitalroom#6 hall-medicaloffice hall-janitor")
    s.stair(0, 13, 1)
    return s


def _yard(w, h, floors, ways):
    """Flats round a yard: a gallery 3 wide along its sides, stairs in the north part (and in the south one)."""
    def flat(s, z, no, left, north, size):
        def put(key, x, y, a, b):
            s.room(z, f"{key}#{no}", x if left else w - x - a, y if north else h - y - b, a, b)
        living = min(7, size - 10)
        put("bedroom", 0, 0, 6, 5)
        put("bathroom", 0, 5, 6, 2)
        put("hall", 6, 4, size - 6 - living, 3)
        put("kitchen", 6, 0, 4, 4)
        if size - 10 - living >= 3:
            put("kidsbedroom", 10, 0, size - 10 - living, 4)
            s.door(z, f"hall#{no}", f"kidsbedroom#{no}")
        put("livingroom", size - living, 0, living, 7)
        for key in ("bedroom", "bathroom", "kitchen", "livingroom"):
            s.door(z, f"hall#{no}", f"{key}#{no}")
        s.door(z, "hall", f"hall#{no}")

    def side(s, z, no, left, y, size):
        def put(key, x, dy, a, b):
            s.room(z, f"{key}#{no}", x if left else w - x - a, y + dy, a, b)
        end = size - 8 if size < 13 else 5
        put("livingroom", 0, 0, 7, end)
        put("bathroom", 0, end, 4, 2)
        put("kitchen", 0, end + 2, 4, 2)
        put("hall", 4, end, 3, 4)
        put("bedroom", 0, end + 4, 7, size - end - 4)
        for key in ("bedroom", "bathroom", "kitchen", "livingroom"):
            s.door(z, f"hall#{no}", f"{key}#{no}")
        s.door(z, "hall", f"hall#{no}")

    def draw():
        s = Sheet(w, h)
        size, m = w // 2 - 2, h - 14
        for z in range(floors):
            for r in ((7, 7, w - 14, 3), (7, h - 10, w - 14, 3), (7, 10, 3, h - 20), (w - 10, 10, 3, h - 20)):
                s.room(z, "hall", *r)
            for north in (True, False):
                s.room(z, "lobby#n" if north else "lobby#s", size, 0 if north else h - 7, 4, 7)
                s.door(z, "hall", "lobby#n" if north else "lobby#s")
                if z == 0 and (not north or ways > 1):
                    s.gate(0, "lobby#n" if north else "lobby#s", "N" if north else "S")
                for left in (True, False):
                    flat(s, z, f"{'n' if north else 's'}{'w' if left else 'e'}", left, north, size)
            n = max(1, m // 12)
            for i in range(n):
                for left in (True, False):
                    side(s, z, f"{'w' if left else 'e'}{i}", left, 7 + m * i // n, m * (i + 1) // n - m * i // n)
            if z < floors - 1:
                s.stair(z, 11, 8, "W")
                if ways > 1:
                    s.stair(z, w - 16, h - 9, "W")
        return s
    return draw


def _corner():
    s = Sheet(36, 30)
    for z in range(4):
        s.room(z, "hall", 14, 0, 4, 14)
        s.room(z, "hall", 4, 11, 10, 3)
        s.room(z, "closet#s", 0, 11, 4, 3)
        flatbox(s, z, "n", 0, 0, 14, 11, "S", mix=z % 2)
        flatbox(s, z, "e", 18, 0, 18, 14, "W", mix=2 + z % 2)
        flatbox(s, z, "s", 0, 14, 14, 16, "N", mix=4 + z % 2)
        s.door(z, "hall", "closet#s")
        if z == 0:
            s.gate(0, "hall", "S")
        if z < 3:
            s.stair(z, 15, 1)
    return s


def _shops_below(s):
    _draw(s, 0, "storage 0 0 8 8; bathroom 8 0 4 8; conveniencestore 0 8 12 12; storage#2 16 0 7 8; office 23 0 5 8; clothesstore 16 8 12 12",
          "conveniencestore-storage storage-bathroom clothesstore-storage#2 clothesstore-office", "conveniencestore:S clothesstore:S")


# id: (uk, en, what is inside uk, en, style, roof, drawing)
READY = {
    "village-cabin": ("Хата з льохом", "Cabin with a cellar", "Вітальня, спальня, кухня, сіни; сходи до підвалу", "Living room, bedroom, kitchen, hall; stairs to a cellar", "cottage", "gable", _cabin),
    "village-veranda": ("Хата з верандою", "House with a veranda", "Дві спальні, веранда на всю ширину", "Two bedrooms, a veranda along the front", "siding", "gable", _veranda),
    "village-longhouse": ("Довга хата", "Long house", "Кімнати одна за одною вздовж сіней", "Rooms one after another along the hall", "cottage", "gable", _longhouse),
    "village-attic": ("Цегляний дім на два поверхи", "Two-storey brick house", "Унизу вітальня й кабінет, угорі три спальні", "Living room and study below, three bedrooms above", "brick", "gable", _attic),
    "village-homestead": ("Садиба з майстернею", "Homestead with a workshop", "Дім, комора, майстерня й навіс", "House, store, workshop and a canopy", "cottage", "gable", _homestead),
    "village-bathhouse": ("Лазня", "Bathhouse", "Роздягальня, мийна, підсобка", "Changing room, washroom, store", "cottage", "hip", _bathhouse),
    "village-barn": ("Сарай із навісом", "Barn with a canopy", "Велика зала, комора, майстерня", "Big hall, store, workshop", "cottage", "gable", _barn),
    "village-garage": ("Гараж-майстерня", "Garage workshop", "Ремонтна зала, комора, кабінет", "Repair hall, store, office", "industrial", "shed", _garage),
    "settlement-four-flats": ("Дім на чотири квартири", "House with four flats", "Два поверхи, по дві квартири", "Two floors, two flats on each", "stone", "gable",
                              _block(22, 14, (9, 0, 4, 14), 2, ((0, 0, 9, 14, "E"), (13, 0, 9, 14, "W")))),
    "settlement-shop": ("Крамниця", "Village shop", "Торгова зала, склад, кабінет", "Sales floor, store, office", "commercial", "flat", _shop),
    "settlement-school": ("Школа", "School", "Два поверхи, одинадцять класів", "Two floors, eleven classrooms", "brick", "hip", _school),
    "settlement-duplex": ("Дім на дві родини", "Duplex", "Дві половини зі своїми входами й сходами", "Two halves with their own doors and stairs", "siding", "gable", _row(2, 11, 14, 2)),
    "settlement-row": ("Ряд із чотирьох домів", "Row of four houses", "Чотири двоповерхові доми стіна до стіни", "Four two-storey houses wall to wall", "modern", "gable", _row(4, 10, 14, 2)),
    "settlement-clinic": ("Поліклініка", "Clinic", "Два поверхи: кабінети й палати", "Two floors: doctors and wards", "commercial", "hip", _clinic),
    "settlement-yard": ("Дім із двором", "House round a yard", "Два поверхи квартир навколо двору", "Two floors of flats round a yard", "stone", "flat", _yard(34, 28, 2, 1)),
    "urban-brick-five": ("Цегляна п'ятиповерхівка", "Five-storey brick block", "Два під'їзди, балкони", "Two entrances, balconies", "brick", "flat", dict(entrances=2, floors=5, flats=2)),
    "urban-panel-five": ("Панельна п'ятиповерхівка", "Five-storey panel block", "Три під'їзди, балкони, підвал", "Three entrances, balconies, a basement", "panel", "flat", dict(entrances=3, floors=5, flats=2, basement=True)),
    "urban-tower-nine": ("Дев'ятиповерхова вежа", "Nine-storey tower", "Один під'їзд, чотири квартири на поверсі", "One entrance, four flats on a floor", "panel", "flat", dict(entrances=1, floors=9, flats=4)),
    "urban-classic-three": ("Старий дім на три поверхи", "Old three-storey house", "Великі квартири, двосхилий дах", "Large flats, a gable roof", "stone", "gable",
                            _block(30, 14, (13, 0, 4, 14), 3, ((0, 0, 13, 14, "E"), (17, 0, 13, 14, "W")))),
    "urban-corner-four": ("Наріжний дім", "Corner house", "Чотири поверхи літерою «Г», три квартири на поверсі", "Four floors in an L, three flats on a floor", "brick", "flat", _corner),
    "urban-compact-six": ("Шестиповерхівка", "Six-storey block", "Один під'їзд, дві квартири на поверсі", "One entrance, two flats on a floor", "modern", "flat",
                          _block(24, 16, (10, 0, 4, 16), 6, ((0, 0, 10, 16, "E"), (14, 0, 10, 16, "W")))),
    "urban-yard-four": ("Квартал із двором", "Block round a yard", "Чотири поверхи, два входи, двоє сходів", "Four floors, two ways in, two stairs", "brick", "flat", _yard(46, 38, 4, 2)),
    "urban-shops": ("Дім із крамницями", "House over shops", "Унизу дві крамниці, вище квартири", "Two shops below, flats above", "brick", "flat",
                    _block(28, 20, (12, 0, 4, 20), 3, ((0, 0, 12, 20, "E"), (16, 0, 12, 20, "W")), _shops_below)),
    "urban-row-three": ("Міський ряд", "City row", "Три триповерхові доми стіна до стіни", "Three three-storey houses wall to wall", "brick", "flat", _row(3, 12, 16, 3)),
}


def ready(id: str, seed: int = 1, furniture: bool = True) -> dict:
    """A ready building as a new plan. seed changes only its furniture."""
    if id not in READY:
        raise ValueError(f"Немає такого готового плану: {id}")
    uk, _, _, _, style, roof, made = READY[id]
    if isinstance(made, dict):
        return plangen.apartments(**made, style=style, roof=roof, seed=seed, furniture=furniture, name=uk)
    s = made()
    alike = {z: 2 - z % 2 for z in s.at if z > 2 and z < max(s.at)}
    return plangen.finish(s.plan(uk, style, roof), seed, furniture, alike)


_SIZES: dict = {}


def ready_list() -> list[dict]:
    """The ready buildings with their sizes."""
    if not _SIZES:
        for k, (*_, made) in READY.items():
            if isinstance(made, dict):
                big = made["flats"] > 2
                w = ((12 if big else 9) * (2 if made["flats"] > 1 else 1) + 3) * made["entrances"]
                _SIZES[k] = (w, (12 if big else 8) + 1, made["floors"], int(made.get("basement", False)))
            else:
                s = made()
                _SIZES[k] = (s.w, s.h, max(s.at) + 1, -min(0, *s.at))
    return [{"id": k, "uk": q[0], "en": q[1], "about_uk": q[2], "about_en": q[3], "cat": k.split("-")[0], "cat_uk": CATS[k.split("-")[0]][0],
             "cat_en": CATS[k.split("-")[0]][1], "w": _SIZES[k][0], "h": _SIZES[k][1], "floors": _SIZES[k][2], "basements": _SIZES[k][3]}
            for k, q in READY.items()]


# ---------------------------------------------------------------- parts of buildings

def _part(w, h, rooms, doors, gates="hall:S", floors=1):
    def draw():
        s = Sheet(w, h)
        for z in range(floors):
            _draw(s, z, rooms, doors, gates if z == 0 else "")
            if z < floors - 1:
                s.stair(z, 1, 1)
        return s
    return draw


PARTS = {
    "lobby": ("Вестибюль", "Lobby", _part(8, 8, "lobby 0 0 8 8", "", "lobby:S")),
    "flat": ("Житлова секція", "Flat", _part(12, 10, "hall 5 0 2 10; livingroom 0 0 5 6; bathroom 0 6 5 4; kitchen 7 0 5 4; bedroom 7 4 5 6",
                                             "hall-livingroom hall-bathroom hall-kitchen hall-bedroom")),
    "ward": ("Лікарняне крило", "Hospital wing", _part(12, 10, "hall 5 0 2 10; hospitalroom 0 0 5 5; medical 0 5 5 5; medicaloffice 7 0 5 6; bathroom 7 6 5 4",
                                                       "hall-hospitalroom hall-medical hall-medicaloffice hall-bathroom")),
    "garage": ("Гараж", "Garage", _part(10, 8, "garagestorage 0 0 10 8", "", "garagestorage:S")),
    "service": ("Господарська прибудова", "Service annex", _part(10, 8, "hall 0 5 10 3; laundry 0 0 4 5; storage 4 0 6 5", "hall-laundry hall-storage")),
    "stairs": ("Сходова клітка, 2 поверхи", "Stairwell, 2 floors", _part(3, 8, "hall 0 0 3 8", "", floors=2)),
    "tower": ("Сходова вежа, 4 поверхи", "Stair tower, 4 floors", _part(3, 8, "hall 0 0 3 8", "", floors=4)),
}


def part(id: str, furniture: bool = True) -> dict:
    if id not in PARTS:
        raise ValueError(f"Немає такої частини будівлі: {id}")
    return plangen.finish(PARTS[id][2]().plan(PARTS[id][0], "brick", "flat"), 1, furniture)


def part_list() -> list[dict]:
    out = []
    for k, (uk, en, made) in PARTS.items():
        s = made()
        out.append({"id": k, "uk": uk, "en": en, "w": s.w, "h": s.h, "floors": max(s.at) + 1})
    return out


def mirror(plan: dict) -> dict:
    """West becomes east. Stairs keep the squares they take; what hangs on walls and has no twin is left out."""
    from .plan_api import _thing
    swap, w = {"W": "E", "E": "W"}, plan["w"]
    p = {**plan, "levels": {z: [row[::-1] for row in g] for z, g in plan["levels"].items()}, "edges": {}}
    p.pop("off", None)
    p.pop("old_roof", None)
    for k, e in plan["edges"].items():
        z, x, y, s = k.split(",")
        p["edges"][f"{z},{w - int(x) - (s == 'N')},{y},{s}"] = dict(e)
    p["floors"] = {(lambda z, x, y: f"{z},{w - 1 - int(x)},{y}")(*k.split(",")): t for k, t in plan.get("floors", {}).items()}
    p["stairs"] = [{**s, "x": w - 1 - s["x"] - (4 if s["dir"] == "W" else 0)} for s in plan["stairs"]]
    p["things"] = []
    for t in plan["things"]:
        i = _thing(t["tile"])
        want = swap.get(i["dir"], i["dir"])
        new = next((q for q in i["turns"] if want and plans._facing(q) == want), t["tile"] if want == i["dir"] else None)
        if new:
            size = lambda q: tuple(max(v[a] for v in decor.parts_of(q)) + 1 for a in (0, 1))  # noqa: E731
            if size(new) == size(t["tile"]):
                p["things"].append({"x": w - t["x"] - size(new)[0], "y": t["y"], "z": t["z"], "tile": new})
    p["extra"] = [[w - 1 - x, y, z, t] for x, y, z, t in plan.get("extra", []) if "attachedW" not in tileprops.props(t) and "attachedE" not in tileprops.props(t)]
    roof = plan["roof"]
    p["roof"] = {**roof, "type": "gable" if roof["type"] == "keep" else roof["type"], "side": swap.get(roof["side"], roof["side"])}
    return plans.clean(p)


def turned(plan: dict, turns: int = 0, flip: bool = False) -> dict:
    """The plan turned by quarters clockwise and, first, mirrored."""
    p = mirror(plan) if flip else plan
    for _ in range(int(turns) % 4):
        p = mirror(plans.transpose(p))
    return p


def cut(plan: dict, x: int, y: int, w: int, h: int, low: int | None = None, high: int | None = None, name: str = "") -> dict:
    """A rectangle of a building as a building of its own. Nothing may be cut through: not stairs, not furniture."""
    plan = plans.clean(plan)
    zs = sorted(map(int, plan["levels"]))
    low, high = zs[0] if low is None else int(low), zs[-1] if high is None else int(high)
    x, y, w, h = int(x), int(y), int(w), int(h)
    if w < 2 or h < 2 or x < 0 or y < 0 or x + w > plan["w"] or y + h > plan["h"]:
        raise ValueError("Ділянка має бути в межах аркуша, щонайменше 2×2 квадрати")
    if low > high or str(low) not in plan["levels"] or str(high) not in plan["levels"]:
        raise ValueError("Таких поверхів у будівлі немає")
    v, dz = plans.View(plan), 0 if low <= 0 <= high else -low
    box = lambda a, b: x <= a < x + w and y <= b < y + h  # noqa: E731
    lv = lambda z: low <= z <= high  # noqa: E731
    p = {"name": name or plan["name"], "w": w, "h": h, "rooms": plan["rooms"], "style": plan["style"],
         "roof": {**plan["roof"], "type": "flat" if plan["roof"]["type"] == "keep" else plan["roof"]["type"]},
         "levels": {str(z + dz): [row[x:x + w] for row in plan["levels"][str(z)][y:y + h]] for z in range(low, high + 1)},
         "edges": {}, "floors": {}, "things": [], "stairs": [], "extra": []}
    for k, e in plan["edges"].items():
        z, a, b, s = k.split(",")
        a, b = int(a) - x, int(b) - y
        if lv(int(z)) and 0 <= a <= w and 0 <= b <= h and not (s == "N" and a == w or s == "W" and b == h):
            p["edges"][f"{int(z) + dz},{a},{b},{s}"] = dict(e)
    for k, t in plan.get("floors", {}).items():
        z, a, b = map(int, k.split(","))
        if lv(z) and box(a, b):
            p["floors"][f"{z + dz},{a - x},{b - y}"] = t
    for s in plan["stairs"]:
        cells = [box(*q) for q in v.steps(s)]
        if any(cells) and (lv(s["z"]) or lv(s["z"] + 1)):
            if all(cells) and lv(s["z"]) and lv(s["z"] + 1):
                p["stairs"].append({**s, "x": s["x"] - x, "y": s["y"] - y, "z": s["z"] + dz})
            elif not all(cells) or lv(s["z"]) and s["z"] != high:
                raise ValueError("Ділянка розрізає сходи: візьміть їх цілими")
    for t in plan["things"]:
        cells = [box(t["x"] + a, t["y"] + b) for a, b, c, _ in decor.parts_of(t["tile"])]
        if lv(t["z"]) and any(cells):
            if not all(cells):
                raise ValueError("Ділянка розрізає меблі: зсуньте її межу")
            p["things"].append({**t, "x": t["x"] - x, "y": t["y"] - y, "z": t["z"] + dz})
    p["extra"] = [[a - x, b - y, z + dz, t] for a, b, z, t in plan.get("extra", []) if lv(z) and box(a, b)]
    p = _drop_unused(plans.clean(p))
    if not any(plans.View(p).at_):
        raise ValueError("На цій ділянці немає жодної кімнати")
    return p


def _drop_unused(p: dict) -> dict:
    used = sorted({v for g in p["levels"].values() for row in g for v in row if v})
    no = {v: i + 1 for i, v in enumerate(used)} | {0: 0}
    return {**p, "rooms": [p["rooms"][v - 1] for v in used], "levels": {z: [[no[v] for v in row] for row in g] for z, g in p["levels"].items()}}


def attach(plan: dict, other: dict, x: int, y: int, z: int = 0, doors: bool = True) -> dict:
    """Put a part to a building: its north-west corner on x, y of the sheet (outside it too: the sheet grows), its ground floor on z.
    Either everything fits or nothing changes. Where they touch, the walls between them get one door on every floor."""
    plan, other = plans.clean(plan), plans.clean(other)
    x, y, z = int(x), int(y), int(z)
    ax, ay = max(0, -x), max(0, -y)
    w, h = max(plan["w"], x + other["w"]) + ax, max(plan["h"], y + other["h"]) + ay
    if w > plans.MAX or h > plans.MAX:
        raise ValueError(f"Завелика будівля: редактор бере до {plans.MAX}×{plans.MAX} квадратів")
    levels = [int(q) + z for q in other["levels"]]
    if min(levels) < plans.MIN_Z or max(levels) > plans.MAX_Z:
        raise ValueError(f"Поверхи: від {plans.MIN_Z} до {plans.MAX_Z}")
    a = plans._moved_over(plan, ax, ay, w, h)
    b = plans._moved_over(other, x + ax, y + ay, w, h, len(plan["rooms"]))
    lift = lambda k: (lambda q, rest: f"{int(q) + z},{rest}")(*k.split(",", 1))  # noqa: E731
    b["levels"] = {str(int(q) + z): g for q, g in b["levels"].items()}
    for q, g in b["levels"].items():
        old = a["levels"].setdefault(q, [[0] * w for _ in range(h)])
        if any(m and n for r, s in zip(old, g) for m, n in zip(r, s)):
            raise ValueError("Частина накриває кімнати будівлі: поставте її поруч")
        a["levels"][q] = [[m or n for m, n in zip(r, s)] for r, s in zip(old, g)]
    for q in range(min(map(int, a["levels"])), max(map(int, a["levels"])) + 1):
        a["levels"].setdefault(str(q), [[0] * w for _ in range(h)])
    v = plans.View(other)
    mine = {(i + x + ax, j + y + ay, k + z) for i, j, k in v.at_}
    look = plan["style"] != other["style"]
    for k, e in b["edges"].items():  # its doors and windows keep their look in a building of another style
        q, i, j, s = k.split(",")
        old = v.edge(int(i) - x - ax, int(j) - y - ay, int(q), s) if look else None
        if old and old["tile"] and not e.get("tile"):
            e["tile"] = old["tile"]
    a["edges"].update({lift(k): e for k, e in b["edges"].items()})
    a["floors"].update({lift(k): t for k, t in b["floors"].items()})
    for k in ("things", "stairs"):
        a[k] += [{**q, "z": q["z"] + z} for q in b[k]]
    a["extra"] += [[i, j, k + z, t] for i, j, k, t in b["extra"]]
    p = {**plan, **a, "w": w, "h": h, "rooms": plan["rooms"] + other["rooms"], "off": [m + n for m, n in zip(plan.get("off") or [0, 0], (ax, ay))]}
    if not p["old_roof"]:
        del p["old_roof"]
    if (p.get("from") or {}).get("map"):
        p["from"] = {**p["from"], "map": [p["from"]["map"][0] - ax, p["from"]["map"][1] - ay]}
    p = plans.clean(p)
    v = plans.View(p)
    busy = {(*q, s["z"]) for s in p["stairs"] for q in v.steps(s)[1:4]} | v.shafts()
    busy |= {(t["x"] + i, t["y"] + j, t["z"] + k) for t in p["things"] for i, j, k, tile in decor.parts_of(t["tile"]) if plans._solid(tile)}
    seams: dict = {}
    for i, j, k in sorted(mine):
        for d, (dx, dy) in plans.STEP.items():
            o = (i + dx, j + dy, k)
            if o in v.at_ and o not in mine:
                n = (i, j) if d in "NW" else (i, j + 1) if d == "S" else (i + 1, j)
                seams.setdefault(k, []).append((f"{k},{n[0]},{n[1]},{'N' if d in 'NS' else 'W'}", (i, j, k), o))
    rank = lambda n: next((i for i, q in enumerate(plans.HALL) if q in n), 9 if n != "bathroom" else 20)  # noqa: E731
    for k, edges in seams.items():
        have = False
        for key, m, o in edges:
            e = p["edges"].get(key)
            if e and e["kind"] == "door" and m not in busy and o not in busy and not have:
                have = True
            elif e and e["kind"] in ("door", "window"):
                del p["edges"][key]
        free = [q for q in edges if q[1] not in busy and q[2] not in busy and p["edges"].get(q[0], {}).get("kind") != "wall"]
        if doors and not have and free:
            pairs: dict = {}
            for key, m, o in free:
                pairs.setdefault((v.at_[m], v.at_[o]), []).append((key, False))
            name = lambda r: p["rooms"][r]["name"]  # noqa: E731
            plans._door(p, pairs[min(pairs, key=lambda q: (rank(name(q[0])) + rank(name(q[1])), -len(pairs[q])))])
    p = plans.clean(p)
    c = plans.check(p)
    if c["status"] == "block" and plans.check(plan)["status"] != "block":
        raise ValueError(c["problems"][0])
    return p
