"""An emergency camp: barracks with a kitchen, a first-aid post, a staff office with stores, showers, rows of tents, gravel ways
with lamps, a parking and a wire fence with an open gateway. One of the kinds of a district (district.py): the same area,
preview, step of undo and removal.

The camp is drawn once with its gateway to the south and turned to the nearest street; then a free place for it is looked for in the area.
"""
from __future__ import annotations

import random
from functools import lru_cache

from . import ground, lotsrc, plangen, planparts, plans, planstore
from .planparts import _draw
from .plangen import Sheet

C = lotsrc.CELL
W, H = 72, 60
WAY = (34, 7, 4, 53)  # the main way from the gateway
NEAR = 12  # a street so near to the area counts as its street
MARGIN = 3  # squares a building needs round it inside its cell
TENT = {0: "camping_01_2", 1: "camping_01_1"}  # its long side along x, along y
TABLE = "camping_01_9"
BAGS = {0: ("camping_02_4", "camping_02_12"), 1: ("camping_02_3", "camping_02_11")}


def _barracks():
    s = Sheet(26, 14)
    _draw(s, 0, "hall 0 6 26 2; bedroom 0 0 7 6; bedroom#2 7 0 6 6; bedroom#3 13 0 6 6; bedroom#4 19 0 7 6; kitchen 0 8 7 6; diningroom 7 8 5 6; "
                "hall#2 12 8 2 6; bedroom#5 14 8 6 6; bathroom 20 8 6 6",
          "hall-bedroom hall-bedroom#2 hall-bedroom#3 hall-bedroom#4 hall-kitchen kitchen-diningroom hall-hall#2 hall-bedroom#5 hall-bathroom", "hall#2:S")
    return s


def _aid():
    s = Sheet(16, 12)
    _draw(s, 0, "hospitalroom 0 0 8 6; medical 8 0 8 6; medicalstorage 0 6 5 6; hall 5 6 5 6; medicaloffice 10 6 6 6",
          "hall-hospitalroom hall-medicalstorage hall-medicaloffice hospitalroom-medical", "hall:S")
    return s


def _staff():
    s = Sheet(14, 10)
    _draw(s, 0, "office 0 0 8 5; storage 8 0 6 5; hall 0 5 5 5; office#2 5 5 9 5", "hall-office hall-office#2 office-storage", "hall:S")
    return s


def _wash():
    s = Sheet(12, 10)
    _draw(s, 0, "showers 0 0 6 5; bathroom 6 0 6 5; hall 0 5 4 5; changeroom 4 5 8 5", "hall-showers hall-changeroom changeroom-bathroom", "hall:S")
    return s


# id: names, sheet, look, kind for the map, turns (its door looks to the main way), place on the sheet of the camp
HOUSES = {
    "barracks": (("Спальний корпус", "Barracks"), _barracks, "siding", "home", 3, (17, 8)),
    "aid": (("Медпункт", "First-aid post"), _aid, "commercial", "services", 3, (19, 38)),
    "staff": (("Штаб і склад", "Staff office and stores"), _staff, "industrial", "office", 1, (41, 8)),
    "wash": (("Душова", "Showers"), _wash, "commercial", "services", 1, (41, 25)),
}


@lru_cache(maxsize=32)
def _built(part: str, turns: int, seed: int) -> tuple[dict, tuple, tuple]:
    """(plan, its size, its outer door: x, y, side) turned so."""
    names, sheet, style, *_ = HOUSES[part]
    plan = planparts.turned(plangen.finish(sheet().plan(names[0], style, "flat"), seed, True, {}), turns)
    plan = plans.clean(plan)
    x, y, w, h = planstore.bounds(plan)
    grid = plan["levels"]["0"]
    at = lambda a, b: 0 <= b < len(grid) and 0 <= a < len(grid[0]) and grid[b][a]  # noqa: E731
    for k, e in plan["edges"].items():
        z, a, b, side = k.split(",")
        a, b = int(a), int(b)
        if z == "0" and e["kind"] == "door":
            i, j = (a, b - 1) if side == "N" else (a - 1, b)
            if bool(at(a, b)) != bool(at(i, j)):
                inside = at(a, b)
                return plan, (w, h), (a - x, b - y, side.lower()) if inside else (i - x, j - y, {"N": "s", "W": "e"}[side])
    raise AssertionError(f"{part}: no way in")


def _sheet(turns: int) -> tuple[int, int]:
    return (W, H) if turns % 2 == 0 else (H, W)


def _turn(turns: int, x: int, y: int, w: int, h: int) -> tuple[int, int, int, int]:
    """A rectangle of the camp's sheet after so many quarters clockwise."""
    a, b = W, H
    for _ in range(turns):
        x, y, w, h, a, b = b - y - h, x, h, w, b, a
    return x, y, w, h


