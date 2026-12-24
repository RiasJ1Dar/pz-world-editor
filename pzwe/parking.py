"""What drivers need in a town made after a real one: petrol pumps in front of every petrol station and places for cars in the yards of
blocks, by shops, farms and some of the houses. OpenStreetMap has the big car parks only (realmap._stalls)."""
from __future__ import annotations

import math
import random

from . import decor, ground, roads

PUMPS = ("location_shop_fossoil_01_", "location_shop_gas2go_01_")
ALONG_X, ALONG_Y = 14, 12  # the pump of a row along x, along y
FORECOURT = (13, 8)
TO_STREET = 30  # squares; further from a street nobody parks
FREE = (0, 4)  # of the squares of `taken`: nothing or a path
OUT = {"n": (0, -1), "s": (0, 1), "w": (-1, 0), "e": (1, 0)}


def way(taken: list, x: int, y: int, w: int, h: int, broad: int, skip: str = "") -> tuple[int, tuple] | None:
    """The shortest straight way from this rectangle to a street: (squares, rectangle of the way); None: something stands between."""
    n, best = len(taken), None
    for side, (i, j) in OUT.items():
        if side == skip:
            continue
        b = min(broad, w if j else h)
        u = (x + (w - b) // 2) if j else (y + (h - b) // 2)
        for k in range(TO_STREET):
            if best and k >= best[0]:
                break
            v = (y + h + k if j > 0 else y - 1 - k) if j else (x + w + k if i > 0 else x - 1 - k)
            if not (0 <= v < n and 0 <= u and u + b <= n):
                break
            row = taken[v][u:u + b] if j else bytes(taken[q][v] for q in range(u, u + b))
            if 1 in row:
                a = v + 1 if (j or i) < 0 else v - k
                best = (k, (u, a, b, k) if j else (a, u, k, b))
                break
            if any(q not in FREE for q in row):
                break
    return best


def beside(box: tuple, long: int, deep: int, gap: int, broad: int, taken: list) -> tuple | None:
    """A free place long x deep along a wall of a building, the one with the shortest way to a street: (x, y, w, h, its way there, the side)."""
    n, (bx, by, bw, bh), best = len(taken), box, None
    for side in OUT:
        flat = side in "ns"
        w, h = (long, deep) if flat else (deep, long)
        room = (bw if flat else bh) - long
        far = range(-gap - long, room + gap + long + 1, 3) if gap > 1 else ()
        for off in sorted({0, room // 2, room, -2, room + 2, *far}):
            x = bx + off if flat else bx - gap - w if side == "w" else bx + bw + gap
            y = by + off if not flat else by - gap - h if side == "n" else by + bh + gap
            if x < 2 or y < 2 or x + w > n - 2 or y + h > n - 2 or any(any(taken[j][x:x + w]) for j in range(y, y + h)):
                continue
            got = way(taken, x, y, w, h, broad, {"n": "s", "s": "n", "w": "e", "e": "w"}[side])
            if got and (best is None or got[0] < best[0]):
                best = (got[0], (x, y, w, h, got[1], side))
    return best and best[1]


def _pave(pen, taken: list, rect: tuple, surface: str, mark: int) -> None:
    x, y, w, h = rect
    if w > 0 and h > 0:
        pen.rectangle([x, y, x + w - 1, y + h - 1], fill=ground.KINDS[surface][0])
        for j in range(y, y + h):
            taken[j][x:x + w] = bytes([mark]) * w


def pumps(out: dict, stations: list, pen, taken: list, x0: int, y0: int, rnd: random.Random) -> int:
    """stations: boxes of the petrol stations on the sheet. Two pumps on a forecourt with a way to the street for each."""
    count = 0
    for box in stations:  # it must have pumps: without them the cars of the town cannot be driven far
        got = next((q for gap in (1, 3, 6, 10, 15) for long, deep in (FORECOURT, (9, 7), (7, 5)) if (q := beside(box, long, deep, gap, min(6, deep), taken))), None)
        if not got:
            continue
        x, y, w, h, road, _ = got
        _pave(pen, taken, (x, y, w, h), "asphalt_light", 2)
        _pave(pen, taken, road, "asphalt_light", 4)
        brand = rnd.choice(PUMPS)
        for k in (1, 3):
            a, b = (x + w * k // 4, y + h // 2) if w >= h else (x + w // 2, y + h * k // 4)
            out["decor"].append({**decor.make(f"{brand}{ALONG_X if w >= h else ALONG_Y}", a + x0, b + y0), "group": "map"})
        count += 1
    return count


def places(out: dict, flats, pen, taken: list, scale: float, most: int, x0: int, y0: int, rnd: random.Random) -> int:
    """Places for cars by the buildings that have none near; flats(house): is it a block of flats. How many cars fit."""
    near = {(q["points"][0][0] // 48, q["points"][0][1] // 48) for q in out["lines"] if q["kind"] == "parking"}
    count = rows = 0
    for h in out["houses"]:
        if rows >= most:
            break
        x, y, w, d = h["bbox"]
        kind, big = "flats" if flats(h) else h["type"], w * d * scale * scale
        if kind == "flats":
            want, share, look, paint = max(2, min(8, max(w, d) // 6)), .8, "asphalt_light", "white"
        elif kind in ("home", "farm"):
            want, share, look, paint = 1, .5 if kind == "farm" else .2, "gravel", ""
        elif kind in ("shed", "outbuilding", "boxes") or big < 80:
            continue
        else:
            want, share, look, paint = max(2, min(8, int(math.sqrt(big) // 5))), .5, "asphalt_old" if kind == "industry" else "asphalt_light", "white"
        guard = next((v for v in ("police", "fire") if v in (h.get("need") or "").split("+")), "")
        cell = x // 48, y // 48
        if rnd.random() >= share and not guard or want > 1 and not guard and any((cell[0] + a, cell[1] + b) in near for a in (-1, 0, 1) for b in (-1, 0, 1)):
            continue
        got = next((q for k in dict.fromkeys((want, max(1, want // 2))) if (q := beside((x - x0, y - y0, w, d), 3 * k, 5, 1, 3 if want == 1 else 4, taken))), None)
        if not got:
            continue
        a, b, i, j, road, side = got
        _pave(pen, taken, (a, b, i, j), look, 2)
        _pave(pen, taken, road, look, 4)
        cars = guard if guard else {"rich": "good", "poor": "bad"}.get(h.get("wealth"), "parkingstall") if kind in ("flats", "home") else "farm" if kind == "farm" else "parkingstall"
        out["lines"].append(roads.make({"kind": "parking", "surface": look, "dir": "N" if side in "ns" else "W", "color": paint, "cars": cars, "group": "map",
                                        "points": [[a + x0, b + y0], [a + i - 1 + x0, b + j - 1 + y0]]}))
        count += max(i, j) // 3 if want > 1 else 1
        rows += 1
        if want > 1:
            near.add(cell)
    return count
