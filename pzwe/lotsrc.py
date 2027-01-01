"""Compiled lots (X_Y.lotheader, world_X_Y.lotpack, chunkdata_X_Y.bin) through the
editor's text sources (*.source).

Format (written by PZ Mapping Tools, lotsourcefiles.cpp):
  lotheader: tile names, rooms (name, level, rects x,y,w,h in cell tiles, objects),
             buildings (room ids), zombie density per chunk.
  lotpack:   1024 chunks (32x32 of 8x8 squares); line "z,x,y = room : tile, tile"
             with x,y inside the chunk.
The text is rewritten exactly the way the editor writes it, so an unchanged
parse/write round-trips byte for byte.
"""
from __future__ import annotations

import fnmatch
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .backup import backup_files, new_stamp, write_text_with_backup
from .config import GAME_MAPS, check_readable, check_writable

CHUNK = 8
CHUNKS_PER_SIDE = 32
CELL = CHUNK * CHUNKS_PER_SIDE  # 256
_CELL_RE = re.compile(r"^(-?\d+)_(-?\d+)\.lotheader$")


def names(x: int, y: int) -> dict:
    return {"header": f"{x}_{y}.lotheader", "pack": f"world_{x}_{y}.lotpack", "chunkdata": f"chunkdata_{x}_{y}.bin"}


def cells_in(directory) -> list[tuple[int, int]]:
    d = Path(directory)
    out = []
    for f in d.iterdir():
        m = _CELL_RE.match(f.name)
        if m:
            out.append((int(m.group(1)), int(m.group(2))))
    return sorted(out)


def chunk_index(cx: int, cy: int) -> int:
    return cx * CHUNKS_PER_SIDE + cy


# ---------------------------------------------------------------- header

@dataclass
class Room:
    name: str
    level: int
    rects: list[tuple[int, int, int, int]]
    objects: list[tuple[int, int, int]]


@dataclass
class Header:
    version: int
    min_level: int
    max_level: int
    tiles: list[str]
    rooms: list[Room]
    buildings: list[list[int]]
    density_text: str  # "zombieDensity = 1024\n{ ... }\n", kept verbatim
    guests: list[Room] = field(default_factory=list)  # rooms of houses that stand over the edge and belong to the next cell: not in the file
    guests: list[Room] = field(default_factory=list)  # rooms of houses that stand over the edge and belong to the next cell: not in the file


class _Lines:
    def __init__(self, text: str):
        self.lines = text.split("\n")
        self.i = 0

    def next(self) -> str:
        line = self.lines[self.i].strip() if self.i < len(self.lines) else ""
        self.i += 1
        return line

    def expect(self, s: str):
        got = self.next()
        if got != s:
            raise ValueError(f"line {self.i}: expected {s!r}, got {got!r}")

    def number(self, key: str) -> int:
        got = self.next()
        k, _, v = got.partition("=")
        if k.strip() != key:
            raise ValueError(f"line {self.i}: expected {key} = N, got {got!r}")
        return int(v.strip())

    def value(self, key: str) -> str:
        got = self.next()
        k, _, v = got.partition("=")
        if k.strip() != key:
            raise ValueError(f"line {self.i}: expected {key} = ..., got {got!r}")
        return v.strip()


