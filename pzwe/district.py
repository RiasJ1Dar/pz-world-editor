"""Districts: the game's own houses put along the streets of an area, each with its front door to the street, a path to it,
a driveway to the garage, a fence round the yard and a tree or two.

plan(p, rect, ...) only looks and answers what would be put where; put(p, ...) writes the same into the project: houses into
"moved", paths, driveways and fences into "lines", trees into "decor", all with group = "district-<n>", and the district
itself into "districts" with the numbers it was made from, so that it can be made again or taken away as a whole.
The same numbers over the same map give the same district.
"""
from __future__ import annotations

import json
import random
from functools import lru_cache

from . import basecell, ground, houses, lotsrc, placement, plans, roads, tileprops
from .config import GAME_MAPS

C = lotsrc.CELL
AREA_MAX, HOUSES_MAX = 2048, 4000
MARGIN, CLEAR = 3, 2  # squares round a house taken along with it (porch, steps, eaves), and cleared of trees beyond
HOME = ("Будинок",)
FLATS = ("Багатоквартирний будинок", "Будинок на дві сім'ї")
_DULL = ("Підсобка", "Порожня будівля", "Занедбана будівля", "Лісовоз", "Армійський намет", "Пост охорони", "Бокс складу", "Гараж", "Будова", "Вбиральня")
# id: names, [(weight, types, kinds or None, ground area from, to)], squares between lots, back yard
USES = {
    "homes": (("Житлові будинки", "Homes"), [(1, ("home",), HOME, 45, 320)], 3, 7),
    "flats": (("Квартирні будинки", "Apartments"), [(1, ("home",), FLATS, 60, 900)], 4, 3),
    "centre": (("Центр: крамниці, кафе, офіси", "Centre: shops, cafes, offices"),
               [(5, ("shop",), None, 50, 600), (3, ("food",), None, 50, 500), (2, ("office",), None, 60, 600), (1, ("services",), None, 60, 700)], 2, 1),
    "mixed": (("Житло й крамниці", "Homes and shops"), [(7, ("home",), HOME, 45, 320), (1, ("home",), FLATS, 60, 700), (2, ("shop", "food"), None, 50, 400)], 3, 5),
    "industry": (("Майстерні й склади", "Workshops and warehouses"), [(1, ("industry",), None, 60, 1200)], 6, 4),
    "farms": (("Село й ферми", "Village and farms"), [(3, ("home",), HOME, 45, 200), (2, ("farm",), ("Хлів", "Ферма"), 30, 500)], 9, 10),
    "camp": (("Аварійний табір", "Emergency camp"), [], 0, 0),  # one camp of its own buildings: camp.py
}
YARD = {"homes", "mixed", "farms"}  # with a fence and trees
FENCE_STYLES = ("picket", "wood_low", "wood_high", "boards", "chain_low")
DEFAULTS = {"use": "homes", "density": 80, "setback": 5, "floors": [1, 3], "fences": True, "drives": True, "trees": True, "seed": 1}
OUT = {"n": (0, -1), "s": (0, 1), "w": (-1, 0), "e": (1, 0)}


def catalog() -> dict:
    return {"uses": [{"id": k, "uk": v[0][0], "en": v[0][1]} for k, v in USES.items()], "defaults": DEFAULTS, "area_max": AREA_MAX}


# ---------------------------------------------------------------- which way the houses of the game look

def _store():
    f = GAME_MAPS / basecell.MAP
    return houses.CACHE_DIR / f"fronts_{int((f / 'map.info').stat().st_mtime)}_{int(f.stat().st_mtime)}_v2.json"


@lru_cache(maxsize=1)
def _known() -> dict:
    try:
        return json.loads(_store().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _keep() -> None:
    f = _store()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(_known(), separators=(",", ":")), encoding="utf-8")


@lru_cache(maxsize=None)
def _made(tile: str) -> bool:
    """Something people built, not ground, plants, litter or marks on the ground."""
    return ground.ground_of(tile) is None and not tile.startswith(("blends_", "vegetation_", "e_", "f_", "d_", "jumbo_tree", "street_", "trash_", "floors_overlay", "overlay_"))


