"""Every function of the «Редактор світу» app, in one place.

The window calls them over HTTP (pzwe.app), Claude calls the same functions as MCP tools (editor_*).
The project lives in mods\\<mod_id>\\worlded-project.json, so changes from either side show up in the other
(the window watches the file's mtime).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from . import history, placement, render, worldmap, worldvec
from .config import GAME_MAPS, RUNS_DIR

ROOT = Path(__file__).resolve().parent.parent
APP_PORT = 48790
RENDERS = RUNS_DIR / "worlded-renders"

_TOWN_UK = {"Muldraugh, KY": "Малдро", "West Point, KY": "Вест-Пойнт", "Riverside, KY": "Ріверсайд",
            "Rosewood, KY": "Роузвуд", "March Ridge, KY": "Марч-Рідж", "Louisville, KY": "Луїсвілл",
            "Ekron, KY": "Екрон", "Irvington, KY": "Ірвінгтон", "Brandenburg, KY": "Бранденбург",
            "Echo Creek, KY": "Еко-Крік", "Valley Station, KY": "Веллі-Стейшн", "Fallas Lake, KY": "Фаллас-Лейк"}


# ------------------------------------------------------------------ map

def info() -> dict:
    p = worldvec.pyramid()
    v = worldvec.vec()
    return {"bounds": p.bounds, "size": p.size, "levels": p.levels,
            "types": {k: {"label": t[0], "label_en": worldmap.TYPES_EN.get(k, k), "color": "#%02x%02x%02x" % t[1]}
                      for k, t in worldmap.TYPES.items()},
            "buildings_bounds": v.bounds, "buildings": len(v.buildings), "map": "Muldraugh, KY",
            "mods_dir": str(placement.MODS_DIR)}


def towns() -> list[dict]:
    out = []
    for d in sorted(GAME_MAPS.iterdir()):
        sp = d / "spawnpoints.lua"
        if not sp.exists():
            continue
        pts = [(int(a), int(b)) for a, b in
               re.findall(r"posX\s*=\s*(\d+),\s*posY\s*=\s*(\d+)", sp.read_text(errors="replace"))]
        if not pts:
            continue
        xs, ys = sorted(p[0] for p in pts), sorted(p[1] for p in pts)
        out.append({"id": d.name, "name": _TOWN_UK.get(d.name, d.name.replace(", KY", "")),
                    "name_en": d.name.replace(", KY", ""),
                    "x": xs[len(xs) // 2], "y": ys[len(ys) // 2]})
    return out


def buildings_in(x0: int, y0: int, x1: int, y1: int, limit: int = 20000) -> dict:
    """Buildings of the game's world map in a box: type, RoomTone, outline."""
    res = worldvec.vec().in_box(x0, y0, x1, y1, limit)
    counts: dict[str, int] = {}
    for b in res:
        counts[b["t"]] = counts.get(b["t"], 0) + 1
    return {"count": len(res), "by_type": counts, "buildings": res}


def cell_buildings(cx: int, cy: int) -> list[dict]:
    """Buildings of one game cell from its lots: type, floors, ground-floor rectangles."""
    return placement.cell_buildings(cx, cy)


