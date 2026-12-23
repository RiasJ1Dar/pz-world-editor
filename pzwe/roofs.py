"""Pitched roofs for a building of any shape, made of the game's 30 degree roof tiles.

One tile rises by 1/6 of a floor. The roof is a height in every corner of the grid (0 at the eaves); a tile is chosen by
which corners of its square are higher. All sheets of the game (roofs_30_NN) and the gable walls
(walls_exterior_roofs_30_NN) have the same order of tiles, so one table serves them all.
"""
from __future__ import annotations

TYPES = ("gable", "hip", "shed", "flat", "none")
SIDES = ("S", "E", "N", "W")
# corners of a square higher than its lowest one: (nw, ne, sw, se) -> tile number for height h (0..5) above the level
_TILE = {(1, 1, 0, 0): lambda h: h, (0, 0, 1, 1): lambda h: 29 - h, (0, 1, 0, 1): lambda h: 16 + h, (1, 0, 1, 0): lambda h: 13 - h,
         (0, 0, 0, 1): lambda h: 93 - h, (0, 1, 0, 0): lambda h: 80 + h, (0, 0, 1, 0): lambda h: 77 - h, (1, 0, 0, 0): lambda h: 64 + h,
         (1, 1, 1, 0): lambda h: 32 + h, (0, 1, 1, 1): lambda h: 48 + h, (1, 0, 1, 1): lambda h: 45 - h, (1, 1, 0, 1): lambda h: 61 - h}


def wings(cells: set[tuple[int, int]]) -> list[tuple[int, int, int, int]]:
    """The largest rectangles (x, y, w, h) that fit in the shape: the wings of the building."""
    if not cells:
        return []
    y0, y1 = min(y for _, y in cells), max(y for _, y in cells)
    rows = {y: 0 for y in range(y0 - 1, y1 + 2)}
    for x, y in cells:
        rows[y] |= 1 << x
    out = []
    for a in range(y0, y1 + 1):
        mask = rows[a]
        for b in range(a, y1 + 1):
            mask &= rows[b]
            if not mask:
                break
            m, x = mask, 0
            while m:
                skip = (m & -m).bit_length() - 1
                m, x = m >> skip, x + skip
                n = (~m & (m + 1)).bit_length() - 1
                run = ((1 << n) - 1) << x
                if rows[a - 1] & run != run and rows[b + 1] & run != run:
                    out.append((x, a, n, b - a + 1))
                m, x = m >> n, x + n
    return out


def _corners(x: int, y: int):
    return (x, y), (x + 1, y), (x, y + 1), (x + 1, y + 1)


def heights(cells: set, kind: str, side: str = "S", ridge: str = "") -> dict[tuple[int, int], int]:
    """Height of the roof in every grid corner of the shape, in sixths of a floor."""
    pts = {c for q in cells for c in _corners(*q)}
    if kind == "hip":
        far = {p for p in pts if any((p[0] - i, p[1] - j) not in cells for i in (0, 1) for j in (0, 1))}
        h, wave, d = {p: 0 for p in far}, far, 0
        while wave:
            d += 1
            wave = {(x + i, y + j) for x, y in wave for i in (-1, 0, 1) for j in (-1, 0, 1)} & pts - set(h)
            h.update(dict.fromkeys(wave, d))
        return h
    h = dict.fromkeys(pts, 0)
    if kind == "shed":
        dx, dy = {"S": (0, 1), "N": (0, -1), "E": (1, 0), "W": (-1, 0)}[side]
        for p in sorted(pts, key=lambda q: -(q[0] * dx + q[1] * dy)):
            # one more than the corner down the slope, when a square of the building lies between them
            if dy:
                j = p[1] if dy > 0 else p[1] - 1
                pair = [(p[0], j), (p[0] - 1, j)]
            else:
                i = p[0] if dx > 0 else p[0] - 1
                pair = [(i, p[1]), (i, p[1] - 1)]
            if any(q in cells for q in pair):
                h[p] = h[(p[0] + dx, p[1] + dy)] + 1
    elif kind == "gable":
        ws = wings(cells)
        big = [w for w in ws if min(w[2:]) >= 3] or ws
        covered = {(i, j) for x, y, w, d in big for i in range(x, x + w) for j in range(y, y + d)}
        big += [w for w in ws if w not in big and any((i, j) not in covered for i in range(w[0], w[0] + w[2]) for j in range(w[1], w[1] + w[3]))]
        for x, y, w, d in big:
            along_y = ridge == "NS" if ridge and len(big) == 1 else w <= d
            for i in range(x, x + w + 1):
                for j in range(y, y + d + 1):
                    v = min(i - x, x + w - i) if along_y else min(j - y, y + d - j)
                    h[i, j] = max(h[i, j], v)
    # no step may be higher than one along the side of a square, or no tile would fit
    near: dict = {}
    for q in cells:
        a, b, c, e = _corners(*q)
        for s, t in ((a, b), (c, e), (a, c), (b, e)):
            near.setdefault(s, set()).add(t)
            near.setdefault(t, set()).add(s)
    todo = sorted(pts, key=h.get)
    while todo:
        nxt = []
        for p in todo:
            for q in near[p]:
                if h[q] > h[p] + 1:
                    h[q] = h[p] + 1
                    nxt.append(q)
        todo = nxt
    return h


