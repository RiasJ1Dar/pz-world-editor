"""WorldEd projects (.pzw): read the world and change lots, objects and settings."""
from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from pathlib import Path

from . import xmlio
from .config import check_readable, check_writable

GENERATE_LOTS_CHILDREN = (
    "exportdir", "ZombieSpawnMap", "BiomeMap", "TileDefFolder", "worldOrigin",
    "numberOfThreads", "preservePlacedTrees", "textSources",
)


def _abs(base: Path, rel: str | None) -> str | None:
    if not rel:
        return rel
    p = Path(rel)
    return str(p if p.is_absolute() else (base / p).resolve())


def _rel(base: Path, path: str) -> str:
    try:
        return os.path.relpath(path, base).replace("\\", "/")
    except ValueError:  # other drive
        return str(path)


def _obj(o: ET.Element) -> dict:
    d = dict(o.attrib)
    p = xmlio.props(o)
    if p:
        d["properties"] = p
    geo = o.find("geometry")
    if geo is not None:
        d["geometry"] = {**geo.attrib, "points": [dict(pt.attrib) for pt in geo.iter("point")]}
    return d


def describe_world(path, cells_limit: int = 500) -> dict:
    p = check_readable(path)
    root = xmlio.load(p).getroot()
    base = p.parent
    gl = root.find("GenerateLots")
    settings = {}
    if gl is not None:
        for child in gl:
            a = dict(child.attrib)
            if "path" in a:
                a["path_abs"] = _abs(base, a["path"])
            settings[child.tag] = a
    cells = []
    for c in root.findall("cell"):
        cells.append({
            "x": int(c.get("x")), "y": int(c.get("y")),
            "map": c.get("map", ""),
            "map_abs": _abs(base, c.get("map")) if c.get("map") else None,
            "lots": len(c.findall("lot")), "objects": len(c.findall("object")),
        })
    w = dict(root.attrib)
    return {
        "file": str(p),
        "world": w,
        "cells_total": len(cells),
        "cells_with_map": sum(1 for c in cells if c["map"]),
        "cells": cells[:cells_limit],
        "cells_truncated": len(cells) > cells_limit,
        "generate_lots": settings,
        "objectgroups": [dict(g.attrib) for g in root.findall("objectgroup")],
        "objecttypes": [g.get("name") for g in root.findall("objecttype")],
        "propertydefs": [dict(g.attrib) for g in root.findall("propertydef")],
        "roads": len(root.findall("road")),
        "bmps": [dict(b.attrib) for b in root.findall("bmp")],
        "world_properties": xmlio.props(root.find("properties")) if root.find("properties") is not None else {},
    }


def _find_cell(root: ET.Element, x: int, y: int) -> ET.Element | None:
    for c in root.findall("cell"):
        if int(c.get("x")) == x and int(c.get("y")) == y:
            return c
    return None


def describe_cell(path, x: int, y: int) -> dict:
    p = check_readable(path)
    root = xmlio.load(p).getroot()
    c = _find_cell(root, x, y)
    if c is None:
        w, h = int(root.get("width", 0)), int(root.get("height", 0))
        return {"file": str(p), "x": x, "y": y, "exists": False, "inside_world": 0 <= x < w and 0 <= y < h}
    base = p.parent
    lots = []
    for i, lot in enumerate(c.findall("lot")):
        d = dict(lot.attrib)
        d["index"] = i
        d["map_abs"] = _abs(base, lot.get("map"))
        d["exists"] = Path(d["map_abs"]).exists() if d["map_abs"] else False
        lots.append(d)
    objects = []
    for i, o in enumerate(c.findall("object")):
        d = _obj(o)
        d["index"] = i
        objects.append(d)
    return {
        "file": str(p), "x": x, "y": y, "exists": True,
        "map": c.get("map"), "map_abs": _abs(base, c.get("map")) if c.get("map") else None,
        "attributes": dict(c.attrib), "properties": xmlio.props(c),
        "lots": lots, "objects": objects,
    }


def _cell_for_edit(root, x, y, create=False):
    c = _find_cell(root, x, y)
    if c is None and create:
        c = ET.Element("cell", {"x": str(x), "y": str(y)})
        xmlio.insert_child(root, c)
    if c is None:
        raise ValueError(f"cell {x},{y} is not in the project")
    return c


