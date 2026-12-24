"""What OpenStreetMap seldom tells of small places: which streets have no asphalt, and where the kitchen gardens behind the houses lie."""
from __future__ import annotations

import math
from collections import Counter, defaultdict

HARD = {"asphalt", "paved", "concrete", "paving_stones", "sett", "concrete:plates", "concrete:lanes", "chipseal", "cobblestone", "unhewn_cobblestone", "bricks"}
SMALL_WAYS = {"residential", "living_street", "unclassified"}
FAR, VOTES = 2000, 5  # metres; the nearest streets that are known
TOWN = 6000  # buildings within FAR: from here on an unknown street has asphalt, below it has none
BLOCKS = 60  # metres from a block of flats: there is asphalt


def surfaces(items: list[dict], put, scale: float, soft: dict, flats: set) -> dict:
    """{id of a street whose surface nobody has written: what it is made of, None for asphalt}. As its other parts, or as most of the nearest
    streets that are known; where none is, by the size of the place. Tried on the known streets of two regions of Ukraine (each hidden in turn):
    right in 89 and 84 of a hundred, while "always asphalt" is right in 29 and 39."""
    known, ask, homes, blocks, names, out = defaultdict(list), [], Counter(), defaultdict(list), defaultdict(list), {}
    for v in items:
        t = v["tags"]
        if t.get("building", "no") != "no":
            if v.get("rings"):
                x, y = (c * scale for c in put(v["rings"][0][0]))
                homes[int(x // 500), int(y // 500)] += 1
                if t["building"] in flats:
                    blocks[int(x // 100), int(y // 100)].append((x, y))
            continue
        kind = t.get("highway")
        if kind not in SMALL_WAYS and kind != "service" or not v.get("line"):
            continue
        pts = v["line"]
        x, y = (c * scale for c in put(pts[len(pts) // 2] if len(pts) > 2 else [(a + b) / 2 for a, b in zip(pts[0], pts[-1])]))
        s, grade = t.get("surface"), t.get("tracktype", "")
        what = soft[s] if s in soft else "" if s in HARD or not s and grade == "grade1" else "gravel" if not s and grade else None
        if what is None:
            if not s:
                ask.append((v["id"], x, y, t.get("name"), kind))
            continue
        if not s and what:
            out[v["id"]] = what
        if kind != "service":
            known[int(x // FAR), int(y // FAR)].append((x, y, what))
            if t.get("name"):
                names[t["name"]].append((x, y, what))
    for id_, x, y, name, kind in ask:
        near = [(d, q[2]) for q in names.get(name, ()) if (d := math.dist((x, y), q[:2])) < FAR] if name else []
        if not near:
            i, j = int(x // 100), int(y // 100)
            if any(math.dist((x, y), q) < BLOCKS for a in (-1, 0, 1) for b in (-1, 0, 1) for q in blocks.get((i + a, j + b), ())):
                out[id_] = None
                continue
            i, j = int(x // FAR), int(y // FAR)
            near = sorted((d, q[2]) for a in (-1, 0, 1) for b in (-1, 0, 1) for q in known.get((i + a, j + b), ()) if (d := math.dist((x, y), q[:2])) < FAR)[:VOTES]
            if len(near) < 2 or 2 * sum(bool(w) for _, w in near) == len(near):  # too few to tell: the place itself
                i, j, k = int(x // 500), int(y // 500), FAR // 500
                near.append((0, "" if sum(homes[a, b] for a in range(i - k, i + k + 1) for b in range(j - k, j + k + 1)) >= TOWN else "gravel"))
        bad = [w for _, w in near if w]
        out[id_] = Counter(bad).most_common(1)[0][0] if 2 * len(bad) > len(near) else None
    return out


LOOK = ("dirt", "dirt", "dirt", "dirt_grass", "dirt_grass", "grass_light", "grass")  # dug over, half grown, stubble, green
ROW = 7.5, 30  # metres: a row of garages is narrower and longer
AWAY = 5  # metres from a house where nothing is dug
YARD = 40  # and from a block, a shop or a factory
LEAST = 6  # squares, the smallest side of a bed


def boxes(homes: list, land: list, scale: float, use) -> list:
    """Garages nobody has named: on the land of garages, and rows longer than thirty metres that are narrower than any house
    (three of four of the named ones are garages) -> the homes [(outline, tags)]. use(tags): something is known of it."""
    out = []
    for ring, t in homes:
        if t["building"] == "yes" and t.get("building:levels", "1") in ("1", "0") and not use(t):
            pts = [(x * scale, y * scale) for x, y in ring]
            closed = [*pts, pts[0]]
            area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(closed, closed[1:]))) / 2
            half = sum(math.dist(a, b) for a, b in zip(closed, closed[1:])) / 2
            wide = half / 2 - math.sqrt(max(0, half * half / 4 - area))  # of the rectangle with this area and this way round
            mid = sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
            if wide < ROW[0] and half - wide >= ROW[1] or any(_in(mid, g) for rings in land for g in rings):
                t = {**t, "building": "garages" if area >= 40 else "garage"}
        out.append((ring, t))
    return out


def _in(p, ring) -> bool:
    x, y, on = p[0], p[1], False
    for (a, b), (c, d) in zip(ring, [*ring[1:], ring[0]]):
        if (b > y) != (d > y) and x < (c - a) * (y - b) / (d - b) + a:
            on = not on
    return on


def gardens(im, field, homes: list, others: list, inside, taken: list, step: int, scale: float, dice, codes: dict) -> int:
    """Kitchen gardens on the raster: where the satellite sees ploughland between the houses, bed by bed, with a path between them.
    field: that mask; homes, others: (x, y, w, h) of the small houses and of all the rest; inside: the mask of the quarters where people live;
    codes: {kind of ground: its code, 0 for the one nobody has chosen}. -> beds"""
    from PIL import Image, ImageChops, ImageDraw
    small = ImageChops.multiply(field, inside)
    pen = ImageDraw.Draw(small)
    for boxes, far in ((homes, AWAY), (others, YARD)):
        r = far / scale
        for x, y, w, h in boxes:
            pen.rectangle([(x - r) / step, (y - r) / step, (x + w + r) / step, (y + h + r) / step], fill=0)
    box, raw, count, n = small.getbbox(), im.load(), 0, im.width
    if not box:
        return 0
    seen, free = small.load(), {codes[k] for k in ("grass", "grass_light", "grass_dark", "dirt_grass")} | {0}
    fine = lambda x, y: x < n and y < n and not taken[y][x] and raw[x, y] in free and seen[min(small.width - 1, x // step), min(small.height - 1, y // step)] > 127  # noqa: E731
    pen = ImageDraw.Draw(im)
    left, top, right, low = (v * step for v in box)
    y = top + dice.randrange(4)
    while y < min(low, n):  # rows of different depth, in each beds of different width
        deep, x = dice.randint(14, 26), left + dice.randrange(6)
        while x < min(right, n):
            wide = dice.randint(LEAST, 13)
            a, b, c, d = x, y, x + wide - 1, y + deep - 1
            while b < d and not all(fine(i, b) for i in (a, (a + c) // 2, c)):
                b += 1
            while d > b and not all(fine(i, d) for i in (a, (a + c) // 2, c)):
                d -= 1
            if d - b + 1 >= LEAST and all(fine(i, j) for j in range(b, d + 1) for i in range(a, c + 1)):
                pen.rectangle([a, b, c, d], fill=codes[dice.choice(LOOK)])
                count += 1
            x += wide + 1
        y += deep + 1 + (dice.random() < .3)
    return count
