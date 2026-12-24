"""A look inside a building of the catalogue: one floor at a time, with its walls whole, low or hidden."""
from __future__ import annotations

import functools
import re
import struct
import threading
from pathlib import Path

from . import basements, decor, houses, pzby, render

PICTURES = houses.CACHE_DIR / "inside"
WALLS = ("low", "none", "near", "all")
KINDS = ("basement", "house", "mod", "map")
_lock = threading.Lock()
BLACK = "floors_exterior_street_01_18"  # over the rooms of the floor below a bunker has their ceiling and this black floor


def _source(kind: str, id: str, slug: str = "") -> dict:
    stamp = 0
    if kind == "map" and slug:  # the building may change with every edit of the project
        from . import placement
        try:
            stamp = (placement.MODS_DIR / slug / placement.PROJECT_FILE).stat().st_mtime_ns
        except OSError:
            pass
    return _read(kind, id, slug, stamp)


@functools.lru_cache(maxsize=6)
def _read(kind: str, id: str, slug: str, stamp: int) -> dict:
    """{squares {(x, y, z): tiles}, rooms: squares inside rooms, rect of the building, levels from the top down};
    z below 0 is under the ground."""
    if kind == "basement":
        own = basements.OWN.get(id)
        d = own or basements._parse_vanilla()["basements"].get(id)
        if not d:
            raise ValueError(f"unknown basement {id!r}")
        try:
            r = pzby.read(own["pzby"] if own else basements.pzby_file(id, d))
        except (IndexError, KeyError, OverflowError, struct.error, OSError) as ex:  # a few old files of the game
            raise ValueError("Файл цього підвалу не читається") from ex
        inner = {(a + i, c + j, z - r["levels"]) for _, z, rects, _ in r["rooms"] for a, c, w, h in rects for i in range(w) for j in range(h)}
        sq = {(x, y, z - r["levels"]): ts for (x, y, z), ts in r["squares"].items()}
        inner -= {k for k, ts in sq.items() if BLACK in ts}
        sq = {k: [t for t in ts if t != BLACK and not t.startswith("ceilings_")] if BLACK in ts else ts for k, ts in sq.items()}
        sq = {k: ts for k, ts in sq.items() if ts}
        w, h = max((k[0] for k in sq), default=0) + 1, max((k[1] for k in sq), default=0) + 1
        return {"squares": sq, "rooms": inner, "rect": (0, 0, w, h), "levels": sorted({k[2] for k in sq}, reverse=True), "margin": 0}
    if kind == "house":
        d = houses.design(id)
        x, y = d["places"][0]
        w, h, m = d["w"], d["h"], 2
        sq, rooms, _ = render.lot_squares(x - m, y - m, w + 2 * m, h + 2 * m, list(range(-32, min(32, d["floors"] + 2))))
        zs = {q["z"] for q in rooms if q["x"] < x + w and q["y"] < y + h and q["x"] + q["w"] > x and q["y"] + q["h"] > y}
        inner = {(q["x"] + i, q["y"] + j, q["z"]) for q in rooms for i in range(q["w"]) for j in range(q["h"])}
        zs = {z for z in zs if z < 0 and d["basement"]} | set(range(d["floors"]))
        return {"squares": sq, "rooms": inner, "rect": (x, y, w, h), "levels": sorted(zs, reverse=True), "margin": m}
    if kind == "map":  # what stands on the map: id is "x,y" of a square of it, slug the project or nothing
        from . import placement
        try:
            x, y = (int(v) for v in id.split(","))
        except ValueError:
            raise ValueError(f"unknown square {id!r}") from None
        world = placement.open_project(slug).get("map", "Muldraugh, KY") if slug else "Muldraugh, KY"
        b = placement.building_at(x, y, world, slug or None)
        if not b:
            raise ValueError("Тут немає будинку")
        (x, y, w, h), m = b["bbox"], 2
        sq, rooms, _ = render.lot_squares(x - m, y - m, w + 2 * m, h + 2 * m, list(range(-32, min(32, b["floors"] + 2))), map_folder=world, mod_id=slug or None, most=1 << 18)
        inner = {(q["x"] + i, q["y"] + j, q["z"]) for q in rooms for i in range(q["w"]) for j in range(q["h"])}
        zs = {z for z in b["levels"] if z < 0} | set(range(b["floors"]))
        return {"squares": sq, "rooms": inner, "rect": (x, y, w, h), "levels": sorted(zs, reverse=True), "margin": m}
    if kind == "mod":
        from . import modimport
        ext = modimport.extract(slug, id, margin=2)
        b = ext["building"]
        x, y, w, h = b["bbox"]
        zs = {r[1] for r in ext["rooms"]} or {0}
        return {"squares": {k: v[1] for k, v in ext["squares"].items()},
                "rooms": {k for k, v in ext["squares"].items() if v[0] >= 0}, "rect": (x, y, w, h), "levels": sorted(zs, reverse=True), "margin": 2}
    raise ValueError(f"kind: {', '.join(KINDS)}")


