"""The building editor for the window and for AI: houses, basements and bunkers drawn room by room (plans.py, planstore.py)."""
from __future__ import annotations

import base64
import inspect
import io
import os
from functools import lru_cache

from . import basements, decor, exchange, history, objects, placement, plans, planstore, render, tileprops
from .editor_api import _own, project_open


def plan_catalog(mod_id: str = "") -> dict:
    """Walls, doors, windows, stairs, roofs, floors and room names a building can have, the commonest first."""
    from . import cellrules
    _own(mod_id)
    c = plans.catalog()
    known = {r["id"]: r for r in cellrules.room_names()} if hasattr(cellrules, "room_names") else {}
    from .editor_api import room_names
    known = known or {r["id"]: r for r in room_names()["rooms"]}
    rooms = {**{k: {**plans.room_style(k), "count": 0} for k in known}, **c["rooms"]}
    c["rooms"] = [{"id": k, "uk": known.get(k, {}).get("uk", k), "en": known.get(k, {}).get("en", k), "count": q["count"],
                   "loot": known.get(k, {}).get("loot", False), "floor": q["floor"], "wall": q["wall"]}
                  for k, q in sorted(rooms.items(), key=lambda v: (-v[1]["count"], v[0]))]
    c.pop("frames")
    return c


@lru_cache(maxsize=1)
def _turns() -> dict[str, dict]:
    return {t: q for q in decor._all() for t in q["tiles"]}


def _thing(tile: str) -> dict:
    q = _turns().get(tile) or next((r for r in decor._own_rows(3) if tile in r["tiles"]), None)
    parts = decor.parts_of(tile)
    return {"uk": q["uk"] if q else objects.tile_name(tile), "en": q["en"] if q else objects.tile_name(tile, "EN"), "parts": parts,
            "turns": q["tiles"] if q else [tile], "dir": tileprops.props(tile).get("Facing", ""),
            "solid": any(tileprops.blocks(t) for *_, t in parts)}


def _full(plan: dict) -> dict:
    """What the window shows: the plan, what is wrong with it and what its things are."""
    things: dict = {}
    for tile in sorted({q["tile"] for q in plan["things"]}):
        q = _thing(tile)
        if q["turns"][0] not in things:
            forms = {t: {"parts": decor.parts_of(t), "dir": tileprops.props(t).get("Facing", "")} for t in {*q["turns"], tile}}
            things[q["turns"][0]] = {**{k: q[k] for k in ("uk", "en", "turns", "solid")}, "forms": forms}
    return {"plan": plan, "check": plans.check(plan), "things": things, "basement": plans.is_basement(plan)}


def plan_new(name: str = "Будинок", w: int = 14, h: int = 12, level: int = 0) -> dict:
    """An empty sheet for a building."""
    return _full(plans.new(name, w, h, level))


def plan_ready() -> dict:
    """What the editor can draw itself: purposes, shapes, styles, ready buildings, parts to put to a building."""
    from . import plangen, planparts
    return {"kinds": [{"id": k, "uk": q["uk"], "en": q["en"]} for k, q in plangen.KINDS.items()], "shapes": list(plangen.SHAPES), "styles": list(plangen.STYLES),
            "layouts": list(plangen.LAYOUTS), "ready": planparts.ready_list(), "parts": planparts.part_list(), "floors": plans.MAX_Z + 1, "basements": -plans.MIN_Z, "side": plangen.BIG}


def plan_make(how: str = "design", **opts) -> dict:
    """A furnished building: how = design (kind, w, h, floors, basements, shape, seed, style), flats (entrances, floors, flats, layout,
    style, seed, basement) or ready (id, seed). The same numbers give the same building."""
    from . import plangen, planparts
    made = {"design": plangen.design, "flats": plangen.apartments, "ready": planparts.ready}.get(how)
    if not made:
        raise ValueError(f"unknown {how!r}: design, flats or ready")
    known = set(inspect.signature(made).parameters) - {"cells"}
    if set(opts) - known:
        raise ValueError(f"unknown: {', '.join(sorted(set(opts) - known))}; known: {', '.join(sorted(known))}")
    return _full(plans.clean(made(**opts)))


def plan_attach(plan: dict, x: int, y: int, z: int = 0, id: str = "", other: dict | None = None, turns: int = 0, flip: bool = False) -> dict:
    """Put a part (id from plan_ready, or another plan) to a building: its north-west corner on x,y, turned by quarters."""
    from . import planparts
    got = planparts.turned(other or planparts.part(id), turns, flip)
    return _full(planparts.attach(plan, got, x, y, z))


