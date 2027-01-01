"""Buildings drawn by the user: a house, a basement or a bunker as a plan of rooms, and the squares the game gets from it.

A plan (project["plans"][id]):
  name, w, h                       size in squares, up to 100x100
  rooms   [{name, floor, wall}]    name = the game's room name (decides loot), "emptyoutside" = a porch or a balcony
  levels  {"0": grid, "-1": ...}   grid[y][x] = 0 (nothing) or 1 + number of the room; at most 32 levels
  edges   {"z,x,y,N": {kind, tile, wall}}  what differs from the rule: door | window | wall | open on the north or west side;
          tile = the door or the window ("none": an empty frame), wall = another wall, or "=tile": exactly this tile ("=": none)
  floors  {"z,x,y": tile}          squares with another floor than their room; "none" = no floor (outside: the ground of the place)
  things  [{x, y, z, tile}]        furniture, each a whole object (decor.parts_of)
  stairs  [{x, y, z, dir, set}]    x,y = the north-west end; 5 squares: landing, three steps, foot; dir N | W = the way up
  extra   [[x, y, z, tile]]         rugs, dirt, curtains and the like of a building taken from the game
  roof    {type, sheet, side, ridge, high, flat}; high = another type for the roofs over the upper floors (a bell tower); type "keep" = old_roof [[x, y, z, [tiles]]], the roof it had in the game
  style   {outer, door_out, door_in, window}
Walls come by themselves between different rooms and around the building.
"""
from __future__ import annotations

import heapq
import json
import re
import random
from collections import Counter, deque
from functools import lru_cache
from pathlib import Path

from . import decor, roofs, tileprops

DATA = Path(__file__).resolve().parent / "data" / "buildings.json"
MAX, MIN_Z, MAX_Z = 250, -32, 30  # a building of the game lies in one cell of 256 squares; its levels go from -32 to 31, the last for the roof
PORCH = "emptyoutside"
CEILING = "ceilings_01_0"
STEP = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}
BACK = {"N": "S", "S": "N", "W": "E", "E": "W"}
STYLE = {"outer": "walls_exterior_house_01_32", "door_out": "fixtures_doors_01_44", "door_in": "fixtures_doors_01_0",
         "window": "fixtures_windows_01_24"}
ROOF = {"type": "gable", "sheet": "roofs_30_02", "side": "S", "ridge": "", "high": "", "flat": "floors_exterior_street_01_17"}
FLOOR, WALL, PORCH_FLOOR = "floors_interior_tilesandwood_01_42", "walls_interior_house_02_48", "floors_exterior_tilesandstone_01_3"
STAIRS = "fixtures_stairs_01_0"
KINDS = ("door", "window", "wall", "open")


def _split(t: str) -> tuple[str, int]:
    s, _, n = t.rpartition("_")
    return s, int(n) if n.isdigit() else -1


