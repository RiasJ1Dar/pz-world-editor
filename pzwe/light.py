"""How light falls on a part of the map: counted by the installed game's own lighting library, not guessed.

The squares are the map as the project leaves it. Doors of the map are shut, as when a new world begins. Lamps of the map
and the lights of its rooms shine when there is power; street lamps only when it is dark. A basement of the game's list
appears only in the game, so it is not known here.
"""
from __future__ import annotations

import struct
import threading
import time as clock
from functools import lru_cache

from . import jvm, lotsrc, placement, tileprops

FLOOR, SOLID, WALL_N, WALL_W, WIN_N, WIN_W, DOOR_N, DOOR_W, OPEN, STAIRS, SKY = (1 << i for i in range(11))
SIZES = (16, 32, 64)
HALO = 24  # squares around the shown part whose lamps still reach it (the longest lamp of the map: 24)
LEVELS = 3
FRAMES = 3  # the light no longer changes after that
SKIES = {"day": (1.0, 1.0, 1.0), "evening": (.5, .38, .32), "night": (.18, .18, .18)}
_busy = threading.Lock()


@lru_cache(maxsize=None)
def _flags(tile: str) -> int:
    p = tileprops.props(tile)
    f = FLOOR if tileprops.is_floor(tile) else 0
    if ("solid" in p or "blocksight" in p) and "tree" not in p:  # the game itself lets light through trees
        f |= SOLID
    if any(k.startswith("stairs") for k in p):
        f |= STAIRS
    for d, wall, win, door in (("N", WALL_N, WIN_N, DOOR_N), ("W", WALL_W, WIN_W, DOOR_W)):
        if f"door{d}" in p:
            f |= door
        elif f"window{d}" in p:
            f |= win
        elif any(k in p for k in (f"Wall{d}", "WallNW", f"collide{d}")) and not any(
                k in p for k in (f"transparent{d}", f"Wall{d}Trans", "WallNWTrans", f"Window{d}", f"DoorWall{d}", f"Hoppable{d}")):
            f |= wall
    return f


@lru_cache(maxsize=None)
def _lamp(tile: str):
    """(r, g, b, radius, only in the dark) of a lamp tile, "room" for a switch of its room, None for the rest."""
    p = tileprops.props(tile)
    if "lightR" in p:
        c = [int(p.get(k) or 0) / 255 for k in ("lightR", "lightG", "lightB")]
        return (*c, int(p.get("LightRadius") or 8), "streetlight" in p) if any(c) else None
    return "room" if "lightswitch" in p else None


def _sky(time: str, sky) -> tuple[float, float, float]:
    if sky:
        c = [int(sky.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)] if isinstance(sky, str) else [float(v) for v in sky]
        if len(c) != 3 or not all(0 <= v <= 1 for v in c):
            raise ValueError("Колір неба: три числа від 0 до 1")
        return tuple(c)
    if time not in SKIES:
        raise ValueError(f"Час доби: {', '.join(SKIES)}")
    return SKIES[time]