def plan_cut(plan: dict, x: int, y: int, w: int, h: int, name: str = "") -> dict:
    """A rectangle of a building, all its floors, kept in the library as a building of its own."""
    from . import planparts
    return plan_library_add(planparts.cut(plan, x, y, w, h, name=name))


def plan_get(mod_id: str, id: str) -> dict:
    """A building of the project; a house on the map comes with the basement the project has under it."""
    _own(mod_id)
    p = placement.open_project(mod_id)
    r = planstore.record(p, id)
    plan, note, stands = planstore.load(mod_id, r["file"]), "", planstore.uses(p, id)[0]
    if stands:
        b = planstore.bounds(plan)
        plan, note = _with_under(p, plan, [stands[0]["to"][0] - b[0], stands[0]["to"][1] - b[1]])
    return {**_full(plan), "id": id, "note": note}


def _under_plan(mod_id: str | None, name: str) -> dict:
    """A basement as a plan: of the game or drawn in the project."""
    d = basements.OWN.get(name)
    if d and mod_id and d["mod"] == mod_id:
        p = placement.open_project(mod_id)
        return planstore.load(mod_id, planstore.record(p, d["plan"])["file"])
    return plans.from_basement(name)


def _with_under(p: dict, house: dict, at: list[int]) -> tuple[dict, str]:
    """The house together with the basements of the project whose stairs come up in it; at = the corner of its sheet on the map.
    -> (plan, why something was left out)."""
    v, notes = plans.View(house), []
    planstore.use(p)
    mine = [q for q in p.get("placements", []) if v.room(q["x"] - at[0], q["y"] - at[1], 0) is not None]
    for q in mine:
        try:
            u = _under_plan(p.get("mod_id"), q["basement"])
            house_ = plans.join(house, u, q["x"] - at[0], q["y"] - at[1])
            tx, ty, _ = plans.top(u)
            at = [min(at[0], q["x"] - tx), min(at[1], q["y"] - ty)]  # the sheet grew to the west and north
        except ValueError as e:
            notes.append(f"{placement.nice_name(q['basement'])}: {e}")
            continue
        house_["from"] = {**(house_.get("from") or {}), "under": [*(house_.get("from") or {}).get("under", []), [q["basement"], q["x"], q["y"]]]}
        house = house_
    return house, "; ".join(notes)


def plan_from(x: int | None = None, y: int | None = None, basement: str = "", mod_id: str | None = None) -> dict:
    """A building of the game's map (the one on square x, y; with mod_id as it is in the mod) or a basement of the game to change.
    A house comes together with the basement the project has under it. basement with x, y = the one the project has there:
    with its house when it has one, else alone."""
    note = ""
    own = basements.OWN.get(basement)
    if mod_id and x is not None:
        for m in placement.open_project(mod_id).get("moved", []):
            a, b, w, h = m["bbox"]
            if (m.get("source") or {}).get("plan") and a <= int(x) < a + w and b <= int(y) < b + h:
                r = plan_get(mod_id, m["source"]["plan"])
                if not basement or [basement, int(x), int(y)] in (r["plan"].get("from") or {}).get("under", []):
                    return r
    if basement and x is not None and placement.building_at(int(x), int(y), mod_id=mod_id or None):
        r = plan_from(x, y, mod_id=mod_id)
        if [basement, int(x), int(y)] in (r["plan"].get("from") or {}).get("under", []):
            return r
        note = r.get("note", "")
    if own and mod_id and own["mod"] == mod_id:
        return {**plan_get(mod_id, own["plan"]), "note": note}
    if basement:
        p = _under_plan(mod_id, basement)
        p["name"] = placement.nice_name(basement)[:80]
        if x is not None:
            p["from"] = {**(p.get("from") or {"basement": basement}), "place": [basement, int(x), int(y)]}
    else:
        p = plans.from_game(int(x), int(y), mod_id or None)
        from . import worldmap
        p["name"] = f"{worldmap.TYPES.get(p['name'], [p['name']])[0]} {x},{y}"
        if mod_id:
            p, note = _with_under(placement.open_project(mod_id), p, p["from"]["map"])
    return {**_full(p), "note": note}