def made(tiles: list[str]) -> list[str]:
    """What of a square beside a house belongs to the house. A fence does when it stands on a porch, not on the grass."""
    out = [t for t in tiles if _made(t)]
    if out and not tileprops.is_floor(out[0]):
        out = [t for t in out if not t.startswith(("fencing_", "fixtures_doors_fences"))]
    return out


def fronts(cx: int, cy: int) -> dict[str, dict]:
    """Every whole house of a cell of the game that can stand on another street, by "x,y" of its corner in houses.scan():
    {src, box, side: where the front door looks, door: [along, squares of porch], garage: [from, to] along or None,
    beside: another building stands so close that parts of it would come along}."""
    k = f"{cx}_{cy}"
    if k not in _known():
        _known()[k] = _fronts(cx, cy)
    return _known()[k]


def _fronts(cx: int, cy: int) -> dict[str, dict]:
    from .house_copy import _get
    data = placement._cell(cx, cy, basecell.MAP)
    out: dict = {}
    if not data:
        return out
    h, pk = data
    for ids in h.buildings:
        rooms = [h.rooms[i] for i in ids]
        base = [r for q in rooms if q.level == 0 and q.name != "emptyoutside" for r in q.rects]
        if not base or min(q.level for q in rooms) < 0:
            continue
        rs = [r for q in rooms for r in q.rects]
        x0, y0, x1, y1 = min(r[0] for r in rs), min(r[1] for r in rs), max(r[0] + r[2] for r in rs), max(r[1] + r[3] for r in rs)
        if min(x0, y0) < MARGIN + 1 or max(x1, y1) > C - MARGIN - 1:
            continue
        mine = set(ids)
        beside = any(a < x1 + MARGIN + 1 and a + w > x0 - MARGIN and b < y1 + MARGIN + 1 and b + d > y0 - MARGIN
                     for i, q in enumerate(h.rooms) if i not in mine and q.name != "emptyoutside" for a, b, w, d in q.rects)
        inside = {(x, y) for a, b, w, d in base for x in range(a, a + w) for y in range(b, b + d)}
        doors, garage = [], {}
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                e = _get(pk, x, y, 0)
                for t in e[1] if e else ():
                    if t.startswith("fixtures_doors_fences"):
                        continue
                    q = tileprops.props(t)
                    for key, i, j, near, far in (("doorN", 0, -1, "n", "s"), ("doorW", -1, 0, "w", "e")):
                        if key not in q or ((x, y) in inside) == ((x + i, y + j) in inside):
                            continue
                        side, sq = (near, (x + i, y + j)) if (x, y) in inside else (far, (x, y))
                        if "GarageDoor" in q:
                            garage.setdefault(side, []).append(sq)
                        else:
                            doors.append((side, sq))
        best = None
        for side, (x, y) in doors:
            i, j = OUT[side]
            porch = street = None
            for n in range(40):
                X, Y = x + i * n, y + j * n
                e = _get(pk, X, Y, 0) if 0 <= X < C and 0 <= Y < C else None
                if not e or not e[1]:
                    break
                if porch is None and not made(e[1]):
                    porch = n
                if ground._asphalt(e[1][0]):
                    street = n
                    break
            wall = {"n": y - y0 + 1, "s": y1 - y, "w": x - x0 + 1, "e": x1 - x}[side]  # squares from the door to the edge of the box
            if porch is None or porch - wall > MARGIN:
                continue
            rank = (street is None, street or 0, wall)
            if best is None or rank < best[0]:
                best = (rank, side, x, y, porch - wall)
        if not best or best[0][0] and len({s for s, _ in doors}) > 1:
            continue
        _, side, x, y, porch = best
        g = garage.get(side)
        along = 1 if side in "ew" else 0
        g = [min(s[along] for s in g) - (x0, y0)[along], max(s[along] for s in g) - (x0, y0)[along]] if g else None
        corner = f"{cx * C + min(r[0] for r in base)},{cy * C + min(r[1] for r in base)}"
        out[corner] = {"src": [cx * C + base[0][0], cy * C + base[0][1]], "box": [cx * C + x0, cy * C + y0, x1 - x0, y1 - y0], "side": side,
                       "door": [(x, y)[along] - (x0, y0)[along], max(0, porch)], "garage": g if g and g[1] - g[0] < 9 else None, "beside": beside}
    return out


