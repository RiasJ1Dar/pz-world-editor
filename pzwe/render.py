"""Pictures for checking map work without opening an editor.

- Isometric render of squares (game-like view) from compiled lots, from the game's own
  cells (copied read-only into a cache) or from a TileZed .tmx.
- Top-down room plan of a BuildingEd .tbx.
- Tileset previews with tile numbers, and single tiles.

Tiles come from the sheets in the editors' Tiles folder (PZTools.ini TilesDirectory,
built by pzwe.tilesheets). Isometry at 2x: a square's floor diamond is 128x64, a level
is 192 px high, a tile frame is anchored by its bottom centre on the diamond's bottom.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import lotsrc, tbx as tbxmod
from .config import RUNS_DIR, check_readable, shared_tiles_dir
from .tmx import FLIP_MASK, Tmx

DW, DH, LH = 128, 64, 192  # diamond width/height and level height at 2x
OUT_DIR = RUNS_DIR / "worlded-renders"
LOT_CACHE = RUNS_DIR / "_worlded-lot-cache"
MAX_SQUARES = 160 * 160
MAX_PIXELS_W = 2400
_TILE_RE = re.compile(r"^(.+)_(\d+)$")


# ------------------------------------------------------------------ tiles

class Tiles:
    def __init__(self, root: str | None = None):
        r = root or shared_tiles_dir()
        if not r:
            raise FileNotFoundError("no Tiles folder: set TilesDirectory in PZTools.ini (see pzwe.tilesheets)")
        self.root = Path(r)
        self.dir = self.root / "2x"
        try:
            self.layout = json.loads((self.root / "tilesheets.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.layout = {}
        self._sheets: dict[str, Image.Image | None] = {}
        self._frames: dict[tuple[str, float], Image.Image | None] = {}

    def sheet(self, ts: str) -> Image.Image | None:
        if ts not in self._sheets:
            f = self.dir / f"{ts}.png"
            self._sheets[ts] = Image.open(f).convert("RGBA") if f.exists() else None
            if len(self._sheets) > 80:  # keep memory bounded
                self._sheets.pop(next(iter(self._sheets)))
        return self._sheets[ts]

    def geometry(self, ts: str) -> tuple[int, int, int] | None:
        """(cols, frame_w, frame_h) of a sheet."""
        if ts in self.layout:
            lay = self.layout[ts]
            return lay["cols"], lay["frame"][0], lay["frame"][1]
        im = self.sheet(ts)
        if im is None:
            return None
        fw = 384 if ts.endswith(("JUMBO_1",)) or "JUMBOX" in ts else 128
        fh = 512 if fw == 384 else 256
        return max(1, im.width // fw), fw, fh

    def frame(self, name: str, scale: float = 1.0) -> Image.Image | None:
        key = (name, scale)
        if key in self._frames:
            return self._frames[key]
        if name in TREE_STAND_INS:  # the game turns these markers into a tree of some kind at load
            img = self.frame(TREE_STAND_INS[name], scale)
            self._frames[key] = img
            return img
        m = _TILE_RE.match(name)
        img = None
        if m:
            ts, n = m.group(1), int(m.group(2))
            g = self.geometry(ts)
            im = self.sheet(ts) if g else None
            if g and im is not None:
                cols, fw, fh = g
                x, y = (n % cols) * fw, (n // cols) * fh
                if y + fh <= im.height:
                    img = im.crop((x, y, x + fw, y + fh))
                    if img.getbbox() is None:
                        img = None
                    elif scale != 1.0:
                        img = img.resize((max(1, round(fw * scale)), max(1, round(fh * scale))), Image.LANCZOS)
        self._frames[key] = img
        return img


# Tree markers in the lots (vegetation_trees_01_8..11): the game picks the kind of tree; a picture shows one.
TREE_STAND_INS = {"vegetation_trees_01_8": "e_americanlindenJUMBO_1_2", "vegetation_trees_01_9": "e_redmapleJUMBO_1_2",
                  "vegetation_trees_01_10": "e_americanhollyJUMBO_1_2", "vegetation_trees_01_11": "e_canadianhemlockJUMBO_1_2"}


@lru_cache(maxsize=1)
def _tiles() -> Tiles:
    return Tiles()


def _font(size: int):
    for f in ("segoeui.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _out_path(name: str, out: str | None) -> Path:
    p = Path(out) if out else OUT_DIR / name
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


# ------------------------------------------------------------------ isometric core

def render_squares(squares: dict[tuple[int, int, int], list[str]], x0: int, y0: int, w: int, h: int,
                   scale: float | None = None, outlines: list[dict] | None = None,
                   title: str | None = None) -> tuple[Image.Image, dict]:
    """squares: (x, y, z) -> tiles bottom to top, x/y in the same space as x0,y0.
    outlines: [{x, y, w, h, z, label, color}] rectangles drawn as diamonds (rooms, markers)."""
    tiles = _tiles()
    levels = sorted({k[2] for k in squares}) or [0]
    zmin, zmax = levels[0], levels[-1]
    if scale is None:
        scale = min(0.5, MAX_PIXELS_W / ((w + h) * (DW / 2)))
    s = scale
    top_margin = 448 + (zmax - zmin) * LH
    W = int((w + h) * DW / 2 * s) + 4
    H = int((top_margin + (w + h) * DH / 2 + DH) * s) + 4
    canvas = Image.new("RGBA", (W, H), (24, 26, 30, 255))
    missing: dict[str, int] = {}
    drawn = 0

    def to_screen(rx: float, ry: float, z: int) -> tuple[float, float]:
        cx = (rx - ry) * DW / 2 + h * DW / 2
        ty = (rx + ry) * DH / 2 + top_margin - (z - zmin) * LH
        return cx * s, ty * s

    for z in levels:
        keys = sorted((k for k in squares if k[2] == z), key=lambda k: (k[0] + k[1], k[0]))
        for (x, y, _z) in keys:
            cx, ty = to_screen(x - x0, y - y0, z)
            for name in squares[(x, y, z)]:
                fr = tiles.frame(name, s)
                if fr is None:
                    missing[name] = missing.get(name, 0) + 1
                    continue
                left = int(round(cx - fr.width / 2))
                top = int(round(ty + DH * s - fr.height))
                if left >= W or top >= H or left + fr.width <= 0 or top + fr.height <= 0:
                    continue
                canvas.alpha_composite(fr, (max(0, left), max(0, top)),
                                       (max(0, -left), max(0, -top)))
                drawn += 1
    draw = ImageDraw.Draw(canvas)
    font = _font(max(11, int(26 * s * 2)))
    for o in outlines or []:
        z = o.get("z", zmin)
        rx, ry = o["x"] - x0, o["y"] - y0
        pts = [to_screen(rx, ry, z), to_screen(rx + o["w"], ry, z), to_screen(rx + o["w"], ry + o["h"], z),
               to_screen(rx, ry + o["h"], z)]
        color = o.get("color", "#ffd84a")
        draw.polygon(pts, outline=color, width=max(1, int(3 * s * 2)))
        if o.get("label"):
            cx = sum(p[0] for p in pts) / 4
            cy = sum(p[1] for p in pts) / 4
            draw.text((cx, cy), o["label"], fill=color, font=font, anchor="mm", stroke_width=2, stroke_fill="black")
    if title:
        draw.text((8, 6), title, fill="white", font=_font(16), stroke_width=2, stroke_fill="black")
    info = {"size": [W, H], "scale": round(s, 4), "levels": levels, "tiles_drawn": drawn,
            "missing_tiles": dict(sorted(missing.items(), key=lambda kv: -kv[1])[:30])}
    return canvas, info


def _check_region(w: int, h: int):
    if w <= 0 or h <= 0 or w * h > MAX_SQUARES:
        raise ValueError(f"region must be 1..{MAX_SQUARES} squares (e.g. 160x160); got {w}x{h}")


# ------------------------------------------------------------------ compiled lots

_lot_cache: dict[tuple[str, int, int], tuple] = {}


def _cell_data(directory: Path, cx: int, cy: int):
    key = (str(directory), cx, cy)
    if key not in _lot_cache:
        if len(_lot_cache) > 12:
            _lot_cache.pop(next(iter(_lot_cache)))
        _lot_cache[key] = (lotsrc.load_header(directory, cx, cy), lotsrc.load_pack(directory, cx, cy))
    return _lot_cache[key]


def _ensure_cell(directory: Path | None, map_folder: str, cx: int, cy: int) -> Path | None:
    """The folder holding the cell; for the game's cells a read-only copy in the cache."""
    if directory is not None:
        return directory if (directory / f"{cx}_{cy}.lotheader").exists() else None
    cache = LOT_CACHE / map_folder.replace(",", "").replace(" ", "_")
    if not (cache / f"{cx}_{cy}.lotheader").exists():
        from .config import GAME_MAPS
        if not (GAME_MAPS / map_folder / f"{cx}_{cy}.lotheader").exists():
            return None
        lotsrc.copy_game_cells([f"{cx}_{cy}"], cache, map_folder)
    if not (cache / f"{cx}_{cy}.lotheader.source").exists():
        # export only this cell: move it into a scratch folder so the editor exports just one
        scratch = cache / f"_x_{cx}_{cy}"
        scratch.mkdir(exist_ok=True)
        for n in lotsrc.names(cx, cy).values():
            (cache / n).replace(scratch / n)
        try:
            lotsrc.ensure_sources(scratch, cx, cy)
        finally:
            for f in scratch.iterdir():
                f.replace(cache / f.name)
            scratch.rmdir()
    return cache


