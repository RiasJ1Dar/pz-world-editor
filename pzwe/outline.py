"""The outline of a real building on the squares of the game: its true length and depth with the walls along the axes, and its shape
when that is not a plain rectangle."""
from __future__ import annotations

import math
from functools import lru_cache

THIN = 3  # a wing narrower than this many squares has no room in it


def _turned(ring: list, a: float, c: tuple) -> list:
    k, s = math.cos(a), math.sin(a)
    return [(c[0] + (x - c[0]) * k - (y - c[1]) * s, c[1] + (x - c[0]) * s + (y - c[1]) * k) for x, y in ring]


def _lean(ring: list) -> float:
    """How far (radians, -45 to 45 degrees) a building has to be turned for its walls to go along the axes."""
    c = s = 0.0
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        a, d = 4 * math.atan2(by - ay, bx - ax), math.hypot(bx - ax, by - ay)  # four quarters of a turn are the same
        c, s = c + math.cos(a) * d, s + math.sin(a) * d
    return -math.atan2(s, c) / 4


NEAR = 4  # squares between buildings of one works, block or row
STAYS = 2  # squares a building may go aside when its whole group is turned
HALL, HALLS = 1000, 3  # squares and number: so many so big halls wall to wall are a works, and its row means more than the place of each
REACH = 700  # the greatest length of a group


def _centre(ring: list) -> tuple[float, float]:
    """The middle of an area."""
    k = [(ax * by - bx * ay, ax + bx, ay + by) for (ax, ay), (bx, by) in zip(ring, ring[1:])]
    if abs(s := 3 * sum(q[0] for q in k)) < 1e-6:
        return ring[0]
    return sum(c * x for c, x, _ in k) / s, sum(c * y for c, _, y in k) / s