def scene(x: int, y: int, z: int, size: int, time: str, power: bool, project: dict | None) -> dict:
    """What the library needs: squares around the shown part, rooms and lamps."""
    ox, oy = x - size // 2, y - size // 2
    x0, y0 = (ox - HALO) // 8 * 8, (oy - HALO) // 8 * 8
    w, h = -(-(ox + size + HALO - x0) // 8) * 8, -(-(oy + size + HALO - y0) // 8) * 8
    z0, C, p = z - 1, lotsrc.CELL, project or {}
    flags, rooms, lamps, lit, switches = [-1] * (w * h * LEVELS), [0] * (w * h * LEVELS), [], [], set()
    dark, known = time != "day", 0
    for cx in range(x0 // C, (x0 + w - 1) // C + 1):
        for cy in range(y0 // C, (y0 + h - 1) // C + 1):
            data = placement._cell(cx, cy, "Muldraugh, KY", p.get("mod_id")) if cx >= 0 and cy >= 0 else None
            if not data:
                continue
            hdr, pack = data
            known += 1
            owner = {r: b for b, rs in enumerate(hdr.buildings) for r in rs}
            code, near = {}, []
            for i, r in enumerate(hdr.rooms):
                if r.name == "emptyoutside" or not z0 <= r.level < z0 + LEVELS:
                    continue
                rects = [(a + cx * C, b + cy * C, rw, rh) for a, b, rw, rh in r.rects]
                if not any(a < x0 + w and a + rw > x0 and b < y0 + h and b + rh > y0 for a, b, rw, rh in rects):
                    continue
                code[i] = (1 + (known << 12) + owner.get(i, len(hdr.buildings)) << 12) | (len(code) % 4095 + 1)
                near.append((i, r.level, rects))
                for a, b, rw, rh in rects:
                    for Y in range(max(b, y0), min(b + rh, y0 + h)):
                        k = ((r.level - z0) * h + Y - y0) * w
                        for X in range(max(a, x0), min(a + rw, x0 + w)):
                            rooms[k + X - x0] = code[i]
            for Y in range(max(y0, cy * C), min(y0 + h, (cy + 1) * C)):
                for X in range(max(x0, cx * C), min(x0 + w, (cx + 1) * C)):
                    lx, ly = X - cx * C, Y - cy * C
                    chunk = pack.chunks[lotsrc.chunk_index(lx // 8, ly // 8)]
                    under = False
                    for Z in range(pack.max_level, z0 - 1, -1):
                        e = chunk.get(lotsrc._pos(Z, lx % 8, ly % 8, pack.min_level)) if Z >= pack.min_level else None
                        if not e or not e[1]:
                            continue
                        f = 0
                        for t in e[1]:
                            f |= _flags(t)
                        if Z < z0 + LEVELS:
                            k = ((Z - z0) * h + Y - y0) * w + X - x0
                            flags[k] = f | (0 if under or Z < 0 else SKY)
                            for t in e[1]:
                                q = _lamp(t)
                                if q == "room":
                                    switches.add(rooms[k])
                                elif q and power and (dark or not q[4]):
                                    lamps.append((X, Y, Z, q[3], *q[:3]))
                        under = under or bool(f & FLOOR)
            if power:
                lit += [(code[i], a, b, lv, rw, rh) for i, lv, rects in near if code[i] in switches for a, b, rw, rh in rects]
    if not known:
        raise ValueError("Місце лежить поза картою гри.")
    at = lambda X, Y, Z: ((Z - z0) * h + Y - y0) * w + X - x0  # noqa: E731
    for o in p.get("objects", []):
        X, Y, Z = o["x"], o["y"], o["z"]
        if not (x0 <= X < x0 + w and y0 <= Y < y0 + h and z0 <= Z < z0 + LEVELS):
            continue
        if o["kind"] == "door" and flags[at(X, Y, Z)] >= 0:
            flags[at(X, Y, Z)] |= (DOOR_N if o["dir"] == "N" else DOOR_W) | (OPEN if o.get("open") else 0)
        if o.get("color") and (power or o.get("power") != "grid"):
            lamps.append((X, Y, Z, o["radius"], *o["color"]))
    return {"x0": x0, "y0": y0, "z0": z0, "w": w, "h": h, "ox": ox, "oy": oy, "flags": flags, "rooms": rooms,
            "lamps": lamps, "lit": lit}


def pack(s: dict, size: int, oz: int, sky) -> bytes:
    n = len(s["flags"])
    top = sum(round(c * 255) << 8 * i for i, c in enumerate(sky))
    b = struct.pack("<13i2f", FRAMES, s["x0"] // 8, s["y0"] // 8, s["w"], s["h"], s["z0"], LEVELS, s["ox"] - s["x0"],
                    s["oy"] - s["y0"], size, size, oz, top, 1.0, 0.0)
    b += struct.pack(f"<{n}h", *s["flags"]) + struct.pack(f"<{n}i", *s["rooms"])
    b += struct.pack("<i", len(s["lamps"])) + b"".join(
        struct.pack("<4i3f", *q[:3], min(q[3], 20), *q[4:]) for q in s["lamps"])  # the game's limit too
    return b + struct.pack("<i", len(s["lit"])) + b"".join(struct.pack("<6i", *q) for q in s["lit"])


def compute(x: int, y: int, z: int = 0, size: int = 32, time: str = "night", sky=None, power: bool = True,
            project: dict | None = None) -> dict:
    """The light of size x size squares around x, y: colors[row][column] = [r, g, b] 0…1, or None where there is
    no square or the library could not look (unseen: how many of those)."""
    if size not in SIZES:
        raise ValueError(f"Розмір ділянки: {', '.join(map(str, SIZES))}")
    if not -32 <= z <= 31:
        raise ValueError("Рівень: від -32 до 31")
    top = _sky(time, sky)
    if not _busy.acquire(blocking=False):
        raise ValueError("Освітлення вже рахується: зачекайте мить.")
    try:
        start = clock.time()
        s = scene(x, y, z, size, time, power, project)
        d = struct.unpack(f"<{size * size * 4}f", jvm.run("WorldEdLight", "Lighting64.dll", pack(s, size, z, top), 30))
    finally:
        _busy.release()
    rows = [[None if d[k + 3] <= 0 else [round(v, 3) for v in d[k:k + 3]] for k in range(j * size * 4, (j + 1) * size * 4, 4)]
            for j in range(size)]
    seen = [max(c) for r in rows for c in r if c]
    return {"x": s["ox"], "y": s["oy"], "z": z, "size": size, "time": time, "sky": [round(v, 3) for v in top], "power": power,
            "colors": rows, "lamps": len(s["lamps"]), "rooms": len({q[0] for q in s["lit"]}),
            "unseen": sum(d[k] == 0 for k in range(3, len(d), 4)), "brightest": max(seen, default=0), "dark": round(sum(v <= max(top) + .03 for v in seen) / max(1, len(seen)), 3),
            "ms": round((clock.time() - start) * 1000)}