def info(kind: str, id: str, slug: str = "") -> dict:
    """The floors that picture() can show: levels from the top down, 0 is the ground floor, −1 the first one below;
    shafts: those of them with nothing but the way down."""
    s = _source(kind, id, slug)
    size = {z: 0 for z in s["levels"]}
    for k in s["squares"]:
        if k[2] in size:
            size[k[2]] += 1
    shafts = [z for z, n in size.items() if z < 0 and n < 400 and n * 6 < max(size.values())]
    return {"levels": s["levels"], "shafts": shafts, "w": s["rect"][2], "h": s["rect"][3], "outside": kind != "basement"}


def _look(s: dict, level: int, walls: str) -> tuple[dict, set]:
    """Squares of one floor without what hides it, and the tiles to draw as low walls."""
    from .plan_api import _hangs, _is_wall
    sq, low = {}, set()
    for k, ts in s["squares"].items():
        if k[2] != level:
            continue
        if walls != "all":
            ts = [t for t in ts if not decor.is_tree(t)]
        if walls == "near" and k not in s["rooms"]:
            ts = [t for t in ts if not _is_wall(t) and not _hangs(t)]
        elif walls in ("low", "none"):
            ts = [t for t in ts if (walls == "low" if _is_wall(t) else not _hangs(t))]
            low.update(t for t in ts if _is_wall(t))
        sq[k] = ts
    return sq, low


def picture(kind: str, id: str, level: int = 0, walls: str = "low", slug: str = "") -> Path:
    """JPEG of one floor (walls: low, none, near = without the outer south and east ones, all), or of the whole
    building from outside (walls: outside). Kept on the disk, except for buildings of mods, which change."""
    if walls not in (*WALLS, "outside"):
        raise ValueError(f"walls: {', '.join(WALLS)}, outside")
    out = PICTURES / (re.sub(r"[^A-Za-z0-9_.-]+", "_", f"{kind}_{slug}_{id}_{level}_{walls}") + ".jpg")
    if out.exists() and kind == "house":
        return out
    s = _source(kind, id, slug)
    if walls != "outside" and level not in s["levels"]:
        raise ValueError(f"level: {', '.join(map(str, s['levels']))}")
    if walls == "outside":
        sq, low = {k: ts for k, ts in s["squares"].items() if k[2] >= 0}, set()
    else:
        sq, low = _look(s, level, walls)
    x, y, w, h = s["rect"]
    m = max(1, s["margin"])  # one more square for the walls of the far edges
    W, H = w + 2 * m, h + 2 * m
    x, y = x - m, y - m
    if walls != "outside" and kind == "basement":  # a floor of a big bunker can be far smaller than the bunker
        on = [k for k, ts in s["squares"].items() if k[2] == level and ts]
        if on:
            x, y = min(k[0] for k in on), min(k[1] for k in on)
            W, H = max(k[0] for k in on) + 1 - x, max(k[1] for k in on) + 1 - y
    scale = min(1.0, 3600 / ((W + H) * render.DW / 2))
    with _lock:
        im, _ = render.render_squares(sq, x, y, W, H, scale, low=low)
    if walls == "outside":
        from PIL import Image, ImageChops
        box = ImageChops.difference(im.convert("RGB"), Image.new("RGB", im.size, (24, 26, 30))).getbbox()
        im = im.crop(box) if box else im
    else:  # the same frame for every kind of walls, so that the picture does not jump
        im = im.crop((0, int((448 - render.LH) * scale), im.width, im.height))
    PICTURES.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(f".{threading.get_ident()}.tmp")
    im.convert("RGB").save(tmp, "JPEG", quality=88)
    tmp.replace(out)
    return out