def together(rings: list, free) -> list:
    """The outlines with every group of buildings that stand wall to wall turned as one, so that a works of ten halls stays a works
    and does not fall apart into steps. One far from the middle of its group would leave its place: it turns where it stands,
    but for the halls of a works.
    free(x, y): nothing of the map is there; a group that would come to lie on streets stays."""
    boxes, up, at = [_box(r) for r in rings], list(range(len(rings))), {}

    def top(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    for i, (r, b) in enumerate(zip(rings, boxes)):
        spots = set()
        for (ax, ay), (bx, by) in zip(r, r[1:]):
            k = max(1, math.ceil(math.hypot(bx - ax, by - ay) / NEAR))
            spots |= {(int((ax + (bx - ax) * j / k) // NEAR), int((ay + (by - ay) * j / k) // NEAR)) for j in range(k)}
        for q in spots:
            if (j := at.setdefault(q, i)) != i:
                up[top(i)] = top(j)
    groups: dict = {}
    for i in range(len(rings)):
        groups.setdefault(top(i), []).append(i)
    out = list(rings)
    for some in groups.values():
        if len(some) < 2:
            continue
        x0, y0, x1, y1 = (f(boxes[i][k] for i in some) for k, f in enumerate((min, min, max, max)))
        if max(x1 - x0, y1 - y0) > REACH:
            continue
        size = {i: abs(sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(rings[i], rings[i][1:]))) / 2 for i in some}
        lean = {i: _lean(rings[i]) for i in some}
        all_ = sum(size.values()) or 1
        a = math.atan2(sum(math.sin(4 * lean[i]) * size[i] for i in some), sum(math.cos(4 * lean[i]) * size[i] for i in some)) / 4
        if abs(a) < .03 or sum(size[i] for i in some if abs(math.remainder(lean[i] - a, math.pi / 2)) < .15) < .7 * all_:
            continue
        mid = tuple(sum((boxes[i][k] + boxes[i][k + 2]) / 2 * size[i] for i in some) / all_ for k in (0, 1))
        new = {i: _turned(rings[i], a, mid) for i in some}
        for i in some if sum(v >= HALL for v in size.values()) < HALLS else ():
            (x, y), (u, v) = _centre(rings[i]), _centre(new[i])
            if math.hypot(x - u, y - v) > STAYS:
                new[i] = [(p + x - u, q + y - v) for p, q in new[i]]
        hits = all_spots = 0
        for i in some:
            (ax, ay, bx, by) = _box(new[i])
            for u in range(5):
                for v in range(5):
                    all_spots += 1
                    hits += not free(int(ax + (bx - ax) * u / 4), int(ay + (by - ay) * v / 4))
        if hits <= .1 * all_spots:
            for i in some:
                out[i] = new[i]
    return out


def _box(ring: list) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _open(cells: set, n: int = THIN) -> set:
    """Without the parts no n x n square fits in. (A row of squares is one number, a bit a square: towns have thousands of these.)"""
    if not cells:
        return set()
    x0, rows = min(x for x, _ in cells), {}
    for x, y in cells:
        rows[y] = rows.get(y, 0) | 1 << (x - x0)
    fits: dict[int, int] = {}  # where the corner of such a square may be
    for y, r in rows.items():
        for j in range(1, n):
            r &= rows.get(y + j, 0)
        for _ in range(1, n):
            r &= r >> 1
        # the shifts one after another have left the corners from which n squares go on
        if r:
            fits[y] = r
    keep: dict[int, int] = {}
    for y, r in fits.items():
        for _ in range(1, n):
            r |= r << 1
        for j in range(n):
            keep[y + j] = keep.get(y + j, 0) | r
    return {(x, y) for x, y in cells if keep.get(y, 0) >> (x - x0) & 1}


def _parts(cells: set) -> list[set]:
    """The pieces that hang together."""
    parts, left = [], set(cells)
    while left:
        piece, todo = set(), [left.pop()]
        while todo:
            q = todo.pop()
            piece.add(q)
            for o in ((q[0] + 1, q[1]), (q[0] - 1, q[1]), (q[0], q[1] + 1), (q[0], q[1] - 1)):
                if o in left:
                    left.discard(o)
                    todo.append(o)
        parts.append(piece)
    return parts


def _largest(cells: set) -> set:
    return max(_parts(cells), key=len, default=set())


def _joined(cells: set, w: int, h: int, n: int = THIN) -> set:
    """Without the thin parts, as of _open, but a thin passage from one wing to another is made as wide as it must be: without it
    the wing behind it would be lost."""
    wide = _open(cells, n)
    parts = _parts(wide)
    if len(parts) < 2:
        return wide
    of = {q: k for k, part in enumerate(parts) for q in part}
    for thin in _parts(cells - wide):
        ends = {of[o] for x, y in thin for o in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if o in of}
        if len(ends) < 2:
            continue
        for x, y in thin:
            a, b = max(0, min(x - n // 2, w - n)), max(0, min(y - n // 2, h - n))
            wide |= {(a + i, b + j) for i in range(n) for j in range(n)}
    return wide


def _area(ring: list) -> float:
    return abs(sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(ring, ring[1:]))) / 2


def with_yard(ring: list, holes: list) -> list:
    """An outline with the yards inside it, as one line: a slit without width leads from the wall into each yard."""
    for hole in holes:
        if (sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(ring, ring[1:])) > 0) == (sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(hole, hole[1:])) > 0):
            hole = hole[::-1]
        i, j = min(((i, j) for i in range(len(ring) - 1) for j in range(len(hole) - 1)), key=lambda q: math.dist(ring[q[0]], hole[q[1]]))
        ring = [*ring[:i + 1], *hole[j:-1], *hole[:j + 1], *ring[i:]]
    return ring


def inside(p, ring: list) -> bool:
    odd = False
    for a, b in zip(ring, ring[1:]):
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]:
            odd = not odd
    return odd


def rows(ring: list, west: int) -> dict[int, int]:
    """squares() as {y: a bit for each square from west on}: quick to count and to compare. Nothing may lie west of west."""
    _, y0, _, y1 = _box(ring)
    out = {}
    for y in range(math.floor(y0), math.ceil(y1)):
        cut = sorted(ax + (y + .5 - ay) * (bx - ax) / (by - ay) for (ax, ay), (bx, by) in zip(ring, ring[1:]) if (ay > y + .5) != (by > y + .5))
        r = 0
        for a, b in zip(cut[::2], cut[1::2]):
            i, k = (next(x for x in range(math.floor(v) - 1, math.floor(v) + 3) if x + .5 >= v) for v in (a, b))
            r |= (1 << (k - west)) - (1 << (i - west))
        if r:
            out[y] = r
    return out


def middle(q: dict[int, int], west: int) -> tuple[int, float, float]:
    """How many squares there are in these rows, and the mean of their x and y."""
    n = xs = ys = 0
    for y, r in q.items():
        k = r.bit_count()
        n, ys, x = n + k, ys + y * k, west
        while r:
            i = (r & -r).bit_length() - 1
            r >>= i
            x += i
            i = (~r & r + 1).bit_length() - 1
            xs += i * x + i * (i - 1) // 2
            r >>= i
            x += i
    return n, xs / (n or 1), ys / (n or 1)


def squares(ring: list) -> set:
    """The squares of the map whose middles lie in the outline as it is, not turned."""
    x0, y0, x1, y1 = _box(ring)
    out = set()
    for y in range(math.floor(y0), math.ceil(y1)):
        cut = sorted(ax + (y + .5 - ay) * (bx - ax) / (by - ay) for (ax, ay), (bx, by) in zip(ring, ring[1:]) if (ay > y + .5) != (by > y + .5))
        for a, b in zip(cut[::2], cut[1::2]):
            out |= {(x, y) for x in range(math.floor(a), math.ceil(b) + 1) if a <= x + .5 < b}
    return out


def lengths(ring: list, k: int) -> list:
    """A long outline cut across into k parts of the same length, from the west to the east or from the north to the south."""
    c = tuple(sum(v) / 2 for v in zip(_box(ring)[:2], _box(ring)[2:]))
    _, a, q = _turn(ring)
    x0, y0, x1, y1 = _box(q)
    out, rest = [], q
    for i in range(1, k):
        p, d = ((x0 + (x1 - x0) * i / k, y0), (0, 1)) if x1 - x0 >= y1 - y0 else ((x0, y0 + (y1 - y0) * i / k), (-1, 0))
        out.append(_side(rest, p, d))
        rest = _side(rest, p, (-d[0], -d[1])) if rest else []
    parts = [*out, rest]
    return [_turned(r, -a, c) for r in parts] if all(parts) else [[]] * k


def _side(ring: list, p: tuple, d: tuple) -> list:
    """The part of a ring to the left of the line through p along d."""
    out, n, far = [], len(ring) - 1, math.hypot(*d) or 1
    off = [round((d[0] * (y - p[1]) - d[1] * (x - p[0])) / far, 6) for x, y in ring[:-1]]
    for i, a in enumerate(ring[:-1]):
        b, u, v = ring[i + 1], off[i], off[(i + 1) % n]
        if u > 0 or not u and max(off[i - 1], v) > 0:  # a corner on the line itself belongs here with a wall on this side
            out.append(a)
        if u * v < 0:
            out.append((a[0] + (b[0] - a[0]) * u / (u - v), a[1] + (b[1] - a[1]) * u / (u - v)))
    return [*out, out[0]] if len(out) > 2 else []


BENT = 24  # squares; nothing shorter is cut
THIN = 12  # but wings that fill less than .4 of their box are: as a box such a house would be three times its size


def pieces(ring: list, deep: int = 4) -> list:
    """A long bent building (a row of garages along a curved lane, halls round a yard askew) as straight ones, cut at its inner corners;
    [ring] when it is straight enough. As one box it would take the ground of everything it goes round."""
    size, _, q = _turn(ring)
    area, (x0, y0, x1, y1) = _area(ring), _box(q)
    if not deep or max(x1 - x0, y1 - y0) < (THIN if area < .4 * size else BENT) or area < 60 or area > .7 * size:
        return [ring]
    long = [(math.hypot(bx - ax, by - ay), abs(math.sin(2 * math.atan2(by - ay, bx - ax)))) for (ax, ay), (bx, by) in zip(q, q[1:])]
    if area > .4 * size and sum(d for d, s in long if s > .2) < .3 * sum(d for d, _ in long):
        return [ring]  # an L, a U or a T with its walls along the axes is a shape of its own
    turn_ = 1 if sum(ax * by - bx * ay for (ax, ay), (bx, by) in zip(ring, ring[1:])) > 0 else -1
    open_, best = ring[:-1], None
    for i, b in enumerate(open_):
        a, c = open_[i - 1], open_[(i + 1) % len(open_)]
        if ((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) * turn_ >= 0:
            continue  # not an inner corner
        for d in ((b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1]), (a[1] - b[1], b[0] - a[0]), (b[1] - c[1], c[0] - b[0])):
            two = [_side(ring, b, d), _side(ring, b, (-d[0], -d[1]))]
            if all(two) and min(map(_area, two)) > .04 * area and (best is None or sum(_turn(r)[0] for r in two) < best[0]):
                best = (sum(_turn(r)[0] for r in two), two)
    if best is None or best[0] > .9 * size:
        return [ring]
    return [p for r in best[1] for p in pieces(r, deep - 1)]


STALL, AISLE, ROW = 16, .6, 48  # squares: the biggest booth of a market, the gap that is none yet, the longest row


def _wrap(rings: list) -> tuple:
    """The smallest box round some booths: (its area, the angle that turns them straight, the box after that turn about 0, 0)."""
    best, mid = None, [_centre(r) for r in rings]
    mx, my = (sum(p[k] for p in mid) / len(mid) for k in (0, 1))
    line = -math.atan2(2 * sum((x - mx) * (y - my) for x, y in mid), sum((x - mx) ** 2 - (y - my) ** 2 for x, y in mid)) / 2  # the way they go
    line -= round(line / (math.pi / 2)) * math.pi / 2
    for a in sorted({round(_lean(r), 3) for r in rings[::max(1, len(rings) // 6)]} | {round(line, 3)}):
        x0, y0, x1, y1 = _box([p for r in rings for p in _turned(r, a, (0, 0))])
        if best is None or (x1 - x0) * (y1 - y0) < best[0]:
            best = ((x1 - x0) * (y1 - y0), a, (x0, y0, x1, y1))
    return best


def market(rings: list) -> list:
    """Booths of a market that stand wall to wall as trading rows: [(the outline of a row, [which booths are in it])]. A house of the game
    keeps a square to its neighbour, so of booths of two squares every other would be lost. A bent row becomes several straight ones."""
    boxes, up, at = [_box(r) for r in rings], list(range(len(rings))), {}

    def top(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i

    def near(a, b) -> bool:
        for one, two in ((a, b), (b, a)):
            for x, y in one[:-1]:
                for (ax, ay), (bx, by) in zip(two, two[1:]):
                    dx, dy = bx - ax, by - ay
                    k = max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy or 1)))
                    if math.hypot(x - ax - k * dx, y - ay - k * dy) <= AISLE:
                        return True
        return False
    for i, b in enumerate(boxes):
        for u in range(int(b[0] - 1) // 8, int(b[2] + 1) // 8 + 1):
            for v in range(int(b[1] - 1) // 8, int(b[3] + 1) // 8 + 1):
                for j in at.setdefault((u, v), []):
                    c = boxes[j]
                    if top(i) != top(j) and b[0] - AISLE <= c[2] and c[0] - AISLE <= b[2] and b[1] - AISLE <= c[3] and c[1] - AISLE <= b[3] and near(rings[i], rings[j]):
                        up[top(i)] = top(j)
                at[u, v].append(i)
    groups: dict = {}
    for i in range(len(rings)):
        groups.setdefault(top(i), []).append(i)
    out, todo = [], [g for g in groups.values() if len(g) > 1]
    while todo:
        some = todo.pop()
        if len(some) < 2:
            continue  # alone at the end of a row: it stays what it is
        size, a, (x0, y0, x1, y1) = _wrap([rings[i] for i in some])
        area, mid = sum(_area(rings[i]) for i in some), {i: _centre(_turned(rings[i], a, (0, 0))) for i in some}
        wide = x1 - x0 >= y1 - y0
        long = max(x1 - x0, y1 - y0)
        best = None
        for k in (0, 1):
            line = sorted(some, key=lambda i: (mid[i][k], i))
            if area >= .8 * size:  # straight, if it is not too long: parts of one length
                if k == wide or long <= ROW:
                    continue
                edge = (x0, y0)[k] + long / math.ceil(long / ROW)
                cuts = [max(1, min(len(line) - 1, sum(mid[i][k] < edge for i in line)))]
            else:
                cuts = range(1, len(line), max(1, len(line) // 12))
            for c in cuts:
                cost = _wrap([rings[i] for i in line[:c]])[0] + _wrap([rings[i] for i in line[c:]])[0]
                if best is None or cost < best[0]:
                    best = (cost, line[:c], line[c:])
        if long <= ROW and (best is None or area >= .5 * size and best[0] > .85 * size):  # a cut makes it no better: booths askew in a line
            deep = max(2.0, area / long)
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            if wide:
                y = sum(mid[i][1] * _area(rings[i]) for i in some) / area
            else:
                x = sum(mid[i][0] * _area(rings[i]) for i in some) / area
            w, h = (long / 2, deep / 2) if wide else (deep / 2, long / 2)
            out.append((_turned([(x - w, y - h), (x + w, y - h), (x + w, y + h), (x - w, y + h), (x - w, y - h)], -a, (0, 0)), some))
            continue
        todo += best[1:]
    return out


def _turn(ring: list) -> tuple[float, float, list]:
    """(the area of the smallest box round it, the angle, the outline turned by it): by 45 degrees at most."""
    c, best = tuple(sum(v) / 2 for v in zip(_box(ring)[:2], _box(ring)[2:])), None
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        if math.hypot(bx - ax, by - ay) < 1.5:
            continue
        a = -math.atan2(by - ay, bx - ax)
        a -= round(a / (math.pi / 2)) * math.pi / 2
        q = _turned(ring, a, c)
        x0, y0, x1, y1 = _box(q)
        size = (x1 - x0) * (y1 - y0) * (1 + .02 * abs(a))
        if best is None or size < best[0]:
            best = (size, a, q)
    x0, y0, x1, y1 = _box(ring)
    return best or ((x1 - x0) * (y1 - y0), 0.0, ring)


def slant(ring: list) -> float:
    """How far from the axes its walls go, in degrees: 0…45."""
    a = abs(math.degrees(_turn(ring)[1])) % 90
    return min(a, 90 - a)


def stepped(ring: list, less: int = 0) -> tuple[float, float, int, int, frozenset] | None:
    """A long straight building that slants, as one building whose walls go in steps along its slant: (centre x, centre y, width,
    height, its squares). less: so many squares narrower, for a neighbour that stands close. None when its steps would be too small
    or its parts would hardly touch."""
    _, a, q = _turn(ring)
    x0, y0, x1, y1 = _box(q)
    c = tuple(sum(v) / 2 for v in zip(_box(ring)[:2], _box(ring)[2:]))
    mid = _turned([((x0 + x1) / 2, (y0 + y1) / 2)], -a, c)[0]
    flat = x1 - x0 >= y1 - y0  # its length goes along x
    long, wide = max(x1 - x0, y1 - y0), min(x1 - x0, y1 - y0)
    run, rise, deep = long * math.cos(a), long * abs(math.sin(a)), round(wide / math.cos(a)) - less
    step = min(deep - 5, max(3, deep / 2))  # what one part is moved from the next by
    if step < 3 or rise < 2 * step:
        return None
    k = math.ceil(rise / step)
    if run / k < 5:
        return None
    up = (-a > 0) == flat  # the way it slants: along the length to greater x and y, or against each other
    cells = set()
    for i in range(k):
        lo, off = round(run * i / k), round(rise * (i if up else k - 1 - i) / k)
        cells |= {(u, v) for u in range(lo, round(run * (i + 1) / k)) for v in range(off, off + deep)}
    if not flat:
        cells = {(v, u) for u, v in cells}
    w, h = max(p[0] for p in cells) + 1, max(p[1] for p in cells) + 1
    return mid[0], mid[1], w, h, frozenset(cells)


@lru_cache(maxsize=65536)
def _grid(ring: tuple, fine: int = 4) -> tuple:
    """A straightened building as rows of bits, fine of them to a square."""
    rows_ = []
    x1, y1 = max(p[0] for p in ring), max(p[1] for p in ring)
    for j in range(math.ceil(y1 * fine)):
        y, bits = (j + .5) / fine, 0
        cut = sorted(ax + (y - ay) * (bx - ax) / (by - ay) for (ax, ay), (bx, by) in zip(ring, ring[1:]) if (ay > y) != (by > y))
        for a, b in zip(cut[::2], cut[1::2]):
            i, k = max(0, round(a * fine)), min(math.ceil(x1 * fine), round(b * fine))
            bits |= (1 << k) - (1 << i) if k > i else 0
        rows_.append(bits)
    return tuple(rows_)


def alike(ring: list, has: dict[int, int], fine: int = 4) -> float:
    """How much of a building and of the squares of its houses ({y: bits}) is the same when one lies on the other, to a quarter of a
    square: 0 to 1. A bent building is compared part by part, each turned straight, as its houses stand."""
    parts = [_turn(r)[2] for r in pieces(ring)]
    x0, y0 = min(math.floor(_box(q)[0]) for q in parts), min(math.floor(_box(q)[1]) for q in parts)
    own: dict[int, int] = {}
    for q in parts:
        for j, b in enumerate(_grid(tuple((round(x - x0, 2), round(y - y0, 2)) for x, y in q), fine)):
            own[j] = own.get(j, 0) | b
    there = {y * fine + k: bits for y, b in has.items() for bits in [int("".join(v * fine for v in bin(b)[2:]), 2)] for k in range(fine)}
    (big, *a), (many, *b) = middle(own, 0), middle(there, 0)
    if not big or not many:
        return 0.0
    dx, dy = round(b[0] - a[0]), round(b[1] - a[1])
    both = sum(((r << dx if dx >= 0 else r >> -dx) & there.get(y + dy, 0)).bit_count() for y, r in own.items())
    return both / (big + many - both)


def _rectangle(q: list, fine: int = 4) -> tuple[float, float, int, int]:
    """The rectangle of whole squares that is the most like a small building: (its middle from the corner of the box, width, height).
    A box of 4.6 x 4.6 with its corners cut off is rather a house of 4 x 4 than one of 5 x 5."""
    x0, y0, x1, y1 = _box(q)
    bits = _grid(tuple((round(x - x0, 2), round(y - y0, 2)) for x, y in q), fine)
    all_, W, H = sum(b.bit_count() for b in bits), x1 - x0, y1 - y0
    best = None
    for w in range(max(1, math.floor(W * .6)), math.ceil(W) + 1):
        for h in range(max(1, math.floor(H * .6)), math.ceil(H) + 1):
            if not .6 * all_ < w * h * fine * fine < 1.6 * all_ + fine * fine:
                continue
            for i in range(min(0, round((W - w) * fine)), max(0, round((W - w) * fine)) + 1):
                mask = ((1 << w * fine) - 1) << i if i >= 0 else ((1 << w * fine) - 1) >> -i
                ins = [(b & mask).bit_count() for b in bits]
                for j in range(min(0, round((H - h) * fine)), max(0, round((H - h) * fine)) + 1):
                    both = sum(ins[max(0, j):j + h * fine])
                    like = both / (all_ + w * h * fine * fine - both), -abs(i / fine + w / 2 - W / 2) - abs(j / fine + h / 2 - H / 2)
                    if best is None or like > best[0]:
                        best = like, i / fine + w / 2, j / fine + h / 2, w, h
    return best[1:] if best else (W / 2, H / 2, max(1, round(W)), max(1, round(H)))


def fit(ring: list, least: float = .4) -> tuple[float, float, int, int, frozenset | None]:
    """(centre x, centre y, width, height, the squares of the shape or None for a rectangle). The building is turned, by 45
    degrees at most, until its walls go along the axes. least: a shape that fills less of its box is drawn as the box."""
    c = tuple(sum(v) / 2 for v in zip(_box(ring)[:2], _box(ring)[2:]))
    _, turned, q = _turn(ring)
    x0, y0, x1, y1 = _box(q)
    w, h = max(1, round(x1 - x0)), max(1, round(y1 - y0))
    mid = _turned([((x0 + x1) / 2, (y0 + y1) / 2)], -turned, c)[0]
    area = _area(q)
    if min(w, h) < 6 and max(w, h) < 40:
        u, v, w, h = _rectangle(q)
        return *_turned([(x0 + u, y0 + v)], -turned, c)[0], w, h, None
    if min(w, h) < 6 or area > .93 * (x1 - x0) * (y1 - y0):
        return *mid, w, h, None
    kx, ky = (x1 - x0) / w, (y1 - y0) / h
    cells = set()
    for j in range(h):
        y = y0 + (j + .5) * ky
        cut = sorted(ax + (y - ay) * (bx - ax) / (by - ay) for (ax, ay), (bx, by) in zip(q, q[1:]) if (ay > y) != (by > y))
        for a, b in zip(cut[::2], cut[1::2]):
            cells |= {(i, j) for i in range(w) if a <= x0 + (i + .5) * kx < b}
    every = {(i, j) for i in range(-3, w + 3) for j in range(-3, h + 3)}
    cells = every - _open(every - cells, 3) if cells else set()  # notches less than three squares deep are filled
    cells = _largest(_joined({q for q in cells if 0 <= q[0] < w and 0 <= q[1] < h}, w, h))
    if len(cells) < least * w * h or len(cells) > .95 * w * h:
        return *mid, w, h, None
    a, b = min(q[0] for q in cells), min(q[1] for q in cells)
    cells = frozenset((x - a, y - b) for x, y in cells)
    W, H = max(q[0] for q in cells) + 1, max(q[1] for q in cells) + 1
    dx, dy = a + W / 2 - w / 2, b + H / 2 - h / 2
    return mid[0] + dx, mid[1] + dy, W, H, None if len(cells) > .95 * W * H else cells


def turn(cells, w: int, h: int, quarters: int) -> frozenset:
    """The squares turned clockwise by quarters."""
    for _ in range(quarters % 4):
        cells, w, h = {(h - 1 - y, x) for x, y in cells}, h, w
    return frozenset(cells)


def text(cells, h: int) -> str:
    """A short name of a shape: for each run of equal rows its height and its spans."""
    rows, at = [], {}
    for x, y in cells:
        at.setdefault(y, []).append(x)
    for y in range(h):
        xs = sorted(at.get(y, ()))
        spans, i = [], 0
        while i < len(xs):
            k = i
            while k + 1 < len(xs) and xs[k + 1] == xs[k] + 1:
                k += 1
            spans.append(f"{xs[i]}-{xs[k]}")
            i = k + 1
        r = "_".join(spans)
        if rows and rows[-1][1] == r:
            rows[-1][0] += 1
        else:
            rows.append([1, r])
    return ",".join(f"{n}x{r}" for n, r in rows)


def cells(name: str) -> frozenset:
    """The squares of a text()."""
    out, y = set(), 0
    for part in name.split(","):
        n, _, r = part.partition("x")
        for _ in range(int(n)):
            for s in filter(None, r.split("_")):
                a, b = s.split("-")
                out |= {(x, y) for x in range(int(a), int(b) + 1)}
            y += 1
    return frozenset(out)
