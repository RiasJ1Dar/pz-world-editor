"""Walls of the game go along two axes only, but the quarters of a real town are turned each in its own way: houses set straight
then stand askew to their streets. Here every quarter is turned together with its streets, a little at a time, so that both go
along the axes; between the quarters the streets bend softly. The town keeps its place, its size and its order."""
from __future__ import annotations

import base64
import functools
import math
import struct
import zlib

KNOTS, MESH = 720, 24  # the greatest number of knots along a side; the least squares between two of them: half a yard
STIFF = (2, .5, .15, .05, .015)  # how unwilling places 96 squares apart are to be turned differently: the program tries them all
CROOKED = 12  # degrees between a house and the axes that catch the eye
PRESSED, HARM = .7, .15  # ground that lost so much of its area is spoilt; what a spoilt house weighs beside a crooked one: one of ten
# finds no place there any more
SAMPLE, SAMPLES = 2500, 4  # squares a side of a part of a big town where it is tried, and how many parts
SOFT = .02  # how firmly the ground nobody has built on keeps its shape, beside 1 for a dense quarter: streets and wastes give way
ROUNDS = 5
AGAIN = .35  # what a quarter was not turned by the first time is asked for once more, up to so many radians
ROOM, PASSES = 1.6, 4  # how many times longer the ground under houses may ask to be, so that turned quarters do not press each other
# together; how often a coarse net is asked anew (the finest one begins with what those have found: 2 are enough)
TIGHT, EASE, EASES = .5, .3, 2  # where a built-up mesh is pressed to less than half its width, two quarters are turned too differently: they
# are held to their own turn so many times more loosely and the turns are found anew, at most so many times
Q = math.pi / 2


TIMES = 40  # how often a net that begins with what a coarser one has found is gone over
MANY = 6_000_000  # knots of a net by times: about two seconds of work, then a second core is worth it


def solved(x: list, *a) -> list:
    """_solve() as a job of workers.py."""
    _solve(x, *a)
    return x


def _solve(x: list, w: int, h: int, right: list, down: list, own: list, e: list, times: int, r: float) -> None:
    """Relaxation of a net of springs: right[p], down[p] = the springs to the next knots, own[p] = one to the ground (it pulls to 0;
    what it wants is in e already), e[p] = the outer force."""
    m, n = w | 1, (w | 1) * h  # with an odd number of knots in a row the neighbours of the even ones are all odd: whole slices at once
    if m > w:
        right, down, own, e, x_ = ([v for k in range(0, w * h, w) for v in (*q[k:k + w], 0.0)] for q in (right, down, own, e, x))
    else:
        x_ = x
    left = [0.0, *right[:-1]]
    up = [0.0] * m + down[:-m]
    every = [a + b + c + d + o or 1.0 for a, b, c, d, o in zip(left, right, up, down, own)]
    y = [0.0] * m + x_ + [0.0] * (m + 1)  # with an edge, so that no neighbour has to be asked whether it is there
    parts = [(m + odd, *([a / b for a, b in zip(q[odd::2], every[odd::2])] for q in (left, right, up, down, e))) for odd in (0, 1)]
    for _ in range(times):
        for at, a_, b_, c_, d_, f_ in parts:
            y[at:m + n:2] = [v + r * (a * p + b * q + c * s + d * t + f - v) for v, p, q, s, t, a, b, c, d, f in zip(
                y[at:m + n:2], y[at - 1:m + n - 1:2], y[at + 1:m + n + 1:2], y[at - m:n:2], y[at + m:2 * m + n:2], a_, b_, c_, d_, f_)]
    x[:] = y[m:m + n] if m == w else [v for k in range(m, m + n, m) for v in y[k:k + w]]


class Net:
    """How far each place is moved: knots some squares apart, straight between them."""

    def __init__(self, step: float, w: int, h: int, dx: list, dy: list):
        self.step, self.w, self.h, self.dx, self.dy = step, w, h, dx, dy

    def move(self, x: float, y: float) -> tuple[float, float]:
        u, v, w = min(max(x / self.step, 0), self.w - 1.001), min(max(y / self.step, 0), self.h - 1.001), self.w
        i, j = int(u), int(v)
        u, v, p = u - i, v - j, j * w + i
        a, b, c, d, q = (1 - u) * (1 - v), u * (1 - v), (1 - u) * v, u * v, p + w
        dx, dy = self.dx, self.dy
        return x + a * dx[p] + b * dx[p + 1] + c * dx[q] + d * dx[q + 1], y + a * dy[p] + b * dy[p + 1] + c * dy[q] + d * dy[q + 1]

    def back(self, x: float, y: float) -> tuple[float, float]:
        a, b = x, y
        for _ in range(60):
            u, v = self.move(a, b)
            a, b = a + (x - u) * .7, b + (y - v) * .7
            if abs(x - u) + abs(y - v) < .2:
                break
        return a, b