def lot_squares(wx: int, wy: int, w: int, h: int, levels: list[int] | None = None,
                directory: str | None = None, map_folder: str = "Muldraugh, KY",
                rooms: bool = True):
    """Squares (world coords) and room outlines of a world area from compiled lots."""
    _check_region(w, h)
    d = Path(directory) if directory else None
    squares: dict[tuple[int, int, int], list[str]] = {}
    outlines: list[dict] = []
    cells_used = []
    C = lotsrc.CELL
    for cx in range(wx // C, (wx + w - 1) // C + 1):
        for cy in range(wy // C, (wy + h - 1) // C + 1):
            folder = _ensure_cell(d, map_folder, cx, cy)
            if folder is None:
                continue
            cells_used.append([cx, cy])
            hdr, pack = _cell_data(folder, cx, cy)
            lv = [z for z in range(pack.min_level, pack.max_level + 1) if levels is None or z in levels]
            x_lo, x_hi = max(wx, cx * C), min(wx + w, (cx + 1) * C)
            y_lo, y_hi = max(wy, cy * C), min(wy + h, (cy + 1) * C)
            for X in range(x_lo, x_hi):
                for Y in range(y_lo, y_hi):
                    lx, ly = X - cx * C, Y - cy * C
                    chunk = pack.chunks[lotsrc.chunk_index(lx // 8, ly // 8)]
                    for z in lv:
                        e = chunk.get(lotsrc._pos(z, lx % 8, ly % 8, pack.min_level))
                        if e and e[1]:
                            squares[(X, Y, z)] = e[1]
            if rooms:
                for i, r in enumerate(hdr.rooms):
                    if levels is not None and r.level not in levels:
                        continue
                    for (a, b, rw, rh) in r.rects:
                        ax, by = a + cx * C, b + cy * C
                        if ax < wx + w and ax + rw > wx and by < wy + h and by + rh > wy:
                            outlines.append({"x": ax, "y": by, "w": rw, "h": rh, "z": r.level,
                                             "label": r.name if rw * rh >= 6 else None, "room": i, "cell": [cx, cy]})
    return squares, outlines, cells_used


def render_world_area(x: int, y: int, width: int = 64, height: int = 64, levels: list[int] | None = None,
                      directory: str | None = None, map_folder: str = "Muldraugh, KY",
                      rooms: bool = True, scale: float | None = None, out: str | None = None,
                      marks: list[dict] | None = None, title: str | None = None) -> dict:
    """marks: extra rectangles [{x, y, w, h, z, label, color}] in world coords, e.g. a planned basement
    footprint (w=h=1 for a single square)."""
    squares, outlines, cells = lot_squares(x, y, width, height, levels, directory, map_folder, rooms)
    title = title or f"{directory or map_folder}  x {x}..{x + width - 1}  y {y}..{y + height - 1}"
    shown = (outlines if rooms else []) + [{"color": "#ff4040", **m} for m in (marks or [])]
    img, info = render_squares(squares, x, y, width, height, scale, shown, title)
    p = _out_path(f"area_{x}_{y}_{width}x{height}.png", out)
    img.convert("RGB").save(p)
    info.update({"file": str(p), "cells": cells, "squares": len(squares),
                 "rooms": sorted({(o["label"] or "?") for o in outlines})[:60]})
    return info



# ------------------------------------------------------------------ TileZed .tmx

def render_cell_map(path: str, x: int = 0, y: int = 0, width: int = 64, height: int = 64,
                    levels: list[int] | None = None, scale: float | None = None, out: str | None = None) -> dict:
    _check_region(width, height)
    t = Tmx(check_readable(path))
    squares: dict[tuple[int, int, int], list[str]] = {}
    for el, lv, base, kind in t.layers():
        if kind != "tile" or el.get("visible") == "0" or (levels is not None and lv not in levels):
            continue
        lw = int(el.get("width", t.width))
        vals = t.tile_values(el)
        for yy in range(y, min(y + height, t.height)):
            row = yy * lw
            for xx in range(x, min(x + width, t.width)):
                v = vals[row + xx]
                if v & FLIP_MASK:
                    squares.setdefault((xx, yy, lv), []).append(t.gid_name(v))
    img, info = render_squares(squares, x, y, width, height, scale, None, f"{Path(path).name}  {x},{y} {width}x{height}")
    p = _out_path(f"{Path(path).stem}_{x}_{y}_{width}x{height}.png", out)
    img.convert("RGB").save(p)
    info.update({"file": str(p), "squares": len(squares),
                 "note": "lots placed in the .pzw (buildings) are not part of the .tmx and are not drawn"})
    return info


# ------------------------------------------------------------------ BuildingEd .tbx

def tbx_squares(path: str) -> tuple[dict[tuple[int, int, int], list[str]], int, int, int]:
    """Tiles of a BuildingEd .tbx per square: {(x, y, level): [tiles bottom to top]}, grid width/height
    (building size + 1, for the walls on the far edges), levels.
    Tile layer grids hold 1-based indexes into <user_tiles> (0 = empty)."""
    from . import xmlio
    root = xmlio.load(check_readable(path)).getroot()
    w, h = int(root.get("width")), int(root.get("height"))
    ut = root.find("user_tiles")
    names = [t.get("tile") for t in (ut.findall("tile") if ut is not None else [])]
    squares: dict[tuple[int, int, int], list[str]] = {}
    floors = root.findall("floor")
    for level, f in enumerate(floors):
        for layer in f.findall("tiles"):
            vals = [v for v in (layer.text or "").replace("\n", "").split(",") if v.strip() != ""]
            gw = w + 1 if len(vals) == (w + 1) * (h + 1) else w  # BuildingEd grids are (w+1)x(h+1): edge walls
            if len(vals) not in (w * h, (w + 1) * (h + 1)):
                continue
            for i, v in enumerate(vals):
                n = int(v)
                if 0 < n <= len(names) and names[n - 1]:
                    squares.setdefault((i % gw, i // gw, level), []).append(names[n - 1])
    return squares, w + 1, h + 1, len(floors)


def render_building_iso(path: str, level: int | None = None, scale: float | None = None,
                        out: str | None = None) -> dict:
    """Isometric picture of a BuildingEd .tbx (furniture, walls, floors), like the game shows it.
    level: one floor only (a cut-away view, best for basements); None draws all floors stacked."""
    squares, w, h, n = tbx_squares(path)
    if level is not None:
        squares = {(x, y, 0): t for (x, y, z), t in squares.items() if z == level}
    name = Path(path).stem
    title = f"{name}" + (f"  — рівень {level} з {n}" if level is not None else f"  — {n} рівн.")
    img, info = render_squares(squares, 0, 0, w, h, scale, None, None)
    bg = Image.new("RGBA", img.size, (24, 26, 30, 255))
    from PIL import ImageChops
    box = ImageChops.difference(img, bg).convert("RGB").getbbox()
    if box:
        img = img.crop((max(0, box[0] - 20), max(0, box[1] - 40), min(img.width, box[2] + 20), min(img.height, box[3] + 20)))
    ImageDraw.Draw(img).text((8, 6), title, fill="white", font=_font(16), stroke_width=2, stroke_fill="black")
    info["size"] = list(img.size)
    p = _out_path(f"{name}_iso{'' if level is None else '_L' + str(level)}.png", out)
    img.convert("RGB").save(p)
    info.update({"file": str(p), "building": [w, h], "levels": n, "squares": len(squares)})
    return info


def render_building_plan(path: str, cell: int = 24, out: str | None = None) -> dict:
    """Top-down plan of every floor: rooms coloured as in BuildingEd, with a legend."""
    b = tbxmod.describe_building(path, with_grids=True)
    w, h = b["width"], b["height"]
    # skip empty floors (no rooms, no objects) and keep the picture under ~2400 px wide
    b["floors"] = [f for f in b["floors"] if f["room_cells"] or f.get("object_list")] or b["floors"][:1]
    cell = max(4, min(cell, (MAX_PIXELS_W - 300) // max(1, len(b["floors"]) * (w + 2))))
    rooms = {r["id"]: r for r in b["rooms"]}
    font = _font(max(10, cell // 2))
    pad, gap, legend_w = 10, 30, 260
    floors = b["floors"]
    W = pad * 2 + len(floors) * (w * cell + gap) + legend_w
    H = pad * 2 + h * cell + 30
    img = Image.new("RGB", (W, H), (32, 34, 38))
    d = ImageDraw.Draw(img)

    def color(rid):
        c = rooms.get(rid, {}).get("color") or "200 200 200"
        return tuple(int(v) for v in c.split()[:3])

    for i, f in enumerate(floors):
        ox, oy = pad + i * (w * cell + gap), pad + 24
        d.text((ox, pad), f"level {f['level']}", fill="white", font=font)
        for yy, row in enumerate(f["room_grid"]):
            for xx, rid in enumerate(row):
                box = (ox + xx * cell, oy + yy * cell, ox + (xx + 1) * cell - 1, oy + (yy + 1) * cell - 1)
                d.rectangle(box, fill=color(rid) if rid else (52, 55, 60), outline=(70, 73, 78))
        for o in f.get("object_list", []):
            try:
                ox2, oy2 = ox + int(float(o.get("x", 0))) * cell, oy + int(float(o.get("y", 0))) * cell
            except ValueError:
                continue
            d.rectangle((ox2 + cell // 3, oy2 + cell // 3, ox2 + 2 * cell // 3, oy2 + 2 * cell // 3), fill=(20, 20, 20))
    lx = W - legend_w + 4
    for j, r in enumerate(b["rooms"]):
        y0 = pad + 24 + j * (cell + 4)
        d.rectangle((lx, y0, lx + cell, y0 + cell), fill=color(r["id"]))
        d.text((lx + cell + 6, y0 + cell // 2), f"{r['id']}. {r['name']} ({r['internal_name']})", fill="white",
               font=font, anchor="lm")
    p = _out_path(f"{Path(path).stem}_plan.png", out)
    img.save(p)
    return {"file": str(p), "size": [W, H], "building": [w, h], "floors": len(floors),
            "note": "small dark squares are doors/windows/furniture objects"}


# ------------------------------------------------------------------ tilesets

def search_tilesets(pattern: str, limit: int = 100) -> dict:
    """Tileset sheets whose name matches a regex (case-insensitive)."""
    tiles = _tiles()
    rx = re.compile(pattern, re.I)
    names = sorted(f.stem for f in tiles.dir.glob("*.png") if rx.search(f.stem))
    out = []
    for n in names[:limit]:
        g = tiles.geometry(n)
        im = tiles.sheet(n) if g else None
        out.append({"tileset": n, "cols": g[0] if g else None, "frame": list(g[1:]) if g else None,
                    "tiles_capacity": (im.width // g[1]) * (im.height // g[2]) if im is not None else None})
    return {"tiles_dir": str(tiles.dir), "matches": len(names), "tilesets": out}


def render_tileset(tileset: str, scale: float = 0.5, out: str | None = None) -> dict:
    """The whole sheet with tile numbers, to pick tile names (tileset_N)."""
    tiles = _tiles()
    g = tiles.geometry(tileset)
    im = tiles.sheet(tileset) if g else None
    if im is None:
        raise FileNotFoundError(f"no sheet {tileset}.png in {tiles.dir}")
    cols, fw, fh = g
    rows = im.height // fh
    sw, sh = max(1, int(fw * scale)), max(1, int(fh * scale))
    img = Image.new("RGB", (cols * sw, rows * sh), (40, 42, 46))
    small = im.resize((cols * sw, rows * sh), Image.LANCZOS)
    img.paste(small, (0, 0), small)
    d = ImageDraw.Draw(img)
    font = _font(max(10, int(22 * scale)))
    empty = []
    for n in range(cols * rows):
        x, y = (n % cols) * sw, (n // cols) * sh
        if im.crop(((n % cols) * fw, (n // cols) * fh, (n % cols + 1) * fw, (n // cols + 1) * fh)).getbbox() is None:
            empty.append(n)
            continue
        d.rectangle((x, y, x + sw - 1, y + sh - 1), outline=(80, 84, 90))
        d.text((x + 3, y + 2), str(n), fill="yellow", font=font, stroke_width=2, stroke_fill="black")
    p = _out_path(f"tileset_{tileset}.png", out)
    img.save(p)
    return {"file": str(p), "tileset": tileset, "cols": cols, "rows": rows,
            "tiles": cols * rows - len(empty), "name_pattern": f"{tileset}_<N>"}


def render_tile(name: str, out: str | None = None) -> dict:
    fr = _tiles().frame(name)
    if fr is None:
        raise FileNotFoundError(f"tile {name} not found in the sheets")
    p = _out_path(f"tile_{name}.png", out)
    fr.save(p)
    return {"file": str(p), "size": list(fr.size)}


# ------------------------------------------------------------------ MCP

def register(mcp) -> None:
    from mcp.server.fastmcp import Image as McpImage

    def reply(info: dict):
        return [McpImage(path=info["file"]), json.dumps(info, ensure_ascii=False)]

    @mcp.tool(name="render_world_area")
    def _render_world_area(x: int, y: int, width: int = 64, height: int = 64, levels: list[int] | None = None,
                               directory: str | None = None, map_folder: str = "Muldraugh, KY",
                               rooms: bool = True, scale: float | None = None,
                               marks: list[dict] | None = None, title: str | None = None):
        """Isometric picture of a world area (world tile coords, up to 160x160) from compiled lots.
        Without `directory` it reads the game's own cells (copied read-only into temp\\runs).
        levels: e.g. [0] or [-1]; rooms draws room outlines with their names. PNG saved in temp\\runs\\worlded-renders.
        marks: extra rectangles [{x, y, w, h, z, label, color}] (world coords), e.g. a planned basement footprint."""
        return reply(render_world_area(x, y, width, height, levels, directory, map_folder, rooms, scale,
                                       marks=marks, title=title))

    @mcp.tool(name="render_cell_map")
    def _render_cell_map(path: str, x: int = 0, y: int = 0, width: int = 64, height: int = 64,
                         levels: list[int] | None = None, scale: float | None = None):
        """Isometric picture of part of a TileZed .tmx (cell-local coords 0..255)."""
        return reply(render_cell_map(path, x, y, width, height, levels, scale))

    @mcp.tool(name="render_building_plan")
    def _render_building_plan(path: str):
        """Top-down plan of a BuildingEd .tbx: rooms per floor in their colours, with a legend."""
        return reply(render_building_plan(path))

    @mcp.tool(name="render_building_iso")
    def _render_building_iso(path: str, level: int | None = None, scale: float | None = None):
        """Isometric picture of a BuildingEd .tbx with all its tiles (walls, floors, furniture), like in the game.
        level: draw one floor as a cut-away (good for basements/bunkers: see basements_catalog source_tbx)."""
        return reply(render_building_iso(path, level, scale))

    @mcp.tool(name="tilesets_search")
    def _tilesets_search(pattern: str, limit: int = 100) -> dict:
        """Find tilesets by regex (e.g. 'bunker|military', 'floors_interior'). Tile names are <tileset>_<N>."""
        return search_tilesets(pattern, limit)

    @mcp.tool(name="render_tileset")
    def _render_tileset(tileset: str, scale: float = 0.5):
        """Picture of a whole tileset with tile numbers, to choose tile names."""
        return reply(render_tileset(tileset, scale))