def building_at(x: int, y: int, mod_id: str | None = None) -> dict:
    """What is at x,y: the building (type, floors, rooms, size) from the lots and the world map.
    With mod_id the project's own map cells count (houses moved there); "moved" is then its record index."""
    v = worldvec.vec().at(x + 0.5, y + 0.5)
    b = placement.building_at(x, y, mod_id=mod_id)
    if b:
        b["type_label"] = worldmap.TYPES[b["type"]][0]
    moved = demolished = None
    if mod_id:
        proj = placement.open_project(mod_id)
        for i, m in enumerate(proj.get("moved", [])):
            bx, by, bw, bh = m["bbox"]
            if bx <= x < bx + bw and by <= y < by + bh:
                moved = i
                v = None  # the world map still shows what was here before
        if moved is None and not b:
            for i, d in enumerate(proj.get("demolished", [])):
                bx, by, bw, bh = d["bbox"]
                if bx <= x < bx + bw and by <= y < by + bh:
                    demolished = i
                    v = None
    cleared = None
    if mod_id:
        for i, a in enumerate(proj.get("cleared", [])):
            ax, ay, aw, ah = a["rect"]
            if ax <= x < ax + aw and ay <= y < ay + ah:
                cleared = i
    return {"x": x, "y": y, "cell": [x // 256, y // 256], "moved": moved, "demolished": demolished, "cleared": cleared,
            "vector": v and {"t": v["t"], "tone": v["tone"], "building": v["b"]}, "lot": b}


def tile(level: int, x: int, y: int) -> bytes | None:
    return worldvec.pyramid().tile(level, x, y)


def view(x: int, y: int, width: int = 400, height: int = 300, style: str = "terrain", mod_id: str | None = None,
         marks: list[dict] | None = None) -> dict:
    """Picture of a part of the map the way the window shows it (terrain | buildings | 3d), with the
    project's placements outlined (green ok, yellow warning, red blocked)."""
    marks = list(marks or [])
    if mod_id:
        p = project_open(mod_id)
        for i, q in enumerate(p["placements"]):
            r = placement.check(q["basement"], q["x"], q["y"], p)
            f = r["footprint"]
            col = {"ok": "#3fbf6a", "warn": "#e8b33d", "block": "#e8534a"}[r["status"]]
            marks.append({"x": f["x"], "y": f["y"], "w": f["w"], "h": f["h"], "color": col,
                          "label": f"{i + 1}. {placement.nice_name(q['basement'])}"})
            marks.append({"x": q["x"], "y": q["y"], "w": 1, "h": 1, "color": "#ffa040"})
    RENDERS.mkdir(parents=True, exist_ok=True)
    out = RENDERS / f"editor_{style}_{x}_{y}_{width}x{height}.png"
    return worldmap.render(x, y, min(width, 2048), min(height, 2048), style, marks=marks, out=str(out))


def closeup(x: int, y: int, w: int, h: int, marks: list[dict] | None = None) -> dict:
    """A small place (up to 140x140) drawn with the game's own tiles."""
    w, h = min(w, 140), min(h, 140)
    RENDERS.mkdir(parents=True, exist_ok=True)
    return render.render_world_area(x, y, w, h, levels=[0, 1, 2], rooms=False, marks=marks or [],
                                    out=str(RENDERS / f"app_area_{x}_{y}.png"))


# ------------------------------------------------------------------ catalog

SIZE_CLASSES = {"small": (0, 150), "medium": (150, 600), "large": (600, 10 ** 9)}


def catalog(search: str = "", group: str = "", sort: str = "", size: str = "") -> dict:
    """Ready-made basements and bunkers the game has (Basements API), with Ukrainian names and groups.
    sort: "" (groups) | size | size_desc | depth | name; size: "" | small (<=150 squares) | medium | large (>600)."""
    c = placement.catalog()
    s = search.lower()
    lo, hi = SIZE_CLASSES.get(size, (0, 10 ** 9))
    items = [i for i in c["items"] if (not group or i["group"] == group)
             and (not s or s in (i["title"] + " " + i["name"]).lower())
             and lo < i["width"] * i["height"] <= hi]
    for i in items:
        a = i["width"] * i["height"]
        i["area"] = a
        i["size_class"] = "small" if a <= 150 else "medium" if a <= 600 else "large"
    keys = {"size": lambda i: (i["area"], i["levels"]), "size_desc": lambda i: (-i["area"], -i["levels"]),
            "depth": lambda i: (i["levels"], i["area"]), "name": lambda i: i["title"]}
    if sort in keys:
        items.sort(key=keys[sort])
    return {"items": items, "groups": sorted({i["group"] for i in c["items"]}), "access": c["access"]}


def catalog_preview(name: str, level: int = 0) -> str:
    """Isometric picture of one level of a catalog item (PNG path)."""
    return str(placement.preview(name, level))


def houses(search: str = "", group: str = "", sort: str = "", size: str = "", floors: int = 0,
           garage: bool = False, limit: int = 400) -> dict:
    """The game's own above-ground buildings, grouped into designs (same rooms and size), with Ukrainian names:
    kind · floors · size · shape · bedrooms · rooms · garage (cars) · вид N. Each item: id, title, info lines,
    count (copies on the map), example [x, y] of the first copy."""
    from . import houses as H
    return H.catalog(search, group, sort, size, floors, garage, limit)


def house_preview(design_id: str) -> str:
    """Picture of the first copy of a building design on the map (PNG path)."""
    from . import houses as H
    return str(H.preview(design_id))


def house_places(design_id: str) -> list:
    """Where on the map this building design stands: [[x, y] of the north-west corner] for every copy."""
    from . import houses as H
    return H.design(design_id)["places"]


# ------------------------------------------------------------------ placement

def check(name: str, x: int, y: int, mod_id: str | None = None, project: dict | None = None) -> dict:
    """Can `name` go with the top of its stairs at x,y? status ok | warn | block, with reasons."""
    if project is None and mod_id:
        project = project_open(mod_id)
    return placement.check(name, x, y, project)


def find_spots(name: str, x: int, y: int, radius: int = 300, count: int = 5, mod_id: str | None = None,
               allow_warn: bool = True, step: int = 6, where: str = "outside") -> dict:
    """Free places for `name` near x,y (nearest first), checked like check().
    where: outside (stairs in the open) | inside (stairs on bare floor inside a house: a house basement) | any."""
    project = project_open(mod_id) if mod_id else None
    d = placement.definition(name)
    C = 256
    # cheap pre-filter: underground rooms and ground-floor rooms of the cells around
    under, ground = [], []
    for cx in range((x - radius - d["width"]) // C, (x + radius + d["width"]) // C + 1):
        for cy in range((y - radius - d["height"]) // C, (y + radius + d["height"]) // C + 1):
            data = placement._cell(cx, cy, "Muldraugh, KY")
            if not data:
                continue
            for room in data[0].rooms:
                for (a, b, w, h) in room.rects:
                    r = (cx * C + a, cy * C + b, w, h)
                    if room.level < 0:
                        under.append(r)
                    elif room.level == 0 and room.name != "emptyoutside":
                        ground.append(r)

    north = d["stairDir"] == "N"

    def stairs_in(sx, sy, a, b, w, h):  # stairs + the square in front, all inside one room rectangle
        if north:
            return a + 1 <= sx < a + w and b + 1 <= sy - 1 and sy + 2 < b + h
        return a + 1 <= sx - 1 and sx + 2 < a + w and b + 1 <= sy < b + h

    def quick(sx, sy):
        fx, fy = sx - d["stairx"], sy - d["stairy"]
        for (a, b, w, h) in under:
            if a < fx + d["width"] and a + w > fx and b < fy + d["height"] and b + h > fy:
                return False
        if where == "inside":
            return any(stairs_in(sx, sy, *r) for r in ground)
        if where == "outside":
            for (a, b, w, h) in ground:
                if a - 1 <= sx <= a + w and b - 3 <= sy <= b + h:
                    return False
        return True

    if where == "inside":  # every floor square of the houses around, not a coarse grid
        cands = list({(sx, sy) for (a, b, w, h) in ground for sx in range(a, a + w) for sy in range(b, b + h)
                      if (sx - x) ** 2 + (sy - y) ** 2 <= radius * radius})
    else:
        cands = [(x + i, y + j) for i in range(-radius, radius + 1, step) for j in range(-radius, radius + 1, step)
                 if i * i + j * j <= radius * radius]
    cands.sort(key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2)
    found, checked, t0 = [], 0, time.time()
    for (sx, sy) in cands:
        if not quick(sx, sy):
            continue
        r = placement.check(name, sx, sy, project)
        checked += 1
        if r["status"] == "ok" or (allow_warn and r["status"] == "warn"):
            if all(abs(sx - f["x"]) > d["width"] or abs(sy - f["y"]) > d["height"] for f in found):
                found.append({"x": sx, "y": sy, "status": r["status"], "warnings": r["warnings"],
                              "distance": round(((sx - x) ** 2 + (sy - y) ** 2) ** 0.5)})
        if len(found) >= count or time.time() - t0 > 60:
            break
    return {"name": name, "near": [x, y], "spots": found, "checked": checked}


def house_basements(x: int, y: int, mod_id: str | None = None) -> dict:
    """For the house at x,y: basements that fit under it (by size), then bunkers and other big ones.
    Pick one, then house_spots() gives the points inside the house where its stairs can go."""
    b = placement.building_at(x, y, mod_id=mod_id)
    if not b or not b["ground"]:
        raise ValueError("Тут немає будинку")
    area = sum(w * h for (_, _, w, h, _) in b["ground"])
    bw, bh = b["bbox"][2], b["bbox"][3]
    items = catalog()["items"]
    fits, bunkers, bigger = [], [], []
    for i in items:
        a2 = i["width"] * i["height"]
        i = {**i, "area": a2}
        if i["group"] == "Бункери й спецоб'єкти":
            bunkers.append(i)
        elif a2 <= area * 1.3 and max(i["width"], i["height"]) <= max(bw, bh) + 4:
            fits.append(i)
        else:
            bigger.append(i)
    home = lambda i: (0 if i["group"] == "Підвали житла" else 1, -i["area"])  # biggest that still fits first
    fits.sort(key=home)
    bunkers.sort(key=lambda i: i["area"])
    bigger.sort(key=lambda i: i["area"])
    b["type_label"] = worldmap.TYPES[b["type"]][0]
    return {"building": b, "house_area": area, "fits": fits, "bunkers": bunkers, "bigger": bigger[:60]}


def house_views(x: int, y: int, mod_id: str | None = None) -> dict:
    """The ground floor of the house at x,y as the game draws it: from above and isometric (for the window)."""
    from . import houseview
    b = placement.building_at(x, y, mod_id=mod_id)
    if not b:
        raise ValueError("Тут немає будинку")
    bx, by, bw, bh = b["bbox"]
    own = placement.mod_map_cell(mod_id, (bx + bw // 2) // 256, (by + bh // 2) // 256)
    return houseview.house_views(b["bbox"], str(own) if own else None)


def house_spots(x: int, y: int, name: str, mod_id: str | None = None) -> dict:
    """Points inside the house at x,y where the stairs of `name` can go (each checked like check()), with the
    rooms of the ground floor named in Ukrainian for the house plan in the window."""
    from . import houses
    r = placement.house_stair_spots(name, x, y, project_open(mod_id) if mod_id else None)
    uk = {}
    for g in r["building"]["ground"]:
        v = houses.ROOMS_UK.get(g[4])
        uk[g[4]] = v[0] if isinstance(v, (tuple, list)) else (v or g[4])
    r["rooms_uk"] = uk
    return r


# ------------------------------------------------------------------ projects (file = shared state)

def projects_list() -> list[dict]:
    return placement.list_projects()


def project_open(mod_id: str) -> dict:
    p = placement.open_project(mod_id)
    p["mtime"] = placement.project_mtime(mod_id)
    return p


def project_new(mod_id: str, name: str = "") -> dict:
    if (placement.MODS_DIR / mod_id).exists():
        raise ValueError(f"Мод {mod_id} уже є: відкрийте його")
    p = {"mod_id": mod_id, "name": name or mod_id, "map": "Muldraugh, KY", "placements": []}
    placement.save_draft(p)
    return project_open(mod_id)


@history.undoable
def project_set(mod_id: str, name: str | None = None) -> dict:
    p = project_open(mod_id)
    if name is not None:
        p["name"] = name
    p.pop("mtime", None)
    placement.save_draft(p)
    return project_open(mod_id)


@history.undoable
def project_add(mod_id: str, name: str, x: int, y: int, force: bool = False) -> dict:
    """Add a placement after check(); a blocked spot is refused unless force."""
    p = project_open(mod_id)
    p.pop("mtime", None)
    r = placement.check(name, x, y, p)
    if r["status"] == "block" and not force:
        raise ValueError("Сюди не можна: " + " ".join(r["problems"]))
    p["placements"].append({"basement": name, "x": x, "y": y, "z": 0})
    placement.save_draft(p)
    out = project_open(mod_id)
    out["check"] = r
    return out


@history.undoable
def project_move(mod_id: str, index: int, x: int, y: int) -> dict:
    p = project_open(mod_id)
    p.pop("mtime", None)
    q = p["placements"][index]
    r = placement.check(q["basement"], x, y, {"placements": [o for i, o in enumerate(p["placements"]) if i != index]})
    if r["status"] == "block":
        raise ValueError("Сюди не можна: " + " ".join(r["problems"]))
    q["x"], q["y"] = x, y
    placement.save_draft(p)
    out = project_open(mod_id)
    out["check"] = r
    return out


@history.undoable
def project_remove(mod_id: str, index: int) -> dict:
    p = project_open(mod_id)
    p.pop("mtime", None)
    p["placements"].pop(index)
    placement.save_draft(p)
    return project_open(mod_id)


def house_move_check(src_x: int, src_y: int, dst_x: int, dst_y: int, mod_id: str | None = None,
                     margin: int = 6, source: dict | None = None) -> dict:
    """Can the game house on src_x,src_y move so its north-west corner lands on dst_x,dst_y? Nothing is written.
    source {"import": slug, "key": key}: a building of an opened mod instead."""
    from . import house_copy
    return house_copy.plan(src_x, src_y, dst_x, dst_y, margin, mod_id=mod_id, source=source)


@history.undoable
def house_move(mod_id: str, src_x: int, src_y: int, dst_x: int, dst_y: int, margin: int = 6,
               source: dict | None = None) -> dict:
    """Copy the game house to the new place as a map mod (the project's mods/<mod_id>); returns the result
    and the project with the move recorded in "moved"."""
    from . import house_copy
    if not (placement.MODS_DIR / mod_id / placement.PROJECT_FILE).exists():
        placement.save_draft({"mod_id": mod_id, "name": mod_id, "map": "Muldraugh, KY", "placements": []})
    r = house_copy.copy_house(mod_id, src_x, src_y, dst_x, dst_y, margin, source=source)
    r.pop("import", None)
    return {"result": r, "project": project_open(mod_id)}


def mods_available() -> dict:
    """Map mods on this computer (Workshop items, our mods folder) and the mods opened before."""
    from . import modimport
    return {"available": modimport.available(), "opened": modimport.opened()}


def mod_open(path: str, refresh: bool = False) -> dict:
    """Open a map mod (.zip or folder): its buildings, those the game also has marked "vanilla"."""
    from . import modimport
    return modimport.open_mod(path, refresh)


def mod_buildings(slug: str) -> dict:
    from . import modimport
    return modimport.catalog(slug)


def workshop_list(limit: int | None = 50, refresh: bool = False) -> dict:
    """The most subscribed Workshop maps (limit None: all) with their state here (new / have / update / steam)."""
    from . import workshop
    return workshop.top(limit, refresh)


def workshop_download(ids: list) -> dict:
    """Download (or update) Workshop items with SteamCMD in the background, each opened into the library."""
    from . import workshop
    return workshop.download([str(i) for i in ids])


def workshop_info(item_id: str) -> dict:
    """A Workshop item's card: description, all preview pictures, tags, Steam page, what we have of it."""
    from . import workshop
    return workshop.item_info(item_id)


def workshop_status() -> dict:
    from . import workshop
    return workshop.status()


def workshop_updates() -> dict:
    from . import workshop
    return workshop.check_updates()


def mod_convert(path: str, mod_id: str | None = None, name: str | None = None, overwrite: bool = False) -> dict:
    """Convert a B41 map mod into a B42 mod mods/<mod_id> (whole maps: lots, rooms, buildings, zombie density,
    spawn points, the mod's own tiles)."""
    from . import convert
    return convert.convert_map_mod(path, mod_id, name, overwrite)


def mod_convert_start(path: str, overwrite: bool = False) -> dict:
    from . import convert
    return convert.start(path, overwrite=overwrite)


def mod_convert_status() -> dict:
    from . import convert
    return convert.job()


def mod_building_preview(slug: str, key: str) -> dict:
    """A picture of one building of an opened mod (iso, all its levels)."""
    from . import modimport, render
    ext = modimport.extract(slug, key, margin=3)
    x, y, w, h = ext["rect"]
    sq = {k: v[1] for k, v in ext["squares"].items()}
    b = ext["building"]
    img, info = render.render_squares(sq, x, y, w, h, None, [], f"{b['key']}  {b['bbox'][2]}x{b['bbox'][3]}")
    out = modimport.IMPORTS / slug / "previews" / (re.sub(r"[^A-Za-z0-9_.-]+", "_", key) + ".png")
    out.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out)
    return {"file": str(out), "squares": len(sq)}


@history.undoable
def house_move_remove(mod_id: str, index: int) -> dict:
    """Take a moved house out of the project; its map cell is built again without it."""
    from . import house_copy
    r = house_copy.remove_move(mod_id, index)
    r.pop("import", None)
    return {"result": r, "project": project_open(mod_id)}


def house_demolish_check(x: int, y: int, mod_id: str | None = None, margin: int = 2) -> dict:
    """Can the game house on x,y be taken off the map? Nothing is written."""
    from . import house_copy
    return house_copy.demolish_plan(x, y, margin, mod_id=mod_id)


@history.undoable
def house_demolish(mod_id: str, x: int, y: int, margin: int = 2) -> dict:
    """Take the game house on x,y off the map as a map mod (the project's mods/<mod_id>); returns the result
    and the project with the house recorded in "demolished"."""
    from . import house_copy
    if not (placement.MODS_DIR / mod_id / placement.PROJECT_FILE).exists():
        placement.save_draft({"mod_id": mod_id, "name": mod_id, "map": "Muldraugh, KY", "placements": []})
    r = house_copy.demolish_house(mod_id, x, y, margin)
    r.pop("import", None)
    return {"result": r, "project": project_open(mod_id)}


@history.undoable
def house_demolish_remove(mod_id: str, index: int) -> dict:
    """Bring a demolished house back; its map cell is built again."""
    from . import house_copy
    r = house_copy.restore_house(mod_id, index)
    r.pop("import", None)
    return {"result": r, "project": project_open(mod_id)}


def area_clear_check(x: int, y: int, w: int, h: int, what: str = "all", mod_id: str | None = None) -> dict:
    """What clearing the area would take off; nothing is written."""
    from . import house_copy
    return house_copy.clear_plan(x, y, w, h, what, mod_id=mod_id)


@history.undoable
def area_clear(mod_id: str, x: int, y: int, w: int, h: int, what: str = "all") -> dict:
    """Clear trees (what="trees") or trees, bushes and undergrowth (what="all") off the area as a map mod."""
    from . import house_copy
    if not (placement.MODS_DIR / mod_id / placement.PROJECT_FILE).exists():
        placement.save_draft({"mod_id": mod_id, "name": mod_id, "map": "Muldraugh, KY", "placements": []})
    r = house_copy.clear_area(mod_id, x, y, w, h, what)
    return {"result": r, "project": project_open(mod_id)}


@history.undoable
def area_clear_remove(mod_id: str, index: int) -> dict:
    """Give a cleared area its plants back; its map cells are built again."""
    from . import house_copy
    r = house_copy.unclear_area(mod_id, index)
    return {"result": r, "project": project_open(mod_id)}


def project_undo(mod_id: str) -> dict:
    """Take back the last change of the project (Ctrl+Z); the map cells it touched are built again."""
    r = history.undo(mod_id)
    return {**project_open(mod_id), "history": r}


def project_redo(mod_id: str) -> dict:
    """Do again the last change undone (Ctrl+Shift+Z)."""
    r = history.redo(mod_id)
    return {**project_open(mod_id), "history": r}


def project_history(mod_id: str) -> dict:
    """{undo: label|None, redo: label|None, undo_steps, redo_steps}"""
    return history.state(mod_id)


def project_checks(mod_id: str) -> list[dict]:
    p = project_open(mod_id)
    return [placement.check(q["basement"], q["x"], q["y"], p) for q in p["placements"]]


def project_build(mod_id: str) -> dict:
    """Write the mod (mod.info + Basements.lua) from the project; refuses if any placement is blocked."""
    p = project_open(mod_id)
    p.pop("mtime", None)
    for q in p["placements"]:
        r = placement.check(q["basement"], q["x"], q["y"], p)
        if r["status"] == "block":
            raise ValueError(f"{q['basement']} на {q['x']},{q['y']}: " + " ".join(r["problems"]))
    return placement.save_project(p)


# ------------------------------------------------------------------ stashes, cars, safe zones, start point

def extras_catalog() -> dict:
    from . import extras
    return extras.catalog()


def _extras_done(mod_id: str, p: dict, **more) -> dict:
    from . import extras
    p.pop("mtime", None)
    placement.save_draft(p)
    out = project_open(mod_id)
    out["extras"] = extras.summary(out)
    out.update(more)
    return out


@history.undoable
def extra_add(mod_id: str, kind: str, x: int, y: int, z: int = 0, kits: list[str] | None = None,
              script: str | None = None, dir: str = "S", r: int = 20) -> dict:
    """Add a stash (kits), a car (script, dir), a zombie-free zone (radius r) or the start point to the project."""
    from . import extras
    p = project_open(mod_id)
    extras.add(p, kind, x, y, z, kits=kits, script=script, dir=dir, r=r)
    warn = extra_check(kind, x, y, z) if z == 0 and kind in ("stash", "vehicle", "spawn") else []
    return _extras_done(mod_id, p, check_warnings=warn)


@history.undoable
def extra_remove(mod_id: str, kind: str, index: int = 0) -> dict:
    from . import extras
    p = project_open(mod_id)
    extras.remove(p, kind, index)
    return _extras_done(mod_id, p)


@history.undoable
def bunker_furnish(mod_id: str, index: int, kits: list[str] | None = None, zone_r: int = 20,
                   spawn: bool = True) -> dict:
    """«Облаштувати бункер»: start inside placement #index, a stash in its biggest room, no zombies around the door."""
    from . import extras
    p = project_open(mod_id)
    added = extras.furnish(p, int(index), kits=kits, zone_r=zone_r, spawn=spawn)
    return _extras_done(mod_id, p, furnished=added)


def extra_check(kind: str, x: int, y: int, z: int = 0) -> list[str]:
    """Warnings for a stash, car or start point on the surface: walls, trees, furniture or water in the way."""
    from . import lotsrc
    C = lotsrc.CELL
    sq = [(x, y)] if kind != "vehicle" else [(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-2, -1, 0, 1, 2)]
    cells = {}
    for (a, b) in sq:
        k = (a // C, b // C)
        if k not in cells:
            cells[k] = placement._cell(k[0], k[1], "Muldraugh, KY")
    bad, water = set(), False
    for (a, b) in sq:
        for t in placement._square_tiles(cells, a, b, z):
            if t.startswith("blends_natural_02"):
                water = True
            elif not t.startswith(placement._FREE_PREFIXES + ("floors_",)):
                bad.add(t)
    out = []
    if water:
        out.append("Тут вода.")
    if bad:
        what = "машини (3×5 клітинок)" if kind == "vehicle" else "цієї клітинки"
        out.append(f"На місці {what} стоїть: {', '.join(sorted(bad)[:3])}. Виберіть вільніше місце.")
    return out


# ------------------------------------------------------------------ game zones: parking, zombie types, terrain

def zones_catalog() -> dict:
    from . import zones
    return zones.catalog()


def zone_check(type: str, name: str = "", rect: list[int] | None = None, points: list[list[int]] | None = None,  # noqa: A002
               dir: str = "N", face: bool = True, z: int = 0, mod_id: str | None = None,  # noqa: A002
               index: int | None = None) -> dict:
    """Can this zone be there; nothing is written. index: the project's zone it would replace."""
    from . import zones
    try:
        zone = zones.make(type, name, rect, points, dir, face, z)
    except ValueError as e:
        return {"status": "block", "problems": [str(e)], "warnings": [], "zone": None, "places": 0}
    return zones.check(zone, project_open(mod_id) if mod_id else None, skip=index)


def _zone_done(mod_id: str, p: dict, r: dict | None = None) -> dict:
    p.pop("mtime", None)
    placement.save_draft(p)
    return {**project_open(mod_id), **({"check_warnings": r["warnings"]} if r else {})}


@history.undoable
def zone_add(mod_id: str, type: str, name: str = "", rect: list[int] | None = None,  # noqa: A002
             points: list[list[int]] | None = None, dir: str = "N", face: bool = True, z: int = 0) -> dict:  # noqa: A002
    """Add a game zone (rect [x, y, w, h] or polygon corners) to the project."""
    from . import zones
    p = project_open(mod_id)
    return _zone_done(mod_id, p, zones.add(p, type=type, name=name, rect=rect, points=points, dir=dir, face=face, z=z))


@history.undoable
def zone_edit(mod_id: str, index: int, type: str | None = None, name: str | None = None,  # noqa: A002
              rect: list[int] | None = None, points: list[list[int]] | None = None, dir: str | None = None,  # noqa: A002
              face: bool | None = None, z: int | None = None) -> dict:
    """Change the given fields of game zone #index."""
    from . import zones
    p = project_open(mod_id)
    return _zone_done(mod_id, p, zones.edit(p, index, type=type, name=name, rect=rect, points=points, dir=dir,
                                            face=face, z=z))


@history.undoable
def zone_remove(mod_id: str, index: int) -> dict:
    from . import zones
    p = project_open(mod_id)
    zones.remove(p, index)
    return _zone_done(mod_id, p)


# ------------------------------------------------------------------ into the player's game

def _copy_into_game(src: Path, name: str) -> dict:
    """Copy one mod folder to <player profile>\\mods\\<name>, the folder the game lists mods from. The only place
    in the player's profile this program writes; an older copy there is backed up first (temp\\worlded-backups)."""
    import shutil
    from . import config
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", name):
        raise ValueError(f"bad mod folder name: {name}")
    mods = config.PLAYER_PROFILE / "mods"
    dest = mods / name
    if dest.resolve().parent != mods.resolve() or dest.is_symlink() or (hasattr(dest, "is_junction") and dest.is_junction()):
        raise PermissionError(f"{dest}: not a plain folder of the game's mods, left alone")
    backup = None
    if dest.exists():
        backup = config.ZOMBOID_ROOT / "temp" / "worlded-backups" / "game-mods" / name / time.strftime("%Y%m%d-%H%M%S")
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(dest, backup)
        shutil.rmtree(dest)
    mods.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("worlded-project.json", ".worlded-mcp-backup", "*.bak"))
    return {"mod": name, "to": str(dest), "backup": str(backup) if backup else None}


def install_to_game(mod_id: str) -> dict:
    """Save the mod and put it into the player's game (%USERPROFILE%\\Zomboid\\mods\\<mod id>), with the
    Bunker Lift mod too when a bunker needs it. Then: enable it in the game's Mods menu and start a NEW world."""
    from . import basements, config
    if not config.PLAYER_PROFILE.is_dir():
        raise FileNotFoundError(f"Не знайдено теку гри {config.PLAYER_PROFILE}: запустіть Project Zomboid хоч раз і повторіть.")
    built = project_build(mod_id)
    src = Path(built["mod"])
    name = next((l.split("=", 1)[1].strip() for l in (src / "42" / "mod.info").read_text(encoding="utf-8").splitlines()
                 if l.startswith("name=")), mod_id)
    done = [_copy_into_game(src, mod_id)]
    lift = None
    if next(src.glob("42/media/lua/shared/*/BunkerLiftData.lua"), None):
        extra = basements.with_lift_mod([str(src)])[1:]
        workshop = config.GAME_DIR.parent.parent / "workshop" / "content" / "108600" / basements.LIFT_WORKSHOP_ID
        if extra:
            done.append(_copy_into_game(Path(extra[0]), basements.LIFT_MOD_ID))
            lift = "installed"
        elif workshop.is_dir() or (config.PLAYER_PROFILE / "mods" / basements.LIFT_MOD_ID).is_dir():
            lift = "installed"  # subscribed in the Workshop or already in the game's mods
        else:
            lift = "workshop"
    maps = [d.name for d in sorted((src / "42" / "media" / "maps").glob("*")) if (d / "map.info").exists()]
    steps = [f"У грі: «Моди» → увімкніть «{name}»" + (" і «Bunker Lift»" if lift else "") + "."]
    if lift == "workshop":
        steps.append(f"Для ліфта в бункері підпишіться в Steam Workshop на Bunker Lift ({basements.LIFT_WORKSHOP_ID}).")
    if maps:
        steps.append(f"Під час створення світу виберіть карту «{maps[0]}» над «Muldraugh, KY» (перенесені й знесені будинки).")
    from . import extras, zones
    proj = project_open(mod_id)
    if extras.has_any(proj):
        steps.append("Що ще є в моді: " + "; ".join(extras.summary(proj)) + ".")
    if zones.has_any(proj):
        steps.append("Зони гри: " + "; ".join(zones.summary(proj)) + ".")
    steps.append("Створіть новий світ: у вже почату гру підвали й зміни карти не потраплять.")
    return {"installed": done, "name": name, "lift": lift, "maps": maps, "steps": steps}


# ------------------------------------------------------------------ in-game test

_tests: dict[str, dict] = {}


def test_start(mod_id: str) -> dict:
    """Build the mod and start a throwaway game world at the first placement (2-4 min, in the background)."""
    from . import preview
    built = project_build(mod_id)
    p = project_open(mod_id)
    tid = f"{mod_id}-{int(time.time())}"
    _tests[tid] = {"state": "running", "started": time.time(), "mod_id": mod_id}

    def run():
        try:
            ex_sq = [[e["x"], e["y"], e.get("z", 0)] for e in p.get("stashes", []) + p.get("vehicles", [])]
            if not p.get("placements"):
                if p.get("spawn") or ex_sq:
                    return run_extras(ex_sq)
                if p.get("game_zones") and not (p.get("cleared") or p.get("demolished") or p.get("moved")):
                    return run_zones()
                return run_map_edit()
            q = p["placements"][0]
            f = placement.footprint(q["basement"], q["x"], q["y"])
            sx, sy = q["x"], q["y"]
            at = (sx + (1 if f["stairDir"] == "N" else -2), sy - (2 if f["stairDir"] == "N" else 0), 0)
            if p.get("spawn"):  # the mod moves the player there anyway
                at = (p["spawn"]["x"], p["spawn"]["y"], p["spawn"]["z"])
            r = preview.game_preview(*at, [built["mod"]], radius=16, levels=list(range(-f["levels"], 1)),
                                     squares=[[sx, sy, 0], [sx, sy, -1]] + ex_sq, timeout=420)
            vals = (r.get("result") or {}).get("values", {})
            rooms = [t for t in str(vals.get("rooms_nearby", "")).split() if "@-" in t]
            _tests[tid] = {"state": "done", "mod_id": mod_id, "bunker_found": bool(rooms), "rooms": rooms,
                           "result": vals, "screenshot": r.get("screenshot"), "exit_code": r.get("exit_code"),
                           "profile": r.get("profile"), "extras": _extras_result(p, vals)}
            if r.get("exit_code"):
                _tests[tid]["output"] = r.get("output", [])
        except Exception as e:  # noqa: BLE001
            _tests[tid] = {"state": "error", "mod_id": mod_id, "error": str(e)}
    def run_extras(ex_sq):
        """Only stashes, cars or a start point: stand at the start point or the first of them."""
        sp = p.get("spawn") or dict(zip("xyz", ex_sq[0]))
        r = preview.game_preview(sp["x"], sp["y"], sp["z"], [built["mod"]], radius=8,
                                 levels=sorted({sp["z"], 0}), squares=ex_sq, timeout=420)
        vals = (r.get("result") or {}).get("values", {})
        ex = _extras_result(p, vals)
        _tests[tid] = {"state": "done", "mod_id": mod_id, "kind": "extras", "ok": ex["ok"], "extras": ex,
                       "result": vals, "screenshot": r.get("screenshot"), "exit_code": r.get("exit_code"),
                       "profile": r.get("profile")}
        if r.get("exit_code"):
            _tests[tid]["output"] = r.get("output", [])

    def run_zones():
        """Only game zones: stand in the first one and ask the game which zones it has there."""
        from . import zones
        at = [zones.inside(q) for q in p["game_zones"]]
        r = preview.game_preview(*at[0], [built["mod"]], radius=8, levels=[0], squares=at, timeout=420)
        vals = (r.get("result") or {}).get("values", {})
        ex = zones.test_result(p, vals)
        _tests[tid] = {"state": "done", "mod_id": mod_id, "kind": "extras", "ok": ex["ok"], "extras": ex,
                       "result": vals, "screenshot": r.get("screenshot"), "exit_code": r.get("exit_code"),
                       "profile": r.get("profile")}
        if r.get("exit_code"):
            _tests[tid]["output"] = r.get("output", [])

    def run_map_edit():
        """A project with map edits only: stand in the first cleared area, demolished or moved house."""
        if p.get("cleared"):
            kind, (x, y, w, h) = "cleared", p["cleared"][0]["rect"]
        elif p.get("demolished"):
            kind, (x, y, w, h) = "demolished", p["demolished"][0]["bbox"]
        elif p.get("moved"):
            kind, (x, y, w, h) = "moved", p["moved"][0]["bbox"]
        else:
            raise ValueError("У проєкті немає ні підвалів, ні змін карти")
        cx, cy = x + w // 2, y + h // 2
        radius = max(4, min(w, h) // 2 - 1)
        r = preview.game_preview(cx, cy, 0, [built["mod"]], radius=radius, levels=[0, 1], squares=[[cx, cy, 0]],
                                 timeout=420)
        vals = (r.get("result") or {}).get("values", {})
        rooms = [t for t in str(vals.get("rooms_nearby", "")).split() if t]
        trees = int(vals.get("trees_nearby", -1) or 0) if "trees_nearby" in vals else None
        ok = {"cleared": trees == 0, "demolished": not rooms, "moved": bool(rooms)}[kind]
        _tests[tid] = {"state": "done", "mod_id": mod_id, "kind": kind, "ok": ok, "trees": trees, "rooms": rooms,
                       "at": [cx, cy], "radius": radius, "result": vals, "screenshot": r.get("screenshot"),
                       "exit_code": r.get("exit_code"), "profile": r.get("profile")}
        if r.get("exit_code"):
            _tests[tid]["output"] = r.get("output", [])

    threading.Thread(target=run, daemon=True).start()
    return {"id": tid, "mod": built["mod"]}


def _extras_result(p: dict, vals: dict) -> dict:
    """What the in-game check found of the project's stashes, cars and start point (in plain words too)."""
    lines, ok = [], True
    for e in p.get("stashes", []):
        k = f"{e['x']},{e['y']},{e['z']}"
        n = vals.get(f"items {k}")
        if n is None and vals.get(f"sq {k}") in (None, "nil"):
            lines.append(f"Схованку на {e['x']},{e['y']} не перевірено. Це місце далеко від гравця: гра його ще не "
                         "завантажила, тож ящик з'явиться, коли гравець підійде.")
        elif n is None:
            ok = False
            lines.append(f"Схованки на {e['x']},{e['y']} не видно.")
        else:
            lines.append(f"Схованка на {e['x']},{e['y']}: ящик, предметів у ньому {n}.")
    far = " Це місце далеко від гравця: гра його ще не завантажила, тож воно з'явиться, коли гравець підійде."
    for e in p.get("vehicles", []):
        k = f"{e['x']},{e['y']},0"
        v = vals.get(f"vehicle {k}")
        if v:
            lines.append(f"Машина на {e['x']},{e['y']}: {v}.")
        elif vals.get(f"sq {k}") in (None, "nil"):
            lines.append(f"Машину на {e['x']},{e['y']} не перевірено." + far)
        else:
            ok = False
            lines.append(f"Машини на {e['x']},{e['y']} не видно.")
    if p.get("spawn"):
        s = p["spawn"]
        at = [int(t) for t in str(vals.get("player", "0,0,0")).split(",")]
        good = abs(at[0] - s["x"]) <= 1 and abs(at[1] - s["y"]) <= 1 and at[2] == s["z"]
        ok = ok and good
        lines.append("Гравець почав гру в точці старту." if good else f"Гравець з'явився на {vals.get('player')}, а не в точці старту.")
    return {"ok": ok, "lines": lines}


def test_status(id: str) -> dict:  # noqa: A002
    return _tests.get(id, {"state": "unknown"})


def game_start(x: int, y: int, z: int = 0, mod_id: str | None = None, hour: int = 12) -> dict:
    """One game launch for many checks (see game_session); mod_id: build that project's mod first."""
    from . import game_session
    mods = [project_build(mod_id)["mod"]] if mod_id else []
    if not mods:  # pzmod needs at least one mod folder
        empty = RUNS_DIR / "_worlded_no_mods"
        (empty / "42").mkdir(parents=True, exist_ok=True)
        (empty / "42" / "mod.info").write_text("name=no mods\nid=WorldEdNoMods\nversionMin=42.0\n", encoding="ascii")
        mods = [str(empty)]
    return game_session.start(mods, x, y, z, hour=hour, wait=False)


def game_status(session: str | None = None):
    from . import game_session
    return game_session.info(session) if session else game_session.sessions()


# ------------------------------------------------------------------ the window (for the user)

def app_running(port: int = APP_PORT) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1) as r:
            return r.status == 200
    except OSError:
        return False


def app_open(mod_id: str | None = None, x: int | None = None, y: int | None = None) -> dict:
    """Open the editor window for the user (if it is not open yet). Optional: a project and a place."""
    q = "&".join(f"{k}={v}" for k, v in (("mod", mod_id), ("x", x), ("y", y)) if v is not None)
    url = f"http://127.0.0.1:{APP_PORT}/" + (f"?{q}" if q else "")
    if app_running():
        return {"running": True, "url": url, "note": "Вікно вже відкрите."}
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    from .config import FROZEN
    pyw = Path(sys.executable).with_name("pythonw.exe")
    launch = [sys.executable] if FROZEN else [str(pyw if pyw.exists() else sys.executable), "-I", str(ROOT / "worldeditor.py")]
    subprocess.Popen([*launch, *(["--open", q] if q else [])],
                     cwd=str(ROOT), creationflags=flags, close_fds=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        if app_running():
            return {"running": True, "url": url, "started": True}
        time.sleep(0.25)
    return {"running": False, "url": url, "note": "Сервер вікна не відповів за 10 с."}


# ------------------------------------------------------------------ MCP

def register(mcp) -> None:
    from mcp.server.fastmcp import Image as McpImage

    def img(r: dict, extra: dict | None = None):
        return [McpImage(path=r["file"]), json.dumps({**r, **(extra or {})}, ensure_ascii=False, default=str)]

    @mcp.tool(name="editor_info")
    def _info() -> dict:
        """«Редактор світу»: map size, building types with colours, number of buildings, mods folder."""
        return info()

    @mcp.tool(name="editor_towns")
    def _towns() -> list[dict]:
        """Towns of the map (Ukrainian names) with a central point each, for quick jumps."""
        return towns()

    @mcp.tool(name="editor_view")
    def _view(x: int, y: int, width: int = 400, height: int = 300, style: str = "terrain",
              mod_id: str | None = None, marks: list[dict] | None = None):
        """See the map like the window: x,y = top-left, style terrain | buildings | 3d. With mod_id the
        project's placements are outlined by their check status. marks: [{x,y,w,h,label,color}]."""
        return img(view(x, y, width, height, style, mod_id, marks))

    @mcp.tool(name="editor_closeup")
    def _closeup(x: int, y: int, w: int = 60, h: int = 60, marks: list[dict] | None = None):
        """A small place (<=140x140, top-left x,y) drawn with the game's own tiles, like in the game."""
        return img(closeup(x, y, w, h, marks))

    @mcp.tool(name="editor_buildings_in")
    def _buildings_in(x0: int, y0: int, x1: int, y1: int, limit: int = 200) -> dict:
        """Buildings of the world map in a box: counts by type and the list (type, RoomTone, outline)."""
        return buildings_in(x0, y0, x1, y1, limit)

    @mcp.tool(name="editor_building_at")
    def _building_at(x: int, y: int, mod_id: str | None = None) -> dict:
        """What is at x,y (what a click in the window shows): type, floors, basement, rooms, size.
        With mod_id, houses the project moved (editor_house_copy) count too."""
        return building_at(x, y, mod_id)

    @mcp.tool(name="editor_cell_buildings")
    def _cell_buildings(cx: int, cy: int) -> list[dict]:
        """Buildings of one 256x256 game cell from its lots: type, floors, ground rectangles (3D view data)."""
        return cell_buildings(cx, cy)

    @mcp.tool(name="editor_catalog")
    def _catalog(search: str = "", group: str = "", sort: str = "", size: str = "") -> dict:
        """Catalog of ready-made basements and bunkers (name, Ukrainian title, size, depth, stairs side).
        sort: size (smallest first) | size_desc | depth | name; size: small (<=150 squares) | medium | large."""
        return catalog(search, group, sort, size)

    @mcp.tool(name="editor_catalog_preview")
    def _catalog_preview(name: str, level: int = 0):
        """Isometric picture of a catalog item, one level (0 = the deepest)."""
        return McpImage(path=catalog_preview(name, level))

    @mcp.tool(name="editor_check")
    def _check(name: str, x: int, y: int, mod_id: str | None = None) -> dict:
        """Check a spot for a catalog item, x,y = the top of its stairs. Stairs may be inside a house on bare floor
        (a house basement). Blocks: rooms or tiles underground, walls/doors/furniture on the stairs,
        stairs on water/fences/trees outdoors, stairs crossing a wall, another placement, outside the map.
        Warns: buildings or water above."""
        return check(name, x, y, mod_id)

    @mcp.tool(name="editor_find_spots")
    def _find_spots(name: str, x: int, y: int, radius: int = 300, count: int = 5, mod_id: str | None = None,
                    allow_warn: bool = True, where: str = "outside") -> dict:
        """Find free places for a catalog item near x,y, nearest first. where: outside (stairs in the open) |
        inside (stairs on bare floor inside a house = a basement for that house) | any."""
        return find_spots(name, x, y, radius, count, mod_id, allow_warn, where=where)

    @mcp.tool(name="editor_houses")
    def _houses(search: str = "", group: str = "", sort: str = "", size: str = "", floors: int = 0,
                garage: bool = False, limit: int = 100) -> dict:
        """Catalog of the game's buildings (houses, shops, garages…) as designs with Ukrainian names and an
        info list. sort: ""|size|size_desc|common|name; size: small (<=120 sq)|medium|large; floors: exact."""
        return houses(search, group, sort, size, floors, garage, limit)

    @mcp.tool(name="editor_house_preview")
    def _house_preview(design_id: str):
        """Picture of a building design (its first copy on the map, game tiles)."""
        return McpImage(path=house_preview(design_id))

    @mcp.tool(name="editor_house_places")
    def _house_places(design_id: str) -> list:
        """Every place [x, y] (north-west corner) where this building design stands on the map."""
        return house_places(design_id)

    @mcp.tool(name="editor_house_basements")
    def _house_basements(x: int, y: int, mod_id: str | None = None) -> dict:
        """Basements and bunkers for the house at x,y: fits (fit under it by size), bunkers, bigger.
        Then editor_house_spots for the stair points inside the house. mod_id: for a house the project moved."""
        r = house_basements(x, y, mod_id)
        short = lambda l: [{k: i[k] for k in ("name", "title", "width", "height", "levels", "info")} for i in l]
        return {"building": r["building"], "house_area": r["house_area"], "fits": short(r["fits"]),
                "bunkers": short(r["bunkers"]), "bigger": short(r["bigger"])}

    @mcp.tool(name="editor_house_spots")
    def _house_spots(x: int, y: int, name: str, mod_id: str | None = None) -> dict:
        """Points inside the house at x,y where the stairs of basement `name` can go: bare floor, no walls or
        furniture, nothing underground in the way. Place one with editor_place(mod_id, name, x, y)."""
        return house_spots(x, y, name, mod_id)

    @mcp.tool(name="editor_projects")
    def _projects() -> list[dict]:
        """Projects (mods with placements) in <work>\\mods."""
        return projects_list()

    @mcp.tool(name="editor_project_open")
    def _project_open(mod_id: str) -> dict:
        """A project: name, placements, and the check of each placement."""
        p = project_open(mod_id)
        p["checks"] = [{"status": c["status"], "problems": c["problems"], "warnings": c["warnings"]}
                       for c in project_checks(mod_id)]
        return p

    @mcp.tool(name="editor_project_new")
    def _project_new(mod_id: str, name: str = "") -> dict:
        """New project = new mod folder in mods\\ (mod_id: latin letters, digits, _ -)."""
        return project_new(mod_id, name)

    @mcp.tool(name="editor_project_rename")
    def _project_rename(mod_id: str, name: str) -> dict:
        """Change the in-game name of the mod."""
        return project_set(mod_id, name)

    @mcp.tool(name="editor_place")
    def _place(mod_id: str, name: str, x: int, y: int, force: bool = False) -> dict:
        """Place a catalog item into the project (checks the spot first; refuses a blocked one)."""
        return project_add(mod_id, name, x, y, force)

    @mcp.tool(name="editor_move")
    def _move(mod_id: str, index: int, x: int, y: int) -> dict:
        """Move placement #index (0-based) to a new x,y (checked)."""
        return project_move(mod_id, index, x, y)

    @mcp.tool(name="editor_remove")
    def _remove(mod_id: str, index: int) -> dict:
        """Remove placement #index (0-based) from the project."""
        return project_remove(mod_id, index)

    @mcp.tool(name="editor_undo")
    def _undo(mod_id: str) -> dict:
        """Take back the last change of the project (same as Ctrl+Z in the window): one step = one editing
        call (a placement, a moved/demolished house, a cleared area, a stash…). Map cells it touched are rebuilt."""
        return project_undo(mod_id)

    @mcp.tool(name="editor_redo")
    def _redo(mod_id: str) -> dict:
        """Do again the last change taken back by editor_undo (Ctrl+Shift+Z)."""
        return project_redo(mod_id)

    @mcp.tool(name="editor_build_mod")
    def _build(mod_id: str) -> dict:
        """Write the mod files from the project (mod.info, Basements.lua); the old folder is backed up."""
        return project_build(mod_id)

    @mcp.tool(name="editor_extras_catalog")
    def _extras_catalog() -> dict:
        """Stash kits (food, water, medical, weapons, tools, light, bags, generator) and cars for editor_extra_add."""
        return extras_catalog()

    @mcp.tool(name="editor_extra_add")
    def _extra_add(mod_id: str, kind: str, x: int, y: int, z: int = 0, kits: list[str] | None = None,
                   script: str | None = None, dir: str = "S", r: int = 20) -> dict:
        """Add to a project: kind=stash (a crate with kits, made once per save), vehicle (script, dir N/E/S/W,
        key in the glove box, full tank), zone (no zombies within r squares of x,y) or spawn (new single-player
        games start at x,y,z). Saved with editor_build_mod."""
        return extra_add(mod_id, kind, x, y, z, kits, script, dir, r)

    @mcp.tool(name="editor_zones_catalog")
    def _zones_catalog() -> dict:
        """Game zone types (parking, zombie type, terrain), the names the game knows for them and the limits."""
        return zones_catalog()

    @mcp.tool(name="editor_zone_check")
    def _zone_check(type: str, name: str = "", rect: list[int] | None = None, points: list[list[int]] | None = None,  # noqa: A002
                    dir: str = "N", face: bool = True, z: int = 0, mod_id: str | None = None,  # noqa: A002
                    index: int | None = None) -> dict:
        """Can a game zone be there? Writes nothing. Same fields as editor_zone_add; index = a zone being changed."""
        return zone_check(type, name, rect, points, dir, face, z, mod_id, index)

    @mcp.tool(name="editor_zone_add")
    def _zone_add(mod_id: str, type: str, name: str = "", rect: list[int] | None = None,  # noqa: A002
                  points: list[list[int]] | None = None, dir: str = "N", face: bool = True, z: int = 0) -> dict:  # noqa: A002
        """Add a game zone to a project: type=ParkingStall (name = car list, dir N/S needs 3x5 squares per car,
        E/W 5x3), ZombiesType (name = outfit list, e.g. Police) or terrain (TownZone, Forest, Farm…, snapped to
        8x8). Area: rect [x, y, w, h] or points [[x, y], …] on tile corners. Names: editor_zones_catalog.
        Works in new worlds only. Saved with editor_build_mod."""
        return zone_add(mod_id, type, name, rect, points, dir, face, z)

    @mcp.tool(name="editor_zone_edit")
    def _zone_edit(mod_id: str, index: int, type: str | None = None, name: str | None = None,  # noqa: A002
                   rect: list[int] | None = None, points: list[list[int]] | None = None,
                   dir: str | None = None, face: bool | None = None, z: int | None = None) -> dict:  # noqa: A002
        """Change the given fields of game zone #index (0-based)."""
        return zone_edit(mod_id, index, type, name, rect, points, dir, face, z)

    @mcp.tool(name="editor_zone_remove")
    def _zone_remove(mod_id: str, index: int) -> dict:
        """Remove game zone #index (0-based) from a project."""
        return zone_remove(mod_id, index)

    @mcp.tool(name="editor_extra_remove")
    def _extra_remove(mod_id: str, kind: str, index: int = 0) -> dict:
        """Remove stash/vehicle/zone #index or the spawn point from a project."""
        return extra_remove(mod_id, kind, index)

    @mcp.tool(name="editor_bunker_furnish")
    def _bunker_furnish(mod_id: str, index: int, kits: list[str] | None = None, zone_r: int = 20,
                        spawn: bool = True) -> dict:
        """Set up placement #index as a survivor bunker: start inside, a stash in its biggest room, a zombie-free
        zone of zone_r squares around the entrance (0 = none)."""
        return bunker_furnish(mod_id, index, kits, zone_r, spawn)

    @mcp.tool(name="editor_install_to_game")
    def _install_to_game(mod_id: str) -> dict:
        """Save the mod and copy it into the player's game (%USERPROFILE%\\Zomboid\\mods\\<mod id>, plus the Bunker
        Lift mod if a bunker needs it); an older copy there is backed up. Returns what to enable in the game."""
        return install_to_game(mod_id)

    @mcp.tool(name="editor_test_start")
    def _test_start(mod_id: str) -> dict:
        """Build the mod and check it in a throwaway game world (2-4 min, background). Poll editor_test_status."""
        return test_start(mod_id)

    @mcp.tool(name="editor_test_status")
    def _test_status(id: str) -> dict:  # noqa: A002
        """State of an in-game test: running | done (bunker_found, rooms, screenshot) | error."""
        return test_status(id)

    @mcp.tool(name="editor_kits")
    def _kits(basement: str = "lot_basement_government_06_secret", limit: int = 20) -> dict:
        """House + bunker kits: homes with a garage far from neighbours where this basement fits under the house
        with the stairs down on bare floor inside (garage/hall first), most secluded first. First call ~1 min."""
        from . import kits
        return kits.kits(basement, limit)

    @mcp.tool(name="editor_kit_place")
    def _kit_place(mod_id: str, basement: str, house_x: int, house_y: int) -> dict:
        """Put a kit from editor_kits (house corner house_x,house_y) into a project: the basement with its stairs in the house."""
        from . import kits
        return kits.place(mod_id, basement, house_x, house_y)

    @mcp.tool(name="editor_house_copy_check")
    def _house_copy_check(src_x: int, src_y: int, dst_x: int, dst_y: int, margin: int = 6,
                          mod_id: str | None = None, source: dict | None = None) -> dict:
        """Can the game house standing on src_x,src_y be copied so its north-west corner lands on dst_x,dst_y?
        Checks the new place (other buildings, water, roads, fences; one map cell) without writing anything.
        mod_id: houses this project moved before count as buildings.
        source {"import": slug, "key": key}: a building of a mod opened with editor_mod_open (src_x, src_y unused)."""
        return house_move_check(src_x, src_y, dst_x, dst_y, mod_id, margin, source)

    @mcp.tool(name="editor_house_copy")
    def _house_copy(mod_id: str, src_x: int, src_y: int, dst_x: int, dst_y: int, margin: int = 6,
                    source: dict | None = None) -> dict:
        """Copy a game house (with a yard of `margin` squares) to a new place as a map mod in mods/<mod_id>: the
        vanilla cell is overridden, trees around are cut, rooms keep their loot. The original house stays.
        Then put a basement under it with editor_place / editor_kit spots (checks see the moved house).
        The move is recorded in the project ("moved"); the cell is built from the vanilla one + all moves.
        source {"import": slug, "key": key}: put a building of a mod opened with editor_mod_open instead; several
        mods' buildings can go into one mod this way."""
        return house_move(mod_id, src_x, src_y, dst_x, dst_y, margin, source)["result"]

    @mcp.tool(name="editor_house_copy_remove")
    def _house_copy_remove(mod_id: str, index: int) -> dict:
        """Take moved house number `index` (0-based, project "moved") out; its cell is built again without it."""
        return house_move_remove(mod_id, index)["result"]

    @mcp.tool(name="editor_house_demolish_check")
    def _house_demolish_check(x: int, y: int, margin: int = 2, mod_id: str | None = None) -> dict:
        """Can the game house standing on x,y be taken off the map (with `margin` squares of its yard)?
        Lists what goes and what is next to it, without writing anything."""
        return house_demolish_check(x, y, mod_id, margin)

    @mcp.tool(name="editor_house_demolish")
    def _house_demolish(mod_id: str, x: int, y: int, margin: int = 2) -> dict:
        """Take the game house on x,y off the map as a map mod in mods/<mod_id>: its rooms, floors, roof and
        basement go, the ground gets the yard's grass, other buildings are not touched. With editor_house_copy
        first, this makes a real move. Recorded in the project ("demolished"); the cell is built again."""
        return house_demolish(mod_id, x, y, margin)["result"]

    @mcp.tool(name="editor_house_demolish_remove")
    def _house_demolish_remove(mod_id: str, index: int) -> dict:
        """Bring demolished house number `index` (0-based, project "demolished") back; its cell is built again."""
        return house_demolish_remove(mod_id, index)["result"]

    @mcp.tool(name="editor_mods_available")
    def _mods_available() -> dict:
        """Map mods on this computer that have buildings (Workshop items, <work>\\mods) and the
        mods opened before. Open one with editor_mod_open."""
        return mods_available()

    @mcp.tool(name="editor_mod_open")
    def _mod_open(path: str, refresh: bool = False) -> dict:
        """Open someone's map mod (a .zip or a mod folder, B41 or B42 lots) and list its buildings: key, type,
        size, floors, rooms; "vanilla" marks buildings the game has on the same spot; "missing_tilesets" are the
        mod's own tiles the game lacks (such buildings cannot be moved yet). Put one into your mod with
        editor_house_move_check / editor_house_move and source={"import": slug, "key": key}."""
        r = mod_open(path, refresh)
        return {**r, "buildings": [b for b in r["buildings"] if not b["vanilla"]][:300]}

    @mcp.tool(name="editor_workshop_list")
    def _workshop_list(limit: int | None = 50, refresh: bool = False) -> dict:
        """The building library from Steam Workshop: the most subscribed map items (limit: top N; null: all, a few
        thousand), each with size, build tags and state here: "new" (can be downloaded), "have" (downloaded,
        current), "update" (Workshop has a newer version), "steam" (the player's Steam subscription; Steam keeps
        it). free_bytes: free space on the download disk. The list is kept for a day (refresh=True to fetch)."""
        r = workshop_list(limit, refresh)
        r["items"] = [{k: v for k, v in it.items() if k != "preview"} for it in r["items"]]
        return r

    @mcp.tool(name="editor_workshop_download")
    def _workshop_download(ids: list[str]) -> dict:
        """Download Workshop items (ids) with SteamCMD (anonymous) into temp\\downloads\\workshop, in the
        background; each arrived item is opened into the building library. Items already here and current, and
        Steam subscriptions, are skipped (never downloaded twice); items with a newer version are updated.
        Ask the user first, saying how many items and how many MB. Poll editor_workshop_status."""
        return workshop_download(ids)

    @mcp.tool(name="editor_workshop_status")
    def _workshop_status() -> dict:
        """The Workshop download job: state (idle/running/done/error), done/total, ok, failed, skipped, library
        (per item: buildings found, or why it is not a map)."""
        return workshop_status()

    @mcp.tool(name="editor_mod_convert")
    def _mod_convert(path: str, mod_id: str | None = None, name: str | None = None, overwrite: bool = False) -> dict:
        """Convert a B41 map mod (folder or .zip; B41 lots are 300x300 cells of 10x10 chunks) into a B42 map mod
        <work>\\mods\\<mod_id> (default: old id + "_B42"): every map folder is cut into B42 cells
        (256x256, chunks 8x8) with the same world coordinates; rooms and buildings are cut along the new cell
        borders, zombie density is carried per chunk, spawn points get B42 positions, objects.lua / worldmap.xml
        are copied, the mod's own tiles (.pack/.tiles) go along. Old jumbo trees become B42 tree markers; other
        tiles B42 lacks are left out and counted (tiles_left_out). Navigation is rebuilt by the editor."""
        return mod_convert(path, mod_id, name, overwrite)

    @mcp.tool(name="editor_area_clear_check")
    def _area_clear_check(x: int, y: int, w: int, h: int, what: str = "all", mod_id: str | None = None) -> dict:
        """How many trees, bushes and undergrowth clearing the area x,y (w x h squares, up to 200x200) would take
        off. what: "trees" (trees only) or "all" (trees, bushes, undergrowth). Nothing is written."""
        return area_clear_check(x, y, w, h, what, mod_id)

    @mcp.tool(name="editor_area_clear")
    def _area_clear(mod_id: str, x: int, y: int, w: int, h: int, what: str = "all") -> dict:
        """Clear the area as a map mod in mods/<mod_id> (a clearing for a bunker or a base): trees, or trees,
        bushes and undergrowth go; grass, dirt, roads and buildings stay. Recorded in the project ("cleared");
        every map cell it touches is built again (vanilla, demolished houses, cleared areas, moved houses)."""
        return area_clear(mod_id, x, y, w, h, what)["result"]

    @mcp.tool(name="editor_area_clear_remove")
    def _area_clear_remove(mod_id: str, index: int) -> dict:
        """Give cleared area number `index` (0-based, project "cleared") its plants back."""
        return area_clear_remove(mod_id, index)["result"]

    @mcp.tool(name="editor_game_start")
    def _game_start(x: int, y: int, z: int = 0, mod_id: str | None = None, hour: int = 12) -> dict:
        """Launch the game ONCE (throw-away profile) with the project's mod built, player at x,y,z; then send
        any number of commands with editor_game_cmd instead of relaunching for every check. Loading takes
        1-3 min: poll editor_game_status until state is "running"."""
        return game_start(x, y, z, mod_id, hour)

    @mcp.tool(name="editor_game_status")
    def _game_status(session: str | None = None) -> dict:
        """State of game sessions (starting | running | game closed | stopped | error)."""
        return game_status(session)

    @mcp.tool(name="editor_game_cmd")
    def _game_cmd(session: str, commands: list[str], timeout: int = 30) -> list:
        """Commands for a running game, one answer each: "tp X Y Z", "pos", "sq X Y Z", "rooms X Y R Z1 Z2",
        "walk X Y Z" (path-finding, stairs too; one or two levels at a time; check with pos later), "hour H",
        "doors open", "lights on", "ui off" / "ui on" (hide panels before editor_game_shot), "lua <code with return>"."""
        from . import game_session
        return game_session.cmds(session, commands, timeout)

    @mcp.tool(name="editor_game_shot")
    def _game_shot(session: str) -> dict:
        """Picture of the running game window (PNG in the session profile)."""
        from . import game_session
        return game_session.shot(session)

    @mcp.tool(name="editor_game_stop")
    def _game_stop(session: str) -> dict:
        """Close the session's game."""
        from . import game_session
        return game_session.stop(session)

    @mcp.tool(name="editor_open_window")
    def _open(mod_id: str | None = None, x: int | None = None, y: int | None = None) -> dict:
        """Open the editor window for the user (not needed for any editor_* tool)."""
        return app_open(mod_id, x, y)
