"""The game's basement files (.pzby): read them and write our own.

Little-endian ints: PZBY, version, tile names (lines), width and height in chunks of 8, levels; rooms (name, level from the
bottom, rects, objects), buildings (room numbers); a table of chunk positions (8 bytes each); then for every chunk two runs over
level, x, y: attributes (1 keep the floor that is there, 2 walls, 4 the rest) and tiles. A run is -1, n = n empty squares or
1 + count, values.
"""
from __future__ import annotations

import struct
from pathlib import Path

N = 8


def read(path) -> dict:
    """{w, h, levels, rooms [(name, level, rects, objects)], buildings, squares {(x, y, level): [tiles]}, attributes}"""
    b, o = Path(path).read_bytes(), 4
    if b[:4] != b"PZBY":
        raise ValueError("Це не файл підвалу гри (.pzby)")

    def i32():
        nonlocal o
        v, = struct.unpack_from("<i", b, o)
        o += 4
        return v

    def line():
        nonlocal o
        e = b.index(b"\n", o)
        s, o = b[o:e].decode("utf-8", "replace").strip(), e + 1
        return s
    version = i32()
    names = [line() for _ in range(i32())]
    w, h, levels = i32(), i32(), i32()
    rooms = []
    for _ in range(i32()):
        name, level = line(), i32()
        rects = [(i32(), i32(), i32(), i32()) for _ in range(i32())]
        rooms.append((name, level, rects, [(i32(), i32(), i32()) for _ in range(i32())]))
    buildings = [[i32() for _ in range(i32())] for _ in range(i32())]
    table, squares, attributes = o, {}, {}
    for cy in range(h):
        for cx in range(w):
            o, = struct.unpack_from("<i", b, table + (cy * w + cx) * 8)
            for out in (attributes, squares):
                skip = 0
                for z in range(levels):
                    for x in range(N):
                        for y in range(N):
                            if skip:
                                skip -= 1
                                continue
                            n = i32()
                            if n == -1:
                                skip = i32()
                                if skip > 0:
                                    skip -= 1
                                    continue
                            vals = [i32() for _ in range(n - 1)] if n > 1 else []
                            if vals:
                                out[(cx * N + x, cy * N + y, z)] = [names[v] for v in vals] if out is squares else vals[0]
    return {"version": version, "w": w * N, "h": h * N, "levels": levels, "rooms": rooms, "buildings": buildings,
            "squares": squares, "attributes": attributes}


def write(path, w: int, h: int, levels: int, rooms: list, buildings: list, squares: dict, attributes: dict | None = None,
          version: int = 0) -> None:
    names = sorted({t for ts in squares.values() for t in ts})
    num = {t: i for i, t in enumerate(names)}
    cw, ch = -(-w // N), -(-h // N)
    out = bytearray(b"PZBY")

    def i32(*vs):
        out.extend(struct.pack(f"<{len(vs)}i", *vs))
    i32(version, len(names))
    for t in names:
        out.extend(t.encode("utf-8") + b"\n")
    i32(cw, ch, levels, len(rooms))
    for name, level, rects, objects in rooms:
        out.extend(name.encode("utf-8") + b"\n")
        i32(level, len(rects), *(v for r in rects for v in r))
        i32(len(objects), *(v for q in objects for v in q))
    i32(len(buildings))
    for q in buildings:
        i32(len(q), *q)
    table = len(out)
    out.extend(bytes(cw * ch * 8))
    for cy in range(ch):
        for cx in range(cw):
            struct.pack_into("<q", out, table + (cy * cw + cx) * 8, len(out))
            for src in ({k: [v] for k, v in (attributes or {}).items() if v}, squares):
                empty = 0
                for z in range(levels):
                    for x in range(N):
                        for y in range(N):
                            q = src.get((cx * N + x, cy * N + y, z))
                            if not q:
                                empty += 1
                                continue
                            if empty:
                                i32(-1, empty)
                                empty = 0
                            i32(len(q) + 1, *(q if src is not squares else [num[t] for t in q]))
                if empty:
                    i32(-1, empty)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(out)
