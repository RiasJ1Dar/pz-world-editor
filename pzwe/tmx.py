"""TileZed cells (.tmx, Tiled 0.8 'levelisometric'): layers, RoomDefs, tiles at a point."""
from __future__ import annotations

import base64
import gzip
import re
import struct
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from pathlib import Path

from . import xmlio
from .config import check_readable, check_writable, shared_tiles_dir

FLIP_MASK = 0x1FFFFFFF
_PREFIX = re.compile(r"^(-?\d+)_(.+)$")


def _layer_level(layer: ET.Element) -> tuple[int, str]:
    name = layer.get("name", "")
    if layer.get("level") is not None:
        lv = int(layer.get("level"))
        m = _PREFIX.match(name)
        return lv, (m.group(2) if m and int(m.group(1)) == lv else name)
    m = _PREFIX.match(name)
    return (int(m.group(1)), m.group(2)) if m else (0, name)


def _decode(data: ET.Element, n: int) -> list[int]:
    enc, comp = data.get("encoding"), data.get("compression")
    if enc == "csv":
        vals = [int(v) for v in (data.text or "").replace("\n", "").split(",") if v.strip()]
    elif enc == "base64":
        raw = base64.b64decode((data.text or "").strip())
        if comp == "zlib":
            raw = zlib.decompress(raw)
        elif comp == "gzip":
            raw = gzip.decompress(raw)
        vals = list(struct.unpack(f"<{len(raw) // 4}I", raw))
    elif enc is None:
        vals = [int(t.get("gid", 0)) for t in data.findall("tile")]
    else:
        raise ValueError(f"unsupported layer encoding {enc}")
    if len(vals) != n:
        raise ValueError(f"layer has {len(vals)} tiles, expected {n}")
    return vals


def _encode(data: ET.Element, vals: list[int]) -> None:
    enc, comp = data.get("encoding"), data.get("compression")
    if enc == "csv":
        data.text = "\n" + ",".join(str(v) for v in vals) + "\n"
        return
    if enc != "base64":
        raise ValueError(f"cannot write layer encoding {enc}")
    raw = struct.pack(f"<{len(vals)}I", *vals)
    if comp == "zlib":
        raw = zlib.compress(raw, 9)
    elif comp == "gzip":
        raw = gzip.compress(raw)
    data.text = base64.b64encode(raw).decode("ascii")