def _pool(parts: list, floors: list[int], rnd: random.Random, want: int = 9, suits=None) -> dict[str, list[dict]]:
    """Houses to choose from by the side they look to: a few neighbourhoods of the game, so that they suit one another."""
    out: dict[str, list] = {s: [] for s in OUT}
    fresh = len(_known())
    for weight, types, kinds, small, big in parts:
        by_cell: dict = {}
        for d in houses.kept():
            if (suits(d) if suits else d["type"] in types and (d["kind"] in kinds if kinds else d["kind"] not in _DULL)) and small <= d["area"] <= big \
                    and floors[0] <= d["floors"] <= floors[1] and not d["basement"] and max(d["w"], d["h"]) <= 60:
                for x, y in d["places"]:
                    by_cell.setdefault((x // C, y // C), []).append((x, y, d))
        cells = sorted(by_cell)
        rnd.shuffle(cells)
        have: dict[str, list] = {s: [] for s in OUT}
        close: dict[str, list] = {s: [] for s in OUT}  # with a neighbour at the wall: only when there is nothing better
        seen = set()
        for n, c in enumerate(cells):
            if n >= 60 or n >= 4 and min(len(v) for v in have.values()) >= want:
                break
            rows = by_cell[c]
            rnd.shuffle(rows)
            took: dict = {}
            for x, y, d in rows:
                f = fronts(*c).get(f"{x},{y}")
                if f and (d["id"], f["side"]) not in seen and (f["beside"] or took.get(f["side"], 0) < 5):
                    if not f["beside"]:
                        seen.add((d["id"], f["side"]))
                        took[f["side"]] = took.get(f["side"], 0) + 1
                    elif len(close[f["side"]]) >= want:
                        continue
                    (close if f["beside"] else have)[f["side"]].append({**f, "weight": weight, "part": types[0], "type": d["type"], "floors": d["floors"], "title": d["title"],
                                            "title_en": d["title_en"], "kind": d["kind"], "rooms": sum(d["rooms"].values()), "area": d["area"], "used": 0})
        for s in OUT:
            out[s] += have[s] or ([] if any(have.values()) else close[s])
    if len(_known()) != fresh:
        _keep()
    return out


# ---------------------------------------------------------------- the area

def rules(use="homes", density=80, setback=5, floors=None, fences=True, drives=True, trees=True, seed=1) -> dict:
    lo, hi = (int(v) for v in (floors or DEFAULTS["floors"]))
    if use not in USES:
        raise ValueError("Невідомий вид району")
    if not 5 <= int(density) <= 100:
        raise ValueError("Щільність: від 5 до 100")
    if not 2 <= int(setback) <= 20:
        raise ValueError("Відстань від дороги: від 2 до 20")
    if not 1 <= lo <= hi <= plans.MAX_Z:
        raise ValueError(f"Поверхи: від 1 до {plans.MAX_Z}, найменше не більше за найбільше")
    return {"use": use, "density": int(density), "setback": int(setback), "floors": [lo, hi], "fences": bool(fences), "drives": bool(drives),
            "trees": bool(trees), "seed": int(seed)}


@lru_cache(maxsize=None)
def _stands(tile: str) -> bool:
    """A tile no house may stand on: a wall, furniture, a fence, water; plants give way."""
    if tile.startswith(("vegetation_", "e_", "f_", "d_", "jumbo_tree", "blends_natural_01", "blends_street", "blends_grass", "street_")):
        return False
    return tileprops.is_water(tile) or not tileprops.is_floor(tile)


def _area(p: dict, x0: int, y0: int, w: int, h: int, free: list) -> tuple[list[bytearray], list[bytearray]]:
    """(streets, what is taken) of the area, row by row. free: rectangles to look at as if nothing stood there."""
    world = basecell.world(p)
    street, busy = [bytearray(w) for _ in range(h)], [bytearray(w) for _ in range(h)]
    for cx in range(x0 // C, (x0 + w - 1) // C + 1):
        for cy in range(y0 // C, (y0 + h - 1) // C + 1):
            data = placement._cell(cx, cy, world, p.get("mod_id"))
            xs, ys = range(max(x0, cx * C), min(x0 + w, cx * C + C)), range(max(y0, cy * C), min(y0 + h, cy * C + C))
            if not data:
                for y in ys:
                    for x in xs:
                        busy[y - y0][x - x0] = 1
                continue
            _, pk = data
            low, game = -pk.min_level * 64, roads._game(cx, cy, world) or bytes(C * C)
            for y in ys:
                for x in xs:
                    lx, ly = x - cx * C, y - cy * C
                    v = pk.chunks[lx // 8 * 32 + ly // 8].get(low + lx % 8 * 8 + ly % 8)
                    if not v or not v[1] or v[0] >= 0 or any(_stands(t) for t in v[1]):
                        busy[y - y0][x - x0] = 1
                    if game[ly * C + lx] & 5 == 1:
                        street[y - y0][x - x0] = 1
    for a, b, i, j in free:
        for y in range(max(y0, b), min(y0 + h, b + j)):
            for x in range(max(x0, a), min(x0 + w, a + i)):
                busy[y - y0][x - x0] = 0
    main = [q for q in p.get("lines", []) if q["kind"] == "road" and q["width"] >= 4 and not q["level"] and q["surface"] != ground.WATER
            and not str(q.get("group", "")).startswith("district-")]
    for x, y in roads.plan({"lines": main})["road"] if main else ():
        if x0 <= x < x0 + w and y0 <= y < y0 + h:
            street[y - y0][x - x0] = 1
    points = [(q["x"], q["y"]) for k in ("spawn_points", "stashes", "vehicles", "placements") for q in p.get(k, []) if "x" in q]
    for x, y in points + ([(p["spawn"]["x"], p["spawn"]["y"])] if p.get("spawn") else []):
        for Y in range(max(y0, y - 3), min(y0 + h, y + 4)):
            for X in range(max(x0, x - 3), min(x0 + w, x + 4)):
                busy[Y - y0][X - x0] = 1
    return street, busy


def _sides(street: list[bytearray], w: int, h: int) -> list[tuple[str, int, int, int]]:
    """Straight sides of the streets where houses may stand: (where the houses look, row or column of the street, from, to)."""
    out = []
    at = lambda x, y: street[y][x] if 0 <= x < w and 0 <= y < h else 1  # noqa: E731  beyond the area nothing is put
    for side, (i, j) in OUT.items():
        rows, cols = (h, w) if j else (w, h)
        for r in range(rows):
            start = None
            for c in range(cols + 1):
                x, y = (c, r) if j else (r, c)
                edge = c < cols and street[y][x] and not at(x - i, y - j)
                if edge and start is None:
                    start = c
                elif not edge and start is not None:
                    if c - start >= 8:
                        out.append((side, r, start, c))
                    start = None
    return sorted(out, key=lambda q: (q[2] - q[3], q))


def _rect(side: str, edge: int, u0: int, u1: int, v0: int, v1: int) -> tuple[int, int, int, int]:
    """Squares u0…u1 along the street, v0…v1 away from it (0 = the first square beside it) -> x0, y0, x1, y1."""
    if side == "s":
        return u0, edge - v1, u1, edge - v0
    if side == "n":
        return u0, edge + 1 + v0, u1, edge + 1 + v1
    if side == "e":
        return edge - v1, u0, edge - v0, u1
    return edge + 1 + v0, u0, edge + 1 + v1, u1


def plan(p: dict, rect: list[int], replace: str | None = None, **kw) -> dict:
    """What would stand in the area; writes nothing: {houses, lines, decor, lots, rules, warnings, streets}."""
    from . import camp
    m = rules(**kw)
    x0, y0, w, h = (int(v) for v in rect)
    if w < 20 or h < 20 or w > AREA_MAX or h > AREA_MAX:
        raise ValueError(f"Ділянка району: від 20 до {AREA_MAX} квадратів у кожен бік")
    old = next((d for d in p.get("districts", []) if d["id"] == replace), None)
    if old and old.get("real"):
        raise ValueError("Це будинки справжнього місця: їх можна лише прибрати")
    if replace and not old:
        raise ValueError("Немає такого району в проєкті")
    k = camp.NEAR if m["use"] == "camp" else 0
    street, busy = _area(p, x0 - k, y0 - k, w + 2 * k, h + 2 * k, old["lots"] if old else [])
    rnd = random.Random(f"{m['seed']}/{m['use']}")
    sides = _sides(street, w, h) if m["use"] != "camp" else []
    out = {"houses": [], "lines": [], "decor": [], "lots": [], "rules": m, "rect": [x0, y0, w, h], "warnings": [], "streets": len(sides)}
    if m["use"] == "camp":
        return camp.plan(m, [x0 - k, y0 - k, w + 2 * k, h + 2 * k], street, busy, out)
    if not sides:
        out["warnings"].append("На ділянці немає доріг: спершу намалюйте дорогу, а будинки стануть уздовж неї")
        return out
    pool = _pool(USES[m["use"]][1], m["floors"], rnd)
    if not any(pool.values()):
        out["warnings"].append("У грі немає таких будівель із такою кількістю поверхів")
        return out
    gap, yard = USES[m["use"]][2:]
    gap += (100 - m["density"]) // 20
    for r in range(h):  # nothing on the streets themselves
        busy[r] = bytearray(a | b for a, b in zip(busy[r], street[r]))
    for side, edge, a, b in sides:
        last: list = []
        u, shared = a, None  # shared: (where the lot before ended, how deep its fence goes)
        while u < b and len(out["houses"]) < HOUSES_MAX:
            if rnd.random() * 100 >= m["density"]:
                u, shared = u + 12, None
                continue
            lot = _lot(m, pool[side], last, rnd, side, edge, u, b, gap, yard, x0, y0, w, h, busy)
            if not lot:
                u, shared = u + 2, None
                continue
            last.append(lot["q"])
            _finish(out, lot, m, rnd, side, edge, shared, x0, y0)
            shared = (lot["u1"], lot["back"]) if lot["fence"] else None
            u = lot["u1"]
    if not out["houses"]:
        out["warnings"].append("Жоден будинок не вмістився: дорогам бракує вільного місця поруч")
    elif len(out["houses"]) >= HOUSES_MAX:
        out["warnings"].append(f"Поставлено найбільше для одного разу: {HOUSES_MAX}. Решту ділянки заповніть ще одним районом")
    return out


def _lot(m, pool, last, rnd, side, edge, u, end, gap, yard, x0, y0, w, h, busy) -> dict | None:
    """The next house along the street from u on, with its yard; None: nothing fits here."""
    twins = {(q["title"], *q["box"][2:]) for q in last[-3:]}  # no twins side by side
    left = sorted(pool, key=lambda q: q["used"] - rnd.random() ** (1 / q["weight"]) + 2 * ((q["title"], *q["box"][2:]) in twins))[:8]
    back = m["setback"] + rnd.randrange(3)
    for q in left:
        bw, bh = q["box"][2:]
        along, deep = (bw, bh) if side in "ns" else (bh, bw)
        pad = gap + rnd.randrange(2)
        u0, u1 = u, u + pad + along + gap
        if u1 > end + gap:
            continue
        s = max(back, q["door"][1] + 1)
        if q["garage"] and m["drives"]:
            s = max(s, 6)
        for behind in dict.fromkeys((yard, yard // 2, 1)):
            X0, Y0, X1, Y1 = _rect(side, edge, u0, u1, 0, s + deep + behind)
            if X0 < 0 or Y0 < 0 or X1 > w or Y1 > h or any(1 in busy[y][X0:X1] for y in range(Y0, Y1)):
                continue
            hx, hy, hx1, hy1 = (a + b for a, b in zip(_rect(side, edge, u0 + pad, u0 + pad + along, s, s + deep), (x0, y0, x0, y0)))
            k = MARGIN + CLEAR
            if (hx - k) // C != (hx1 + k - 1) // C or (hy - k) // C != (hy1 + k - 1) // C:
                continue  # a house lies in one cell of the map
            for y in range(Y0, Y1):
                busy[y][X0:X1] = b"\1" * (X1 - X0)
            q["used"] += 1
            return {"q": q, "u0": u0, "u1": u1, "at": u0 + pad, "s": s, "back": s + deep + behind, "along": along, "deep": deep,
                    "house": [hx, hy, hx1 - hx, hy1 - hy], "lot": [X0 + x0, Y0 + y0, X1 - X0, Y1 - Y0],
                    "fence": m["fences"] and m["use"] in YARD and behind >= 3 and q["type"] != "shop"}
    return None


def _finish(out: dict, t: dict, m: dict, rnd: random.Random, side: str, edge: int, shared, x0: int, y0: int) -> None:
    q, n = t["q"], len(out["houses"])

    def squares(u0, u1, v0, v1):  # a strip of ground as the ends of a line and its width
        a, b, c, d = _rect(side, edge, u0, u1, v0, v1)
        return a + x0, b + y0, c + x0, d + y0

    def road(u0, u1, v1, surface):
        a, b, c, d = squares(u0, u1, 0, v1)
        k = u1 - u0
        ends = [[a + k // 2, b], [a + k // 2, d - 1]] if side in "ns" else [[a, b + k // 2], [c - 1, b + k // 2]]
        return {"kind": "road", "surface": surface, "width": k, "points": ends}

    out["lots"].append(t["lot"])
    out["houses"].append({"src": q["src"], "from": q["box"][:2], "bbox": t["house"], "side": side, "type": q["type"], "floors": q["floors"], "rooms": q["rooms"],
                          "title": q["title"], "title_en": q["title_en"]})
    door, porch = q["door"]
    v = t["s"] - porch
    used = {t["at"] + door}
    if v >= 2:
        out["lines"].append(road(t["at"] + door, t["at"] + door + 1, v, "gravel"))
    if q["garage"] and m["drives"]:
        g0, g1 = t["at"] + q["garage"][0], t["at"] + q["garage"][1] + 1
        g1 = max(g1, g0 + 3)
        used |= set(range(g0, g1))
        a, b, c, d = squares(g0, g1, 0, t["s"])
        out["lines"].append({"kind": "parking", "surface": "asphalt_light", "dir": side.upper(), "color": "", "zone": True, "points": [[a, b], [c - 1, d - 1]]})
    if t["fence"]:
        style = rnd.choice(FENCE_STYLES)
        f, k = t["s"] + 1, t["back"]

        def corner(u, v):
            return {"s": [u + x0, edge - v + y0], "n": [u + x0, edge + 1 + v + y0], "e": [edge - v + x0, u + y0], "w": [edge + 1 + v + x0, u + y0]}[side]
        pts = [corner(t["u0"], k), corner(t["u1"], k), corner(t["u1"], f)]
        if not shared or shared[0] != t["u0"]:
            pts.insert(0, corner(t["u0"], f))
        elif shared[1] < k:
            pts.insert(0, corner(t["u0"], shared[1]))
        out["lines"].append({"kind": "fence", "style": style, "points": pts})
    if m["trees"] and m["use"] in YARD:
        spots = [(u, 1 + rnd.randrange(max(1, t["s"] - 3))) for u in (t["u0"] + 1, t["u1"] - 2)] + [(rnd.randrange(t["u0"] + 1, t["u1"] - 1), t["back"] - 2)]
        for u, v in spots:
            if rnd.random() < .45 and u not in used and u - 1 not in used and u + 1 not in used and not (t["s"] - 3 <= v <= t["s"] + t["deep"] + 1):
                a, b, *_ = squares(u, u + 1, v, v + 1)
                out["decor"].append({"tile": ground.TREES[(n + u) % len(ground.TREES)], "x": a, "y": b})


# ---------------------------------------------------------------- into the project

def put(p: dict, rect: list[int], replace: str | None = None, **kw) -> dict:
    """Write the district of these numbers into the project (house_copy.change_rules builds its cells)."""
    d = plan(p, rect, replace, **kw)
    if not d["houses"]:
        raise ValueError(d["warnings"][0])
    if replace:
        remove(p, replace)
    if d["rules"]["use"] == "camp":
        from . import camp
        camp.draw(p, d)
    return settle(p, d, replace)


def settle(p: dict, d: dict, replace: str | None = None, real: bool = False) -> dict:
    """Write the houses, lines and trees of a plan as one district. real: the houses of a real place (realmap.py)."""
    from . import decor
    n = 1 + max([int(q["id"].split("-")[1]) for q in p.get("districts", [])], default=0)
    name = replace or f"district-{n}"
    if len(p.get("lines", [])) + len(d["lines"]) > roads.LINES_MAX:
        raise ValueError(f"Забагато ліній у проєкті: найбільше {roads.LINES_MAX}")
    for q in d["houses"]:
        x, y, w, h = q["bbox"]
        own = q.get("source")  # a building of the project, drawn for this place
        p.setdefault("moved", []).append({"src": q["src"], "to": [x, y], "margin": 1 if own else MARGIN, "clear": 2 if own else CLEAR, "bbox": q["bbox"],
                                          "cell": [x // C, y // C], "type": q["type"], "floors": q["floors"], "rooms": q["rooms"], "lot": True, "group": name,
                                          **({"source": own} if own else {}), **({"wealth": q["wealth"]} if q.get("wealth") else {}), **({"blind": q["blind"]} if q.get("blind") else {})})
    p.setdefault("lines", []).extend(roads.make({**q, "group": name}) for q in d["lines"])
    if d["decor"]:
        p.setdefault("decor", []).extend({**decor.make(q["tile"], q["x"], q["y"]), "group": name} for q in d["decor"])
    _bare(p, name)
    rec = {"id": name, "rect": d["rect"], "rules": d["rules"], "houses": len(d["houses"]), "lots": d["lots"], **({"real": True} if real else {})}
    p["districts"] = sorted([*p.get("districts", []), rec], key=lambda q: int(q["id"].split("-")[1]))
    return {"id": name, "houses": len(d["houses"]), "lines": len(d["lines"]), "trees": len(d["decor"]), "warnings": d.get("warnings", [])}


def _bare(p: dict, name: str) -> None:
    """Take painted ground from under the houses and ways of a district, and a painted wood from round the houses."""
    if not p.get("ground"):
        return
    from . import house_copy
    wood, built, near = ground.KINDS[ground.FOREST][0], set(), set()
    for m in (q for q in p["moved"] if q.get("group") == name):
        if (m.get("source") or {}).get("plan"):
            from . import planstore
            pl = planstore.load(p["mod_id"], m["source"]["file"])
            b = planstore.bounds(pl)
            built |= {(x + m["to"][0] - b[0], y + m["to"][1] - b[1]) for x, y, z in plans.View(pl).at_ if z == 0}
            x, y, w, h = m["bbox"]
            near |= {(a, c) for a in range(x - 3, x + w + 3) for c in range(y - 3, y + h + 3)}
            continue
        cut = house_copy._cut(*m["src"], MARGIN, basecell.MAP)
        i, j = (m["to"][k] - cut["bbox"][k] for k in (0, 1))
        built |= {(x + i, y + j) for (z, x, y), (room, ts) in cut["squares"].items() if z == 0 and (room >= 0 or made(ts))}
        x, y, w, h = m["bbox"]
        k = MARGIN + CLEAR
        near |= {(a, b) for a in range(x - k, x + w + k) for b in range(y - k, y + h + k)}
    ground.bare(p, built, wet=True)
    ground.bare(p, near, only={wood})
    roads.clear_way(p, [q for q in p["lines"] if q.get("group") == name])


def remove(p: dict, name: str) -> dict:
    """Take a district away with all that came with it."""
    if not any(d["id"] == name for d in p.get("districts", [])):
        raise ValueError("Немає такого району в проєкті")
    n = {}
    own = {m["source"]["plan"] for m in p.get("moved", []) if m.get("group") == name and (m.get("source") or {}).get("plan")} if _camp(p, name) else set()
    for k in ("moved", "lines", "decor"):
        if p.get(k):
            keep = [q for q in p[k] if q.get("group") != name]
            n[k] = len(p[k]) - len(keep)
            p[k] = keep
    own -= {(m.get("source") or {}).get("plan") for m in p.get("moved", [])}
    if own:  # the buildings drawn for this camp and standing nowhere else
        p["plans"] = [q for q in p["plans"] if q["id"] not in own]
    p["districts"] = [d for d in p["districts"] if d["id"] != name]
    return {"id": name, "removed": n}


def _camp(p: dict, name: str | None) -> bool:
    return any(d["id"] == name and d["rules"].get("use") == "camp" for d in p.get("districts", []))


def drop(p: dict, index: int) -> None:
    """Take one house of a district away with its path, driveway, fence and trees."""
    m = p["moved"].pop(index)
    if _camp(p, m.get("group")):  # its ways and tents belong to the camp, not to one building
        plan = (m.get("source") or {}).get("plan")
        if plan and not any((q.get("source") or {}).get("plan") == plan for q in p["moved"]):
            p["plans"] = [q for q in p.get("plans", []) if q["id"] != plan]
        if not any(q.get("group") == m["group"] for q in p["moved"]):  # the last one: the camp is gone
            for k in ("lines", "decor"):
                if p.get(k):
                    p[k] = [q for q in p[k] if q.get("group") != m["group"]]
        return
    x, y = m["to"]
    d = next((q for q in p.get("districts", []) if q["id"] == m.get("group")), None)
    a, b, c, e = m["bbox"]
    near = [q for q in d["lots"] if q[0] <= x < q[0] + q[2] and q[1] <= y < q[1] + q[3]] if d else []  # a house in the corner of another lies in the lot of both
    lot = min(near, key=lambda q: (list(q) != [a - 1, b - 1, c + 2, e + 2], q[2] * q[3]), default=None)
    if not lot:
        return
    X, Y, w, h = lot
    d["lots"].remove(lot)
    inner = [q for q in d["lots"] if q[2] * q[3] < w * h and q[0] < X + w and X < q[0] + q[2] and q[1] < Y + h and Y < q[1] + q[3]]
    mine = lambda q, pts: q.get("group") == d["id"] and all(X <= a <= X + w and Y <= b <= Y + h for a, b in pts) \
        and not any(all(i <= a <= i + k and j <= b <= j + l_ for a, b in pts) for i, j, k, l_ in inner)  # noqa: E731
    p["lines"] = [q for q in p.get("lines", []) if not mine(q, q["points"])]
    p["decor"] = [q for q in p.get("decor", []) if not mine(q, [(q["x"], q["y"])])]


def tidy(p: dict) -> None:
    """A district without houses is no district any more."""
    left = {q.get("group") for q in p.get("moved", [])}
    p["districts"] = [{**d, "houses": sum(q.get("group") == d["id"] for q in p["moved"])} for d in p.get("districts", []) if d["id"] in left]
    for k in ("districts", "moved"):
        if not p.get(k):
            p.pop(k, None)
