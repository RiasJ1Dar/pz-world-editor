"""Can a player walk there? A graph of squares of the map with the project's own doors, obstacles and moved houses.

A player walks in four directions, over floors and ground, through doors, up and down stairs and over low fences (the
game lets them); not through walls, windows, tall fences, furniture, trees and water. A door locked by the project opens
once its key can be reached. Basements of the game are not on the map before a world is made, so they are not known here.
"""
from __future__ import annotations

from collections import deque
from functools import lru_cache

from . import tileprops

FLOOR, BLOCK, WATER, WALL_N, WALL_W, DOOR_N, DOOR_W, LOW_N, LOW_W = (1 << i for i in range(9))
STAIR = {k: 1 << (9 + i) for i, k in enumerate(("stairsBN", "stairsMN", "stairsTN", "stairsBW", "stairsMW", "stairsTW"))}
STAIRS_N = STAIR["stairsBN"] | STAIR["stairsMN"] | STAIR["stairsTN"]
STAIRS_W = STAIR["stairsBW"] | STAIR["stairsMW"] | STAIR["stairsTW"]
MAX = 256  # squares of a side
ROUTE_MAX = 8192


@lru_cache(maxsize=None)
def _flags(tile: str) -> int:
    p, f = tileprops.props(tile), 0
    if tileprops.is_floor(tile):
        f |= FLOOR
    if tileprops.blocks(tile):
        f |= BLOCK
    if tileprops.is_water(tile):
        f |= WATER
    for d, wall, door, low in (("N", WALL_N, DOOR_N, LOW_N), ("W", WALL_W, DOOR_W, LOW_W)):
        if any(k in p for k in (f"door{d}", f"DoorWall{d}", f"DoorWall{d}Trans", f"doorFr{d}")):
            f |= door
        elif f"Hoppable{d}" in p:
            f |= low
        elif any(k in p for k in (f"Wall{d}", "WallNW", f"Wall{d}Trans", "WallNWTrans", f"Window{d}", f"window{d}",
                                  f"collide{d}")):
            f |= wall
    for k, v in STAIR.items():
        if k in p:
            f |= v
    return f