def parse_header(text: str) -> Header:
    L = _Lines(text)
    L.expect("lotheader")
    version = L.number("version")
    L.number("chunkWidth"); L.number("chunkHeight")
    mn, mx = L.number("minLevel"), L.number("maxLevel")
    n = L.number("tiles"); L.expect("{")
    tiles = [L.next() for _ in range(n)]
    L.expect("}")
    rooms = []
    n = L.number("rooms"); L.expect("{")
    for i in range(n):
        L.expect(f"room {i}"); L.expect("{")
        name = L.value("name")
        level = L.number("level")
        rc = L.number("rects"); L.expect("{")
        rects = [tuple(int(v) for v in L.next().split(",")) for _ in range(rc)]
        L.expect("}")
        oc = L.number("objects")
        objs = []
        if oc:
            L.expect("{")
            objs = [tuple(int(v) for v in L.next().split(",")) for _ in range(oc)]
            L.expect("}")
        L.expect("}")
        rooms.append(Room(name, level, rects, objs))
    L.expect("}")
    buildings = []
    n = L.number("buildings"); L.expect("{")
    for i in range(n):
        L.expect(f"building {i}"); L.expect("{")
        rc = L.number("rooms"); L.expect("{")
        buildings.append([int(L.next()) for _ in range(rc)])
        L.expect("}"); L.expect("}")
    L.expect("}")
    density = "\n".join(text.split("\n")[L.i:])
    return Header(version, mn, mx, tiles, rooms, buildings, density)


def density_text(values) -> str:
    """The 1024 numbers of zombie density as the text sources keep them: a row per chunk column (x), y inside."""
    rows = ["".join(f"{v:4d}" for v in values[i:i + CHUNKS_PER_SIDE]) + " " for i in range(0, 1024, CHUNKS_PER_SIDE)]
    return "zombieDensity = 1024\n{\n" + "\n".join(rows) + "\n}\n"


def density_values(text: str) -> list[int]:
    """The numbers of density_text; index = chunk x * 32 + chunk y."""
    return [int(v) for v in text[text.index("{") + 1:text.rindex("}")].split()]


def header_text(h: Header) -> str:
    out = [f"lotheader\nversion = {h.version}\nchunkWidth = {CHUNK}\nchunkHeight = {CHUNK}"
           f"\nminLevel = {h.min_level}\nmaxLevel = {h.max_level}\ntiles = {len(h.tiles)}\n{{\n"]
    out += [f"    {t}\n" for t in h.tiles]
    out.append(f"}}\nrooms = {len(h.rooms)}\n{{\n")
    for i, r in enumerate(h.rooms):
        out.append(f"    room {i}\n    {{\n        name = {r.name}\n        level = {r.level}"
                   f"\n        rects = {len(r.rects)}\n        {{\n")
        out += [f"            {a},{b},{c},{d}\n" for a, b, c, d in r.rects]
        out.append(f"        }}\n        objects = {len(r.objects)}\n")
        if r.objects:
            out.append("        {\n")
            out += [f"            {a},{b},{c}\n" for a, b, c in r.objects]
            out.append("        }\n")
        out.append("    }\n")
    out.append(f"}}\nbuildings = {len(h.buildings)}\n{{\n")
    for i, b in enumerate(h.buildings):
        out.append(f"    building {i}\n    {{\n        rooms = {len(b)}\n        {{\n")
        out += [f"            {r}\n" for r in b]
        out.append("        }\n    }\n")
    out.append("}\n")
    return "".join(out) + h.density_text


# ---------------------------------------------------------------- lotpack

@dataclass
class Pack:
    version: int
    min_level: int
    max_level: int
    chunks: list[dict] = field(default_factory=list)  # pos -> (room, [tile names])


def _pos(z: int, x: int, y: int, mn: int) -> int:
    return (z - mn) * CHUNK * CHUNK + x * CHUNK + y


def parse_pack(text: str) -> Pack:
    lines = text.split("\n")
    head = {}
    i = 1
    if lines[0].strip() != "lotpack":
        raise ValueError("not a lotpack source")
    while "=" in lines[i] and not lines[i].startswith("chunk "):
        k, _, v = lines[i].partition("=")
        head[k.strip()] = int(v)
        i += 1
    p = Pack(head["version"], head["minLevel"], head["maxLevel"])
    mn = p.min_level
    while i < len(lines):
        line = lines[i]
        if line.startswith("chunk "):
            chunk = {}
            i += 2  # skip "{"
            while lines[i].strip() != "}":
                coord, _, rest = lines[i].partition("=")
                z, x, y = (int(v) for v in coord.split(","))
                room, _, tiles = rest.partition(":")
                chunk[_pos(z, x, y, mn)] = (int(room), [t.strip() for t in tiles.split(",") if t.strip()])
                i += 1
            p.chunks.append(chunk)
        i += 1
    if len(p.chunks) != CHUNKS_PER_SIDE * CHUNKS_PER_SIDE:
        raise ValueError(f"lotpack source has {len(p.chunks)} chunks")
    return p