def _join(plan: dict, basement: str, x: int | None, y: int | None, dir: str, mod_id: str) -> dict:
    """The house with a basement under it: at x, y of the sheet (the first step from above) or where it fits best."""
    under = _under_plan(mod_id or None, basement)
    turned = None
    spots = [{"x": int(x), "y": int(y), "dir": dir or plans.top(under)[2]}] if x is not None else plans.places_under(plan, under, dir)
    best, why = None, "У будинку немає місця для сходів: потрібно п'ять вільних квадратів поспіль в одній кімнаті"
    for q in spots:
        u = under
        if best and q["dir"] != plans.top(under)[2]:  # turned basements lose what hangs on walls: only when nothing else fits
            break
        if q["dir"] != plans.top(under)[2]:
            u = turned = turned or plans.transpose(under)
        try:
            p = plans.join(plan, u, q["x"], q["y"])
        except ValueError as e:
            why = str(e)
            continue
        c = plans.check(p)
        if c["status"] == "block":
            why = c["problems"][0]
        elif best is None or len(c["warnings"]) < best[0]:
            best = (len(c["warnings"]), p)
            if len(spots) == 1 or len(c["warnings"]) <= len(plans.check(plan)["warnings"]):
                break
    if not best:
        raise ValueError(why)
    return best[1]


def plan_look(plan: dict) -> dict:
    """Check a plan as it is being drawn."""
    return _full(plans.clean(plan))


WALLS = ("all", "near", "low", "none")


def _yard(plan: dict, mod_id: str, id: str, m: int) -> dict:
    """The ground around a house, m squares wide: of its place on the map when it has one, else plain grass. Trees only behind it."""
    from .house_copy import GROUND_FALLBACK, NATURAL
    at = (plan.get("from") or {}).get("map")
    if mod_id and id:
        stands = planstore.uses(placement.open_project(mod_id), id)[0]
        if stands:
            b = planstore.bounds(plan)
            at = [stands[0]["to"][0] - b[0], stands[0]["to"][1] - b[1]]
    w, h = plan["w"], plan["h"]
    bx, by, bw, bh = planstore.bounds(plan)
    x0, y0, x1, y1 = max(-m, bx - 8), max(-m, by - 8), min(w + m, bx + bw + 8), min(h + m, by + bh + 8)  # a bunker's sheet is far wider
    out = {(x, y): [GROUND_FALLBACK] for x in range(x0, x1) for y in range(y0, y1)}
    if at:
        real = render.lot_squares(at[0] + x0, at[1] + y0, x1 - x0, y1 - y0, [0], rooms=False)[0]
        for (X, Y, _), ts in real.items():
            x, y = X - at[0], Y - at[1]
            front = x >= bx + bw or y >= by + bh
            far = x < bx or y < by or x > bx + bw or y > by + bh  # what stands in the yard is shown too
            keep = [t for t in ts if (far or t.startswith(NATURAL) and not t.startswith("vegetation_indoor"))
                    and not (decor.is_tree(t) and not t.startswith("e_newgrass") and (front or (x >= bx and y >= by)))]
            if keep:
                out[x, y] = keep if keep[0].startswith(("blends_", "floors_", "street_")) else [GROUND_FALLBACK, *keep]
    return out


def _is_wall(t: str) -> bool:
    return any(k in tileprops.props(t) for k in decor._WALLS if k != "solidfloor" and not k.startswith("stairs"))


def _hangs(t: str) -> bool:
    p = tileprops.props(t)
    return any(k in p for k in ("attachedN", "attachedW", "attachedNW", "curtainN", "curtainW", "WallOverlay")) or t.startswith(("walls_", "overlay_grime_wall", "fixtures_windows_"))