class Area:
    """The squares x..x+w, y..y+h of the map as the project leaves it (project None: as the game has it)."""

    def __init__(self, x: int, y: int, w: int, h: int, project: dict | None = None, map_folder: str = "Muldraugh, KY"):
        from . import lotsrc, placement
        if not (0 < w <= MAX and 0 < h <= MAX):
            raise ValueError(f"Ділянка завелика: щонайбільше {MAX}×{MAX} клітинок")
        self.x, self.y, self.w, self.h = x, y, w, h
        self.project = project or {}
        C = lotsrc.CELL
        self.cells = {(cx, cy): placement._cell(cx, cy, map_folder, self.project.get("mod_id"))
                      for cx in range(x // C, (x + w - 1) // C + 1) for cy in range(y // C, (y + h - 1) // C + 1)
                      if cx >= 0 and cy >= 0}
        self._sq: dict = {}
        self.rooms: list[dict] = []
        self.room_at: dict = {}
        for (cx, cy), data in self.cells.items():
            for r in data[0].rooms if data else ():
                if r.name == "emptyoutside":
                    continue
                sq = [(cx * C + i, cy * C + j, r.level) for a, b, rw, rh in r.rects for i in range(a, a + rw)
                      for j in range(b, b + rh)]
                inside = [s for s in sq if self.has(*s)]
                if inside:
                    for s in inside:
                        self.room_at[s] = len(self.rooms)
                    self.rooms.append({"name": r.name, "z": r.level, "squares": inside, "whole": len(inside) == len(sq)})
        self.locked: dict = {}   # (x, y, z, dir) -> key
        self.doors: set = set()
        self.solid: set = set()
        self.keys: list = []
        from . import objects
        for o in self.project.get("objects", []):
            at = (o["x"], o["y"], o["z"])
            if o["kind"] == "door":
                self.doors.add((*at, o["dir"]))
                if o.get("locked") and not o.get("open"):
                    self.locked[(*at, o["dir"])] = o["key"]
            elif o["kind"] == "key":
                self.keys.append((at, o["key"]))
            elif objects.solid(o):
                self.solid.update(objects.squares(o))
        for s in self.project.get("stashes", []):
            self.solid.add((s["x"], s["y"], s.get("z", 0)))

    def has(self, x: int, y: int, z: int = 0) -> bool:
        return self.x <= x < self.x + self.w and self.y <= y < self.y + self.h

    def flags(self, x: int, y: int, z: int) -> int:
        k = (x, y, z)
        f = self._sq.get(k)
        if f is None:
            from . import placement
            f = 0
            for t in placement._square_tiles(self.cells, x, y, z):
                f |= _flags(t)
            self._sq[k] = f
        return f

    def stand(self, x: int, y: int, z: int) -> bool:
        f = self.flags(x, y, z)
        if f & (STAIRS_N | STAIRS_W):
            return True
        return bool(f & FLOOR) and not f & (BLOCK | WATER) and (x, y, z) not in self.solid

    def _edge(self, x: int, y: int, z: int, d: str):
        """The N or W edge of a square: False closed, True open, or the number of the key that opens it."""
        if (x, y, z, d) in self.locked:
            return self.locked[(x, y, z, d)]
        f = self.flags(x, y, z)
        wall, door, low = (WALL_N, DOOR_N, LOW_N) if d == "N" else (WALL_W, DOOR_W, LOW_W)
        if (x, y, z, d) in self.doors or f & (door | low):
            return True
        return not f & wall

    def between(self, x: int, y: int, z: int, dx: int, dy: int):
        """The edge between a square and its neighbour (see _edge)."""
        if dy:
            return self._edge(x, y if dy < 0 else y + 1, z, "N")
        return self._edge(x if dx < 0 else x + 1, y, z, "W")

    def steps(self, x: int, y: int, z: int):
        """Where one step leads: (square, edge)."""
        f = self.flags(x, y, z)
        for dx, dy in ((0, -1), (-1, 0), (0, 1), (1, 0)):
            X, Y = x + dx, y + dy
            if not self.has(X, Y):
                continue
            if f & STAIRS_N and dx or f & STAIRS_W and dy:
                continue
            if f & STAIR["stairsTN"] and dy < 0 or f & STAIR["stairsTW"] and dx < 0:  # from the top step: a floor up
                if self.stand(X, Y, z + 1):
                    yield (X, Y, z + 1), self.between(x, y, z + 1, dx, dy)
                continue
            g = self.flags(X, Y, z)
            if g & STAIRS_N and dx or g & STAIRS_W and dy:
                continue
            if g & STAIR["stairsTN"] and dy > 0 or g & STAIR["stairsTW"] and dx > 0:  # behind the top step: no way on
                continue
            if self.stand(X, Y, z):
                yield (X, Y, z), self.between(x, y, z, dx, dy)
            elif dx > 0 or dy > 0:  # down the stairs
                b = self.flags(X, Y, z - 1)
                if b & STAIR["stairsTN"] and dy > 0 or b & STAIR["stairsTW"] and dx > 0:
                    yield (X, Y, z - 1), self.between(x, y, z, dx, dy)

    def roots(self) -> list:
        """Outdoor squares of the border: that is where a player comes from."""
        x1, y1 = self.x + self.w - 1, self.y + self.h - 1
        ring = [(x, y, 0) for x in range(self.x, x1 + 1) for y in (self.y, y1)] \
            + [(x, y, 0) for y in range(self.y, y1 + 1) for x in (self.x, x1)]
        return [s for s in dict.fromkeys(ring) if s not in self.room_at and self.stand(*s)]

    def near(self, at, reached) -> tuple | None:
        """The reached square from which `at` can be touched: itself, or a neighbour with nothing in between."""
        if at in reached:
            return at
        x, y, z = at
        for dx, dy in ((0, -1), (-1, 0), (0, 1), (1, 0)):
            s = (x + dx, y + dy, z)
            if s in reached and self.between(x, y, z, dx, dy) is True:
                return s
        return None

    def walk(self, starts: list | None = None) -> dict:
        """All squares a player gets to from the starts: {square: the one before it}. Locked doors open with their keys."""
        before: dict = {s: None for s in (self.roots() if starts is None else starts)}
        queue, have, shut = deque(before), {k for k in ()}, {}
        while True:
            while queue:
                s = queue.popleft()
                for t, edge in self.steps(*s):
                    if t in before or edge is False:
                        continue
                    if edge is not True and edge not in have:
                        shut.setdefault(edge, []).append((s, t))
                        continue
                    before[t] = s
                    queue.append(t)
            for at, key in self.keys:
                if key not in have and self.near(at, before):
                    have.add(key)
                    for s, t in shut.pop(key, ()):
                        if t not in before:
                            before[t] = s
                            queue.append(t)
            if not queue:
                self.have = have
                return before


def route(before: dict, to) -> list:
    out = []
    while to is not None:
        out.append(to)
        to = before[to]
    return out[::-1]


def corners(path: list) -> list[list[int]]:
    """A route without the squares in the middle of its straight parts."""
    keep = [s for i, s in enumerate(path) if i in (0, len(path) - 1)
            or tuple(b - a for a, b in zip(path[i - 1], s)) != tuple(b - a for a, b in zip(s, path[i + 1]))]
    return [list(s) for s in keep]


def box(points: list, margin: int = 40) -> tuple[int, int, int, int]:
    xs, ys = [q[0] for q in points], [q[1] for q in points]
    out = []
    for a, b in ((min(xs), max(xs)), (min(ys), max(ys))):
        m = max(2, min(margin, (MAX - (b - a + 1)) // 2))
        out.append((max(0, a - m), min(MAX, b - a + 1 + 2 * m)))
    return out[0][0], out[1][0], out[0][1], out[1][1]


def to_place(x: int, y: int, z: int = 0, project: dict | None = None, start: list[int] | None = None) -> dict:
    """The way to a place from outdoors or from `start` -> {ok, steps, path (corners), text}."""
    pts = [(x, y)] + ([tuple(start[:2])] if start else [])
    bx = box(pts, 60)
    if any(not (bx[0] <= a < bx[0] + bx[2] and bx[1] <= b < bx[1] + bx[3]) for a, b in pts):
        raise ValueError(f"Точки задалеко одна від одної: щонайбільше {MAX} клітинок")
    area = Area(*bx, project)
    if not any(area.cells.values()):
        raise ValueError("Місце лежить поза картою гри.")
    if start and not area.stand(*start):
        return {"ok": False, "steps": 0, "path": [], "area": list(bx), "text": "На початку шляху стояти не можна."}
    before = area.walk([tuple(start)] if start else None)
    end = area.near((x, y, z), before)
    if not end:
        return {"ok": False, "steps": 0, "path": [], "area": list(bx),
                "text": "Сюди не дійти: заважають стіни, замкнені двері, меблі, вода або високий паркан."}
    path = route(before, end)[-ROUTE_MAX:]
    return {"ok": True, "steps": len(path) - 1, "path": corners(path), "area": list(bx),
            "text": f"Сюди можна дійти, кроків: {len(path) - 1}."}


def closed_rooms(area: Area, before: dict) -> list[dict]:
    """Rooms that lie wholly in the area, have a square to stand on and cannot be entered."""
    out = []
    for r in area.rooms:
        free = [s for s in r["squares"] if area.stand(*s)]
        if r["whole"] and free and not any(s in before for s in free):
            out.append({"name": r["name"], "at": list(free[0]), "squares": len(free)})
    return out
