"""Placing ready-made basements and bunkers: catalog, the check of a spot, projects (one project = one mod).

The check reads the game's compiled lots around the spot:
- blocking: another underground room or underground tiles under the footprint, another placement of the
  project overlapping, water / walls / trees / furniture on the stairs or the square in front of them,
  a cell that is not part of the map;
- warning: buildings or water above the footprint (the basement is underground, so it can go under them,
  but stairs must stay outside or the entrance ends up inside someone's house).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from . import basecell, basements, lotsrc, render
from .config import EDITOR_ROOT, GAME_DIR, RUNS_DIR, ZOMBOID_ROOT, check_writable, swap
from .worldmap import building_type

MODS_DIR = ZOMBOID_ROOT / "mods"
PREVIEWS = RUNS_DIR / "_worlded-cache" / "previews"
PROJECT_FILE = "worlded-project.json"
_FREE_PREFIXES = ("blends_", "floors_exterior", "e_newgrass", "d_", "vegetation_groundcover", "floors_burnt",
                  "f_", "overlay_grime", "street_trafficlines", "blends_grassoverlays")
_lock = threading.Lock()

_NICE = [  # (substring of the name, Ukrainian name)
    ("government", "Урядовий бункер"), ("secret", "Секретний бункер"), ("coldwar_bunker", "Бункер холодної війни"), ("jamieton_bunker", "Бункер (Джеймітон)"), ("bunker", "Бункер"),
    ("sanatorium_tunnel", "Тунель санаторію"), ("prison", "Підвал в'язниці"), ("police", "Підвал поліції"),
    ("bank", "Підвал банку"), ("school", "Підвал школи"), ("restaurant", "Підвал ресторану"),
    ("storefront", "Підвал крамниці"), ("plaza", "Підвал торгового центру"), ("gunstore", "Підвал збройової крамниці"),
    ("farmhouse", "Підвал фермерського будинку"), ("apartmentbuilding", "Підвал багатоквартирного будинку"),
    ("parking", "Підземна парковка"), ("pool_construction", "Котлован басейну"), ("aged_stores", "Підвал старих крамниць"),
    ("house", "Підвал будинку"), ("exterior", "Вхід надворі"), ("interior", "Вхід усередині"),
]


def nice_name(name: str) -> str:
    t = _TITLES.get(name)
    if t:
        return t["title"]
    n = name.lower()
    num = re.search(r"(\d+)$", n)
    for key, uk in _NICE:
        if key in n:
            return uk + (f" №{int(num.group(1))}" if num else "")
    return name


def _group(name: str) -> str:
    n = name.lower()
    if any(k in n for k in ("bunker", "tunnel", "prison", "police", "government", "secret", "military")):
        return "Бункери й спецоб'єкти"
    if "house" in n or "apartment" in n:
        return "Підвали житла"
    return "Підвали інших будівель"


_TITLES: dict[str, dict] = {}


def _titles() -> dict[str, dict]:
    if not _TITLES:
        from . import catalog_names
        bs = [b for b in basements.catalog()["basements"] if b["pzby"]]
        _TITLES.update(catalog_names.titles([b["name"] for b in bs], {b["name"]: (b["width"], b["height"]) for b in bs}))
    return _TITLES


def _town(x: int, y: int, en: bool = False) -> str:
    from . import editor_api
    try:
        towns = editor_api.towns()
    except Exception:
        return ""
    t = min(towns, key=lambda t: (t["x"] - x) ** 2 + (t["y"] - y) ** 2)
    if en:
        return t.get("id", "").replace(", KY", "")
    return t.get("name_uk") or t.get("name", "")


def _mark_in_map(items: list[dict]) -> None:
    """Basements that the map already has built in (same size and rooms): where they are."""
    from . import houses
    try:
        under = houses.underground()
    except Exception:
        return
    # every built-in underground part picks the one catalog item that fits it best
    best: dict[str, list] = {}
    for u in under:
        pick, pick_score = None, 1e9
        for i in items:
            w, h = i["width"], i["height"]
            if abs(u["w"] - w) > 2 or abs(u["h"] - h) > 2:
                continue
            s = (_TITLES.get(i["name"]) or {}).get("shape") or {}
            mine, theirs = set(s.get("room_area") or {}) - {"emptyoutside"}, set(u["rooms"]) - {"emptyoutside"}
            jac = len(mine & theirs) / max(1, len(mine | theirs)) if mine else 0.0
            if mine and jac < 0.6:
                continue
            sq = s.get("squares") or w * h
            score = abs(u["w"] - w) + abs(u["h"] - h) + 3 * min(1.0, abs(u["area"] / max(1, sq) - 1)) + 5 * (1 - jac)
            if score < pick_score:
                pick, pick_score = i, score
        if pick is not None and pick_score < 6:
            best.setdefault(pick["name"], []).append(u)
    for i in items:
        hits = best.get(i["name"])
        if not hits:
            continue
        i["in_map"] = [{"x": u["x"], "y": u["y"], "depth": u["depth"], "town": _town(u["x"], u["y"]),
                        "town_en": _town(u["x"], u["y"], en=True)} for u in hits]
        where = "; ".join(f"{p['x']}, {p['y']} (найближче місто — {p['town']})" for p in i["in_map"][:3])
        more = f" і ще {len(hits) - 3}" if len(hits) > 3 else ""
        i["info"] = i["info"] + [f"Уже є на карті гри: {where}{more}"]
        where_en = "; ".join(f"{p['x']}, {p['y']} (nearest town: {p.get('town_en') or p['town']})" for p in i["in_map"][:3])
        i["info_en"] = i.get("info_en", []) + [f"Already on the game map: {where_en}" +
                                               (f" and {len(hits) - 3} more" if len(hits) > 3 else "")]


OWN_GROUP = "Мої підвали й бункери"


def catalog() -> dict:
    c = basements.catalog()
    T = _titles()
    items = []
    for b in c["basements"]:
        if not b["pzby"]:
            continue
        t = {"title": b["title"], "title_en": b["title"], "group": OWN_GROUP, "group_en": "My basements"} if b["own"] else T.get(b["name"]) or {"title": nice_name(b["name"]), "group": _group(b["name"]), "info": [], "kind": ""}
        items.append({"name": b["name"], "title": t["title"], "kind": t.get("kind", ""), "group": t["group"],
                      "info": t.get("info", []), "title_en": t.get("title_en", b["name"]),
                      "kind_en": t.get("kind_en", ""), "group_en": t.get("group_en", ""),
                      "info_en": t.get("info_en", []), "width": b["width"], "height": b["height"],
                      "stairx": b["stairx"], "stairy": b["stairy"], "stairDir": b["stairDir"], "levels": b["levels"],
                      "registered_by_game": b["registered_by_game"], "preview": bool(b["source_tbx"]) or b["own"], **({"own": b["plan"], "mod": b["mod"]} if b["own"] else {})})
    _mark_in_map(items)
    order = {OWN_GROUP: -1, "Бункери й спецоб'єкти": 0, "Підвали інших будівель": 1, "Підвали житла": 2, "Інше": 3}
    items.sort(key=lambda i: (order.get(i["group"], 9), i["title"], i["name"]))
    access = [{"name": a["name"], "title": nice_name(a["name"]), "stairDir": a["stairDir"],
               "width": a["width"], "height": a["height"]} for a in c["access"]]
    return {"items": items, "access": access}


def definition(name: str) -> dict:
    d = basements._parse_vanilla()["basements"].get(name)
    if not d:
        raise ValueError(f"unknown basement {name!r}")
    lv = basements.pzby_levels(basements.pzby_file(name, d))
    return {**d, "levels": lv}


def preview(name: str, level: int = 0) -> Path:
    """Isometric picture of one level of a catalog item (cached)."""
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    own = basements.OWN.get(name)
    out = PREVIEWS / (f"{Path(own['pzby']).stem}_L{level}.png" if own else f"{name}_{level}.png")
    if own and not out.exists():
        from . import pzby
        r = pzby.read(own["pzby"])
        with _lock:
            render.render_squares({(x, y, 0): ts for (x, y, z), ts in r["squares"].items() if z == level}, 0, 0, own["width"], own["height"],
                                  0.25)[0].save(out)
    if not out.exists():
        tbx = EDITOR_ROOT / "pzby_tbx" / "binmap" / f"{name}.tbx"
        if not tbx.exists():
            raise FileNotFoundError(f"no source for {name}")
        with _lock:
            render.render_building_iso(str(tbx), level=level, scale=0.25, out=str(out), label=False)
        (PREVIEWS / f"{name}_L{level}.png").unlink(missing_ok=True)  # up to 0.5.4: with the file name written on it
    return out


def footprint(name: str, x: int, y: int) -> dict:
    d = definition(name)
    return {"x": x - d["stairx"], "y": y - d["stairy"], "w": d["width"], "h": d["height"],
            "stairDir": d["stairDir"], "levels": d["levels"]}


def _stairs(x: int, y: int, stair_dir: str) -> tuple[list[tuple[int, int]], tuple[int, int]]:
    if stair_dir == "W":
        return [(x, y), (x + 1, y), (x + 2, y)], (x - 1, y)
    return [(x, y), (x, y + 1), (x, y + 2)], (x, y - 1)


_OWN_STAMPS: dict = {}


def mod_map_cell(mod_id: str | None, cx: int, cy: int) -> Path | None:
    """The project's own map folder when it overrides this cell (a house moved there by house_copy)."""
    if not mod_id:
        return None
    for d in sorted((MODS_DIR / mod_id / "42" / "media" / "maps").glob("*")):
        if (d / f"{cx}_{cy}.lotheader").exists():
            return d
    return None


