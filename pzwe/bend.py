"""Walls of the game go along two axes only, but the quarters of a real town are turned each in its own way: houses set straight
then stand askew to their streets. Here every quarter is turned together with its streets, a little at a time, so that both go
along the axes; between the quarters the streets bend softly. The town keeps its place, its size and its order."""
from __future__ import annotations

import base64
import functools
import math
import struct
import zlib

KNOTS = 150  # the greatest number of knots along a side
STIFF = .25  # how unwilling neighbouring knots are to be turned differently
SOFT = .06  # how firmly the ground nobody has built on keeps its shape, beside 1 for a dense quarter
ROUNDS = 5
Q = math.pi / 2


def _solve(x: list, w: int, h: int, right: list, down: list, own: list, e: list, times: int, r: float) -> None:
    """Relaxation of a net of springs: right[p], down[p] = the springs to the next knots, own[p] = one to the ground (it pulls to 0;
    what it wants is in e already), e[p] = the outer force."""
    left = [0.0, *right[:-1]]
    up = [0.0] * w + down[:-w]
    every = [a + b + c + d + o or 1.0 for a, b, c, d, o in zip(left, right, up, down, own)]
    y = [0.0] * w + x + [0.0] * (w + 1)  # with an edge, so that no neighbour has to be asked whether it is there
    order = [[(p + w, left[p] / every[p], right[p] / every[p], up[p] / every[p], down[p] / every[p], e[p] / every[p])
              for p in range(w * h) if (p // w + p % w) % 2 == odd] for odd in (0, 1)]
    for _ in range(times):
        for some in order:
            for p, a, b, c, d, f in some:
                y[p] += r * (a * y[p - 1] + b * y[p + 1] + c * y[p - w] + d * y[p + w] + f - y[p])
    x[:] = y[w:w + w * h]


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


def net(lines: list, size: int) -> Net | None:
    """lines: [(points, weight)] on the squares of the map: streets and the walls of houses."""
    step = max(32, size / KNOTS)
    w = h = math.ceil(size / step) + 1
    all_ = Net(step, w, h, [0.0] * (w * h), [0.0] * (w * h))
    turn = [0.0] * (w * h)
    c, s = [0.0] * (w * h), [0.0] * (w * h)
    for pts, much in lines:
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            far = math.hypot(bx - ax, by - ay)
            for k in range(n := max(1, math.ceil(far / step))) if far > 2 else ():
                i, j = round((ax + (bx - ax) * (k + .5) / n) / step), round((ay + (by - ay) * (k + .5) / n) / step)
                if 0 <= i < w and 0 <= j < h:
                    a = 4 * math.atan2(by - ay, bx - ax)
                    c[j * w + i] += math.cos(a) * far / n * much
                    s[j * w + i] += math.sin(a) * far / n * much
    sure = [min(1.0, math.hypot(a, b) / (1.5 * step)) for a, b in zip(c, s)]
    lean = [-math.atan2(b, a) / 4 for a, b in zip(c, s)]
    if not any(sure):
        return None
    one_r, one_d = [float(p % w < w - 1) for p in range(w * h)], [float(p // w < h - 1) for p in range(w * h)]
    own = [v / STIFF for v in sure]
    for _ in range(ROUNDS):  # a quarter of a turn more or less is the same: each time the nearest one
        want = [(a + round((t - a) / Q) * Q) * o for a, t, o in zip(lean, turn, own)]
        _solve(turn, w, h, one_r, one_d, own, want, 40, 1.6)
    # the net whose every mesh is turned so and is stretched as little as can be, least of all where houses stand
    hold = [SOFT + v for v in sure]
    right = [min(hold[p], hold[p + 1]) if one_r[p] else 0.0 for p in range(w * h)]
    down = [min(hold[p], hold[p + w]) if one_d[p] else 0.0 for p in range(w * h)]
    ex, ey = [0.0] * (w * h), [0.0] * (w * h)
    cos, sin = [math.cos(t) - 1 for t in turn], [math.sin(t) for t in turn]
    for p in range(w * h):
        if k := right[p]:
            a, b = (cos[p] + cos[p + 1]) / 2 * step * k, (sin[p] + sin[p + 1]) / 2 * step * k
            ex[p], ey[p], ex[p + 1], ey[p + 1] = ex[p] - a, ey[p] - b, ex[p + 1] + a, ey[p + 1] + b
        if k := down[p]:
            a, b = -(sin[p] + sin[p + w]) / 2 * step * k, (cos[p] + cos[p + w]) / 2 * step * k
            ex[p], ey[p], ex[p + w], ey[p + w] = ex[p] - a, ey[p] - b, ex[p + w] + a, ey[p + w] + b
    none, r = [0.0] * (w * h), 2 / (1 + math.sin(math.pi / w))
    for x, e in ((all_.dx, ex), (all_.dy, ey)):
        _solve(x, w, h, right, down, none, e, 60 + 5 * w, r)
        m = sum(x) / len(x)
        x[:] = [v - m for v in x]
    _unfold(all_)
    return all_


LEAST = .45  # a mesh may lose so much of its area, not more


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
    for pts, much in lines:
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
