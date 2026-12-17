"""Pictures of one house's ground floor as it looks in the game, for choosing where a basement entrance goes:
- "iso": the game's isometric view of level 0 only (no roof, no upper floors), drawn with the game's tiles;
- "top": the same tiles from above: floors unrolled into squares (each floor tile's diamond mapped onto its
  square), furniture and fixtures as their own sprites shrunk into the square, walls along the room borders of the
  lots, doors and windows marked on those walls.
Each picture comes with what the window needs to put points on it (square -> pixel)."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from . import lotsrc, render
from .config import RUNS_DIR

OUT = RUNS_DIR / "_app" / "houseview"
GROUND = ("floors_", "blends_")
SKIP_TOP = ("walls_", "roofs_", "lighting_outdoor")  # walls: drawn as lines; nothing above the floor of interest
DOORS = ("fixtures_doors", "doors_", "fixtures_doorframes", "location_community_church_small_01_doors")
WINDOWS = ("fixtures_windows", "windows_")


def _squares(x0: int, y0: int, w: int, h: int, directory: str | None):
    squares, outlines, _ = render.lot_squares(x0, y0, w, h, [0], directory, rooms=True)
    room = {}
    for o in outlines:
        if o.get("z", 0) != 0:
            continue
        rid = (tuple(o["cell"]), o["room"])
        for X in range(o["x"], o["x"] + o["w"]):
            for Y in range(o["y"], o["y"] + o["h"]):
                room[(X, Y)] = rid
    return {(x, y): t for (x, y, z), t in squares.items() if z == 0}, room


_floor_cache: dict = {}
_icon_cache: dict = {}


def _floor_square(tiles, name: str, P: int) -> Image.Image | None:
    """The floor diamond of a tile, mapped onto a P x P square (north-west corner = the diamond's top vertex)."""
    key = (name, P)
    if key in _floor_cache:
        return _floor_cache[key]
    fr = tiles.frame(name, 1.0)
    out = None
    if fr is not None:
        W, H = fr.size
        top = (W / 2, H - render.DH)  # top vertex; right vertex = top + (DW/2, DH/2); left = top + (-DW/2, DH/2)
        a, b, c = (render.DW / 2) / P, -(render.DW / 2) / P, top[0]
        d, e, f = (render.DH / 2) / P, (render.DH / 2) / P, top[1]
        out = fr.transform((P, P), Image.AFFINE, (a, b, c, d, e, f), resample=Image.BILINEAR)
        if out.getbbox() is None:
            out = None
    if len(_floor_cache) > 400:
        _floor_cache.clear()
    _floor_cache[key] = out
    return out


def _icon(tiles, name: str, P: int) -> Image.Image | None:
    key = (name, P)
    if key in _icon_cache:
        return _icon_cache[key]
    fr = tiles.frame(name, 1.0)
    out = None
    if fr is not None and fr.getbbox():
        im = fr.crop(fr.getbbox())
        k = P * 0.95 / max(im.size)
        out = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
    if len(_icon_cache) > 400:
        _icon_cache.clear()
    _icon_cache[key] = out
    return out


def top_view(x0: int, y0: int, w: int, h: int, directory: str | None = None, P: int = 28) -> tuple[Image.Image, dict]:
    tiles = render._tiles()
    sq, room = _squares(x0, y0, w, h, directory)
    img = Image.new("RGBA", (w * P, h * P), (24, 26, 30, 255))
    icons = []
    for (X, Y), ts in sq.items():
        px, py = (X - x0) * P, (Y - y0) * P
        for t in ts:
            if t.startswith(GROUND):
                f = _floor_square(tiles, t, P)
                if f is not None:
                    img.alpha_composite(f, (px, py))
            elif not t.startswith(SKIP_TOP + DOORS + WINDOWS):
                icons.append((X, Y, t))
    # rooms a little lighter than the yard, so the house stands out
    shade = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for (X, Y) in sq:
        if (X, Y) not in room:
            sd.rectangle(((X - x0) * P, (Y - y0) * P, (X - x0 + 1) * P - 1, (Y - y0 + 1) * P - 1), fill=(0, 0, 0, 70))
    img.alpha_composite(shade)
    for X, Y, t in icons:
        ic = _icon(tiles, t, P)
        if ic is not None:
            px, py = (X - x0) * P + (P - ic.width) // 2, (Y - y0) * P + (P - ic.height) // 2
            img.alpha_composite(ic, (px, py))
    d = ImageDraw.Draw(img)
    lw = max(2, P // 7)
    # walls: every edge between two different rooms, or a room and the outside
    for (X, Y), r in room.items():
        px, py = (X - x0) * P, (Y - y0) * P
        for dx, dy, line in ((0, -1, (px, py, px + P, py)), (-1, 0, (px, py, px, py + P)),
                             (0, 1, (px, py + P, px + P, py + P)), (1, 0, (px + P, py, px + P, py + P))):
            if room.get((X + dx, Y + dy)) != r:
                d.line(line, fill=(235, 235, 230, 255), width=lw)
    # doors and windows sit on the north or west edge of their square
    for (X, Y), ts in sq.items():
        kind = "door" if any(t.startswith(DOORS) or "door" in t for t in ts) else \
            "window" if any(t.startswith(WINDOWS) or "window" in t for t in ts) else None
        if not kind:
            continue
        px, py = (X - x0) * P, (Y - y0) * P
        r = room.get((X, Y))
        north = room.get((X, Y - 1)) != r
        west = room.get((X - 1, Y)) != r
        col = (176, 110, 50, 255) if kind == "door" else (120, 190, 240, 255)
        seg = (px + 3, py, px + P - 3, py) if (north or not west) else (px, py + 3, px, py + P - 3)
        d.line(seg, fill=col, width=lw + 2)
    return img, {"kind": "top", "x0": x0, "y0": y0, "P": P}


def iso_view(x0: int, y0: int, w: int, h: int, directory: str | None = None) -> tuple[Image.Image, dict]:
    sq, _ = _squares(x0, y0, w, h, directory)
    squares = {(x, y, 0): [t for t in ts if not t.startswith("roofs_")] for (x, y), ts in sq.items()}
    s = min(0.5, 1800 / ((w + h) * (render.DW / 2)))
    img, info = render.render_squares(squares, x0, y0, w, h, s, [], None)
    top_margin = 448  # render_squares: 448 + (zmax - zmin) * LH, one level here
    # cut off the empty band above (room for upper floors that are not drawn here)
    bg = Image.new("RGBA", img.size, (24, 26, 30, 255))
    from PIL import ImageChops
    box = ImageChops.difference(img, bg).getbbox() or (0, 0, img.width, img.height)
    ox, oy = max(0, box[0] - 8), max(0, box[1] - 8)
    img = img.crop((ox, oy, min(img.width, box[2] + 8), min(img.height, box[3] + 8)))
    return img, {"kind": "iso", "x0": x0, "y0": y0, "w": w, "h": h, "s": s, "top": top_margin,
                 "DW": render.DW, "DH": render.DH, "ox": ox, "oy": oy}


def house_views(bbox: list[int], directory: str | None = None, margin: int = 3) -> dict:
    bx, by, bw, bh = bbox
    x0, y0, w, h = bx - margin, by - margin, bw + 2 * margin, bh + 2 * margin
    OUT.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, fn in (("top", top_view), ("iso", iso_view)):
        img, geo = fn(x0, y0, w, h, directory)
        f = OUT / f"{name}_{bx}_{by}_{bw}x{bh}.png"
        img.convert("RGB").save(f)
        out[name] = {"file": str(f), "size": list(img.size), **geo}
    return out