def plan_picture(plan: dict, level: int = 0, roof: bool = False, walls: str = "all", ground: bool = True, scale: float = 0.5,
                 mod_id: str = "", id: str = "") -> dict:
    """The building as the game shows it, floor by floor or whole with its roof. walls: all, near (without the outer south and east ones),
    low (only their lowest part) or none. ground: with the yard around a house."""
    if walls not in WALLS:
        raise ValueError(f"walls: {', '.join(WALLS)}")
    plan = plans.clean(plan)
    house = any(int(z) >= 0 and any(map(any, g)) for z, g in plan["levels"].items())
    ground = ground and house and level >= 0
    b = plans.build(plan, None if roof else list(range(0, level + 1)) if ground else [level], roof)
    sq = {}
    porch = {-1, *(i for i, q in enumerate(b["rooms"]) if q[0] == "emptyoutside")}
    for k, (r, ts) in b["squares"].items():
        if roof and house and k[2] < 0:
            continue
        if not roof and walls == "near" and k[2] == level and r in porch:
            ts = [t for t in ts if r >= 0 and not _is_wall(t) and not _hangs(t) or "solidfloor" in tileprops.props(t)]
        if not roof and k[2] == level and walls in ("low", "none"):
            ts = [t for t in ts if (walls == "low" if _is_wall(t) else not _hangs(t))]
        sq[k] = list(ts)
    m = 4 if ground else 1
    if ground:
        for (x, y), ts in _yard(plan, mod_id, id, m).items():
            have = sq.get((x, y, 0))
            if have is None:
                sq[x, y, 0] = ts
            elif not _floored(have):
                sq[x, y, 0] = [t for t in ts if t.startswith(("blends_", "floors_", "street_"))] + have
    w, h, scale = plan["w"] + 2 * m, plan["h"] + 2 * m, max(0.1, min(1.0, scale))
    scale = min(scale, 6000 / ((w + h) * render.DW / 2))
    low = {t for k, ts in sq.items() if k[2] == level for t in ts if _is_wall(t)} if walls == "low" and not roof else set()
    im, info = render.render_squares(sq, -m, -m, w, h, scale, low=low)
    f = io.BytesIO()
    im.convert("RGB").save(f, "JPEG", quality=88)
    first = info["levels"][0]
    top = 448 + (info["levels"][-1] - first) * render.LH
    # square (x, y) of the level is at u = ((x+m) - (y+m) + h) * DW/2, v = ((x+m) + (y+m)) * DH/2 + top - (level - first) * LH, times scale
    return {"jpg": base64.b64encode(f.getvalue()).decode("ascii"), "size": info["size"], "scale": scale, "h": h, "m": m, "dw": render.DW,
            "dh": render.DH, "top": top - (level - first) * render.LH, "missing": info["missing_tiles"]}


def _floored(ts: list[str]) -> bool:
    return any("solidfloor" in tileprops.props(t) and "FloorOverlay" not in tileprops.props(t) for t in ts)


def plan_auto(plan: dict, what: str = "openings", z: int | None = None, room: int | None = None, seed: int = 1, replace: bool = True,
              basement: str = "", x: int | None = None, y: int | None = None, dir: str = "", mod_id: str = "") -> dict:
    """Let the editor do it: "openings" (doors and windows), "furniture" (as in such rooms on the game's map), "turn" (north becomes west),
    "join" (put `basement` under the house and make them one building; x, y, dir = its stairs, else the editor finds the place)."""
    plan = plans.clean(plan)
    if what == "openings":
        plan = plans.auto_openings(plan, z)
    elif what == "furniture":
        plan = plans.furnish(plan, z, room, seed, replace)
    elif what == "turn":
        plan = plans.transpose(plan)
    elif what == "join":
        plan = _join(plan, basement, x, y, dir, mod_id)
    else:
        raise ValueError(f"unknown {what!r}: openings, furniture, turn or join")
    return _full(plans.clean(plan))


@history.undoable
def plan_save(mod_id: str, plan: dict, id: str | None = None) -> dict:
    """Keep the building in the project; where it stands on the map it changes too."""
    _own(mod_id)
    if not (placement.MODS_DIR / mod_id / placement.PROJECT_FILE).exists():
        placement.save_draft({"mod_id": mod_id, "name": mod_id, "map": "Muldraugh, KY", "placements": []})
    r = planstore.save(mod_id, plan, id or None)
    return {"result": r, "project": project_open(mod_id)}