class Tmx:
    def __init__(self, path):
        self.path = Path(path)
        self.tree = xmlio.load(self.path)
        self.root = self.tree.getroot()
        self.width = int(self.root.get("width"))
        self.height = int(self.root.get("height"))
        self.tilesets = []  # (firstgid, name, count, element)
        for ts in self.root.findall("tileset"):
            img = ts.find("image")
            tw, th = int(ts.get("tilewidth", 64)), int(ts.get("tileheight", 128))
            count = 0
            if img is not None and img.get("width"):
                count = (int(img.get("width")) // tw) * (int(img.get("height")) // th)
            self.tilesets.append((int(ts.get("firstgid")), ts.get("name"), count, ts))
        self.tilesets.sort(key=lambda t: t[0])

    def gid_name(self, gid: int) -> str | None:
        gid &= FLIP_MASK
        if gid == 0:
            return None
        best = None
        for first, name, _, _ in self.tilesets:
            if first <= gid:
                best = (first, name)
        return f"{best[1]}_{gid - best[0]}" if best else f"#{gid}"

    def name_gid(self, tile: str, create: bool = False) -> int:
        m = re.match(r"^(.*)_(\d+)$", tile)
        if not m:
            raise ValueError(f"tile name must look like tileset_N, got {tile!r}")
        ts_name, idx = m.group(1), int(m.group(2))
        for first, name, count, _ in self.tilesets:
            if name == ts_name:
                if count and idx >= count:
                    raise ValueError(f"{tile}: tileset {name} has {count} tiles")
                return first + idx
        if not create:
            raise ValueError(f"tileset {ts_name} is not in this map")
        return self._add_tileset(ts_name) + idx

    def _add_tileset(self, name: str) -> int:
        size = tileset_image_size(name)
        if size is None:
            raise ValueError(f"tileset {name} is not in the map and its PNG was not found in the Tiles folder "
                             f"({shared_tiles_dir()}); add it once in TileZed")
        w, h = size
        nxt = max((f + max(c, 1) for f, _, c, _ in self.tilesets), default=1)
        ts = ET.Element("tileset", {"firstgid": str(nxt), "name": name, "tilewidth": "64", "tileheight": "128"})
        img = ET.SubElement(ts, "image", {"source": f"{name}.png", "width": str(w), "height": str(h)})
        img.tail = "\n "
        ts.text = "\n  "
        last = self.tilesets[-1][3] if self.tilesets else None
        xmlio.insert_child(self.root, ts, after=last)
        self.tilesets.append((nxt, name, (w // 64) * (h // 128), ts))
        self.tilesets.sort(key=lambda t: t[0])
        return nxt

    def layers(self):
        for el in self.root:
            if el.tag == "layer":
                lv, base = _layer_level(el)
                yield el, lv, base, "tile"
            elif el.tag == "objectgroup":
                lv, base = _layer_level(el)
                yield el, lv, base, "object"

    def tile_values(self, layer: ET.Element) -> list[int]:
        w, h = int(layer.get("width", self.width)), int(layer.get("height", self.height))
        return _decode(layer.find("data"), w * h)

    def find_layer(self, level: int, name: str) -> ET.Element:
        for el, lv, base, kind in self.layers():
            if kind == "tile" and lv == level and (base == name or el.get("name") == name):
                return el
        raise ValueError(f"no tile layer {name!r} on level {level}")


def tileset_image_size(name: str) -> tuple[int, int] | None:
    """Size in 1x pixels of a tileset PNG from the Tiles folder (2x images are halved)."""
    root = shared_tiles_dir()
    if not root:
        return None
    root = Path(root)
    try:
        from PIL import Image  # optional
    except ImportError:
        Image = None
    for scale, div in (("2x", 2), ("1x", 1), ("custom", 2), ("", 2)):
        f = root / scale / f"{name}.png" if scale else root / f"{name}.png"
        if f.exists():
            if Image:
                with Image.open(f) as im:
                    w, h = im.size
            else:
                with open(f, "rb") as fh:
                    head = fh.read(24)
                w, h = struct.unpack(">II", head[16:24])
            return w // div, h // div
    return None


def describe_tmx(path) -> dict:
    p = check_readable(path)
    t = Tmx(p)
    layers = []
    for el, lv, base, kind in t.layers():
        d = {"name": el.get("name"), "level": lv, "kind": kind}
        if el.get("visible") == "0":
            d["visible"] = False
        if kind == "tile":
            vals = t.tile_values(el)
            used = Counter(t.gid_name(v) for v in vals if v & FLIP_MASK)
            d["tiles"] = sum(used.values())
            d["top_tiles"] = dict(used.most_common(5))
        else:
            objs = el.findall("object")
            d["objects"] = len(objs)
            d["types"] = dict(Counter(o.get("type") or "" for o in objs))
        layers.append(d)
    return {"file": str(p), "map": dict(t.root.attrib),
            "tilesets": [{"firstgid": f, "name": n, "tiles": c} for f, n, c, _ in t.tilesets],
            "layers": layers}


def list_objects(path, layer_filter: str | None = None) -> list[dict]:
    """Objects of object layers (RoomDefs, zones), optionally only layers whose name contains the filter."""
    t = Tmx(check_readable(path))
    out = []
    for el, lv, base, kind in t.layers():
        if kind != "object" or (layer_filter and layer_filter.lower() not in el.get("name", "").lower()):
            continue
        for i, o in enumerate(el.findall("object")):
            d = {"layer": el.get("name"), "level": lv, "index": i, **o.attrib}
            pr = xmlio.props(o)
            if pr:
                d["properties"] = pr
            out.append(d)
    return out


def tiles_at(path, x: int, y: int, level: int | None = None) -> dict:
    t = Tmx(check_readable(path))
    if not (0 <= x < t.width and 0 <= y < t.height):
        raise ValueError(f"x,y must be inside {t.width}x{t.height}")
    out = []
    for el, lv, base, kind in t.layers():
        if kind != "tile" or (level is not None and lv != level):
            continue
        w = int(el.get("width", t.width))
        v = t.tile_values(el)[y * w + x]
        if v & FLIP_MASK:
            out.append({"level": lv, "layer": base, "tile": t.gid_name(v)})
    return {"file": str(t.path), "x": x, "y": y, "tiles": out}


def set_tile(path, x: int, y: int, level: int, layer: str, tile: str | None) -> dict:
    """Put a tile (or None to erase) on one square of a tile layer."""
    p = check_writable(path)
    t = Tmx(p)
    if not (0 <= x < t.width and 0 <= y < t.height):
        raise ValueError(f"x,y must be inside {t.width}x{t.height}")
    el = t.find_layer(level, layer)
    w = int(el.get("width", t.width))
    vals = t.tile_values(el)
    before = t.gid_name(vals[y * w + x])
    vals[y * w + x] = t.name_gid(tile, create=True) if tile else 0
    _encode(el.find("data"), vals)
    info = xmlio.save(t.tree, p)
    return {"x": x, "y": y, "level": level, "layer": layer, "before": before, "after": tile, "backup": info}