def crooked(lines: list, n: Net | None = None) -> float:
    """The share of the houses, by the length of their walls, that stand askew to the axes, 0..1."""
    far = bad = 0.0
    for pts, _, house in lines:
        if not house:
            continue
        c = s = d = 0.0
        q = [n.move(*p) for p in pts] if n else pts
        for (ax, ay), (bx, by) in zip(q, q[1:]):
            k, a = math.hypot(bx - ax, by - ay), 4 * math.atan2(by - ay, bx - ax)
            c, s, d = c + k * math.cos(a), s + k * math.sin(a), d + k
        far += d
        bad += d * (abs(math.degrees(math.atan2(s, c)) / 4) > CROOKED)
    return bad / far if far else 0.0


def pressed(lines: list, n: Net) -> float:
    """The share of the houses, by the length of their walls, where the ground is pressed together."""
    far = bad = 0.0
    for pts, _, house in lines:
        if house:
            d = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
            x, y, k = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts), n.step / 2
            (a, b), (c, e), (g, h), (i, j) = n.move(x - k, y), n.move(x + k, y), n.move(x, y - k), n.move(x, y + k)
            far += d
            bad += d * ((c - a) * (j - h) - (e - b) * (i - g) < PRESSED * n.step ** 2)
    return bad / far if far else 0.0