def _cell(cx: int, cy: int, map_folder: str, mod_id: str | None = None):
    own = mod_map_cell(mod_id, cx, cy)
    if own is not None:
        stamp = (own / f"{cx}_{cy}.lotheader").stat().st_mtime
        if _OWN_STAMPS.get((str(own), cx, cy)) != stamp:  # the cell was rebuilt: read it again
            render._lot_cache.pop((str(own), cx, cy), None)
        _OWN_STAMPS[(str(own), cx, cy)] = stamp
        return render._cell_data(own, cx, cy)
    folder = render._ensure_cell(None, map_folder, cx, cy)
    if folder is None:
        return None
    return render._cell_data(folder, cx, cy)


def _square_tiles(cells, X: int, Y: int, z: int) -> list[str]:
    C = lotsrc.CELL
    data = cells.get((X // C, Y // C))
    if not data:
        return []
    _, pack = data
    if z < pack.min_level or z > pack.max_level:
        return []
    lx, ly = X % C, Y % C
    e = pack.chunks[lotsrc.chunk_index(lx // 8, ly // 8)].get(lotsrc._pos(z, lx % 8, ly % 8, pack.min_level))
    return list(e[1]) if e and e[1] else []


def check(name: str, x: int, y: int, project: dict | None = None, map_folder: str = "Muldraugh, KY") -> dict:
    """Can `name` go with its top stair square at x,y? -> {status: ok|warn|block, problems, warnings, footprint}"""
    f = footprint(name, x, y)
    fx, fy, fw, fh = f["x"], f["y"], f["w"], f["h"]
    C, world = lotsrc.CELL, basecell.world(project, map_folder)
    problems, warnings = [], []
    cells = {}
    for cx in range((fx - 1) // C, (fx + fw) // C + 1):
        for cy in range((fy - 1) // C, (fy + fh) // C + 1):
            if not basecell.has(world, cx, cy):
                problems.append(f"Клітинка {cx},{cy} не належить карті: гра пропустить підвал.")
                continue
            cells[(cx, cy)] = _cell(cx, cy, map_folder, (project or {}).get("mod_id"))
    stairs, entry = _stairs(x, y, f["stairDir"])
    # rooms of existing buildings over / under the footprint
    under, above, inside = {}, {}, {}
    for (cx, cy), data in cells.items():
        if not data:
            continue
        hdr, _ = data
        room_bld = {r: bi for bi, rooms in enumerate(hdr.buildings) for r in rooms}
        for ri, room in enumerate(hdr.rooms):
            for (a, b, rw, rh) in room.rects:
                ax, by = cx * C + a, cy * C + b
                if ax < fx + fw and ax + rw > fx and by < fy + fh and by + rh > fy:
                    key = (cx, cy, room_bld.get(ri, -ri))
                    (under if room.level < 0 else above).setdefault(key, set()).add(room.name)
                for (sx, sy) in stairs + [entry]:
                    if room.level == 0 and room.name != "emptyoutside" and ax <= sx < ax + rw and by <= sy < by + rh:
                        inside[(sx, sy)] = room.name
    for names in under.values():
        problems.append("Під землею вже є приміщення: " + ", ".join(sorted(names)) + ".")
    if above:
        from .worldmap import TYPES
        kinds = sorted({TYPES[building_type(sorted(n))][0].lower() for n in above.values()})
        warnings.append(f"Над підземною частиною стоїть будівель: {len(above)} ({', '.join(kinds)}). "
                        "Під землею вона їм не заважає.")
    # underground tiles (rooms aside)
    if not under:
        for X in range(fx, fx + fw):
            for Y in range(fy, fy + fh):
                if any(_square_tiles(cells, X, Y, z) for z in range(-32, 0)):
                    problems.append(f"Під землею є тайли (наприклад, на {X},{Y}).")
                    break
            else:
                continue
            break
    # stairs and the square in front of them
    # Inside a house is fine (vanilla house basements do this: the game cuts the floor and puts the stairs in),
    # as long as the squares are bare floor: no walls, doors or furniture.
    if inside:
        if len(inside) < len(stairs) + 1:
            problems.append("Сходи частково в будинку, частково надворі: їх перетинає стіна. "
                            "Поставте їх повністю всередині або повністю надворі.")
        else:
            rooms = ", ".join(sorted(set(inside.values())))
            warnings.append(f"Вхід усередині будинку (кімната: {rooms}). Гра проріже підлогу й поставить сходи вниз, "
                            "як у ванільних підвалах.")
    road = False
    for (sx, sy) in stairs + [entry]:
        tiles = _square_tiles(cells, sx, sy, 0)
        free = _FREE_PREFIXES + (("floors_",) if (sx, sy) in inside else ())
        bad = [t for t in tiles if not t.startswith(free)]
        if (sx, sy) in inside and bad:
            problems.append(f"У будинку на місці сходів ({sx},{sy}) стоїть: {', '.join(bad[:3])}. "
                            "Потрібна чиста підлога без стін, дверей і меблів.")
            continue
        if any(t.startswith("blends_natural_02") for t in tiles):
            problems.append(f"Вода на вході ({sx},{sy}).")
        elif bad:
            problems.append(f"На вході ({sx},{sy}) стоїть: {', '.join(bad[:3])}.")
        elif any("street" in t or "road" in t for t in tiles) and not road and (sx, sy) not in inside:  # a garage floor is no road
            road = True
            warnings.append(f"Вхід на асфальті чи дорозі ({sx},{sy}). Гра проріже діру під сходи, тож перевірте, чи це не проїжджа частина.")
    water = 0
    for X in range(fx, fx + fw, 2):
        for Y in range(fy, fy + fh, 2):
            if any(t.startswith("blends_natural_02") for t in _square_tiles(cells, X, Y, 0)):
                water += 1
    if water:
        warnings.append("Над частиною підземелля вода (річка чи озеро).")
    # other placements of the project
    for p in (project or {}).get("placements", []):
        if p.get("x") == x and p.get("y") == y and p.get("basement") == name:
            continue
        try:
            o = footprint(p["basement"], p["x"], p["y"])
        except ValueError:
            continue
        if o["x"] < fx + fw + 1 and o["x"] + o["w"] + 1 > fx and o["y"] < fy + fh + 1 and o["y"] + o["h"] + 1 > fy:
            problems.append(f"Перетинається з іншим розміщенням ({p['basement']} на {p['x']},{p['y']}).")
    status = "block" if problems else ("warn" if warnings else "ok")
    return {"status": status, "problems": problems, "warnings": warnings, "footprint": f,
            "stairs": stairs, "entry": entry, "z_range": [-f["levels"], -1] if f["levels"] else None}


# ------------------------------------------------------------------ projects (one project = one mod)

_LUA_SPAWN = re.compile(r'\{\s*x=(\d+),\s*y=(\d+),(?:\s*z=(-?\d+),)?\s*stairDir="(\w*)",\s*choices=\{"([^"]+)"[^}]*\}'
                        r'(?:,\s*access="([^"]+)")?\s*\}')


def read_project_file(f: Path) -> str:
    for _ in range(40):
        try:
            return f.read_text(encoding="utf-8")
        except PermissionError:  # Windows, at the very moment of write_project_file
            time.sleep(.01)
    return f.read_text(encoding="utf-8")


def write_project_file(f: Path, text: str) -> None:
    """The project in one step: nobody reads a half-written file, and a crash while saving leaves the old one."""
    tmp = f.with_name(f"{f.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        swap(tmp, f)
    finally:
        tmp.unlink(missing_ok=True)


def list_projects(mods_dir: Path = MODS_DIR) -> list[dict]:
    out = []
    if not mods_dir.is_dir():  # a new work folder, or the folder was deleted: the first mod makes it again
        return out
    for d in sorted(p for p in mods_dir.iterdir() if p.is_dir()):
        if d.is_symlink() or _is_junction(d):
            continue
        proj = d / PROJECT_FILE
        lua = next(iter(d.glob("42/media/lua/shared/*/Basements.lua")), None)
        if proj.exists() or (lua and "worlded MCP" in lua.read_text(encoding="utf-8", errors="replace")):
            p = open_project(d.name, mods_dir)
            out.append({"mod_id": d.name, "name": p["name"], "placements": len(p["placements"]) + len(p.get("moved", []))
                        + len(p.get("demolished", [])) + len(p.get("cleared", [])) + len(p.get("game_zones", []))
                        + len(p.get("spawn_points", [])) + len(p.get("objects", []))
                        + len(p.get("density", {}).get("areas", [])) + bool(p.get("density", {}).get("paint"))
                        + len(p.get("room_names", [])) + len(p.get("decor", [])) + len(p.get("lines", [])) + bool(p.get("ground"))})
    return out


def _is_junction(p: Path) -> bool:
    try:
        return p.resolve() != p.absolute() and not str(p.resolve()).lower().startswith(str(p.absolute()).lower())
    except OSError:
        return True


def open_project(mod_id: str, mods_dir: Path = MODS_DIR) -> dict:
    d = mods_dir / mod_id
    proj = d / PROJECT_FILE
    if proj.exists():
        p = json.loads(read_project_file(proj))
        if p.get("plans"):
            from . import planstore
            planstore.use(p)
        return p
    p = {"mod_id": mod_id, "name": mod_id, "map": "Muldraugh, KY", "placements": []}
    info = d / "42" / "mod.info"
    if info.exists():
        m = re.search(r"^name=(.*)$", info.read_text(encoding="utf-8", errors="replace"), re.M)
        if m:
            p["name"] = m.group(1).strip()
    lua = next(iter(d.glob("42/media/lua/shared/*/Basements.lua")), None)
    if lua:
        for m in _LUA_SPAWN.finditer(lua.read_text(encoding="utf-8", errors="replace")):
            p["placements"].append({"basement": m.group(5), "x": int(m.group(1)), "y": int(m.group(2)),
                                    "z": int(m.group(3) or 0), "stairDir": m.group(4), "access": m.group(6)})
    return p


def save_draft(p: dict, mods_dir: Path = MODS_DIR) -> dict:
    """Only the project file (worlded-project.json): the window and the MCP tools share it. No Lua yet."""
    mod_id = p.get("mod_id", "")
    if not re.match(r"^[A-Za-z0-9_\-]+$", mod_id):
        raise ValueError("Назва мода: лише латинські літери, цифри, _ і -")
    root = check_writable(mods_dir / mod_id)
    root.mkdir(parents=True, exist_ok=True)
    p.setdefault("name", mod_id)
    p.setdefault("map", "Muldraugh, KY")
    p.setdefault("placements", [])
    f = root / PROJECT_FILE
    from . import owntiles
    owntiles.note(p)
    write_project_file(f, json.dumps(p, ensure_ascii=False, indent=1))
    return {"project_file": str(f), "mtime": f.stat().st_mtime, "placements": len(p["placements"])}


def _project_text(mod_id: str) -> str | None:
    f = MODS_DIR / mod_id / PROJECT_FILE
    return read_project_file(f) if f.exists() else None


def _project_restore(mod_id: str, text: str | None) -> None:
    f = check_writable(MODS_DIR / mod_id / PROJECT_FILE)
    if text is None:
        f.unlink(missing_ok=True)
    else:
        write_project_file(f, text)


def project_mtime(mod_id: str, mods_dir: Path = MODS_DIR) -> float:
    f = mods_dir / mod_id / PROJECT_FILE
    return f.stat().st_mtime if f.exists() else 0.0


def save_project(p: dict, mods_dir: Path = MODS_DIR) -> dict:
    mod_id = p["mod_id"]
    if not re.match(r"^[A-Za-z0-9_\-]+$", mod_id):
        raise ValueError("Назва мода: лише латинські літери, цифри, _ і -")
    root = check_writable(mods_dir / mod_id)
    from . import worldroom
    place = worldroom.say(p) if mods_dir == MODS_DIR else []
    if p.get("new_map", {}).get("alone") and not p.get("spawn_points"):
        raise ValueError("Окремій карті потрібна хоча б одна точка появи: додайте її на вкладці «Проєкт»")
    from . import cellrules, decor, extras, ground, house_copy, newmap, objects, owntiles, roads, spawns, zones
    owntiles.use(p)
    owntiles.note(p)
    lifts = []
    if p.get("plans") or (root / "42" / "media" / "binmap").is_dir():
        from . import planstore
        planstore.use(p)
        planstore.tidy_mod(root, p)
        lifts = planstore.lifts(p)
    newmap.write(house_copy.map_dir(mod_id) if mods_dir == MODS_DIR else root / "42" / "media" / "maps" / mod_id, p)
    if not p.get("placements") and (p.get("moved") or p.get("demolished") or p.get("cleared") or p.get("new_map") or cellrules.has_any(p) or extras.has_any(p)
                                   or ground.has_any(p) or decor.has_any(p) or roads.has_any(p)
                                   or zones.has_any(p) or zones.file_of(root, mod_id).exists()
                                   or spawns.has_any(p) or objects.has_any(p)
                                   or owntiles.has_any(p)):
        # only map edits, extras (stashes, cars, safe zones, start point), game zones and/or spawn points
        info = root / "42" / "mod.info"
        info.parent.mkdir(parents=True, exist_ok=True)
        info.write_text(f"name={p.get('name') or mod_id}\nid={mod_id}\ndescription=Map edits by World Editor"
                        f" (new saves only).\nversionMin=42.0\nmodversion=0.1.0\n"
                        + owntiles.info_lines(p), encoding="utf-8")
        write_project_file(root / PROJECT_FILE, json.dumps(p, ensure_ascii=False, indent=1))
        ex = [f for f in (extras.write(root, mod_id, p), zones.write(root, mod_id, p),
                          spawns.write(root, mod_id, p), extras.write_spawns(root, p),
                          *objects.write(root, mod_id, p), *owntiles.write(root, p), basements.write_lifts(root, mod_id, lifts)) if f]
        from . import savefix
        savefix.write_plan(root, p)  # moved, demolished or cleared houses
        newmap.show_maps(root)
        return {"mod": str(root), "files": [str(info)] + ex, "warnings": place,
                "project_file": str(root / PROJECT_FILE)}
    if not p.get("placements"):
        raise ValueError("У проєкті немає жодного розміщення")
    for q in p["placements"]:  # where a player can appear in it (a server's spawn point); kept in the project too
        sp = extras.spawn_point(q["basement"], q["x"], q["y"], q.get("z", 0))
        if sp:
            q["spawn"] = sp
        else:
            q.pop("spawn", None)
    placements = [{"x": q["x"], "y": q["y"], "z": q.get("z", 0), "stairDir": definition(q["basement"])["stairDir"],
                   "basement": q["basement"], **({"access": q["access"]} if q.get("access") else {})}
                  for q in p["placements"]]
    r = basements.write_mod(str(mods_dir), mod_id, placements, name=p.get("name") or mod_id,
                            map_id=p.get("map", "Muldraugh, KY"), overwrite=root.exists(), more_lifts=lifts)
    write_project_file(root / PROJECT_FILE, json.dumps(p, ensure_ascii=False, indent=1))
    more = owntiles.info_lines(p)
    if more:
        info = root / "42" / "mod.info"
        info.write_text(info.read_text(encoding="utf-8").rstrip() + "\n" + more, encoding="utf-8")
    from . import savefix
    for f in (extras.write(root, mod_id, p), zones.write(root, mod_id, p), spawns.write(root, mod_id, p),
              extras.write_spawns(root, p), *objects.write(root, mod_id, p),
              *owntiles.write(root, p), savefix.write_plan(root, p)):
        if f:
            r["files"].append(f)
    newmap.show_maps(root)
    r["project_file"] = str(root / PROJECT_FILE)
    r["warnings"] = [*r.get("warnings", []), *place]
    return r


# ------------------------------------------------------------------ lots per cell (3D heights, click info)

def cell_buildings(cx: int, cy: int, map_folder: str = "Muldraugh, KY") -> list[dict]:
    data = _cell(cx, cy, map_folder)
    if not data:
        return []
    hdr, _ = data
    C = lotsrc.CELL
    out = []
    for rooms_idx in hdr.buildings:
        rooms = [hdr.rooms[i] for i in rooms_idx if 0 <= i < len(hdr.rooms)]
        ground = [r for r in rooms if r.level == 0 and r.name != "emptyoutside"]
        if not ground:
            continue
        out.append({"t": building_type([r.name for r in rooms]), "f": max(1, max(r.level for r in rooms) + 1),
                    "r": [[cx * C + a, cy * C + b, w, h] for r in ground for (a, b, w, h) in r.rects]})
    return out


def moved_at(p: dict, x: int, y: int) -> int | None:
    """Which house of the project stands on the square: the smaller one where the box of another goes round it."""
    near = [(w * h, i) for i, m in enumerate(p.get("moved", [])) for a, b, w, h in (m["bbox"],) if a <= x < a + w and b <= y < b + h]
    return min(near)[1] if near else None


def building_at(x: int, y: int, map_folder: str = "Muldraugh, KY", mod_id: str | None = None) -> dict | None:
    """The building with a room over or under the square, or None. A house on the edge of a cell belongs to the cell of
    its north-west corner and goes over its east and south edge."""
    cx, cy = x // lotsrc.CELL, y // lotsrc.CELL
    if not basecell.has(map_folder, cx, cy) and mod_map_cell(mod_id, cx, cy) is None:
        return None
    for c in ((cx, cy), (cx - 1, cy), (cx, cy - 1), (cx - 1, cy - 1)):
        b = _building_of(*c, x, y, map_folder, mod_id)
        if b:
            return b
    return None


def _building_of(cx: int, cy: int, x: int, y: int, map_folder: str, mod_id: str | None) -> dict | None:
    C = lotsrc.CELL
    data = _cell(cx, cy, map_folder, mod_id)
    if not data:
        return None
    hdr, _ = data
    if x >= (cx + 1) * C or y >= (cy + 1) * C:
        if not any(a + w > C or b + h > C for r in hdr.rooms for a, b, w, h in r.rects):
            return None
    for bi, rooms_idx in enumerate(hdr.buildings):
        rooms = [hdr.rooms[i] for i in rooms_idx if 0 <= i < len(hdr.rooms)]
        for r in rooms:
            for (a, b, w, h) in r.rects:
                if cx * C + a <= x < cx * C + a + w and cy * C + b <= y < cy * C + b + h:
                    xs = [cx * C + a for rr in rooms for (a, b, w, h) in rr.rects]
                    ys = [cy * C + b for rr in rooms for (a, b, w, h) in rr.rects]
                    x2 = [cx * C + a + w for rr in rooms for (a, b, w, h) in rr.rects]
                    y2 = [cy * C + b + h for rr in rooms for (a, b, w, h) in rr.rects]
                    levels = sorted({rr.level for rr in rooms})
                    counts: dict[str, int] = {}
                    for rr in rooms:
                        counts[rr.name] = counts.get(rr.name, 0) + 1
                    return {"cell": [cx, cy], "building": bi, "type": building_type([rr.name for rr in rooms]),
                            "room": r.name, "level": r.level, "levels": levels,
                            "floors": max(1, max(l for l in levels) + 1), "basement": min(levels) < 0,
                            "rooms": counts, "bbox": [min(xs), min(ys), max(x2) - min(xs), max(y2) - min(ys)],
                            "ground": [[cx * C + a, cy * C + b, w, h, rr.name] for rr in rooms
                                       if rr.level == 0 and rr.name != "emptyoutside" for (a, b, w, h) in rr.rects]}
    return None


# where a basement entrance is best: rooms first in this list (a garage before a bedroom)
ROOM_PREF = ["garage", "garagestorage", "hall", "storage", "laundry", "utilityroom", "pantry", "closet", "office",
             "livingroom", "diningroom", "kitchen", "bedroom"]
STAIR_OK_WARNINGS = ("Над підземною частиною стоїть", "Вхід усередині будинку")


def house_stair_spots(name: str, x: int, y: int, project: dict | None = None, map_folder: str = "Muldraugh, KY",
                      limit: int = 400) -> dict:
    """Where inside the house at x,y the stairs of basement `name` can go (bare floor, nothing in the way
    underground). Returns {building, spots: [{x, y, status, warnings, room, rooms, stairs, best}],
    rejected: {reason: count}}. Candidates are checked best rooms first (ROOM_PREF), so a limit never cuts off
    the garage at the far end of a big house; "best" marks the point a kit would take (one room, best room)."""
    mod_id = (project or {}).get("mod_id")
    b = building_at(x, y, map_folder, mod_id)
    if not b or not b["ground"]:
        raise ValueError("Тут немає будинку з приміщеннями на землі")
    d = definition(name)
    north = d["stairDir"] == "N"
    rects = b["ground"]

    def inside(px, py):
        return any(a <= px < a + w and c <= py < c + h for (a, c, w, h, _) in rects)

    def room_of(px, py):
        return next((r for (a, c, w, h, r) in rects if a <= px < a + w and c <= py < c + h), "")

    C = lotsrc.CELL
    cells = {}
    for (a, c, w, h, _) in rects:
        for cx in range((a - 1) // C, (a + w + 1) // C + 1):
            for cy in range((c - 1) // C, (c + h + 1) // C + 1):
                if (cx, cy) not in cells:
                    cells[(cx, cy)] = _cell(cx, cy, map_folder, mod_id)
    rejected: dict[str, int] = {}
    cands = []
    for (a, c, w, h, _) in rects:
        for px in range(a, a + w):
            for py in range(c, c + h):
                stairs, entry = _stairs(px, py, d["stairDir"])
                sq = stairs + [entry]
                if not all(inside(qx, qy) for qx, qy in sq):
                    rejected["сходи виходять за стіни"] = rejected.get("сходи виходять за стіни", 0) + 1
                    continue
                if any(not t.startswith(_FREE_PREFIXES + ("floors_",)) for qx, qy in sq
                       for t in _square_tiles(cells, qx, qy, 0)):
                    rejected["стіни, двері чи меблі"] = rejected.get("стіни, двері чи меблі", 0) + 1
                    continue
                cands.append((px, py))
    def rank(p):
        st, en = _stairs(p[0], p[1], d["stairDir"])
        rooms = {room_of(qx, qy) for qx, qy in st + [en]}
        r0 = room_of(*p)
        return (len(rooms) > 1, ROOM_PREF.index(r0) if r0 in ROOM_PREF else len(ROOM_PREF), p[0], p[1])

    cands = sorted(set(cands), key=rank)
    spots = []
    for (px, py) in cands[:limit]:
        r = check(name, px, py, project, map_folder)
        if r["status"] == "block":
            key = r["problems"][0].split(":")[0] if r["problems"] else "інше"
            rejected[key] = rejected.get(key, 0) + 1
            continue
        st, en = _stairs(px, py, d["stairDir"])
        rooms = sorted({room_of(qx, qy) for qx, qy in st + [en]} - {""})
        spots.append({"x": px, "y": py, "status": r["status"], "warnings": r["warnings"], "room": room_of(px, py),
                      "rooms": rooms, "stairs": [list(q) for q in st], "entry": list(en), "best": False})
    good = [s for s in spots if len(s["rooms"]) <= 1 and all(w.startswith(STAIR_OK_WARNINGS) for w in s["warnings"])]
    if good:
        min(good, key=lambda s: (ROOM_PREF.index(s["room"]) if s["room"] in ROOM_PREF else len(ROOM_PREF),
                                 s["x"], s["y"]))["best"] = True
    return {"building": {k: b[k] for k in ("type", "floors", "rooms", "bbox", "ground", "basement")},
            "basement": name, "stairDir": d["stairDir"], "spots": spots, "checked": min(len(cands), limit),
            "candidates": len(cands), "rejected": rejected}