def build(cells: set, kind: str, z: int, sheet: str, gable, side: str = "S", ridge: str = "", taller=frozenset(),
          trim: str = "roofs_accents_30_01") -> dict[tuple[int, int, int], list[str]]:
    """Tiles of the roof over `cells` whose floor is z (the eaves are at z + 1).
    gable = (sheet name, first tile, west wall, north wall); taller = squares where the building goes on upwards."""
    out: dict = {}
    if kind in ("flat", "none") or not cells:
        return out

    def put(x, y, level, tile):
        out.setdefault((x, y, z + 1 + level), []).append(tile)
    h = heights(cells, kind, side, ridge)
    flat = {}
    for q in sorted(cells):
        v = [h[c] for c in _corners(*q)]
        m = min(v)
        up = tuple(min(1, a - m) for a in v)
        if up in _TILE:
            n = _TILE[up](m % 6)
        elif sum(up) == 0:
            low = {}
            for s, (dx, dy) in {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}.items():
                o = (q[0] + dx, q[1] + dy)
                low[s] = min(h[c] for c in _corners(*o)) < m if o in cells else m == 0
            ns, we = low["N"] and low["S"], low["W"] and low["E"]
            if ns and we:
                run = [sum(1 for k in range(1, 200) if (q[0] + i * k, q[1] + j * k) in cells and all(
                    (q[0] + i * n2, q[1] + j * n2) in cells for n2 in range(1, k))) for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))]
                if len(cells) == 1 or kind == "hip" and m:
                    n = 112 + m % 6
                else:
                    n = 109 - m % 6 if run[2] + run[3] >= run[0] + run[1] else 96 + m % 6
                    ns = n < 109 - 6
            else:
                n = 96 + m % 6 if ns or (low["N"] or low["S"]) and not we else 109 - m % 6
                ns = n < 109 - 6
            flat[q] = "EW" if ns else "NS"
        else:  # two opposite corners: a pass between two slopes, the nearest tile there is
            n = 32 + m % 6
        put(*q, m // 6, f"{sheet}_{n}")
    for x, y in sorted(cells):
        # only the gables one can see: like the game's own houses, none on the north and west
        for s, (o, a, b) in {"S": ((x, y + 1), (x, y + 1), (x + 1, y + 1)), "E": ((x + 1, y), (x + 1, y + 1), (x + 1, y))}.items():
            # a = the west (or south) end of the edge, b = the east (or north) end; the wall stands on the square outside
            if o in cells or o in taller or not (h[a] or h[b]):
                continue
            north, at = s == "S", o
            m, full = min(h[a], h[b]), gable[3 if north else 2]
            if h[a] == h[b] and flat.get((x, y)) != ("NS" if north else "EW"):  # the high side of a slope
                for k in range(-(-m // 6)):
                    put(*at, k, full)
                continue
            n = m % 6
            i = ((40 if north else 32) + n if h[a] == h[b] else (16 if north else 0) + n if h[b] > h[a] else (29 if north else 13) - n)
            for k in range(m // 6):
                put(*at, k, full)
            put(*at, m // 6, f"{gable[0]}_{gable[1] + i}")
            if trim:
                put(*at, m // 6, f"{trim}_{i}")
    return out