def pack_text(p: Pack) -> str:
    out = [f"lotpack\nversion = {p.version}\nchunks = {len(p.chunks)}\nchunkWidth = {CHUNK}\nchunkHeight = {CHUNK}"
           f"\nminLevel = {p.min_level}\nmaxLevel = {p.max_level}\n"]
    for idx, chunk in enumerate(p.chunks):
        out.append(f"chunk {idx}\n{{\n")
        for pos in sorted(chunk):
            room, tiles = chunk[pos]
            z = p.min_level + pos // (CHUNK * CHUNK)
            x = (pos // CHUNK) % CHUNK
            y = pos % CHUNK
            out.append(f"    {z},{x},{y} = {room} : {', '.join(tiles)}\n")
        out.append("}\n")
    return "".join(out)


# ---------------------------------------------------------------- folder ops

def _src(directory, x, y, kind) -> Path:
    return Path(directory) / (names(x, y)[kind] + ".source")


def _edited(directory, x: int, y: int, kind: str) -> bool:
    """The text of the file is newer than the file itself: a lots_* tool changed it and lots_import has not run yet."""
    s, b = _src(directory, x, y, kind), Path(directory) / names(x, y)[kind]
    return s.exists() and (not b.exists() or s.stat().st_mtime_ns > b.stat().st_mtime_ns)


def _binary_header(directory, x: int, y: int) -> Header:
    from . import lotbin
    f = Path(directory) / names(x, y)["header"]
    if not f.exists():
        raise FileNotFoundError(f"cell {x},{y} has no lotheader in {directory}")
    return lotbin.parse_header(f.read_bytes())


def load_header(directory, x, y) -> Header:
    if _edited(directory, x, y, "header"):
        return parse_header(_src(directory, x, y, "header").read_text(encoding="utf-8"))
    return _binary_header(directory, x, y)


def load_pack(directory, x, y) -> Pack:
    from . import lotbin
    if _edited(directory, x, y, "pack"):
        return parse_pack(_src(directory, x, y, "pack").read_text(encoding="utf-8"))
    return lotbin.load_pack(directory, x, y, _binary_header(directory, x, y))


def export_sources(directory) -> dict:
    """Write the text of every cell of a folder next to its files."""
    d = check_writable(directory)
    existing = list(d.glob("*.source"))
    info = backup_files(existing) if existing else None
    for x, y in cells_in(d):
        h, p = load_header(d, x, y), load_pack(d, x, y)
        _src(d, x, y, "header").write_text(header_text(h), encoding="utf-8")
        _src(d, x, y, "pack").write_text(pack_text(p), encoding="utf-8")
    return {"ok": True, "cells": [f"{x}_{y}" for x, y in cells_in(d)], "previous_sources_backup": info}


def import_sources(directory, rebuild_navigation: bool = False, tiledefs: list[str] | None = None) -> dict:
    """Build the cells again from their text. tiledefs: .tiles files of a mod whose tiles the cells use."""
    from . import lotbin, tileprops
    d = check_writable(directory)
    for f in tiledefs or []:
        if Path(f).is_file():
            tileprops.register_file(Path(f))
    cells = sorted({tuple(int(v) for v in f.name.split(".")[0].split("_")) for f in d.glob("*.lotheader.source")}
                   | {tuple(int(v) for v in f.name.split(".")[0].split("_")[1:]) for f in d.glob("world_*.lotpack.source")})
    info = backup_files([f for x, y in cells for f in (d / n for n in names(x, y).values()) if f.exists()])
    done = []
    for x, y in cells:
        h, p, nav = load_header(d, x, y), load_pack(d, x, y), d / names(x, y)["chunkdata"]
        same = nav.read_bytes() if nav.exists() and not rebuild_navigation else None
        lotbin.save(d, x, y, h, p, base=d if nav.exists() else None)
        if same is not None:
            nav.write_bytes(same)
        done.append(f"{x}_{y}")
    return {"ok": True, "cells": done, "binaries_backup": info["stamp"]}


def _room_bbox(room: Room):
    xs = [a for a, b, c, d in room.rects] + [a + c for a, b, c, d in room.rects]
    ys = [b for a, b, c, d in room.rects] + [b + d for a, b, c, d in room.rects]
    return [min(xs), min(ys), max(xs), max(ys)] if xs else None


def describe_cell(directory, x: int, y: int, rooms_limit: int = 400) -> dict:
    d = check_readable(directory)
    h = load_header(d, x, y)
    owner = {}
    for bi, b in enumerate(h.buildings):
        for r in b:
            owner[r] = bi
    buildings = []
    for bi, b in enumerate(h.buildings):
        rooms = [h.rooms[r] for r in b if 0 <= r < len(h.rooms)]
        boxes = [_room_bbox(r) for r in rooms if r.rects]
        bbox = [min(v[0] for v in boxes), min(v[1] for v in boxes), max(v[2] for v in boxes), max(v[3] for v in boxes)] if boxes else None
        buildings.append({"id": bi, "rooms": len(b), "levels": sorted({r.level for r in rooms}),
                          "room_types": sorted({r.name for r in rooms}), "bbox_x1y1x2y2": bbox})
    rooms = [{"id": i, "name": r.name, "level": r.level, "rects": r.rects, "objects": len(r.objects),
              "building": owner.get(i)} for i, r in enumerate(h.rooms[:rooms_limit])]
    return {"dir": str(d), "cell": [x, y], "world_origin_tiles": [x * CELL, y * CELL],
            "levels": [h.min_level, h.max_level], "tile_names": len(h.tiles),
            "rooms_total": len(h.rooms), "rooms_truncated": len(h.rooms) > rooms_limit,
            "buildings": buildings, "rooms": rooms}


def find_rooms(directory, pattern: str, limit: int = 200) -> list[dict]:
    """Rooms whose name matches a glob (e.g. 'gasstore', '*kitchen*') in every cell of the folder."""
    d = check_readable(directory)
    out = []
    for x, y in cells_in(d):
        h = load_header(d, x, y)
        owner = {r: bi for bi, b in enumerate(h.buildings) for r in b}
        for i, r in enumerate(h.rooms):
            if fnmatch.fnmatch(r.name, pattern):
                bb = _room_bbox(r)
                out.append({"cell": [x, y], "room": i, "name": r.name, "level": r.level, "building": owner.get(i),
                            "world_bbox": [bb[0] + x * CELL, bb[1] + y * CELL, bb[2] + x * CELL, bb[3] + y * CELL] if bb else None})
                if len(out) >= limit:
                    return out
    return out


def _check_xyz(h_or_p, x, y, z):
    if not (0 <= x < CELL and 0 <= y < CELL):
        raise ValueError("x,y are tiles inside the cell: 0..255")
    if not (h_or_p.min_level <= z <= h_or_p.max_level):
        raise ValueError(f"level must be {h_or_p.min_level}..{h_or_p.max_level} in this cell")


def get_square(directory, cx: int, cy: int, x: int, y: int, z: int = 0) -> dict:
    d = check_readable(directory)
    p = load_pack(d, cx, cy)
    _check_xyz(p, x, y, z)
    chunk = p.chunks[chunk_index(x // CHUNK, y // CHUNK)]
    entry = chunk.get(_pos(z, x % CHUNK, y % CHUNK, p.min_level))
    out = {"cell": [cx, cy], "x": x, "y": y, "z": z, "world": [cx * CELL + x, cy * CELL + y, z],
           "room": None, "tiles": []}
    if entry:
        out["tiles"] = entry[1]
        out["pack_room_id"] = entry[0]
    h = load_header(d, cx, cy)
    owner = {r: bi for bi, b in enumerate(h.buildings) for r in b}
    for i, r in enumerate(h.rooms):
        if r.level == z and any(a <= x < a + w and b <= y < b + hh for a, b, w, hh in r.rects):
            out["room"] = {"id": i, "name": r.name, "building": owner.get(i)}
            break
    return out


def rename_room(directory, cx: int, cy: int, room: int, name: str) -> dict:
    d = check_writable(directory)
    h = load_header(d, cx, cy)
    if not (0 <= room < len(h.rooms)):
        raise ValueError(f"room must be 0..{len(h.rooms) - 1}")
    if not name or any(c in name for c in "\n=") or name != name.strip():
        raise ValueError("room name must be one line without '='")
    before = h.rooms[room].name
    h.rooms[room].name = name
    info = write_text_with_backup(_src(d, cx, cy, "header"), header_text(h))
    return {"room": room, "before": before, "after": name, "backup": info,
            "next": "call lots_import to rebuild the binary files"}


def set_square(directory, cx: int, cy: int, x: int, y: int, z: int, tiles: list[str],
               room: int | None = None) -> dict:
    """Replace the tile stack of one square (bottom to top). Empty list clears the square.
    `room`: room id (-1 for outdoors); None keeps the current one."""
    d = check_writable(directory)
    h = load_header(d, cx, cy)
    p = load_pack(d, cx, cy)
    _check_xyz(p, x, y, z)
    if room is not None and not (-1 <= room < len(h.rooms)):
        raise ValueError(f"room must be -1..{len(h.rooms) - 1}")
    chunk = p.chunks[chunk_index(x // CHUNK, y // CHUNK)]
    pos = _pos(z, x % CHUNK, y % CHUNK, p.min_level)
    before = chunk.get(pos)
    added = []
    for t in tiles:
        if not re.match(r"^[A-Za-z0-9_]+_\d+$", t):
            raise ValueError(f"bad tile name {t!r}")
        if t not in h.tiles:
            h.tiles.append(t)
            added.append(t)
    if tiles:
        r = room if room is not None else (before[0] if before else -1)
        chunk[pos] = (r, list(tiles))
    else:
        chunk.pop(pos, None)
    stamp = new_stamp()
    files = [write_text_with_backup(_src(d, cx, cy, "pack"), pack_text(p), stamp)]
    if added:
        files.append(write_text_with_backup(_src(d, cx, cy, "header"), header_text(h), stamp))
    return {"before": {"room": before[0], "tiles": before[1]} if before else None,
            "after": {"room": chunk[pos][0], "tiles": chunk[pos][1]} if tiles else None,
            "new_tile_names_in_header": added, "backup_stamp": stamp,
            "next": "call lots_import (rebuild_navigation=true if walls/floors changed on level 0)"}


def copy_game_cells(cells: list[str], dest, map_folder: str = "Muldraugh, KY") -> dict:
    """Copy vanilla lot triplets (e.g. ['41_38']) into a writable folder for experiments."""
    src = GAME_MAPS / map_folder
    if not src.is_dir():
        raise FileNotFoundError(f"no game map folder {src}")
    dst = check_writable(dest)
    dst.mkdir(parents=True, exist_ok=True)
    copied = []
    for c in cells:
        x, y = (int(v) for v in c.split("_"))
        for n in names(x, y).values():
            f = src / n
            if f.exists():
                if (dst / n).exists():
                    raise FileExistsError(f"{dst / n} already exists")
                shutil.copy2(f, dst / n)
                copied.append(n)
    return {"from": str(src), "to": str(dst), "copied": copied}