def samples(lines: list, size: int) -> list[tuple[list, int]]:
    """The parts of a big town with the most houses, to try things on: each as lines of its own."""
    if size <= SAMPLE * 1.5:
        return [(lines, size)]
    at, many = {}, {}
    for q in lines:
        k = int(q[0][0][0] // SAMPLE), int(q[0][0][1] // SAMPLE)
        at.setdefault(k, []).append(q)
        many[k] = many.get(k, 0) + (len(q[0]) if q[2] else 0)
    return [([([(x - i * SAMPLE, y - j * SAMPLE) for x, y in pts], much, house) for pts, much, house in at[i, j]], SAMPLE)
            for i, j in sorted(many, key=lambda k: (-many[k], k))[:SAMPLES]]


def tried_on(lines: list, size: int, stiff: float) -> float:
    """How bad this part of a town still is after such a turn (also a job of workers.py)."""
    n = net(lines, size, stiff)
    return crooked(lines, n) + HARM * pressed(lines, n) if n else crooked(lines)


def best(lines: list, size: int) -> tuple[Net | None, float, float]:
    """The program finds itself what does the most good: it turns the ground under the houses more and more freely and weighs the
    houses that got straight against the ground that was spoilt; in a big town it tries that on the densest quarters.
    -> (the net, the share of crooked houses before, the share after)"""
    before, parts = crooked(lines), samples(lines, size)
    least, chosen = sum(crooked(q) for q, _ in parts), None
    if len(parts) > 1:  # a big town: every core tries something
        from . import workers
        tried = workers.run("bend", [[q, n, stiff] for stiff in STIFF for q, n in parts])
    for k, stiff in enumerate(STIFF):
        v = sum(tried[k * len(parts) + i] if len(parts) > 1 else tried_on(q, n, stiff) for i, (q, n) in enumerate(parts))
        if v < least:
            least, chosen = v, stiff
        elif v > least + .02 * len(parts):  # it only gets worse from here
            break
    got = chosen and net(lines, size, chosen)
    after = crooked(lines, got) if got else before
    return (got, before, after) if after < before else (None, before, before)


def net(lines: list, size: int, stiff: float = .05) -> Net | None:
    """lines: [(points, weight, is it a house)] on the squares of the map: streets and the walls of houses. First a coarse net, then
    finer ones that begin with what the coarse one has found: a city would take too long otherwise."""
    fine = max(MESH, size / KNOTS)
    found = None
    for step in [fine * k for k in (8, 4, 2) if size / fine / k > 6] + [fine]:
        if not (found := _level(lines, size, step, found, stiff, PASSES if step > fine else 2)):
            return None
    _unfold(found[0])
    return found[0]


def _gather(lines: list, step: float, w: int, h: int) -> tuple[list, list]:
    c, s = [0.0] * (w * h), [0.0] * (w * h)
    for pts, much in lines:
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            far = math.hypot(bx - ax, by - ay)
            if far <= 2:
                continue
            a, n = 4 * math.atan2(by - ay, bx - ax), max(1, math.ceil(far / step))
            u, v = math.cos(a) * far / n * much, math.sin(a) * far / n * much
            for k in range(n):
                i, j = round((ax + (bx - ax) * (k + .5) / n) / step), round((ay + (by - ay) * (k + .5) / n) / step)
                if 0 <= i < w and 0 <= j < h:
                    c[j * w + i] += u
                    s[j * w + i] += v
    return c, s


def _tight(net_: Net, built: list) -> set[int]:
    """The knots round the meshes with houses that are pressed together or folded over."""
    w, h, s, out = net_.w, net_.h, net_.step, set()
    for j in range(h - 1):
        for i in range(w - 1):
            p = j * w + i
            if not (built[p] or built[p + 1] or built[p + w] or built[p + w + 1]):
                continue
            ax, ay = 1 + (net_.dx[p + 1] - net_.dx[p]) / s, (net_.dy[p + 1] - net_.dy[p]) / s
            bx, by = (net_.dx[p + w] - net_.dx[p]) / s, 1 + (net_.dy[p + w] - net_.dy[p]) / s
            half, area = (ax * ax + ay * ay + bx * bx + by * by) / 2, ax * by - ay * bx
            if area < 0 or half - math.sqrt(max(0.0, half * half - area * area)) < TIGHT ** 2:  # the square of its least width
                out |= {y * w + x for y in range(max(0, j - 1), min(h, j + 3)) for x in range(max(0, i - 1), min(w, i + 3))}
    return out


def _level(lines: list, size: int, step: float, old: tuple | None, stiff: float, passes: int = 2) -> tuple[Net, Net, Net] | None:
    """-> (the net, the turns as a net whose dx they are, how much longer than it is the ground wants to be: to the right and down)"""
    w = h = math.ceil(size / step) + 1
    n = w * h
    c1, s1 = _gather([(p, 1) for p, _, house in lines if house], step, w, h)
    c2, s2 = _gather([(p, .5) for p, _, house in lines if not house], step, w, h)
    c, s = [a + b for a, b in zip(c1, c2)], [a + b for a, b in zip(s1, s2)]
    sure = [min(1.0, math.hypot(a, b) / (1.5 * step)) for a, b in zip(c, s)]
    lean = [-math.atan2(b, a) / 4 for a, b in zip(c, s)]
    if not any(sure):
        return None
    all_, turn, more = Net(step, w, h, [0.0] * n, [0.0] * n), [0.0] * n, Net(step, w, h, [0.0] * n, [0.0] * n)
    if old:
        for p in range(n):
            x, y = p % w * step, p // w * step
            u, v = old[0].move(x, y)
            all_.dx[p], all_.dy[p], turn[p] = u - x, v - y, old[1].move(x, y)[0] - x
            u, v = old[2].move(x, y)
            more.dx[p], more.dy[p] = u - x, v - y
    one_r, one_d = [float(p % w < w - 1) for p in range(n)], [float(p // w < h - 1) for p in range(n)]
    own = [v / (stiff * (96 / step) ** 2) for v in sure]

    def find(turn: list, own: list, rounds: int) -> None:
        for _ in range(rounds):  # a quarter of a turn more or less is the same: each time the nearest one
            want = [(a + round((t - a) / Q) * Q) * o for a, t, o in zip(lean, turn, own)]
            _solve(turn, w, h, one_r, one_d, own, want, 40, 1.6)

    find(turn, own, ROUNDS)
    # the net whose every mesh is turned so and is stretched as little as can be, least of all where houses stand
    hold = [SOFT + min(1.0, math.hypot(a, b) / step) for a, b in zip(c1, s1)]
    right = [min(hold[p], hold[p + 1]) if one_r[p] else 0.0 for p in range(n)]
    down = [min(hold[p], hold[p + w]) if one_d[p] else 0.0 for p in range(n)]
    none, goal = [0.0] * n, turn[:]
    times = min(60 + 5 * w, TIMES) if old else 60 + 5 * w
    r = 2 / (1 + math.sin(math.pi / min(w, 60)))
    built, ease, eased, again = [v > 2 * SOFT for v in hold], [1.0] * n, 0, -1
    while again < passes - 1:
        again += 1
        ex, ey = [0.0] * n, [0.0] * n
        cos, sin = [math.cos(t) - 1 for t in turn], [math.sin(t) for t in turn]
        for p in range(n):
            if k := right[p]:
                g = more.dx[p]
                a, b = ((cos[p] + cos[p + 1]) / 2 * (1 + g) + g) * step * k, (sin[p] + sin[p + 1]) / 2 * (1 + g) * step * k
                ex[p], ey[p], ex[p + 1], ey[p + 1] = ex[p] - a, ey[p] - b, ex[p + 1] + a, ey[p + 1] + b
            if k := down[p]:
                g = more.dy[p]
                a, b = -(sin[p] + sin[p + w]) / 2 * (1 + g) * step * k, ((cos[p] + cos[p + w]) / 2 * (1 + g) + g) * step * k
                ex[p], ey[p], ex[p + w], ey[p + w] = ex[p] - a, ey[p] - b, ex[p + w] + a, ey[p + w] + b
        two = [[x, w, h, right, down, none, e, times, r] for x, e in ((all_.dx, ex), (all_.dy, ey))]  # neither needs the other
        if n * times > MANY:
            from . import workers
            got = workers.run("springs", two, helpers=min(2, workers.count()))
        else:
            got = [solved(*q) for q in two]
        for x, y in zip((all_.dx, all_.dy), got):
            x[:] = y
            m = sum(x) / len(x)
            x[:] = [v - m for v in x]
        if not again and eased < EASES and (tight := _tight(all_, built)):
            eased, again = eased + 1, -1
            for p in tight:
                ease[p] *= EASE
            find(goal, [v * e for v, e in zip(own, ease)], 2)
            turn = goal[:]
            continue
        if again < passes - 1:  # what came out shorter than it is asks for so much more the next time
            for p in range(n):
                if right[p] > 2 * SOFT:
                    d = math.hypot(1 + (all_.dx[p + 1] - all_.dx[p]) / step, (all_.dy[p + 1] - all_.dy[p]) / step)
                    more.dx[p] = min(ROOM - 1, max(0.0, more.dx[p] + 1 - d))
                if down[p] > 2 * SOFT:
                    d = math.hypot((all_.dx[p + w] - all_.dx[p]) / step, 1 + (all_.dy[p + w] - all_.dy[p]) / step)
                    more.dy[p] = min(ROOM - 1, max(0.0, more.dy[p] + 1 - d))
        if not again:
            for p in range(n):
                q = p - (p % w == w - 1) - w * (p // w == h - 1)
                a, b = 1 + (all_.dx[q + 1] - all_.dx[q]) / step, (all_.dy[q + 1] - all_.dy[q]) / step
                c_, d = (all_.dx[q + w] - all_.dx[q]) / step, 1 + (all_.dy[q + w] - all_.dy[q]) / step
                turn[p] += max(-AGAIN, min(AGAIN, goal[p] - math.atan2(b - c_, a + d))) * sure[p]
    return all_, Net(step, w, h, goal, none), more


LEAST = .52  # a mesh may lose so much of its area, not more


def _unfold(n: Net) -> None:
    """Where the net is pressed together, it is let loose a little."""
    w, h, s = n.w, n.h, n.step
    for _ in range(60):
        bad = set()
        for j in range(h - 1):
            for p in range(j * w, j * w + w - 1):
                ax, ay = 1 + (n.dx[p + 1] - n.dx[p]) / s, (n.dy[p + 1] - n.dy[p]) / s
                bx, by = (n.dx[p + w] - n.dx[p]) / s, 1 + (n.dy[p + w] - n.dy[p]) / s
                if ax * by - ay * bx < LEAST:
                    bad |= {p + i + j_ * w for i in (-1, 0, 1, 2) for j_ in (-1, 0, 1, 2)}
        if not bad:
            return
        for d in (n.dx, n.dy):
            new = {}
            for p in bad:
                if 0 <= p < w * h:
                    near = [q for q in (p - 1 if p % w else -1, p + 1 if p % w < w - 1 else -1, p - w, p + w) if 0 <= q < w * h]
                    new[p] = (d[p] + sum(d[q] for q in near)) / (len(near) + 1)
            for p, v in new.items():
                d[p] = v


def askew(lines: list, n: Net | None = None) -> float:
    """How many degrees the lines stand off the axes, on average."""
    far = off = 0.0
    for pts, much, *_ in lines:
        q = [n.move(*p) for p in pts] if n else pts
        for (ax, ay), (bx, by) in zip(q, q[1:]):
            d = math.hypot(bx - ax, by - ay) * much
            far, off = far + d, off + d * abs(math.remainder(math.atan2(by - ay, bx - ax), Q))
    return math.degrees(off / far) if far else 0.0


def text(n: Net) -> str:
    v = [n.w, n.h, round(n.step * 100), *(round(q) for q in n.dx), *(round(q) for q in n.dy)]
    return base64.b64encode(zlib.compress(struct.pack(f"<{len(v)}i", *v), 9)).decode("ascii")


@functools.lru_cache(8)
def read(s: str) -> Net:
    b = zlib.decompress(base64.b64decode(s))
    w, h, step, *v = struct.unpack(f"<{len(b) // 4}i", b)
    return Net(step / 100, w, h, v[:w * h], v[w * h:])