def _strip(q: tuple, surface: str, **more) -> dict:
    """A rectangle of ground as a road."""
    x, y, w, h = q
    ends = [[x + w // 2, y], [x + w // 2, y + h - 1]] if h >= w else [[x, y + h // 2], [x + w - 1, y + h // 2]]
    return {"kind": "road", "surface": surface, "width": min(w, h), "points": ends, **more}


def layout(turns: int, m: dict) -> dict:
    """The camp on its own sheet: {size, houses [{part, turns, box}], lines, decor}."""
    rnd = random.Random(f"{m['seed']}/camp")
    out = {"turns": turns, "size": _sheet(turns), "houses": [], "lines": [], "decor": []}
    way = lambda *q, **k: out["lines"].append(_strip(_turn(turns, *q), "gravel", **k))  # noqa: E731
    way(*WAY, lamps=12)
    way(38, 40, 24, 2)
    way(60, 8, 2, 32)
    way(10, 36, 24, 2)
    way(10, 8, 2, 48)
    for part, (*_, own, (x, y)) in HOUSES.items():
        t = (own + turns) % 4
        _, (w, h), (dx, dy, side) = _built(part, t, m["seed"])
        size = (w, h) if turns % 2 == 0 else (h, w)
        X, Y, *_ = _turn(turns, x, y, *size)
        out["houses"].append({"part": part, "turns": t, "box": [X, Y, w, h], "side": side})
        a, b = X + dx, Y + dy
        wx, wy, ww, wh = _turn(turns, *WAY)
        if side in "ns":
            q = (a, wy + wh, 1, b - wy - wh) if side == "n" else (a, b + 1, 1, wy - b - 1)
        else:
            q = (wx + ww, b, a - wx - ww, 1) if side == "w" else (a + 1, b, wx - a - 1, 1)
        if min(q[2:]) > 0 and max(q[2:]) > 1:
            out["lines"].append(_strip(q, "gravel"))
    spots = [(x, y) for x in (57, 63) for y in (10, 16, 22, 28, 34)] + [(x, y) for x in (6, 13) for y in (10, 16, 22, 28, 46, 52)]
    for x, y in spots:
        if rnd.random() < .12:  # a place where nobody has pitched a tent, or it has been taken down
            continue
        X, Y, w, h = _turn(turns, x, y, 2, 1)
        k = int(h > w)
        out["decor"].append({"tile": TENT[k], "x": X, "y": Y})
        if rnd.random() < .4:
            X, Y, *_ = _turn(turns, x, y + 2, 2, 1)
            out["decor"].append({"tile": rnd.choice(BAGS[k]), "x": X, "y": Y})
    for y in (12, 19, 28):
        X, Y, *_ = _turn(turns, 54, y, 2, 2)
        out["decor"].append({"tile": TABLE, "x": X, "y": Y})
    if m["drives"]:
        x, y, w, h = _turn(turns, 38, 43, 5, 12)
        out["lines"].append({"kind": "parking", "surface": "gravel", "dir": "NESW"[(3 + turns) % 4], "color": "white", "zone": True, "points": [[x, y], [x + w - 1, y + h - 1]]})
    if m["trees"]:
        for x, y in ((3, 3), (14, 4), (28, 4), (47, 4), (67, 4), (3, 56), (30, 56), (48, 57), (56, 50), (62, 55), (67, 47), (67, 56)):
            if rnd.random() < .75:
                X, Y, *_ = _turn(turns, x, y, 1, 1)
                out["decor"].append({"tile": rnd.choice(ground.TREES), "x": X, "y": Y})
    if m["fences"]:
        ends = [_turn(turns, x, y, 0, 0)[:2] for x, y in ((34, H - 1), (1, H - 1), (1, 1), (W - 1, 1), (W - 1, H - 1), (38, H - 1))]
        out["lines"].append({"kind": "fence", "style": "chain_high", "points": [list(q) for q in ends]})
    return out


def _gate(street: list, w: int, h: int) -> int:
    """Turns that bring the gateway to the side of the area with the most street near it."""
    k = [0, 0, 0, 0]  # south, west, north, east: the order of the turns
    for y in range(h):
        for x in range(w):
            if street[y][x]:
                k[min(((h - y, 0), (x, 1), (y, 2), (w - x, 3)))[1]] += 1
    return k.index(max(k))


def plan(m: dict, rect: list[int], street: list, busy: list, out: dict) -> dict:
    """rect, street and busy: the area with NEAR more squares on every side, where a street beside the area may lie."""
    x0, y0, w, h = rect
    best = None
    first = _gate(street, w, h)
    taken = busy
    busy = [bytearray(a | b for a, b in zip(busy[r], street[r])) for r in range(h)]
    total = [[0] * (w + 1)]  # how much is taken above and to the left, so that any rectangle is counted at once
    for y in range(h):
        row, s = [0], 0
        for x in range(w):
            s += busy[y][x]
            row.append(total[-1][x + 1] + s)
        total.append(row)
    for turns in dict.fromkeys((first, (first + 1) % 4, (first + 3) % 4, (first + 2) % 4)):
        q = layout(turns, m)
        cw, ch = q["size"]
        for dy in range(NEAR, h - NEAR - ch + 1, 2):
            for dx in range(NEAR, w - NEAR - cw + 1, 2):
                if total[dy + ch][dx + cw] - total[dy][dx + cw] - total[dy + ch][dx] + total[dy][dx]:
                    continue
                if any(_cut(b[i] + (dx + x0, dy + y0)[i], b[i + 2]) for b in (t["box"] for t in q["houses"]) for i in (0, 1)):
                    continue
                far = 3 * abs((h - ch - dy, dx, dy, w - cw - dx)[turns] - NEAR - m["setback"]) + abs(dx * 2 + cw - w) + abs(dy * 2 + ch - h)  # by the street, else in the middle
                if best is None or far < best[0]:
                    best = (far, dx + x0, dy + y0, q)
        if best:
            break
    if not best:
        out["warnings"].append(f"Для табору потрібне вільне місце {W}×{H} квадратів у межах однієї клітинки карти. Візьміть більшу або вільнішу ділянку")
        return out
    _, X, Y, q = best
    for t in q["houses"]:
        names, _, _, kind, *_ = HOUSES[t["part"]]
        b = [t["box"][0] + X, t["box"][1] + Y, *t["box"][2:]]
        rooms = len({v for row in _built(t["part"], t["turns"], m["seed"])[0]["levels"]["0"] for v in row if v})
        out["houses"].append({"part": t["part"], "turns": t["turns"], "src": b[:2], "bbox": b, "side": t["side"], "type": kind, "floors": 1, "rooms": rooms,
                              "title": names[0], "title_en": names[1]})
    q["lines"] += _to_street(q["turns"], X - x0, Y - y0, street, taken)
    out["lines"] = [{**v, "points": [[a + X, b + Y] for a, b in v["points"]]} for v in q["lines"]]
    out["decor"] = [{**v, "x": v["x"] + X, "y": v["y"] + Y} for v in q["decor"]]
    out["lots"] = [[X, Y, *q["size"]]]
    return out


def _to_street(turns: int, dx: int, dy: int, street: list, busy: list) -> list[dict]:
    """The way from the gateway straight to the street, when there is one in front and nothing stands between them."""
    x, y, w, h = _turn(turns, *WAY)
    i, j = ((0, 1), (-1, 0), (0, -1), (1, 0))[turns]
    x, y = (x + w - 1 if i > 0 else x), (y + h - 1 if j > 0 else y)  # the outer end of the main way
    n = 0
    while True:
        row = [(x + dx + i * (n + 1) + (k if j else 0), y + dy + j * (n + 1) + (k if i else 0)) for k in range(4)]
        if any(not (0 <= b < len(street) and 0 <= a < len(street[0])) for a, b in row):
            return []
        if any(street[b][a] for a, b in row):
            break
        if any(busy[b][a] for a, b in row):
            return []
        n += 1
    if not n:
        return []
    q = (x, y + 1, 4, n) if j > 0 else (x, y - n, 4, n) if j < 0 else (x + 1, y, n, 4) if i > 0 else (x - n, y, n, 4)
    ends = [[q[0] + 2, q[1]], [q[0] + 2, q[1] + n - 1]] if j else [[q[0], q[1] + 2], [q[0] + n - 1, q[1] + 2]]
    if n == 1:  # a line has two ends
        ends = [[a - i, b - j] for a, b in ends[:1]] + ends[1:]
    return [{"kind": "road", "surface": "gravel", "width": 4, "points": ends}]


def _cut(at: int, size: int) -> bool:
    return (at - MARGIN) // C != (at + size + MARGIN - 1) // C


def draw(p: dict, d: dict) -> None:
    """The buildings of the camp become buildings of the project, so that each can be opened and changed."""
    for q in d["houses"]:
        r, b = planstore.add(p, _built(q["part"], q["turns"], d["rules"]["seed"])[0])
        q.update(source=planstore.source(r), type=b["type"], rooms=r["rooms"])