def edit_lot(path, cell_x: int, cell_y: int, action: str, index: int | None = None,
             tbx: str | None = None, x: int | None = None, y: int | None = None,
             level: int | None = None, width: int | None = None, height: int | None = None) -> dict:
    """action: add | move | remove. Coordinates are tiles inside the cell."""
    p = check_writable(path)
    tree = xmlio.load(p)
    root = tree.getroot()
    c = _cell_for_edit(root, cell_x, cell_y, create=(action == "add"))
    lots = c.findall("lot")
    if action == "add":
        if not tbx or x is None or y is None:
            raise ValueError("add needs tbx, x, y")
        tbx_path = Path(tbx) if Path(tbx).is_absolute() else (p.parent / tbx)
        if width is None or height is None:
            from .tbx import building_size
            width, height = building_size(tbx_path)
        lot = ET.Element("lot", {
            "x": str(x), "y": str(y), "level": str(level or 0),
            "width": str(width), "height": str(height),
            "map": _rel(p.parent, str(tbx_path.resolve())) if Path(tbx).is_absolute() else tbx,
        })
        xmlio.insert_child(c, lot, after=lots[-1] if lots else None, before_tags=("object",))
        result = dict(lot.attrib)
    else:
        if index is None or not (0 <= index < len(lots)):
            raise ValueError(f"index must be 0..{len(lots) - 1}")
        lot = lots[index]
        if action == "move":
            for k, v in (("x", x), ("y", y), ("level", level)):
                if v is not None:
                    lot.set(k, str(v))
            result = dict(lot.attrib)
        elif action == "remove":
            result = dict(lot.attrib)
            xmlio.remove_child(c, lot)
        else:
            raise ValueError("action must be add, move or remove")
    info = xmlio.save(tree, p)
    return {"action": action, "lot": result, "backup": info}


def edit_object(path, cell_x: int, cell_y: int, action: str, index: int | None = None,
                type: str | None = None, group: str | None = None, name: str | None = None,
                x: int | None = None, y: int | None = None, level: int | None = None,
                width: int | None = None, height: int | None = None,
                properties: dict | None = None) -> dict:
    """Zones, spawn points and other cell objects. action: add | update | remove."""
    p = check_writable(path)
    tree = xmlio.load(p)
    root = tree.getroot()
    c = _cell_for_edit(root, cell_x, cell_y, create=(action == "add"))
    objs = c.findall("object")
    if action == "add":
        if not type or x is None or y is None:
            raise ValueError("add needs type, x, y")
        known = {t.get("name") for t in root.findall("objecttype")}
        if type not in known:
            raise ValueError(f"unknown object type {type!r}; the project defines: {sorted(known)}")
        o = ET.Element("object", {
            "type": type, "group": group or type, "name": name or "",
            "x": str(x), "y": str(y), "level": str(level or 0),
            "width": str(width or 1), "height": str(height or 1),
        })
        xmlio.insert_child(c, o)
    else:
        if index is None or not (0 <= index < len(objs)):
            raise ValueError(f"index must be 0..{len(objs) - 1}")
        o = objs[index]
        if action == "remove":
            result = _obj(o)
            xmlio.remove_child(c, o)
            return {"action": action, "object": result, "backup": xmlio.save(tree, p)}
        if action != "update":
            raise ValueError("action must be add, update or remove")
        for k, v in (("type", type), ("group", group), ("name", name), ("x", x), ("y", y),
                     ("level", level), ("width", width), ("height", height)):
            if v is not None:
                o.set(k, str(v))
    if properties:
        existing = {pe.get("name"): pe for pe in o.findall("property")}
        for k, v in properties.items():
            if v is None:
                if k in existing:
                    xmlio.remove_child(o, existing[k])
            elif k in existing:
                existing[k].set("value", str(v))
            else:
                xmlio.insert_child(o, ET.Element("property", {"name": k, "value": str(v)}))
    info = xmlio.save(tree, p)
    return {"action": action, "object": _obj(o), "backup": info}


def set_generate_lots(path, export_dir: str | None = None, tiledef_folder: str | None = None,
                      zombie_spawn_map: str | None = None, world_origin: tuple[int, int] | None = None,
                      threads: int | None = None, preserve_placed_trees: bool | None = None,
                      text_sources: bool | None = None) -> dict:
    p = check_writable(path)
    tree = xmlio.load(p)
    root = tree.getroot()
    gl = root.find("GenerateLots")
    if gl is None:
        gl = ET.Element("GenerateLots")
        xmlio.insert_child(root, gl, before_tags=("propertyenum", "propertydef", "objecttype", "objectgroup", "cell"))

    def child(tag):
        e = gl.find(tag)
        if e is None:
            e = ET.Element(tag)
            xmlio.insert_child(gl, e)
        return e

    def pathval(v):
        return _rel(p.parent, str(Path(v).resolve())) if Path(v).is_absolute() else v

    if export_dir is not None:
        child("exportdir").set("path", pathval(export_dir))
    if tiledef_folder is not None:
        child("TileDefFolder").set("path", pathval(tiledef_folder))
    if zombie_spawn_map is not None:
        child("ZombieSpawnMap").set("path", pathval(zombie_spawn_map))
    if world_origin is not None:
        child("worldOrigin").set("origin", f"{int(world_origin[0])},{int(world_origin[1])}")
    if threads is not None:
        child("numberOfThreads").set("count", str(int(threads)))
    if preserve_placed_trees is not None:
        child("preservePlacedTrees").set("enabled", "true" if preserve_placed_trees else "false")
    if text_sources is not None:
        child("textSources").set("enabled", "true" if text_sources else "false")
    info = xmlio.save(tree, p)
    return {"generate_lots": {e.tag: dict(e.attrib) for e in gl}, "backup": info}
