"""Overview maps of the world from compiled lots, in three looks:

- terrain:   top-down, like the in-game map (water, roads, grass, trees, buildings);
- buildings: top-down, buildings coloured by type (homes, shops, food, medical, police...), with a legend;
- 3d:        isometric 2.5D: the terrain map turned 45 degrees, buildings as blocks as tall as their floors.

A building's type comes from its room names (bedroom -> home, policeoffice -> police, ...).
`map_viewer` puts all three into one HTML page with buttons, zoom and pan.
"""
from __future__ import annotations

import base64
import io
import json
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw

from . import lotsrc
from .render import _cell_data, _ensure_cell, _font, _out_path

MAP_MAX = 2048  # squares per side

_TERRAIN = [  # first matching prefix of any tile on the square (z=0), top tile first
    ("blends_natural_02", (52, 92, 150)),          # water
    ("vegetation_trees", (38, 74, 36)),
    ("walls_", (70, 60, 52)),
    ("floors_exterior_street", (112, 112, 112)),
    ("blends_street", (112, 112, 112)),
    ("floors_interior", (196, 170, 128)),
    ("carpentry_02", (196, 170, 128)),
    ("blends_natural_01", (88, 122, 62)),
    ("floors_exterior", (150, 146, 138)),
]
_GROUND = (120, 130, 100)
_BUILDING = (205, 160, 110)
_WALL = (70, 60, 52)

# building types: id -> (Ukrainian label, colour)
TYPES = {
    "home": ("Житло", (222, 186, 128)),
    "shop": ("Магазини й послуги", (246, 210, 60)),
    "food": ("Їжа й бари", (244, 128, 44)),
    "office": ("Офіси", (80, 200, 200)),
    "medical": ("Медицина", (236, 64, 88)),
    "services": ("Поліція, пожежні, армія", (66, 112, 240)),
    "education": ("Школи, церкви, культура", (176, 100, 226)),
    "industry": ("Промисловість і склади", (150, 136, 124)),
    "farm": ("Ферми", (124, 200, 76)),
    "outbuilding": ("Гаражі й сараї", (168, 156, 140)),
    "motel": ("Мотелі й готелі", (240, 140, 196)),
    "other": ("Інше", (205, 205, 205)),
}
TYPES_EN = {"home": "Homes", "shop": "Shops and services", "food": "Food and bars", "office": "Offices",
            "medical": "Medical", "services": "Police, fire, army", "education": "Schools, churches, culture",
            "industry": "Industry and warehouses", "farm": "Farms", "outbuilding": "Garages and sheds",
            "motel": "Motels and hotels", "other": "Other"}
_KEYWORDS = [  # (type, substrings) checked in this order for each room name
    ("services", ("police", "fire", "prison", "security", "interrogation", "evidence", "detective", "captain",
                  "army", "military", "guard", "armory", "radio")),
    ("medical", ("medical", "hospital", "pharmac", "clinic", "dentist", "laboratory", "morgue", "surgery")),
    ("education", ("classroom", "school", "elementary", "secondary", "library", "church", "daycare", "theatre",
                   "gallery", "chapel", "mainhall", "music", "backstage", "dressingroom")),
    ("motel", ("motel", "hotel")),
    ("food", ("restaurant", "dining", "cafe", "bakery", "burger", "donut", "icecream", "pizza", "spiffo",
              "seafood", "fishchips", "crepe", "hotdog", "butcher", "cafeteria", "western", "italian", "chinese",
              "diner", "kitchen_", "barkitchen", "barstorage", "bar")),
    ("farm", ("barn", "farm", "pigsty", "hay", "greenhouse", "chicken", "stable", "cowshed")),
    ("industry", ("factory", "warehouse", "mechanic", "metal", "construction", "fabrication", "logging",
                  "workshop", "industrial", "plant", "loading")),
    ("shop", ("store", "grocery", "gigamart", "mall", "gas2go", "fossoil", "liquor", "jewel", "post", "bank",
              "vault", "depositboxes", "movierental", "zippee", "spa", "salon", "barber", "arcade", "gym",
              "carsupply", "paintershop", "pawn", "laundromat", "giftstore", "aesthetic", "fishing")),
    ("office", ("office", "meetingroom", "lobby", "conference")),
    ("home", ("bedroom", "livingroom", "diningroom", "kitchen")),
    ("outbuilding", ("garage", "shed", "gardeningstorage", "toolstorage")),
]
_WEIGHT = {"home": 1.0, "office": 0.5, "outbuilding": 0.3}


