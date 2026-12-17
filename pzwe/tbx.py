"""BuildingEd buildings (.tbx): floors, rooms, palette, objects; small edits."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from . import xmlio
from .config import check_readable, check_writable

ROOM_TILE_ATTRS = ("InteriorWall", "InteriorWallTrim", "Floor", "GrimeFloor", "GrimeWall", "Ceiling")


def building_size(path) -> tuple[int, int]:
    root = xmlio.load(path).getroot()
    return int(root.get("width")), int(root.get("height"))


def _palette(root: ET.Element) -> list[dict]:
    """tile_entry list; attribute values in the file are 1-based indexes into it (0 = none)."""
    out = []
    for i, te in enumerate(root.findall("tile_entry"), start=1):
        out.append({"index": i, "category": te.get("category"),
                    "tiles": {t.get("enum"): t.get("tile") for t in te.findall("tile")}})
    return out


def _grid(text: str, width: int, height: int) -> list[list[int]]:
    vals = [int(v) for v in (text or "").replace("\n", "").split(",") if v.strip() != ""]
    if len(vals) != width * height:
        raise ValueError(f"room grid has {len(vals)} values, expected {width}x{height}")
    return [vals[r * width:(r + 1) * width] for r in range(height)]


def _grid_text(grid: list[list[int]]) -> str:
    rows = [",".join(str(v) for v in row) for row in grid]
    return "\n" + ",\n".join(rows) + "\n"


def describe_building(path, with_grids: bool = False) -> dict:
    p = check_readable(path)
    root = xmlio.load(p).getroot()
    w, h = int(root.get("width")), int(root.get("height"))
    palette = _palette(root)

    def entry(i):
        i = xmlio.to_int(i)
        return palette[i - 1] if 0 < i <= len(palette) else None

    rooms = []
    for i, r in enumerate(root.findall("room"), start=1):
        d = {"id": i, "name": r.get("Name"), "internal_name": r.get("InternalName"), "color": r.get("Color")}
        for a in ROOM_TILE_ATTRS:
            e = entry(r.get(a))
            d[a] = e["category"] + ":" + next(iter(e["tiles"].values()), "") if e else None
        rooms.append(d)
    floors = []
    room_cells = Counter()
    for level, f in enumerate(root.findall("floor")):
        rooms_el = f.find("rooms")
        grid = _grid(rooms_el.text, w, h) if rooms_el is not None else [[0] * w for _ in range(h)]
        cells = Counter(v for row in grid for v in row if v)
        for rid, n in cells.items():
            room_cells[(rid, level)] += n
        objs = Counter(o.get("type") for o in f.findall("object"))
        fd = {"level": level, "objects": dict(objs), "room_cells": {str(k): v for k, v in sorted(cells.items())},
              "tile_layers": [t.get("layer") for t in f.findall("tiles")]}
        if with_grids:
            fd["room_grid"] = grid
            fd["object_list"] = [dict(o.attrib) for o in f.findall("object")]
        floors.append(fd)
    for r in rooms:
        r["cells_by_level"] = {str(lv): n for (rid, lv), n in sorted(room_cells.items()) if rid == r["id"]}
    attrs = {k: v for k, v in root.attrib.items() if k not in ("version", "width", "height")}
    building_tiles = {k: (entry(v)["category"] if entry(v) else None) for k, v in attrs.items()}
    return {
        "file": str(p), "version": root.get("version"), "width": w, "height": h,
        "floors": floors, "rooms": rooms, "building_tiles": building_tiles,
        "palette_size": len(palette),
        "palette": palette if with_grids else None,
        "used_furniture": len((root.findtext("used_furniture") or "").split()),
        "furniture_defs": len(root.findall("furniture")),
    }


def edit_room(path, room: int | str, name: str | None = None, internal_name: str | None = None,
              color: str | None = None, tiles: dict | None = None) -> dict:
    """Change a room's name, internal name (RoomDef type), colour or palette indexes.

    `room` is the 1-based id or the current internal name / name."""
    p = check_writable(path)
    tree = xmlio.load(p)
    root = tree.getroot()
    rooms = root.findall("room")
    r = _room(rooms, room)
    before = dict(r.attrib)
    if name is not None:
        r.set("Name", name)
    if internal_name is not None:
        r.set("InternalName", internal_name)
    if color is not None:
        r.set("Color", color)
    for k, v in (tiles or {}).items():
        if k not in ROOM_TILE_ATTRS:
            raise ValueError(f"tile attribute must be one of {ROOM_TILE_ATTRS}")
        if not (0 <= int(v) <= len(root.findall("tile_entry"))):
            raise ValueError(f"{k}={v} is not a palette index")
        r.set(k, str(int(v)))
    info = xmlio.save(tree, p)
    return {"before": before, "after": dict(r.attrib), "backup": info}


def _room(rooms, room):
    if isinstance(room, int) or str(room).isdigit():
        i = int(room)
        if not (1 <= i <= len(rooms)):
            raise ValueError(f"room id must be 1..{len(rooms)}")
        return rooms[i - 1]
    for r in rooms:
        if r.get("InternalName") == room or r.get("Name") == room:
            return r
    raise ValueError(f"no room {room!r}")


def paint_rooms(path, level: int, x: int, y: int, width: int, height: int, room: int | str) -> dict:
    """Assign a rectangle of the floor grid to a room (0 or 'none' clears it)."""
    p = check_writable(path)
    tree = xmlio.load(p)
    root = tree.getroot()
    w, h = int(root.get("width")), int(root.get("height"))
    floors = root.findall("floor")
    if not (0 <= level < len(floors)):
        raise ValueError(f"level must be 0..{len(floors) - 1}")
    rid = 0 if str(room).lower() in ("0", "none") else root.findall("room").index(_room(root.findall("room"), room)) + 1
    if x < 0 or y < 0 or x + width > w or y + height > h or width <= 0 or height <= 0:
        raise ValueError(f"rectangle outside the {w}x{h} building")
    rooms_el = floors[level].find("rooms")
    if rooms_el is None:
        rooms_el = ET.Element("rooms")
        rooms_el.text = _grid_text([[0] * w for _ in range(h)])
        xmlio.insert_child(floors[level], rooms_el)
    grid = _grid(rooms_el.text, w, h)
    changed = 0
    for yy in range(y, y + height):
        for xx in range(x, x + width):
            if grid[yy][xx] != rid:
                grid[yy][xx] = rid
                changed += 1
    rooms_el.text = _grid_text(grid)
    info = xmlio.save(tree, p)
    return {"level": level, "room": rid, "changed_cells": changed, "backup": info}