@lru_cache(maxsize=1)
def learned() -> dict:
    """What the game's own map says about buildings (tools/learn_buildings.py)."""
    return json.loads(DATA.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- walls, doors, windows, stairs of the game

def _wall_sets(g: dict) -> dict[str, dict[str, str]]:
    out = {}
    for t, p in g.items():
        w, n = p.get("CornerWestWall"), p.get("CornerNorthWall")
        if "WallNW" not in p or w not in g or n not in g or w in out:
            continue
        s, i = _split(w)
        q = {"W": w, "N": n, "NW": t}
        for k, d, prop in (("windowW", 8, "WindowW"), ("windowN", 9, "WindowN"), ("doorW", 10, "DoorWallW"), ("doorN", 11, "DoorWallN")):
            if prop in g.get(f"{s}_{i + d}", {}):
                q[k] = f"{s}_{i + d}"
        if len(q) == 7:
            post = f"{s}_{i + 3}"
            if "WallSE" in g.get(post, {}):
                q["SE"] = post
            out[w] = q
    return out


@lru_cache(maxsize=1)
def _game_walls() -> dict[str, dict[str, str]]:
    return _wall_sets(tileprops.game())


def wall_set(name: str) -> dict[str, str]:
    """Tiles of a wall by its name, the west wall tile: W, N, NW, SE and the frames windowW/N, doorW/N."""
    q = _game_walls().get(name)
    if q:
        return q
    s = name.rpartition("_")[0]
    if s in tileprops.EXTRA:
        q = _wall_sets(tileprops.EXTRA[s]["tiles"]).get(name)
    if not q:
        raise ValueError(f"Немає такої стіни: {name}")
    return q


@lru_cache(maxsize=1)
def wall_tiles() -> dict[str, tuple[str, str, str]]:
    """{tile: (wall, sides "W" | "N" | "NW", "wall" | "window" | "door")} for every wall tile of the game's sets."""
    out = {}
    for name, q in _game_walls().items():
        for k, t in q.items():
            if k != "SE":
                out[t] = (name, k[-1] if k[0] in "wd" else k, "window" if k.startswith("window") else "door" if k.startswith("door") else "wall")
    return out


def _pair(kind: str, prop: str) -> list[str]:
    """West tiles of the doors or windows that also have their north tile next."""
    g = tileprops.game()
    out = []
    for t, p in g.items():
        if prop + "W" in p:
            s, i = _split(t)
            if prop + "N" in g.get(f"{s}_{i + 1}", {}) and (kind == "window" and i % 8 in (0, 1, 2, 3, 4, 5, 6, 7) or i % 4 == 0):
                out.append(t)
    return out


@lru_cache(maxsize=1)
def doors() -> tuple[str, ...]:
    ds = _pair("door", "door")
    rank = Counter(learned()["doors_out"]) + Counter(learned()["doors_in"])
    return tuple(sorted((d for d in ds if not d.startswith(("walls_garage", "location_"))), key=lambda t: (-rank.get(t, 0), t)))


@lru_cache(maxsize=1)
def windows() -> tuple[str, ...]:
    rank = learned()["windows"]
    return tuple(sorted((t for t in _pair("window", "window") if "Curtain" not in tileprops.props(t).get("CustomName", "")),
                        key=lambda t: (-rank.get(t, 0), t)))


@lru_cache(maxsize=1)
def stair_sets() -> dict[str, dict[str, list[str]]]:
    """{first west tile: {"W": [top, middle, bottom], "N": [...]}}, the order of the squares from the north-west end."""
    g, out = tileprops.game(), {}
    for t, p in g.items():
        if "stairsBW" not in p or t.startswith(("fixtures_escalators", "crafted", "constructed")):
            continue
        s, i = _split(t)
        if all(k in g.get(f"{s}_{i + d}", {}) for k, d in (("stairsMW", 1), ("stairsTW", 2), ("stairsBN", 8), ("stairsMN", 9), ("stairsTN", 10))):
            out[t] = {"W": [f"{s}_{i + d}" for d in (2, 1, 0)], "N": [f"{s}_{i + d}" for d in (10, 9, 8)]}
    return out


def _room_info(name: str, home: bool) -> dict:
    rooms = learned()["rooms"]
    return home and rooms.get("home:" + name) or rooms.get(name) or (rooms.get("storage") if name == "basement" else None) or {}


@lru_cache(maxsize=1)
def _shops() -> frozenset:
    from . import needs
    return frozenset(q["main"] for q in needs.NEEDS.values() if q.get("main") and q.get("shop"))


def is_home(p: dict) -> bool:
    """A dwelling: its halls and stores are furnished as in houses, not as in schools."""
    return any("bedroom" in r["name"] for r in p["rooms"])


def room_style(name: str) -> dict:
    """The commonest floor and wall of such rooms on the game's map."""
    q = _room_info(name, True)
    walls = [w for w in q.get("walls", []) if w in _game_walls()]
    return {"name": name, "floor": PORCH_FLOOR if name == PORCH else (q.get("floors") or [FLOOR])[0], "wall": (walls or [WALL])[0]}


def catalog() -> dict:
    """What a building can be made of, the commonest on the game's map first."""
    d, sets = learned(), _game_walls()
    top = lambda m: sorted(sets, key=lambda t: (-m.get(t, 0), t))  # noqa: E731
    outer = [t for t in top(d["outer"]) if d["outer"].get(t) or t.startswith("walls_exterior")]
    inner = [t for t in top(d["walls"]) if d["walls"].get(t) or t.startswith("walls_interior")]
    own = [t for s, v in tileprops.EXTRA.items() for t in _wall_sets(v["tiles"])]
    return {"outer": own + outer, "inner": own + inner, "frames": {t: sets[t] for t in {*outer, *inner}}, "doors": list(doors()),
            "windows": list(windows()), "stairs": list(stair_sets()),
            "roofs": sorted({t.rpartition("_")[0] for t in tileprops.game() if t.startswith("roofs_30_")}, key=lambda s: -d["roofs"].get(s, 0)),
            "flat": [t for t in d["flat"] if t != CEILING][:16], "types": list(roofs.TYPES), "style": STYLE, "roof": ROOF,
            "rooms": {k: {"floor": room_style(k)["floor"], "wall": room_style(k)["wall"], "count": v["count"]}
                      for k, v in d["rooms"].items() if not k.startswith("home:")},
            "max": MAX, "levels": [MIN_Z, MAX_Z]}


# ---------------------------------------------------------------- the plan

def new(name: str = "Будинок", w: int = 12, h: int = 10, level: int = 0) -> dict:
    return clean({"name": name, "w": w, "h": h, "rooms": [], "levels": {str(level): [[0] * w for _ in range(h)]}})


def clean(p: dict) -> dict:
    """A plan checked and brought to its full form; raises on what cannot be a building."""
    w, h = int(p.get("w", 0)), int(p.get("h", 0))
    if not (1 <= w <= MAX and 1 <= h <= MAX):
        raise ValueError(f"Розмір будівлі: від 1 до {MAX} квадратів")
    rooms = []
    for r in p.get("rooms", []):
        name = str(r.get("name", "")).strip()
        if not name or len(name) > 60 or not name.replace("_", "").replace("-", "").isalnum():
            raise ValueError("Назва кімнати: латинські літери й цифри, як у грі")
        st = room_style(name)
        q = {"name": name, "floor": r.get("floor") or st["floor"], "wall": r.get("wall") or st["wall"]}
        if not tileprops.exists(q["floor"]) or not tileprops.is_floor(q["floor"]):
            raise ValueError(f"Це не підлога: {q['floor']}")
        wall_set(q["wall"])
        rooms.append(q)
    levels = {}
    for z, g in p.get("levels", {}).items():
        z = int(z)
        if not MIN_Z <= z <= MAX_Z:
            raise ValueError(f"Поверхи: від {MIN_Z} до {MAX_Z}")
        if len(g) != h or any(len(row) != w for row in g) or any(not 0 <= int(v) <= len(rooms) for row in g for v in row):
            raise ValueError("План поверху не збігається з розміром будівлі")
        levels[str(z)] = [[int(v) for v in row] for row in g]
    if not levels:
        levels["0"] = [[0] * w for _ in range(h)]
    edges = {}
    for k, e in p.get("edges", {}).items():
        z, x, y, s = k.split(",")
        z, x, y = int(z), int(x), int(y)
        if s in "NW" and str(z) in levels and 0 <= x <= w and 0 <= y <= h and e.get("kind") in KINDS:
            if e.get("wall", "=")[0] != "=":
                wall_set(e["wall"])
            elif len(e.get("wall", "=")) > 1 and not tileprops.exists(e["wall"][1:]):
                raise ValueError(f"У грі немає плитки «{e['wall'][1:]}»")
            if e.get("tile", "none") != "none" and not tileprops.exists(e["tile"]):
                raise ValueError(f"У грі немає плитки «{e['tile']}»")
            edges[f"{z},{x},{y},{s}"] = {"kind": e["kind"], **{q: e[q] for q in ("tile", "wall") if e.get(q)}}
    floors = {}
    for k, t in p.get("floors", {}).items():
        z, x, y = (int(q) for q in k.split(","))
        if str(z) in levels and 0 <= x < w and 0 <= y < h and levels[str(z)][y][x]:
            if t != "none" and not tileprops.is_floor(t):
                raise ValueError(f"Це не підлога: {t}")
            if t != rooms[levels[str(z)][y][x] - 1]["floor"]:
                floors[f"{z},{x},{y}"] = t
    things = []
    for t in p.get("things", []):
        if not tileprops.exists(t["tile"]):
            raise ValueError(f"У грі немає плитки «{t['tile']}»")
        things.append({"x": int(t["x"]), "y": int(t["y"]), "z": int(t["z"]), "tile": decor.parts_of(t["tile"])[0][3]})
    stairs = [{"x": int(s["x"]), "y": int(s["y"]), "z": int(s["z"]), "dir": "W" if s.get("dir") == "W" else "N",
               "set": s["set"] if s.get("set") in stair_sets() else STAIRS} for s in p.get("stairs", [])]
    roof = {k: (p.get("roof") or {}).get(k, v) for k, v in ROOF.items()}
    old = [[int(x), int(y), int(z), [t for t in ts if tileprops.exists(t)]] for x, y, z, ts in p.get("old_roof", [])]
    extra = [[int(x), int(y), int(z), t] for x, y, z, t in p.get("extra", []) if tileprops.exists(t)]
    if len(things) > 20_000 or len(extra) > 200_000:
        raise ValueError("Забагато предметів у будівлі")
    if roof["type"] not in (*roofs.TYPES, *(["keep"] if old else [])) or roof["side"] not in roofs.SIDES or roof["ridge"] not in ("", "NS", "EW") or roof["high"] not in ("", *roofs.TYPES) \
            or not tileprops.exists(roof["sheet"] + "_0") or not tileprops.exists(roof["flat"]):
        raise ValueError("Немає такого даху")
    style = {k: (p.get("style") or {}).get(k) or v for k, v in STYLE.items()}
    wall_set(style["outer"])
    for k in ("door_out", "door_in", "window"):
        if not tileprops.exists(style[k]):
            raise ValueError(f"У грі немає плитки «{style[k]}»")
    off = [int(v) for v in (p.get("off") or [0, 0])][:2]  # rows added on the west and north since the first sheet: a house on the map stays
    return {"name": str(p.get("name") or "Будинок")[:80], "w": w, "h": h, "rooms": rooms,
            "levels": dict(sorted(levels.items(), key=lambda q: int(q[0]))), "edges": edges, "things": things, "stairs": stairs, "roof": roof,
            "style": style, **({"floors": floors} if floors else {}), **({"extra": extra} if extra else {}), **({"old_roof": old} if old else {}),
            **({"from": p["from"]} if p.get("from") else {}), **({"off": off} if any(off) else {})}


class View:
    """A plan with quick answers about its squares."""

    def __init__(self, p: dict):
        self.p, self.zs = p, sorted(int(z) for z in p["levels"])
        self.at_ = {(x, y, z): v - 1 for z in self.zs for y, row in enumerate(p["levels"][str(z)]) for x, v in enumerate(row) if v}
        self.porch = {i for i, r in enumerate(p["rooms"]) if r["name"] == PORCH}

    def room(self, x, y, z):
        """Number of the room, None outside and on a porch."""
        r = self.at_.get((x, y, z))
        return None if r is None or r in self.porch else r

    def edge(self, x, y, z, s) -> dict | None:
        """The wall on the north or west side of a square: {kind, wall, tile} or None."""
        o = self.room(x, y - 1, z) if s == "N" else self.room(x - 1, y, z)
        r = self.room(x, y, z)
        e = self.p["edges"].get(f"{z},{x},{y},{s}")
        kind = e["kind"] if e else "wall" if r != o else "open"
        if kind == "open" or r is None and o is None and not e:
            return None
        outside = r is None or o is None
        wall = e["wall"] if e and e.get("wall") else self.p["rooms"][r]["wall"] if r is not None else self.p["style"]["outer"] if z >= 0 else self.p["rooms"][o]["wall"] if o is not None else WALL
        st = self.p["style"]
        tile = (e or {}).get("tile") or (st["door_out" if outside else "door_in"] if kind == "door" else st["window"] if kind == "window" else None)
        return {"kind": kind, "wall": wall, "tile": None if tile == "none" else tile, "out": outside}

    def side(self, x, y, z, d) -> dict | None:
        return self.edge(x, y, z, d) if d in "NW" else self.edge(x, y + 1, z, "N") if d == "S" else self.edge(x + 1, y, z, "W")

    def steps(self, s) -> list[tuple[int, int]]:
        dx, dy = (0, 1) if s["dir"] == "N" else (1, 0)
        return [(s["x"] + dx * i, s["y"] + dy * i) for i in range(5)]

    def shafts(self) -> set:
        return {(*q, s["z"] + 1) for s in self.p["stairs"] for q in self.steps(s)[1:4]}

    def yards(self) -> list[set]:
        """Squares of the ground floor under the open sky with the building all round: [(x, y), ...] for every yard."""
        w, h = self.p["w"], self.p["h"]
        left = {(x, y) for x in range(-1, w + 1) for y in range(-1, h + 1) if self.room(x, y, 0) is None}
        out = []
        for start in [(-1, -1), *sorted(left)]:
            if start not in left:
                continue
            left.discard(start)
            piece, todo = {start}, [start]
            while todo:
                x, y = todo.pop()
                for dx, dy in STEP.values():
                    if (o := (x + dx, y + dy)) in left:
                        left.discard(o)
                        piece.add(o)
                        todo.append(o)
            out.append(piece)
        return out[1:]  # the first one is the land outside

    def parts(self) -> list[tuple[int, int, set]]:
        """Rooms as the game counts them: every separate piece on every level, [(room, z, squares)]."""
        out, wide = [], self.p["w"] + 2
        ways = [(dx + dy * wide, dx, dy) for dx, dy in STEP.values()]
        for z in self.zs:
            left = [-1] * (wide * (self.p["h"] + 2))  # the rooms with an empty row round them
            for y, row in enumerate(self.p["levels"][str(z)], 1):
                left[y * wide + 1:y * wide + 1 + len(row)] = [v - 1 for v in row]
            for k, r in enumerate(left):
                if r < 0 or left[k] < 0:
                    continue
                left[k] = -1
                x, y = k % wide - 1, k // wide - 1
                piece, todo = {(x, y)}, [(k, x, y)]
                while todo:
                    k, x, y = todo.pop()
                    for d, dx, dy in ways:
                        if left[k + d] == r:
                            left[k + d] = -1
                            piece.add((x + dx, y + dy))
                            todo.append((k + d, x + dx, y + dy))
                out.append((r, z, piece))
        return out


def _rects(sq: set) -> list[tuple[int, int, int, int]]:
    """The squares as rectangles without overlaps."""
    left, out = set(sq), []
    for x, y in sorted(sq, key=lambda q: (q[1], q[0])):
        if (x, y) not in left:
            continue
        w = 1
        while (x + w, y) in left:
            w += 1
        h = 1
        while all((x + i, y + h) in left for i in range(w)):
            h += 1
        left -= {(x + i, y + j) for i in range(w) for j in range(h)}
        out.append((x, y, w, h))
    return out


@lru_cache(maxsize=64)
def gable_of(wall: str) -> tuple[str, int]:
    """The gable tiles (30 degrees) that go with an outside wall: as on the game's map, else the nearest in colour."""
    known = learned()["gables"]
    if wall in known:
        return _split(known[wall])
    from . import render

    def colour(t):
        f = render._tiles().frame(t, 1.0)
        px = [q[:3] for q in f.resize((32, 64)).getdata() if q[3] > 200] if f else []
        return tuple(sum(c) / len(px) for c in zip(*px)) if px else (0, 0, 0)
    me = colour(wall_set(wall)["N"])
    best = min(sorted(set(known.values())), key=lambda t: sum((a - b) ** 2 for a, b in zip(me, colour(f"{_split(t)[0]}_{_split(t)[1] + 20}"))))
    return _split(best)


def build(plan: dict, levels: list[int] | None = None, roof: bool = True) -> dict:
    """The squares of a plan: {(x, y, z): (room or -1, [tiles])}; the rooms [(name, z, rects, [])] they point to.
    Squares outside hold only the walls of the south and east sides. levels: only these floors (for a picture)."""
    v = View(plan)
    sq: dict = {}
    pieces = v.parts()
    home = {(x, y, z): i for i, (_, z, piece) in enumerate(pieces) for x, y in piece}
    shafts = v.shafts()

    def put(k, *ts):
        sq.setdefault(k, [home.get(k, -1), []])[1].extend(ts)
    floors = plan.get("floors", {})
    for k, r in v.at_.items():
        if k not in shafts:
            t = floors.get(f"{k[2]},{k[0]},{k[1]}") or plan["rooms"][r]["floor"]
            put(k, *([] if t == "none" else [t]))
    for z in v.zs:
        for y in range(plan["h"] + 1):
            for x in range(plan["w"] + 1):
                n, w = v.edge(x, y, z, "N"), v.edge(x, y, z, "W")
                if n and w and n["kind"] == w["kind"] == "wall" and n["wall"] == w["wall"] and n["wall"][0] != "=":
                    put((x, y, z), wall_set(n["wall"])["NW"])
                else:
                    for e, s in ((w, "W"), (n, "N")):
                        if e and e["wall"][0] == "=":
                            put((x, y, z), *filter(None, [e["wall"][1:]]))
                        elif e:
                            put((x, y, z), wall_set(e["wall"])[s if e["kind"] == "wall" else e["kind"] + s])
                if not n and not w:
                    a, b = v.edge(x, y - 1, z, "W"), v.edge(x - 1, y, z, "N")
                    if a and b and a["wall"][0] != "=" and wall_set(a["wall"]).get("SE"):
                        put((x, y, z), wall_set(a["wall"])["SE"])
                for e, d in ((w, 0), (n, 1)):
                    if e and e["tile"]:
                        s, i = _split(e["tile"])
                        put((x, y, z), f"{s}_{i + d}")
    for x, y, z, t in plan.get("extra", []):
        put((x, y, z), t)
    for s in plan["stairs"]:
        for q, t in zip(v.steps(s)[1:4], stair_sets()[s["set"]][s["dir"]]):
            put((*q, s["z"]), t)
    for t in plan["things"]:
        for dx, dy, dz, tile in decor.parts_of(t["tile"]):
            put((t["x"] + dx, t["y"] + dy, t["z"] + dz), tile)
    if roof and plan["roof"]["type"] == "keep":
        for x, y, z, ts in plan["old_roof"]:
            put((x, y, z), *ts)
    for z in v.zs if roof else ():
        if z < 0 or plan["roof"]["type"] in ("none", "keep"):
            continue
        closed = {k[:2] for k in v.at_ if k[2] == z and v.room(*k) is not None}
        above = {k[:2] for k in v.at_ if k[2] == z + 1}
        top = closed - above
        kind = z > 0 and plan["roof"].get("high") or plan["roof"]["type"]
        for q in top:
            put((*q, z + 1), plan["roof"]["flat"] if kind == "flat" else CEILING)
        outer = wall_set(plan["style"]["outer"])
        through = above if plan["roof"].get("high") else set()  # the roof goes on as if there were no tower in it
        for k, ts in roofs.build(top | through, kind, z, plan["roof"]["sheet"], (*gable_of(plan["style"]["outer"]), outer["W"], outer["N"]),
                                 plan["roof"]["side"], plan["roof"]["ridge"], above).items():
            if k[:2] not in through and not (k[:2] not in top and through & {(k[0], k[1] - 1), (k[0] - 1, k[1])}):
                put(k, *ts)
    if levels is not None:
        sq = {k: q for k, q in sq.items() if k[2] in levels}
    zs = [k[2] for k in sq] or [0]
    return {"squares": {k: (r, ts) for k, (r, ts) in sq.items()},
            "rooms": [(plan["rooms"][r]["name"], z, _rects(piece), []) for r, z, piece in pieces], "levels": [min(0, *zs), max(0, *zs)]}


# ---------------------------------------------------------------- what is wrong with it

def _solid(t: str) -> bool:
    return tileprops.blocks(t)


def reach(v: View) -> tuple[set, set]:
    """(squares one can walk to from outside, all squares of the rooms). Things that block and closed walls stop the way."""
    p = v.p
    stop = {(t["x"] + a, t["y"] + b, t["z"] + c) for t in p["things"] for a, b, c, tile in decor.parts_of(t["tile"]) if _solid(tile)}
    shafts, links = v.shafts(), {}
    for s in p["stairs"]:
        q = v.steps(s)
        for i in (1, 2, 3):
            stop.add((*q[i], s["z"]))
        links.setdefault((*q[4], s["z"]), []).append((*q[0], s["z"] + 1))
        links.setdefault((*q[0], s["z"] + 1), []).append((*q[4], s["z"]))
    yards = {(*q, 0) for piece in v.yards() for q in piece if (*q, 0) not in v.at_}  # one has to get there through the building
    free = {k for k in v.at_.keys() | yards if k not in stop and k not in shafts}
    out = {(x, y, 0) for x in range(-1, p["w"] + 1) for y in range(-1, p["h"] + 1) if (x, y, 0) not in v.at_ and (x, y, 0) not in stop} - yards
    seen, todo = set(out), deque(out)
    room, made = {k: r for k, r in v.at_.items() if r not in v.porch}.get, {}  # View.side() without what nobody asks here
    for k, e in p["edges"].items():
        z, x, y, s = k.split(",")
        made[int(x), int(y), int(z), s] = e["kind"] in ("open", "door")
    while todo:
        x, y, z = k = todo.popleft()
        near = list(links.get(k, []))
        r = room(k)
        for d, (dx, dy) in STEP.items():
            o = (x + dx, y + dy, z)
            if o not in seen and o in free:
                e = made.get((*(k if d in "NW" else o), "N" if d in "NS" else "W"))
                if room(o) == r if e is None else e:
                    near.append(o)
        for o in near:
            if o not in seen and o in free:
                seen.add(o)
                todo.append(o)
    return seen - out - yards, set(v.at_)


def _lvl(z: int) -> str:
    return f"поверх {z + 1}" if z >= 0 else f"підвал −{-z}"


def check(plan: dict) -> dict:
    """-> {status, problems, warnings}: can it be put on the map, and what the player would trip over."""
    v, problems, warnings = View(plan), [], []
    if not any(v.room(*k) is not None for k in v.at_):
        problems.append("У будівлі ще немає жодної кімнати")
        return {"status": "block", "problems": problems, "warnings": []}
    walk, _ = reach(v)
    outside = [k for k in plan["edges"] if v.edge(int(k.split(",")[1]), int(k.split(",")[2]), int(k.split(",")[0]), k[-1])]
    ground = any(z >= 0 for *_, z in v.at_)
    if ground and not any((e := v.edge(int(x), int(y), int(z), s)) and e["kind"] == "door" and e["out"] and int(z) == 0
                          for z, x, y, s in (k.split(",") for k in outside)):
        warnings.append("Немає дверей надвір")
    else:
        for r, z, piece in v.parts():
            if r not in v.porch and plan["rooms"][r]["name"] not in ("elevator", "empty") and not any((*q, z) in walk for q in piece) and (ground or z < 0 and any(s["z"] == -1 for s in plan["stairs"])):
                warnings.append(f"До кімнати не дійти: {plan['rooms'][r]['name']}, {_lvl(z)}")
    for s in plan["stairs"]:
        q, up = v.steps(s), s["z"] + 1
        if any((*a, s["z"]) not in v.at_ for a in q[1:]):
            problems.append(f"Сходи ({_lvl(s['z'])}) виходять за кімнати")
        if (*q[0], up) not in v.at_ and up != 0:
            problems.append(f"Сходи ({_lvl(s['z'])}) нікуди не ведуть: угорі немає підлоги")
        for a, b in zip(q, q[1:]):
            d = "S" if s["dir"] == "N" else "E"
            if v.side(*a, s["z"], d) and a != q[0]:
                problems.append(f"Сходи ({_lvl(s['z'])}) проходять крізь стіну")
                break
    steps = {(*a, s["z"]) for s in plan["stairs"] for a in v.steps(s)[1:4]} | v.shafts()
    taken: dict = {}
    for t in plan["things"]:
        for a, b, c, tile in decor.parts_of(t["tile"]):
            k = (t["x"] + a, t["y"] + b, t["z"] + c)
            if c == 0 and k not in v.at_:
                warnings.append("Є предмети поза будівлею")
            if k in steps and _solid(tile):
                problems.append("Предмет стоїть на сходах")
            if _solid(tile):
                if k in taken and not plan.get("from") and not any("IsTableTop" in tileprops.props(q) or tileprops.props(q).get("CustomName") in ("Sink", "Television") for q in (tile, taken[k])):
                    warnings.append("Два предмети стоять на одному місці")
                taken[k] = tile
    for *q, z in v.at_ if not plan.get("from") else ():
        if z > 0 and (*q, z - 1) not in v.at_ and str(z - 1) in plan["levels"] and not any((q[0] + i, q[1] + j, z - 1) in v.at_ for i in (-1, 0, 1) for j in (-1, 0, 1)):
            warnings.append(f"Поверх {z + 1} висить у повітрі")
            break
    problems, warnings = list(dict.fromkeys(problems)), list(dict.fromkeys(warnings))
    return {"status": "block" if problems else "warn" if warnings else "ok", "problems": problems, "warnings": warnings}


# ---------------------------------------------------------------- done by itself: doors, windows, furniture

BIG_HALL = 600  # squares of the ground floor: a bigger building gets a second door
HALL = ("hall", "livingroom", "lobby", "corridor", "kitchen")


def auto_openings(plan: dict, z: int | None = None) -> dict:
    """Doors so that every room can be reached (through halls first) and windows in the outside walls, as houses of the
    game have them. The user's own doors stay; windows go only to walls without any."""
    p = clean(plan)
    v = View(p)
    pieces = v.parts()
    where = {(x, y, zz): i for i, (_, zz, piece) in enumerate(pieces) for x, y in piece}
    yards = {-2 - n: q for n, q in enumerate(v.yards())}  # a door to a yard is no way in from the street
    where |= {(*q, 0): n for n, piece in yards.items() for q in piece if (*q, 0) not in where}
    busy = {(*a, s["z"]) for s in p["stairs"] for a in v.steps(s)[1:4]} | v.shafts()
    busy |= {(t["x"] + a, t["y"] + b, t["z"] + c) for t in p["things"] for a, b, c, tile in decor.parts_of(t["tile"]) if _solid(tile)}
    name = lambda i: p["rooms"][pieces[i][0]]["name"]  # noqa: E731
    rank = lambda i: next((k for k, n in enumerate(HALL) if n in name(i)), 9 if name(i) != "bathroom" else 20)  # noqa: E731
    links: dict = {}  # (piece, piece or -1) -> [(key, on a corner)]
    joined = {}
    for zz in v.zs:
        if z is not None and zz != z:
            continue
        for y in range(p["h"] + 1):
            for x in range(p["w"] + 1):
                for s in "NW":
                    a, b = (x, y, zz), (x, y - 1, zz) if s == "N" else (x - 1, y, zz)
                    i, j = where.get(a, -1), where.get(b, -1)
                    if i == j or a in busy or b in busy:
                        continue
                    e = v.edge(x, y, zz, s)
                    k = tuple(sorted((i, j), reverse=True))
                    if e is None or e["kind"] == "door":
                        joined[k] = True
                    elif e["kind"] == "wall":
                        dx, dy = (1, 0) if s == "N" else (0, 1)
                        corner = sum(where.get((a[0] + dx * n, a[1] + dy * n, zz), -1) == i and where.get((b[0] + dx * n, b[1] + dy * n, zz), -1) == j
                                     for n in (-1, 1)) < 2
                        links.setdefault(k, []).append((f"{zz},{x},{y},{s}", corner))
    for zz in {q[1] for q in pieces if z is None or q[1] == z}:
        ids = [i for i, q in enumerate(pieces) if q[1] == zz and q[0] not in v.porch]
        porch = {i for i, q in enumerate(pieces) if q[0] in v.porch}
        if not ids:
            continue
        got = set()

        def spread():
            grew = True
            while grew:
                grew = False
                for a, b in joined:
                    for m, n in ((a, b), (b, a)):
                        if n in got and m in ids and m not in got:
                            got.add(m)
                            grew = True
        if zz == 0:
            open_ = {-1, *porch}
            if not any((a in open_) != (b in open_) and {a, b} & set(ids) for a, b in joined):
                best = min(((rank(max(k)) - (2 if set(k) & porch else 0), -len(q), k) for k, q in links.items()
                            if set(k) & set(ids) and (k[0] in open_) != (k[1] in open_)), default=None)
                if best:
                    _door(p, links[best[2]], south=True)
                    joined[best[2]] = True
            got |= open_
        else:
            starts = {where.get((*v.steps(s)[0], zz)) for s in p["stairs"] if s["z"] + 1 == zz} | {where.get((*v.steps(s)[4], zz)) for s in p["stairs"] if s["z"] == zz}
            got |= {i for i in starts if i is not None} or {min(ids, key=rank)}
        spread()
        while set(ids) - got:
            ways = [(min(rank(k[0]), 30) + rank(k[1]) if min(k) >= 0 else 99, -len(q), k) for k, q in links.items()
                    if (k[0] in got) != (k[1] in got) and k[1] >= 0 and not set(k) & porch]
            if not ways:
                break
            k = min((rank(k[0] if k[0] in got else k[1]), n, k) for _, n, k in ways)[2]
            _door(p, links[k])
            joined[k] = True
            spread()
        if zz == 0:
            _more_doors(p, links, joined, {i for i in got if i >= 0 and i in ids}, yards, rank, where, sum(len(pieces[i][2]) for i in ids))
    v = View(p)
    for (a, b), q in links.items():
        if b >= 0 and pieces[b][0] not in v.porch or pieces[a][0] in v.porch or pieces[a][1] < 0:
            continue
        for s in "NW":
            for side in (True, False):  # the room lies on this side of the wall
                run: list = []
                keys = sorted((tuple(int(n) for n in k[:-2].split(",")) for k, _ in q if k[-1] == s
                               and (where.get((int(k.split(",")[1]), int(k.split(",")[2]), int(k.split(",")[0]))) == a) == side),
                              key=lambda c: (c[2], c[1]) if s == "N" else (c[1], c[2]))
                for c in keys + [None]:
                    if run and (c is None or c != ((run[-1][0], run[-1][1] + 1, run[-1][2]) if s == "N" else (run[-1][0], run[-1][1], run[-1][2] + 1))):
                        free = [r for r in run if v.edge(r[1], r[2], r[0], s)["kind"] == "wall"]
                        if len(run) == len(free) or len(run) > 5:
                            n = max(1, (len(run) + 1) // 4) if len(run) >= 2 else 0
                            if "bathroom" in p["rooms"][pieces[a][0]]["name"] or "closet" in p["rooms"][pieces[a][0]]["name"]:
                                n = min(n, 1)
                            for m in range(n):
                                r = run[int((m + .5) * len(run) / n)]
                                if v.edge(r[1], r[2], r[0], s)["kind"] == "wall":
                                    p["edges"][f"{r[0]},{r[1]},{r[2]},{s}"] = {"kind": "window"}
                        run = []
                    if c is not None:
                        run.append(c)
    return p


def _more_doors(p: dict, links: dict, joined: dict, got: set, yards: dict, rank, where: dict, area: int) -> None:
    """A way into every yard, and a back door for a big building with one door only."""
    for n, piece in yards.items():
        ways = [(rank(k[0]), -len(q), k) for k, q in links.items() if k[1] == n and k[0] in got]
        if len(piece) >= 6 and ways and not any(n in k for k in joined):
            _door(p, links[min(ways)[2]])
    at = lambda key: tuple(int(c) for c in key.split(",")[1:3])  # noqa: E731
    doors = []
    for key, e in p["edges"].items():
        if e["kind"] == "door" and key.startswith("0,"):
            x, y = at(key)
            if -1 in (where.get((x, y, 0), -1), where.get((x, y - 1, 0) if key[-1] == "N" else (x - 1, y, 0), -1)):
                doors.append((x, y))
    if area <= BIG_HALL or len(doors) != 1:
        return
    far = lambda key: abs(at(key)[0] - doors[0][0]) + abs(at(key)[1] - doors[0][1])  # noqa: E731
    ways = [(far(key) - 5 * rank(k[0]), k, key) for k, q in links.items() if k[1] == -1 and k[0] in got and rank(k[0]) < 20
            for key, corner in q if not corner and p["edges"].get(key, {}).get("kind", "wall") == "wall"]
    if ways:
        _, k, best = max(ways)
        _door(p, [(key, c) for key, c in links[k] if far(key) >= far(best) - 6 and p["edges"].get(key, {}).get("kind", "wall") == "wall"])


def _door(p: dict, places: list, south: bool = False) -> None:
    """A door in the middle of the longest straight piece of wall, away from corners; the front door looks south or east."""
    good = [k for k, corner in places if not corner] or [k for k, _ in places]
    if south:
        v = View(p)
        front = [k for k in good if v.room(int(k.split(",")[1]), int(k.split(",")[2]), int(k.split(",")[0])) is None]
        good = front or good
    lines: dict = {}
    for k in good:
        z, x, y, s = k.split(",")
        lines.setdefault((s, y if s == "N" else x), []).append(k)
    line = max(lines.values(), key=len)
    p["edges"][line[len(line) // 2]] = {"kind": "door"}


SWITCH = {"N": "lighting_indoor_01_0", "W": "lighting_indoor_01_1", "E": "lighting_indoor_01_2", "S": "lighting_indoor_01_3"}


@lru_cache(maxsize=4096)
def _row_of(first: str) -> dict:
    return next((q for q in decor._all() if q["tiles"][0] == first), {"tiles": [first], "dirs": [""], "en": first})


def furnish(plan: dict, z: int | None = None, room: int | None = None, seed: int = 1, replace: bool = True) -> dict:
    """Furniture for the rooms, by how often the game's rooms of that name have it. It keeps doors and stairs clear and every
    room walkable. room = number of one room of the plan; replace = first take out what stands in those rooms."""
    p = clean(plan)
    v = View(p)
    walls, side = {}, v.side
    v.side = lambda *k: walls[k] if k in walls else walls.setdefault(k, side(*k))  # they do not change here and are asked for a lot
    rnd = random.Random(seed)
    todo = [(r, zz, piece) for r, zz, piece in v.parts() if r not in v.porch and (z is None or zz == z) and (room is None or r == room)]
    spots = {(x, y, zz) for _, zz, piece in todo for x, y in piece}
    if replace:
        p["things"] = [t for t in p["things"] if (t["x"], t["y"], t["z"]) not in spots]
    keep = {(*a, s["z"]) for s in p["stairs"] for a in v.steps(s)} | v.shafts() | {(*v.steps(s)[0], s["z"] + 1) for s in p["stairs"]}
    for k in p["edges"]:
        zz, x, y, s = k.split(",")
        e = v.edge(int(x), int(y), int(zz), s)
        if e and e["kind"] == "door":
            keep |= {(int(x), int(y), int(zz)), (int(x), int(y) - 1, int(zz)) if s == "N" else (int(x) - 1, int(y), int(zz))}
    for r, zz, piece in todo:
        for some in _bays(piece):
            _furnish_room(p, v, p["rooms"][r]["name"], zz, some, keep, rnd)
    return p


BAY = 1600  # squares: a hall bigger than this is furnished a part at a time, or the work grows with the square of its size


def _bays(piece: set) -> list[set]:
    if len(piece) <= BAY:
        return [piece]
    x0, y0, x1, y1 = min(q[0] for q in piece), min(q[1] for q in piece), max(q[0] for q in piece) + 1, max(q[1] for q in piece) + 1
    a, b = (x1 - x0) / max(1, round((x1 - x0) / 24)), (y1 - y0) / max(1, round((y1 - y0) / 24))
    out: dict = {}
    for x, y in piece:
        out.setdefault((int((x - x0) / a), int((y - y0) / b)), set()).add((x, y))
    return [out[k] for k in sorted(out)]


def _furnish_room(p: dict, v: View, name: str, z: int, piece: set, keep: set, rnd: random.Random) -> None:
    info = _room_info(name, is_home(p))
    used: dict = {}
    xs, ys = [q[0] for q in piece], [q[1] for q in piece]
    x0, x1, y0, y1 = min(xs) - 6, max(xs) + 6, min(ys) - 6, max(ys) + 6
    for t in p["things"]:
        if not (z - 3 <= t["z"] <= z and x0 <= t["x"] <= x1 and y0 <= t["y"] <= y1):
            continue
        for a, b, c, tile in decor.parts_of(t["tile"]):
            used.setdefault((t["x"] + a, t["y"] + b, t["z"] + c), []).append(tile)
    doors = [q for q in piece if (*q, z) in keep]
    # the switch: on a wall next to the door
    spot = min(((min((abs(q[0] - d[0]) + abs(q[1] - d[1]) for d in doors), default=0) or 9, q, d) for q in sorted(piece) for d in "NW"
                if (e := v.side(*q, z, d)) and e["kind"] == "wall"), default=None)
    if spot and not any("lightswitch" in tileprops.props(t) for q in piece for t in used.get((*q, z), ())):
        p["things"].append({"x": spot[1][0], "y": spot[1][1], "z": z, "tile": SWITCH[spot[2]]})
    if not info:
        return
    scale = min(2.5, max(.4, len(piece) / max(1, info["size"])))
    order, trade = [], not is_home(p) and name in _shops()
    holds = lambda q: "on" not in q and "container" in tileprops.props(q["tiles"][0][0])  # noqa: E731
    # what a shop lives by: the two kinds of shelves, counters and lockers such rooms have most of; without them there is nothing to find
    goods = sorted((q for q in info["things"] if q["each"] > 1.3 and holds(q)), key=lambda q: -q["share"] * q["each"])[:2] if trade else []
    set_ = _pews(p, info, z, piece, keep, used) if name == "church" else _stacks(p, info, z, piece, keep, used, rnd) if name in HALLS else ()
    for q in info["things"]:
        if q["name"] in set_:
            continue
        if not any(q is g for g in goods) and rnd.random() > (max(.75, q["share"]) if trade and q["each"] >= 4 else min(1, q["share"] * (1.6 if trade else min(1.3, max(.7, scale))))):
            continue
        many = q["each"] * (scale if q["each"] > 1.3 or len(piece) > 40 else 1)
        if q["each"] > 1.3 and not is_home(p):  # a hall far bigger than the game's: its shelves go on, not only the ones of a small shop
            many = q["each"] * min(9, max(scale, .8 * len(piece) / max(1, info["size"])))
        if any(q is g for g in goods):
            many = min(max(many, len(piece) / 9), max(3, len(piece) / 5))
        elif trade:
            many = min(many, max(1, len(piece) / 14))  # a few on show, with room to walk between them
        kinds, weight = zip(*q["tiles"])
        order.append(({**q, "tile": rnd.choices(kinds, weight)[0]}, max(1, int(many + rnd.random()))))
    # against a wall first, the biggest first; then what stands free, what goes to a partner, what lies on something
    size = lambda q: len(decor.parts_of(q["tile"]))  # noqa: E731
    order.sort(key=lambda o: ("on" in o[0], "front" in o[0], o[0].get("back", 0) < .6, -size(o[0])))
    room_left = int(len(piece) * .55)
    full = {k for k, ts in used.items() if any(_solid(t) for t in ts)}
    walk, sides = _Walk(v, z, piece, keep, full), {}
    for q, n in order:
        spots = _Spots(q, z, _stands(v, q, z, piece, keep, sides), used, full)
        for k in range(n := min(n, 120)):
            if not (got := _place(p, z, spots, walk, rnd)):
                break
            room_left -= got[0]
            if k < n - 1:
                spots.changed(got[1])
        if room_left <= 0:
            break


HALLS = {"warehouse", "weldingworkshop", "factory", "factorystorage", "storage", "storageunit"}
GOODS = ("Crate", "Cartbox", "Empty Pallet")


def _stacks(p: dict, info: dict, z: int, piece: set, keep: set, used: dict, rnd: random.Random) -> tuple:
    """The goods of a hall: double rows with ways between them and a break every few squares, each row of one kind; the walls are left
    for shelves and lockers. The names of what is settled by this; nothing in a room too small for rows."""
    kind = {q["name"]: q["tiles"][0][0] for q in info["things"] if q["name"] in GOODS and len(decor.parts_of(q["tiles"][0][0])) == 1}
    xs, ys = [q[0] for q in piece], [q[1] for q in piece]
    x0, y0, w, h = min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    across, along = min(w, h), max(w, h)
    if "Crate" not in kind or across < 9 or along < 10:
        return ()
    names, left = [n for n in GOODS if n in kind], 90  # so many chests at most: each is filled by the game
    turned = w > h
    first = 3 + (across - 6 - 2) % 5 // 2  # the rows stand in the middle of what is left between the ways
    for a in range(first, across - 3, 5):
        name = rnd.choices(names, (5, 3, 2)[:len(names)])[0]
        for b in range(3, along - 3):
            if (b - 3) % 8 > 5:
                continue
            if (b - 3) % 8 == 0 and rnd.random() < .25:
                name = rnd.choices(names, (5, 3, 2)[:len(names)])[0]
            for c in (a, a + 1):
                x, y = (x0 + b, y0 + c) if turned else (x0 + c, y0 + b)
                chest = name != "Empty Pallet"
                if c > across - 4 or (x, y) not in piece or (x, y, z) in keep or any(_solid(o) for o in used.get((x, y, z), ())) or rnd.random() < .12:
                    continue
                if any((x + i, y + j) not in piece for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))) or chest and not left:
                    continue
                left -= chest
                p["things"].append({"x": x, "y": y, "z": z, "tile": kind[name]})
                used.setdefault((x, y, z), []).append(kind[name])
    return tuple(names)


def _pews(p: dict, info: dict, z: int, piece: set, keep: set, used: dict) -> tuple:
    """The seats of a church: rows that look at the altar, with a way between them and along the walls. The names of what is
    settled by this; nothing in a room too small for rows."""
    kind = {q["name"]: _row_of(q["tiles"][0][0]) for q in info["things"] if q["name"] in ("Pew", "Altar")}
    if len(kind) < 2 or not {"N", "W"} <= set(kind["Pew"]["dirs"]) or not {"S", "E"} <= set(kind["Altar"]["dirs"]):
        return ()
    xs, ys = [q[0] for q in piece], [q[1] for q in piece]
    x0, y0, w, h = min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    north = h >= w  # they look north or west: the altar of the game is seen from the south and from the east only
    wide, deep = (w, h) if north else (h, w)
    if wide < 7 or deep < 8:
        return ()
    tile = lambda name, d: kind[name]["tiles"][kind[name]["dirs"].index(d)]  # noqa: E731
    pew, altar = tile("Pew", "N" if north else "W"), tile("Altar", "S" if north else "E")

    def put(t: str, across: int, along: int) -> None:
        x, y = (x0 + across, y0 + along) if north else (x0 + along, y0 + across)
        parts = decor.parts_of(t)
        a0, b0 = min(q[0] for q in parts), min(q[1] for q in parts)
        at = [(x + a - a0, y + b - b0) for a, b, c, _ in parts if c == 0]
        if all(s in piece and (*s, z) not in keep and not any(_solid(o) for o in used.get((*s, z), ())) for s in at):
            p["things"].append({"x": x - a0, "y": y - b0, "z": z, "tile": t})
            for a, b, c, o in parts:
                used.setdefault((x + a - a0, y + b - b0, z + c), []).append(o)
    put(altar, wide // 2 - 1, 1)
    half = (wide - 4) // 2  # beside the way in the middle, the ways along the walls left out
    for along in range(5, deep - 2, 2):
        for k in range(half // 3):
            put(pew, wide // 2 - 1 - 3 * (k + 1), along)
            put(pew, wide // 2 + 1 + 3 * k, along)
    return "Pew", "Altar"


def _stands(v, q, z, piece, keep, sides: dict) -> list[tuple]:
    """Where a thing can stand as far as walls and doors go: these do not change while a room is furnished. In the order of _place.
    sides = what is on each side of a square, kept for the whole room."""
    row, out = _row_of(q["tile"]), []
    order = sorted(piece)
    if not sides:
        sides |= {s: {e: v.side(*s, z, e) for e in STEP} for s in order}
    lies, wants, faces = "on" in q, q.get("back", 0) >= .6, "front" in q
    for t, d in zip(row["tiles"], row["dirs"]):
        parts = decor.parts_of(t)
        base = [(a, b) for a, b, c, _ in parts if c == 0]
        solid, many = any(_solid(tile) for *_, tile in parts), len(base) > 1
        inner = [(s, e) for s in base for e in STEP if many and (s[0] + STEP[e][0], s[1] + STEP[e][1]) in base]
        if back := BACK.get(d):
            behind = [s for s in base if (s[0] + STEP[back][0], s[1] + STEP[back][1]) not in base]
            next_to = [(s[0] + i * STEP[d][1], s[1] + i * STEP[d][0]) for s in base for i in (-1, 1)]
            before = [s for s in ((s[0] + STEP[d][0], s[1] + STEP[d][1]) for s in base) if s not in base]
        for x, y in order:
            at = [(x + a, y + b) for a, b in base]
            if many and not piece.issuperset(at) or not many and at and at[0] not in piece:
                continue
            if inner and any(sides[x + a, y + b][e] for (a, b), e in inner):
                continue
            plus, beside, ahead = 0.0, (), ()
            if not lies:
                if solid and any((*s, z) in keep for s in at):
                    continue
                if back:
                    wall = [sides[x + a, y + b][back] for a, b in behind]
                    if wants and not all(e and e["kind"] != "door" for e in wall):
                        continue
                    ahead = [(x + a, y + b, z) for a, b in before]
                    if not faces and any(s[:2] not in piece for s in ahead):
                        continue
                    beside = [(x + a, y + b, z) for a, b in next_to]
                    plus = .8 * sum(1 for e in wall if e and e["kind"] == "wall") / max(1, len(wall))
                elif q.get("back") is None and solid:
                    walls = sum(1 for s in at for e in sides[s].values() if e)
                    plus = (walls == 0) * 1.5 if many else walls * .4
            out.append((t, d, x, y, at, solid, plus, beside, ahead))
    return out


class _Spots:
    """How good every place of _stands is now. One more thing changes that only near itself, so the rest is not weighed again:
    a big shop puts a hundred shelves in thousands of places."""

    def __init__(self, q, z, stands: list, used: dict, full: set):
        self.q, self.z, self.stands, self.used, self.full = q, z, stands, used, full
        self.tiles, self.near = set(_row_of(q["tile"])["tiles"]), None
        self.worth = [self._weigh(s) for s in stands]

    def _weigh(self, stand) -> tuple | bool | None:
        """What is added to the chance; None = no place, False = no place either, but a number of chance is spent on it."""
        q, z, used, full = self.q, self.z, self.used, self.full
        _, d, _, _, at, solid, plus, beside, ahead = stand
        here = [tile for x, y in at if (x, y, z) in used for tile in used[x, y, z]]
        if "on" in q:
            return None if not here or any(_kind(h) != q["on"] for h in here) or (_facing(here[0]) or d) != d else (0, 0, 0)
        if here and (not solid or any((*s, z) in full for s in at)):
            return None
        if d not in BACK:
            return 0, plus, 0
        row = q["each"] > 1.6 and any(h in self.tiles and _facing(h) == d for s in beside for h in used.get(s, ()))  # counters and shelves make a row
        front = 0
        if "front" in q:
            if any(_kind(h) == q["front"] for s in ahead for h in used.get(s, ())):
                front = 5
            elif q.get("back", 0) < .6:
                return False
        elif any(s in full for s in ahead):
            return False
        return .7 * row, plus, front

    def changed(self, squares: list) -> None:
        if self.near is None:
            self.near = {}
            for n, (*_, at, _, _, beside, ahead) in enumerate(self.stands):
                for s in {*((*a, self.z) for a in at), *beside, *ahead}:
                    self.near.setdefault(s, []).append(n)
        for n in {n for s in squares for n in self.near.get(s, ())}:
            self.worth[n] = self._weigh(self.stands[n])

    def best(self, rnd):
        """The places from the best one on."""
        chance = rnd.random
        found = []
        for n, w in enumerate(self.worth):
            if w is not None:
                score = chance()
                if w:
                    found.append((-(score + w[0] + w[1] + w[2]), n))
        heapq.heapify(found)
        while found:
            yield self.stands[heapq.heappop(found)[1]]


def _place(p, z, spots: _Spots, walk: _Walk, rnd) -> tuple | None:
    """Put a thing where it fits best -> (how many solid tiles, the squares it took)."""
    used, full = spots.used, spots.full  # what lies on every square, the squares one cannot walk on
    for t, _, x, y, at, solid, *_ in spots.best(rnd):
        if solid and "on" not in spots.q and not walk.free(set(at)):
            continue
        p["things"].append({"x": x, "y": y, "z": z, "tile": t})
        parts = [((x + a, y + b, z + c), tile, _solid(tile)) for a, b, c, tile in decor.parts_of(t)]
        for s, tile, hard in parts:
            used.setdefault(s, []).append(tile)
            if hard:
                full.add(s)
        walk.less({s[:2] for s, _, hard in parts if hard and s[2] == z})
        return sum(hard for *_, hard in parts), [s for s, *_ in parts]
    return None


def _kind(tile: str) -> str:
    return tileprops.props(tile).get("CustomName") or tile


def _facing(tile: str) -> str:
    return tileprops.props(tile).get("Facing", "")


def _one_piece(v, z, free: set) -> bool:
    seen = {min(free)} if free else set()
    todo = list(seen)
    while todo:
        x, y = todo.pop()
        for d, (dx, dy) in STEP.items():
            o = (x + dx, y + dy)
            if o in free and o not in seen and not v.side(x, y, z, d):
                seen.add(o)
                todo.append(o)
    return len(seen) == len(free)


class _Walk:
    """The free floor of a room: does it stay in one piece, with everything that stands in reach, when one thing more is put there?"""

    def __init__(self, v, z, piece, keep, full: set):
        memo = v.__dict__
        holes = memo.setdefault("holes", {(*a, s["z"]) for s in v.p["stairs"] for a in v.steps(s)[1:4]} | v.shafts()) if "holes" not in memo else memo["holes"]
        holes = {q for q in piece if (*q, z) in holes}
        if holes:  # one walks round the stairs, not over them
            key = ("whole", z, min(piece))
            if key not in memo:
                memo[key] = _one_piece(v, z, piece - holes)
            holes = holes if memo[key] else set()
        self.open = {q for q in piece if (*q, z) not in full} - holes
        self.first = [q for q in sorted(self.open) if (*q, z) in keep]
        links = memo.setdefault("links", {})  # where one can go from a square: the walls do not change while a room is furnished
        for x, y in self.open:
            if (x, y, z) not in links:
                links[x, y, z] = [(x + dx, y + dy) for d, (dx, dy) in STEP.items() if (x + dx, y + dy) in piece and not v.side(x, y, z, d)]
        self.links, self.z, self.whole, self.safe = links, z, None, None

    def less(self, squares: set) -> None:
        """Something solid stands on these squares now."""
        if gone := squares & self.open:
            self.open -= gone
            self.whole = True if gone == self.safe else None  # free() has just seen that the rest is in one piece
        self.safe = None

    def _seen(self, free: set) -> set:
        start = next((q for q in self.first if q in free), None) or min(free)
        seen, todo, links, z = {start}, [start], self.links, self.z
        while todo:
            for o in links[(*todo.pop(), z)]:
                if o in free and o not in seen:
                    seen.add(o)
                    todo.append(o)
        return seen

    def _round(self, more: set) -> bool:
        """Can one walk round the thing right beside it? Then nothing is cut off (when the floor was in one piece before)."""
        xs, ys = [q[0] for q in more], [q[1] for q in more]
        near = {(x, y) for x in range(min(xs) - 1, max(xs) + 2) for y in range(min(ys) - 1, max(ys) + 2)} & self.open - more
        doors = {o for q in more for o in self.links[(*q, self.z)] if o in near}
        if not doors:
            return False
        start = min(doors)
        seen, todo = {start}, [start]
        while todo:
            for o in self.links[(*todo.pop(), self.z)]:
                if o in near and o not in seen:
                    seen.add(o)
                    todo.append(o)
        return doors <= seen

    def free(self, more: set) -> bool:
        self.safe = None
        if self.whole is None:
            self.whole = bool(self.open) and len(self._seen(self.open)) == len(self.open)
        if self.open <= more:
            return False
        if not (self.whole and more <= self.open and self._round(more)):
            left = self.open - more
            if len(self._seen(left)) < len(left):
                return False
        if not any((o := (q[0] + dx, q[1] + dy)) in self.open and o not in more for q in more for dx, dy in STEP.values()):
            return False
        self.safe = more & self.open
        return True


# ---------------------------------------------------------------- a building of the game as a plan

@lru_cache(maxsize=1)
def _openings() -> dict[str, tuple[str, str, str]]:
    """{door or window tile: (kind, side, its west tile)}"""
    out = {}
    for kind, prop in (("door", "door"), ("window", "window")):
        for t in _pair(kind, prop):
            s, i = _split(t)
            out[t], out[f"{s}_{i + 1}"] = (kind, "W", t), (kind, "N", t)
    return out


def _wall_like(p: dict) -> tuple[str, str]:
    """(sides, kind) of a wall tile that belongs to no full set of the game: a trailer's, a fence, a garage door's frame."""
    for kind, keys in (("wall", ("WallNW", "WallNWTrans")), ("window", ("WindowN", "WindowW")), ("door", ("DoorWallN", "DoorWallW")),
                       ("wall", ("WallN", "WallW", "WallNTrans", "WallWTrans"))):
        for q in keys:
            if q in p:
                q = q.replace("Trans", "")
                return "NW" if q == "WallNW" else q[-1], kind
    return "", "wall"


def from_squares(name: str, w: int, h: int, squares: dict, rooms: list[str], origin: dict | None = None) -> dict:
    """A plan of a building: squares {(x, y, z): (number of its room or -1, [tiles])}, x and y from its corner."""
    g, W, O = tileprops.game(), wall_tiles(), _openings()
    inside = {k: r for k, (r, _) in squares.items() if r >= 0 and 0 <= k[0] < w and 0 <= k[1] < h}
    zs = sorted({k[2] for k in inside}) or [0]
    floor, wall, outer = {}, {}, Counter()
    at: dict = {}  # (x, y, z, side) -> (wall or None, kind, tile)
    porch = lambda r: rooms[r] == PORCH  # noqa: E731
    in_ = lambda k: k in inside and not porch(inside[k])  # noqa: E731
    for k, (r, ts) in squares.items():
        for t in ts:
            p = g.get(t, {})
            if r >= 0 and "solidfloor" in p:
                floor.setdefault(r, Counter())[t] += 1
            if t in W:
                what, sides, kind = W[t]
                (wall.setdefault(r, Counter()) if in_(k) else outer)[what] += len(sides)
            else:
                what, (sides, kind) = "=" + t, _wall_like(p)
            for i, s in enumerate(reversed(sides)):  # a tile for both sides is kept on the west one
                if (*k, s) not in at or at[(*k, s)][0][0] == "=" and what[0] != "=":
                    at[(*k, s)] = ("=" if i and what[0] == "=" else what, kind, "none")
        for t in ts:
            if t in O and (*k, O[t][1]) in at:
                q = at[(*k, O[t][1])]
                if q[1] == O[t][0]:
                    at[(*k, O[t][1])] = (q[0], q[1], O[t][2])
    plan = {"name": name, "w": w, "h": h, "rooms": [], "levels": {}, "edges": {}, "things": [], "stairs": [], "extra": [], "floors": {}}
    if origin:
        plan["from"] = origin
    number = {}
    for r in sorted(set(inside.values())):
        st = room_style(rooms[r])
        number[r] = len(plan["rooms"]) + 1
        plan["rooms"].append({"name": rooms[r], "floor": floor[r].most_common(1)[0][0] if r in floor else st["floor"],
                              "wall": wall[r].most_common(1)[0][0] if r in wall else st["wall"]})
    for z in range(zs[0], zs[-1] + 1):
        plan["levels"][str(z)] = [[number.get(inside.get((x, y, z)), 0) for x in range(w)] for y in range(h)]
    top = lambda kind, out: Counter(q[2] for k, q in at.items() if q[1] == kind and q[2] != "none"  # noqa: E731
                                    and (in_(k[:3]) != in_((k[0], k[1] - 1, k[2]) if k[3] == "N" else (k[0] - 1, k[1], k[2]))) == out)
    plan["style"] = {}
    for key, c in (("outer", outer), ("door_out", top("door", True)), ("door_in", top("door", False)), ("window", top("window", True))):
        if c:
            plan["style"][key] = c.most_common(1)[0][0]
    v = View(clean(plan))
    edges = v.p["edges"]
    for z in v.zs:
        for y in range(h + 1):
            for x in range(w + 1):
                for s in "NW":
                    q, rule = at.get((x, y, z, s)), v.edge(x, y, z, s)
                    touches = in_((x, y, z)) or in_((x, y - 1, z) if s == "N" else (x - 1, y, z))
                    if not touches and not (q and ((x, y, z) in inside)):
                        continue
                    e, key = {}, f"{z},{x},{y},{s}"
                    if q is None:
                        if rule:
                            e = {"kind": "open"}
                    else:
                        if not rule or q[1] != "wall":
                            e = {"kind": q[1]}
                        edges[key] = {"kind": q[1]}
                        made = v.edge(x, y, z, s)
                        del edges[key]
                        if q[0] != made["wall"]:
                            e = {"kind": q[1], "wall": q[0]}
                        if q[1] != "wall" and (q[2] if q[2] != "none" else None) != made["tile"]:
                            e["tile"] = q[2]
                    if e:
                        plan["edges"][key] = e
    raw = {(k[:3], q[0][1:]) for k, q in at.items() if q[0][0] == "="}
    sets = stair_sets()
    first = {q[d][0]: (n, d) for n, q in sets.items() for d in "NW"}
    steps = {t for q in sets.values() for d in "NW" for t in q[d]}
    lattice = {k: list(ts) for k, (r, ts) in squares.items()}
    used: Counter = Counter()
    roof: dict = {}
    for k in sorted(squares, key=lambda q: (q[2], q[1], q[0])):
        r, ts = squares[k]
        x, y, z = k
        home = 0 <= x <= w and 0 <= y <= h and (z <= zs[-1]) and (k in inside or z < 0 or any(
            in_(o) for o in ((x - 1, y, z), (x, y - 1, z), (x - 1, y - 1, z))))
        laid = False
        own = plan["rooms"][number[r] - 1]["floor"] if k in inside else ""
        for i, t in enumerate(ts):
            p = g.get(t, {})
            if used[(k, t)]:
                used[(k, t)] -= 1
                continue
            if not home or z > 0 and t.startswith(("roofs_", "walls_exterior_roofs", "ceilings_")):
                if z > 0:
                    roof.setdefault(k, []).append(t)
                continue
            if t in first:
                n, d = first[t]
                plan["stairs"].append({"x": x - (d == "W"), "y": y - (d == "N"), "z": z, "dir": d, "set": n})
                continue
            if t in steps or t in W or (k, t) in raw or t in O and (*k, O[t][1]) in at or "WallSE" in p and t.startswith("walls_"):
                continue
            if k in inside and "solidfloor" in p and not laid:
                laid = True
                if t != own:
                    plan["floors"][f"{z},{x},{y}"] = "none" if z == 0 and t.startswith("blends_") else t
                continue
            parts = decor.parts_of(t)
            whole = parts[0][3] == t and all(q in lattice.get((x + a, y + b, z + c), ()) for a, b, c, q in parts)
            if k in inside and whole and not t.startswith(decor._NOT) and not any(q in p for q in decor._WALLS):
                plan["things"].append({"x": x, "y": y, "z": z, "tile": t})
                for a, b, c, q in parts[1:]:
                    used[((x + a, y + b, z + c), q)] += 1
            elif k in inside and not (z == 0 and t.startswith("blends_")) or k not in inside and not ("solidfloor" in p and not ("FloorOverlay" in p or t.startswith("floors_") and ((*k, "W") in at or (*k, "N") in at)) or t.startswith(("blends_", "vegetation", "e_", "d_", "street_"))):
                plan["extra"].append([x, y, z, t])
        if k in inside and not laid:
            plan["floors"][f"{z},{x},{y}"] = "none"
    slopes = Counter(_split(t)[0] for ts in roof.values() for t in ts if t.startswith("roofs_30_"))
    flat = Counter(t for ts in roof.values() for t in ts if "solidfloor" in g.get(t, {}) and t != CEILING)
    plan["roof"] = {"type": "keep" if roof else "none"}
    if slopes:
        plan["roof"]["sheet"] = slopes.most_common(1)[0][0]
    if flat:
        plan["roof"]["flat"] = flat.most_common(1)[0][0]
    plan["old_roof"] = [[*k, ts] for k, ts in roof.items()]
    return clean(plan)


def from_game(x: int, y: int, mod_id: str | None = None, map_folder: str = "Muldraugh, KY") -> dict:
    """The building of the game's map on a square, as a plan (with mod_id: as it is in the mod)."""
    from . import house_copy, placement
    b = placement.building_at(x, y, map_folder, mod_id)
    if not b:
        raise ValueError(f"На {x},{y} немає будівлі")
    bx, by, w, h = b["bbox"]
    if w > MAX or h > MAX:
        raise ValueError(f"Завелика будівля: редактор бере до {MAX}×{MAX} квадратів")
    cx, cy = b["cell"]
    C = house_copy.C
    hdr, _ = placement._cell(cx, cy, map_folder, mod_id)
    ids = next(q for q in hdr.buildings if any(cx * C + a <= x < cx * C + a + rw and cy * C + c <= y < cy * C + c + rh
                                               for i in q for a, c, rw, rh in hdr.rooms[i].rects))
    own = {i: k for k, i in enumerate(ids)}
    squares = {}
    for px in range(cx, (bx + w) // C + 1):
        for py in range(cy, (by + h) // C + 1):
            d = placement._cell(px, py, map_folder, mod_id)
            if not d:
                continue
            pack = d[1]
            for X in range(max(bx, px * C), min(bx + w + 1, (px + 1) * C)):
                for Y in range(max(by, py * C), min(by + h + 1, (py + 1) * C)):
                    for z in range(pack.min_level, pack.max_level + 1):
                        e = house_copy._get(pack, X - px * C, Y - py * C, z)
                        if e and e[1]:
                            squares[(X - bx, Y - by, z)] = (own.get(e[0], -1) if (px, py) == (cx, cy) else -1, list(e[1]))
    # rooms that go over the edge of the cell are known by their rectangles only
    for i, k in own.items():
        for a, c, rw, rh in hdr.rooms[i].rects:
            for X in range(cx * C + a, cx * C + a + rw):
                for Y in range(cy * C + c, cy * C + c + rh):
                    q = squares.get((X - bx, Y - by, hdr.rooms[i].level))
                    if q and q[0] < 0:
                        squares[(X - bx, Y - by, hdr.rooms[i].level)] = (k, q[1])
    return from_squares(b["type"], w, h, squares, [hdr.rooms[i].name for i in ids], {"map": [bx, by], "at": [x, y], "corner": [bx, by]})


def from_basement(name: str) -> dict:
    """A basement or bunker of the game as a plan; its top floor is -1."""
    from . import basements, pzby
    d = basements._parse_vanilla()["basements"].get(name)
    if not d:
        raise ValueError(f"unknown basement {name!r}")
    r = pzby.read(basements.pzby_file(name, d))
    where = {(a + i, c + j, level): n for n, (_, level, rects, _) in enumerate(r["rooms"]) for a, c, w, h in rects for i in range(w) for j in range(h)}
    used = [k for k in r["squares"]] or [(0, 0, 0)]
    w, h = max(k[0] for k in used) + 1, max(k[1] for k in used) + 1
    if w > MAX or h > MAX:
        raise ValueError(f"Завелика будівля: редактор бере до {MAX}×{MAX} квадратів")
    squares = {(x, y, z - r["levels"]): (where.get((x, y, z), -1), ts) for (x, y, z), ts in r["squares"].items()}
    return from_squares(name, w, h, squares, [q[0] for q in r["rooms"]], {"basement": name})


def is_basement(plan: dict) -> bool:
    """Everything is under the ground and stairs come up to it: the game can put it like its own basements."""
    return all(int(z) < 0 or not any(map(any, g)) for z, g in plan["levels"].items()) and any(s["z"] == -1 for s in plan["stairs"])


def write_basement(plan: dict, path) -> dict:
    """The plan as the game's basement file; -> its definition for the Basements API."""
    from . import pzby
    b = build(plan, roof=False)
    low = min(k[2] for k in b["squares"])
    levels = -low
    s = next(s for s in plan["stairs"] if s["z"] == -1)
    sq = {(x, y, z + levels): ts for (x, y, z), (_, ts) in b["squares"].items() if z < 0}
    w, h = max(k[0] for k in sq) + 1, max(k[1] for k in sq) + 1
    rooms = [(n, z + levels, rects, []) for n, z, rects, _ in b["rooms"] if z < 0]
    pzby.write(path, w, h, levels, rooms, [list(range(len(rooms)))], sq)
    n = s["dir"] == "N"
    return {"pzby": str(path), "width": w, "height": h, "stairx": s["x"] + (not n), "stairy": s["y"] + n, "stairDir": s["dir"], "levels": levels}


def top(plan: dict) -> tuple[int, int, str]:
    """The highest square of the stairs from -1 to the ground and where they go up: the point the game places a basement by."""
    s = next((s for s in plan["stairs"] if s["z"] == -1), None)
    if not s:
        raise ValueError("У підвалу немає сходів нагору")
    return s["x"] + (s["dir"] == "W"), s["y"] + (s["dir"] == "N"), s["dir"]


def _moved_over(p: dict, dx: int, dy: int, w: int, h: int, rooms: int = 0) -> dict:
    """The parts of a plan on a sheet of w x h, dx, dy further, with room numbers from `rooms` on."""
    def key(k):
        z, x, y, *s = k.split(",")
        return ",".join([z, str(int(x) + dx), str(int(y) + dy), *s])
    out = {"levels": {}, "edges": {key(k): dict(e) for k, e in p["edges"].items()}, "floors": {key(k): t for k, t in p.get("floors", {}).items()}}
    for z, g in p["levels"].items():
        new = [[0] * w for _ in range(h)]
        for y, row in enumerate(g):
            for x, v in enumerate(row):
                if v:
                    new[y + dy][x + dx] = v + rooms
        out["levels"][z] = new
    for k in ("things", "stairs"):
        out[k] = [{**q, "x": q["x"] + dx, "y": q["y"] + dy} for q in p[k]]
    for k in ("extra", "old_roof"):
        out[k] = [[q[0] + dx, q[1] + dy, *q[2:]] for q in p.get(k, [])]
    return out


def join(house: dict, under: dict, x: int, y: int) -> dict:
    """A house and a basement or bunker as one building; the top of the basement's stairs comes on x, y of the house's sheet."""
    tx, ty, _ = top(under)
    dx, dy = x - tx, y - ty
    ax, ay = max(0, -dx), max(0, -dy)
    w, h = max(house["w"], dx + under["w"]) + ax, max(house["h"], dy + under["h"]) + ay
    if w > MAX or h > MAX:
        raise ValueError(f"Завелика будівля: редактор бере до {MAX}×{MAX} квадратів")
    a, b = _moved_over(house, ax, ay, w, h), _moved_over(under, dx + ax, dy + ay, w, h, len(house["rooms"]))
    b["levels"] = {z: g for z, g in b["levels"].items() if int(z) < 0}
    for z, g in b["levels"].items():
        old = a["levels"].get(z)
        if old and any(p and q for r, s in zip(old, g) for p, q in zip(r, s)):
            raise ValueError("Під будинком уже є підвал на цьому місці")
        a["levels"][z] = [[p or q for p, q in zip(r, s)] for r, s in zip(old, g)] if old else g
    v = View(under)
    for k, e in under["edges"].items():  # doors and windows keep their look: the house may have another style
        z, i, j, s = k.split(",")
        q = v.edge(int(i), int(j), int(z), s) if int(z) < 0 else None
        if q and q["tile"] and not e.get("tile"):
            b["edges"][f"{z},{int(i) + dx + ax},{int(j) + dy + ay},{s}"]["tile"] = q["tile"]
    low = lambda k: int(k.split(",")[0]) < 0  # noqa: E731
    for k in ("edges", "floors"):
        a[k].update({q: t for q, t in b[k].items() if low(q)})
    for k in ("things", "stairs"):
        a[k] += [q for q in b[k] if q["z"] < 0]
    a["extra"] += [q for q in b["extra"] if q[2] < 0]
    p = {**house, **a, "w": w, "h": h, "rooms": house["rooms"] + under["rooms"],
         "off": [q + d for q, d in zip(house.get("off") or [0, 0], (ax, ay))]}
    if not p["old_roof"]:
        del p["old_roof"]
    if (p.get("from") or {}).get("map"):
        p["from"] = {**p["from"], "map": [p["from"]["map"][0] - ax, p["from"]["map"][1] - ay]}
    p = clean(p)
    hole = View(p).shafts()  # nothing stands over the stairs
    size = lambda t: decor.parts_of(t["tile"])  # noqa: E731
    p["things"] = [t for t in p["things"] if t["z"] != 0 or not any((t["x"] + i, t["y"] + j, k) in hole for i, j, k, _ in size(t))]
    p["extra"] = [q for q in p.get("extra", []) if q[2] != 0 or tuple(q[:3]) not in hole]
    return clean(p)


def places_under(house: dict, under: dict, dir: str = "", limit: int = 25) -> list[dict]:
    """Where the stairs of a basement can come up in a house, the best first: [{x, y, dir}] for join."""
    v, out = View(house), []
    zone = [k for k in v.at_ if k[2] == 0 and v.room(*k) is not None]
    if not zone:
        return []
    mx, my = sum(k[0] for k in zone) / len(zone), sum(k[1] for k in zone) / len(zone)
    busy = {(t["x"] + i, t["y"] + j) for t in house["things"] if t["z"] == 0 for i, j, k, _ in decor.parts_of(t["tile"]) if k == 0}
    taken = {(*q, s["z"]) for s in house["stairs"] for q in v.steps(s)} | v.shafts()
    near = {(x + a, y + b) for z, x, y, s in (k.split(",") for k in house["edges"]) if z == "0" for x, y in [(int(x), int(y))]
            if (e := v.edge(x, y, 0, s)) and e["kind"] == "door" for a, b in ((0, 0), (0, -1) if s == "N" else (-1, 0))}
    own = top(under)[2]
    for d in ("N", "W") if not dir else (dir,):
        for x, y, _ in zone:
            q = v.steps({"x": x, "y": y, "dir": d})
            if any(v.room(*a, 0) is None or (*a, 0) in taken for a in q) or any(v.side(*a, 0, "S" if d == "N" else "E") for a in q[:4]):
                continue
            cost = 6 * sum(a in busy for a in q) + 8 * sum(a in near for a in q[1:]) + 30 * (d != own) + (abs(x - mx) + abs(y - my)) / 10
            out.append((cost, {"x": q[1][0], "y": q[1][1], "dir": d}))
    return [q for _, q in sorted(out, key=lambda q: q[0])[:limit]]


def _twin(tile: str) -> str | None:
    """The tile beside this one in its sheet that is the same thing on the other side of a square (north - west)."""
    want = {re.sub(r"(?<=[a-z])[NW](?=$|Trans)", lambda m: "W" if m[0] == "N" else "N", k) for k in tileprops.props(tile)}
    if not tile or want == set(tileprops.props(tile)):
        return None
    sheet, i = _split(tile)
    return next((q for d in (-1, 1) if tileprops.exists(q := f"{sheet}_{i + d}") and set(tileprops.props(q)) == want), None)


def transpose(plan: dict) -> dict:
    """The building turned: what looked north looks west. Rooms, walls, doors, stairs and furniture with a turned variant follow."""
    from .plan_api import _thing
    swap = {"N": "W", "W": "N", "S": "E", "E": "S", "": ""}
    p = {**plan, "w": plan["h"], "h": plan["w"], "off": (plan.get("off") or [0, 0])[::-1]}
    p["levels"] = {z: [list(q) for q in zip(*g)] for z, g in plan["levels"].items()}
    key = lambda k: (lambda z, x, y, s: f"{z},{y},{x},{swap[s]}")(*k.split(","))  # noqa: E731
    p["edges"] = {}
    for k, e in plan["edges"].items():
        e = dict(e)
        if e.get("wall", "")[:1] == "=":  # one odd tile: a railing has a turned twin beside it in the sheet, most others have none
            if twin := _twin(e["wall"][1:]):
                e["wall"] = "=" + twin
            else:
                del e["wall"]
        p["edges"][key(k)] = e
    p["floors"] = {(lambda z, x, y: f"{z},{y},{x}")(*k.split(",")): t for k, t in plan.get("floors", {}).items()}
    p["stairs"] = [{**s, "x": s["y"], "y": s["x"], "dir": swap[s["dir"]]} for s in plan["stairs"]]
    p["things"] = []
    for t in plan["things"]:
        i = _thing(t["tile"])
        w, h = (max(v[a] for v in i["parts"]) + 1 for a in (0, 1))
        want = swap.get(i["dir"], "")
        new = next((q for q in i["turns"] if want and _facing(q) == want), t["tile"])
        nw, nh = (max(v[a] for v in decor.parts_of(new)) + 1 for a in (0, 1))
        if (nw, nh) == (h, w):
            p["things"].append({"x": t["y"], "y": t["x"], "z": t["z"], "tile": new})
    p["extra"] = [[y, x, z, t] for x, y, z, t in plan.get("extra", []) if "attachedW" not in tileprops.props(t) and "attachedN" not in tileprops.props(t)]
    p.pop("old_roof", None)
    roof = plan["roof"]
    p["roof"] = {**roof, "type": "gable" if roof["type"] == "keep" else roof["type"], "side": swap[roof["side"]],
                 "ridge": {"NS": "EW", "EW": "NS"}.get(roof["ridge"], "")}
    return clean(p)