def room_type(name: str) -> str | None:
    n = name.lower()
    for t, words in _KEYWORDS:
        for w in words:
            if w == "bar" and not (n == "bar" or n.startswith("bar_")):
                continue
            if w == "kitchen" and n != "kitchen":
                continue
            if w in n:
                return t
    return None


def building_type(room_names: list[str]) -> str:
    score: dict[str, float] = {}
    for name in room_names:
        t = room_type(name)
        if t:
            score[t] = score.get(t, 0) + _WEIGHT.get(t, 2.0)
    for t in ("services", "medical", "education", "motel"):
        if score.get(t):
            return t
    return max(score, key=score.get) if score else "other"


@dataclass
class Building:
    type: str
    floors: int
    rects: list[tuple[int, int, int, int]] = field(default_factory=list)  # level-0 rects, world coords
    rooms: list[str] = field(default_factory=list)


def map_data(x: int, y: int, width: int, height: int, directory: str | None = None,
             map_folder: str = "Muldraugh, KY"):
    """Terrain image (1 px per square, buildings not filled) and the buildings of the area."""
    if width <= 0 or height <= 0 or width > MAP_MAX or height > MAP_MAX:
        raise ValueError(f"width/height must be 1..{MAP_MAX}")
    d = Path(directory) if directory else None
    img = Image.new("RGB", (width, height), (24, 26, 30))
    pix = img.load()
    C, K = lotsrc.CELL, lotsrc.CHUNK
    cells, buildings = [], []
    for cx in range(x // C, (x + width - 1) // C + 1):
        for cy in range(y // C, (y + height - 1) // C + 1):
            folder = _ensure_cell(d, map_folder, cx, cy)
            if folder is None:
                continue
            cells.append([cx, cy])
            hdr, pack = _cell_data(folder, cx, cy)
            base = (0 - pack.min_level) * K * K
            for ci, chunk in enumerate(pack.chunks):
                ox = cx * C + (ci // lotsrc.CHUNKS_PER_SIDE) * K - x
                oy = cy * C + (ci % lotsrc.CHUNKS_PER_SIDE) * K - y
                if ox + K <= 0 or oy + K <= 0 or ox >= width or oy >= height:
                    continue
                for pos in range(base, base + K * K):
                    e = chunk.get(pos)
                    if not (e and e[1]):
                        continue
                    r = pos - base
                    X, Y = ox + r // K, oy + r % K
                    if 0 <= X < width and 0 <= Y < height:
                        pix[X, Y] = _color(e[1])
            for room_ids in hdr.buildings:
                rooms = [hdr.rooms[i] for i in room_ids if 0 <= i < len(hdr.rooms)]
                ground = [r for r in rooms if r.level == 0 and r.name != "emptyoutside"]
                if not ground:
                    continue
                rects = [(cx * C + a, cy * C + b, rw, rh) for r in ground for (a, b, rw, rh) in r.rects]
                if not any(a < x + width and a + rw > x and b < y + height and b + rh > y for a, b, rw, rh in rects):
                    continue
                names = [r.name for r in rooms]
                floors = max(r.level for r in rooms) + 1
                buildings.append(Building(building_type(names), max(1, floors), rects, sorted(set(names))))
    return img, buildings, cells


def _color(tiles: list[str]):
    for name in reversed(tiles):
        for prefix, col in _TERRAIN:
            if name.startswith(prefix):
                return col
    return _GROUND


def _fill_buildings(img: Image.Image, x: int, y: int, buildings: list[Building], by_type: bool):
    draw = ImageDraw.Draw(img)
    for b in buildings:
        col = TYPES[b.type][1] if by_type else _BUILDING
        for (a, c, rw, rh) in b.rects:
            draw.rectangle([a - x, c - y, a - x + rw - 1, c - y + rh - 1], fill=col)


def _shade(col, k):
    return tuple(max(0, min(255, int(v * k))) for v in col)


def _iso(img: Image.Image, x: int, y: int, width: int, height: int, buildings: list[Building],
         a: float, floor_px: float, by_type: bool):
    """Turn the top-down image 45 degrees into an isometric picture and raise buildings as blocks.
    Square (X, Y) -> screen ((X - Y) * a + off, (X + Y) * a / 2 + top)."""
    top = int(max((b.floors for b in buildings), default=1) * floor_px) + 40
    off = height * a
    W, H = int((width + height) * a) + 2, int((width + height) * a / 2) + top + 2
    # inverse affine for PIL: input = f(output)
    coeffs = (1 / (2 * a), 1 / a, -off / (2 * a) - top / a,
              -1 / (2 * a), 1 / a, off / (2 * a) - top / a)
    ground = img.transform((W, H), Image.AFFINE, coeffs, resample=Image.NEAREST, fillcolor=(24, 26, 30))
    draw = ImageDraw.Draw(ground)

    def P(X, Y, z=0.0):
        X, Y = X - x, Y - y
        return ((X - Y) * a + off, (X + Y) * a / 2 + top - z)

    boxes = []
    for b in buildings:
        col = TYPES[b.type][1] if by_type else _BUILDING
        h = b.floors * floor_px
        for (rx, ry, rw, rh) in b.rects:
            boxes.append((rx + rw + ry + rh, rx, ry, rw, rh, h, col))
    boxes.sort()
    for _, rx, ry, rw, rh, h, col in boxes:
        # south-west face (along x at y+h) and south-east face (along y at x+w), then the roof
        draw.polygon([P(rx, ry + rh), P(rx + rw, ry + rh), P(rx + rw, ry + rh, h), P(rx, ry + rh, h)],
                     fill=_shade(col, 0.62))
        draw.polygon([P(rx + rw, ry), P(rx + rw, ry + rh), P(rx + rw, ry + rh, h), P(rx + rw, ry, h)],
                     fill=_shade(col, 0.8))
        draw.polygon([P(rx, ry, h), P(rx + rw, ry, h), P(rx + rw, ry + rh, h), P(rx, ry + rh, h)],
                     fill=col, outline=_shade(col, 0.5))
    return ground, P


def _marks_flat(img, x, y, marks, px):
    draw = ImageDraw.Draw(img)
    font = _font(max(14, 8 * px + 6))
    for m in marks or []:
        col = m.get("color", "#ff4040")
        x0, y0 = (m["x"] - x) * px, (m["y"] - y) * px
        w, h = max(1, m.get("w", 1)) * px, max(1, m.get("h", 1)) * px
        if w <= 2 * px and h <= 2 * px:
            r = 5 + 2 * px
            draw.ellipse([x0 - r, y0 - r, x0 + r, y0 + r], fill=col, outline="black", width=2)
        else:
            draw.rectangle([x0, y0, x0 + w, y0 + h], outline=col, width=max(2, px + 1))
        _label(draw, m, x0 + w + 8, y0, col, font)


def _marks_iso(img, P, marks, a):
    draw = ImageDraw.Draw(img)
    font = _font(16)
    for m in marks or []:
        col = m.get("color", "#ff4040")
        w, h = max(1, m.get("w", 1)), max(1, m.get("h", 1))
        X, Y = m["x"], m["y"]
        if w <= 2 and h <= 2:
            cx, cy = P(X, Y)
            r = 7
            draw.line([cx, cy, cx, cy - 26], fill=col, width=3)
            draw.ellipse([cx - r, cy - 26 - r, cx + r, cy - 26 + r], fill=col, outline="black", width=2)
            _label(draw, m, cx + 12, cy - 36, col, font)
        else:
            pts = [P(X, Y), P(X + w, Y), P(X + w, Y + h), P(X, Y + h)]
            draw.polygon(pts, outline=col, width=3)
            _label(draw, m, pts[1][0] + 8, pts[1][1] - 8, col, font)


def _label(draw, m, lx, ly, col, font):
    text = m.get("label")
    if not text:
        return
    if m.get("label_side") == "left":
        draw.text((lx - 16, ly), text, fill=col, font=font, anchor="ra", stroke_width=3, stroke_fill="black")
    else:
        draw.text((lx, ly), text, fill=col, font=font, stroke_width=3, stroke_fill="black")


def _legend(img, buildings):
    present = [t for t in TYPES if any(b.type == t for b in buildings)]
    if not present:
        return
    draw = ImageDraw.Draw(img)
    font = _font(15)
    lh = 22
    x0, y0 = 10, img.height - 14 - lh * len(present)
    draw.rectangle([x0 - 6, y0 - 8, x0 + 250, img.height - 6], fill=(20, 22, 26))
    for i, t in enumerate(present):
        label, col = TYPES[t]
        n = sum(1 for b in buildings if b.type == t)
        yy = y0 + i * lh
        draw.rectangle([x0, yy + 3, x0 + 16, yy + 17], fill=col, outline="black")
        draw.text((x0 + 24, yy + 1), f"{label} — {n}", fill="white", font=font)


def render(x: int, y: int, width: int = 768, height: int = 768, style: str = "terrain",
           directory: str | None = None, map_folder: str = "Muldraugh, KY", marks: list[dict] | None = None,
           px: int = 1, iso_scale: float = 1.0, title: str | None = None, out: str | None = None,
           _data=None, legend: bool = True) -> dict:
    """One map image. style: terrain | buildings | 3d. legend/title off: the HTML viewer draws its own."""
    if style not in ("terrain", "buildings", "3d"):
        raise ValueError("style: terrain | buildings | 3d")
    terrain, buildings, cells = _data or map_data(x, y, width, height, directory, map_folder)
    img = terrain.copy()
    if style == "3d":
        img, P = _iso(img, x, y, width, height, buildings, a=iso_scale, floor_px=4 * iso_scale + 2, by_type=True)
        _marks_iso(img, P, marks, iso_scale)
        if legend:
            _legend(img, buildings)
    else:
        _fill_buildings(img, x, y, buildings, by_type=(style == "buildings"))
        if px > 1:
            img = img.resize((width * px, height * px), Image.NEAREST)
        _marks_flat(img, x, y, marks, px)
        if style == "buildings" and legend:
            _legend(img, buildings)
    draw = ImageDraw.Draw(img)
    if legend:
        draw.text((8, 6), title or f"{directory or map_folder}  x {x}..{x + width - 1}  y {y}..{y + height - 1}",
                  fill="white", font=_font(18), stroke_width=3, stroke_fill="black")
    p = _out_path(f"map_{style}_{x}_{y}_{width}x{height}.png", out)
    img.save(p)
    counts = {t: sum(1 for b in buildings if b.type == t) for t in TYPES}
    return {"file": str(p), "style": style, "size": list(img.size), "cells": cells,
            "buildings": len(buildings), "by_type": {t: n for t, n in counts.items() if n}}


_VIEWER = """<!DOCTYPE html>
<html lang="uk"><head><meta charset="utf-8"><title>%(title)s</title>
<style>
html,body{margin:0;height:100%%;background:#18191c;color:#e8e8e8;font:14px "Segoe UI",sans-serif;overflow:hidden}
#bar{position:fixed;top:0;left:0;right:0;display:flex;gap:6px;align-items:center;padding:8px 10px;
 background:#202227ee;z-index:2;border-bottom:1px solid #333}
#bar b{margin-right:10px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:40%%}
#legend{position:fixed;left:10px;bottom:10px;background:#202227ee;border:1px solid #333;border-radius:8px;
 padding:8px 12px;z-index:2;display:none}
#legend div{display:flex;align-items:center;gap:8px;line-height:22px}
#legend i{display:inline-block;width:14px;height:14px;border:1px solid #000}
button{background:#2c2f36;color:#e8e8e8;border:1px solid #444;border-radius:6px;padding:6px 12px;cursor:pointer;font:inherit}
button.on{background:#3d6fe0;border-color:#3d6fe0;color:#fff}
#hint{margin-left:auto;color:#9a9a9a}
#view{position:absolute;top:46px;left:0;right:0;bottom:0;cursor:grab}
#view.drag{cursor:grabbing}
#view img{position:absolute;left:0;top:0;transform-origin:0 0;image-rendering:pixelated;user-select:none;-webkit-user-drag:none}
</style></head><body>
<div id="bar"><b>%(title)s</b>
<button data-k="terrain">Місцевість</button><button data-k="buildings">Типи будівель</button><button data-k="3d">3D</button>
<button id="fit">Вмістити</button><span id="hint">колесо — масштаб, перетягування — рух, 1/2/3 — вигляд</span></div>
<div id="view"><img id="img" alt=""></div><div id="legend">%(legend)s</div>
<script>
const SRC = %(images)s;
const img = document.getElementById('img'), view = document.getElementById('view');
let k = 'terrain', s = 1, tx = 0, ty = 0;
function apply(){ img.style.transform = `translate(${tx}px,${ty}px) scale(${s})`; }
function fit(){ const W = view.clientWidth, H = view.clientHeight;
  s = Math.min(W / img.naturalWidth, H / img.naturalHeight); tx = (W - img.naturalWidth * s) / 2; ty = (H - img.naturalHeight * s) / 2; apply(); }
function show(n){ k = n; document.querySelectorAll('button[data-k]').forEach(b => b.classList.toggle('on', b.dataset.k === n));
  document.getElementById('legend').style.display = n === 'terrain' ? 'none' : 'block';
  img.onload = fit; img.src = SRC[n]; }
document.querySelectorAll('button[data-k]').forEach(b => b.onclick = () => show(b.dataset.k));
document.getElementById('fit').onclick = fit;
view.addEventListener('wheel', e => { e.preventDefault(); const r = view.getBoundingClientRect();
  const mx = e.clientX - r.left, my = e.clientY - r.top, f = e.deltaY < 0 ? 1.2 : 1 / 1.2;
  tx = mx - (mx - tx) * f; ty = my - (my - ty) * f; s *= f; apply(); }, {passive:false});
let d = null;
view.addEventListener('mousedown', e => { d = [e.clientX - tx, e.clientY - ty]; view.classList.add('drag'); });
addEventListener('mouseup', () => { d = null; view.classList.remove('drag'); });
addEventListener('mousemove', e => { if (d) { tx = e.clientX - d[0]; ty = e.clientY - d[1]; apply(); } });
addEventListener('keydown', e => { const m = {'1':'terrain','2':'buildings','3':'3d'}[e.key]; if (m) show(m); });
addEventListener('resize', fit);
show('terrain');
</script></body></html>
"""


def viewer(x: int, y: int, width: int = 768, height: int = 768, directory: str | None = None,
           map_folder: str = "Muldraugh, KY", marks: list[dict] | None = None, px: int = 1,
           iso_scale: float = 1.0, title: str | None = None, out: str | None = None) -> dict:
    """All three looks in one self-contained HTML page with buttons (Місцевість / Типи будівель / 3D)."""
    data = map_data(x, y, width, height, directory, map_folder)
    t = title or f"{directory or map_folder}  x {x}..{x + width - 1}  y {y}..{y + height - 1}"
    images, files, info = {}, {}, {}
    for style in ("terrain", "buildings", "3d"):
        r = render(x, y, width, height, style, directory, map_folder, marks, px, iso_scale, t, _data=data,
                   legend=False)
        files[style] = r["file"]
        info = r
        buf = io.BytesIO()
        Image.open(r["file"]).save(buf, "PNG", optimize=True)
        images[style] = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    page = _out_path(f"map_viewer_{x}_{y}_{width}x{height}.html", out)
    rows = "".join(f'<div><i style="background:rgb{TYPES[k][1]}"></i>{TYPES[k][0]} — {n}</div>'
                   for k, n in info["by_type"].items())
    page.write_text(_VIEWER % {"title": t.replace("<", "&lt;"), "images": json.dumps(images), "legend": rows},
                    encoding="utf-8")
    return {"file": str(page), "images": files, "buildings": info["buildings"], "by_type": info["by_type"],
            "size_kb": round(page.stat().st_size / 1024)}


def register(mcp) -> None:
    from mcp.server.fastmcp import Image as McpImage

    @mcp.tool(name="render_world_map")
    def _render_world_map(x: int, y: int, width: int = 768, height: int = 768, style: str = "terrain",
                          directory: str | None = None, map_folder: str = "Muldraugh, KY",
                          marks: list[dict] | None = None, px: int = 1, iso_scale: float = 1.0,
                          title: str | None = None):
        """Overview map of up to 2048x2048 squares. style: terrain (like the in-game map) | buildings
        (coloured by type: homes, shops, food, medical, police..., with a legend) | 3d (isometric, buildings
        as blocks as tall as their floors). marks: [{x, y, w, h, label, color, label_side}] in world coords
        (w=h=1 is a pin). For a small place in full game detail use render_world_area."""
        r = render(x, y, width, height, style, directory, map_folder, marks, px, iso_scale, title)
        return [McpImage(path=r["file"]), json.dumps(r, ensure_ascii=False)]

    @mcp.tool(name="map_viewer")
    def _map_viewer(x: int, y: int, width: int = 768, height: int = 768, directory: str | None = None,
                    map_folder: str = "Muldraugh, KY", marks: list[dict] | None = None, px: int = 1,
                    iso_scale: float = 1.0, title: str | None = None) -> dict:
        """One HTML page (self-contained, opens in any browser) with the three looks of render_world_map
        and buttons to switch between them (Місцевість / Типи будівель / 3D), wheel zoom and drag to pan."""
        return viewer(x, y, width, height, directory, map_folder, marks, px, iso_scale, title)