@history.undoable
def plan_replace(mod_id: str, id: str) -> dict:
    """Put a changed house of the game's map (or a basement of the project) back in its place: the old one goes, the new one stands there."""
    from . import house_copy
    r = planstore.record(placement.open_project(mod_id), id)
    plan = planstore.load(mod_id, r["file"])
    if r["kind"] == "basement" and (plan.get("from") or {}).get("place"):
        return _replace_basement(mod_id, r, plan)
    at = (plan.get("from") or {}).get("map")
    if not at or r["kind"] != "house":
        raise ValueError("Ця будівля не взята з карти гри: поставте її на нове місце")
    b = planstore.bounds(plan)
    x, y = at[0] + b[0], at[1] + b[1]
    had = next(((i, m) for i, m in enumerate(placement.open_project(mod_id).get("moved", [])) if m["to"] == plan["from"].get("corner", at)), None)
    if had:
        house_copy.remove_move(mod_id, had[0])
    else:
        old = plan["from"].get("at") or at
        q = house_copy.demolish_house(mod_id, *old, margin=1, near=True)
        if q["status"] == "block":
            raise ValueError(q["problems"][0])
    q = house_copy.copy_house(mod_id, 0, 0, x, y, source={"plan": id})
    if q["status"] == "block" or not q["copied"]:
        if not had:
            house_copy.restore_house(mod_id, len(placement.open_project(mod_id)["demolished"]) - 1)
        raise ValueError((q["problems"] or ["Не вдалося поставити будинок"])[0])
    q.pop("import", None)
    if plan["from"].get("under"):
        p = placement.open_project(mod_id)
        p.pop("mtime", None)
        planstore.absorb(p, plan)
        placement.save_draft(p)
    return {"result": q, "project": project_open(mod_id)}


def _replace_basement(mod_id: str, r: dict, plan: dict) -> dict:
    """The changed basement comes where the old one was: the top of its stairs stays."""
    p = placement.open_project(mod_id)
    p.pop("mtime", None)
    planstore.use(p)
    old = next((q for q in p.get("placements", []) if [q["basement"], q["x"], q["y"]] == plan["from"]["place"]), None)
    if not old:
        raise ValueError("Старого підвалу на карті вже немає: поставте цей на нове місце")
    name = planstore.name_of(mod_id, r["id"])
    rest = {**p, "placements": [q for q in p["placements"] if q is not old]}
    c = placement.check(name, old["x"], old["y"], rest)
    if c["status"] == "block":
        raise ValueError(c["problems"][0])
    old.update(basement=name, stairDir=placement.definition(name)["stairDir"])
    old.pop("access", None)
    placement.save_draft(p)
    return {"result": {"status": c["status"], "problems": [], "warnings": c["warnings"]}, "project": project_open(mod_id)}


@history.undoable
def plan_remove(mod_id: str, id: str) -> dict:
    """Take a building out of the project (not while it stands on the map)."""
    r = planstore.remove(mod_id, id)
    return {"result": r, "project": project_open(mod_id)}


def plan_import(name: str, data: str, under: bool = False) -> dict:
    """Open a building from a file (its name and bytes in base64): the editor's own, .tbx, .tmx or .pzby. The project stays as it is."""
    try:
        raw = base64.b64decode(data.split(",", 1)[-1], validate=True)
    except ValueError as ex:
        raise ValueError("Файл пошкоджено: не дочитано") from ex
    plan, notes = exchange.read(name, raw, under)
    return {**_full(plan), "notes": notes}


def plan_export(plan: dict, kind: str = "own") -> dict:
    """Write a building to a new file. kind: own, tbx (BuildingEd), tmx (TileZed), pzby (a basement of the game)."""
    return exchange.write(plan, kind)


def plan_library(search: str = "") -> dict:
    return {"items": exchange.library(search), "dir": str(exchange.LIBRARY)}


def plan_library_add(plan: dict) -> dict:
    return exchange.library_add(plan)


def plan_library_open(file: str) -> dict:
    return _full(exchange.library_get(file))


def plan_library_remove(file: str) -> dict:
    return exchange.library_remove(file)


def plan_files_show(what: str = "exports") -> dict:
    """Open the folder of written files or of the library in the Explorer."""
    folder = exchange.LIBRARY if what == "library" else exchange.EXPORTS
    folder.mkdir(parents=True, exist_ok=True)
    os.startfile(folder)
    return {"dir": str(folder)}


ROUTES_GET = {"plan_ready": (plan_ready, {}), "plan_library": (plan_library, {"search": str}), "plan_catalog": (plan_catalog, {"mod_id": str}), "plan_get": (plan_get, {"mod_id": str, "id": str})}
ROUTES_POST = {"plan_new": plan_new, "plan_make": plan_make, "plan_attach": plan_attach, "plan_cut": plan_cut, "plan_from": plan_from, "plan_look": plan_look, "plan_picture": plan_picture, "plan_auto": plan_auto,
               "plan_save": plan_save, "plan_replace": plan_replace, "plan_remove": plan_remove, "plan_import": plan_import,
               "plan_export": plan_export, "plan_library_add": plan_library_add, "plan_library_open": plan_library_open,
               "plan_library_remove": plan_library_remove, "plan_files_show": plan_files_show}
