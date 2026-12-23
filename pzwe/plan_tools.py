"""MCP tools of the building editor: an AI draws a house or a bunker with a list of simple steps (plan_api.py has the window's side)."""
from __future__ import annotations

import base64
import json
from pathlib import Path

from . import decor, exchange, history, placement, plan_api, plans, planstore
from .config import RUNS_DIR

SIDES = {"N": (0, 0, "N"), "W": (0, 0, "W"), "S": (0, 1, "N"), "E": (1, 0, "W")}


def _step(p: dict, q: dict, mod_id: str = "") -> dict:
    """One step on a plan; the plan is changed or a new one comes back."""
    op, z = q.get("op"), int(q.get("z", 0))
    if op == "level":
        src = p["levels"].get(str(q["copy"])) if "copy" in q else None
        p["levels"][str(z)] = [list(r) for r in src] if src else [[0] * p["w"] for _ in range(p["h"])]
        if src and q.get("things"):
            p["things"] += [{**t, "z": z} for t in p["things"] if t["z"] == int(q["copy"])]
        return p
    if op in ("openings", "furniture", "turn"):
        return plan_api.plan_auto(p, op, q.get("z"), q.get("room"), int(q.get("seed", 1)), bool(q.get("replace", True)))["plan"]
    if op == "join":
        return plan_api.plan_auto(p, "join", basement=q["basement"], x=q.get("x"), y=q.get("y"), dir=q.get("dir", ""), mod_id=mod_id)["plan"]
    if op in ("roof", "style"):
        p[op] = {**p[op], **{k: v for k, v in q.items() if k != "op"}}
        return p
    if op in ("room", "erase"):
        x, y, w, h = map(int, q["rect"])
        g = p["levels"].setdefault(str(z), [[0] * p["w"] for _ in range(p["h"])])
        if x < 0 or y < 0 or w < 1 or h < 1 or x + w > p["w"] or y + h > p["h"]:
            raise ValueError(f"Прямокутник {x},{y} {w}×{h} виходить за аркуш {p['w']}×{p['h']}")
        n = 0
        if op == "room":
            n = int(q["room"]) + 1 if "room" in q else 0
            if not n:
                st = plans.room_style(q["name"])
                p["rooms"].append({"name": q["name"], "floor": q.get("floor") or st["floor"], "wall": q.get("wall") or st["wall"]})
                n = len(p["rooms"])
            elif not 1 <= n <= len(p["rooms"]):
                raise ValueError(f"Немає кімнати №{n - 1}")
        for j in range(y, y + h):
            g[j][x:x + w] = [n] * w
        if not n:
            p["things"] = [t for t in p["things"] if t["z"] != z or not (x <= t["x"] < x + w and y <= t["y"] < y + h)]
        return p
    if op in ("door", "window", "wall", "open", "auto"):
        dx, dy, s = SIDES[q.get("side", "N")]
        for i in range(int(q.get("length", 1))):
            x, y = int(q["x"]) + dx + (i if s == "N" else 0), int(q["y"]) + dy + (i if s == "W" else 0)
            k = f"{z},{x},{y},{s}"
            if op == "auto":
                p["edges"].pop(k, None)
            else:
                p["edges"][k] = {"kind": op, **({"wall" if op == "wall" else "tile": q["tile"]} if q.get("tile") else {})}
        return p
    if op == "stairs":
        p["stairs"].append({"x": int(q["x"]), "y": int(q["y"]), "z": z, "dir": q.get("dir", "N"), "set": q.get("set", "")})
        return p
    if op == "thing":
        p["things"].append({"x": int(q["x"]), "y": int(q["y"]), "z": z, "tile": q["tile"]})
        return p
    if op == "floor":
        x, y, w, h = map(int, q["rect"])
        p.setdefault("floors", {}).update({f"{z},{i},{j}": q["tile"] for i in range(x, x + w) for j in range(y, y + h)})
        return p
    if op == "remove":
        x, y, w, h = map(int, q["rect"])
        hit = lambda a, b, c: c == z and x <= a < x + w and y <= b < y + h  # noqa: E731
        p["things"] = [t for t in p["things"] if not hit(t["x"], t["y"], t["z"])]
        p["extra"] = [e for e in p.get("extra", []) if not hit(*e[:3])]
        p["stairs"] = [s for s in p["stairs"] if not (q.get("stairs") and hit(s["x"], s["y"], s["z"]))]
        return p
    if op == "move":
        t = p["things"][int(q["thing"])]
        t.update({k: q[k] for k in ("x", "y", "z", "tile") if k in q})
        return p
    raise ValueError(f"unknown op {op!r}")


def draw(plan: dict, steps: list[dict], mod_id: str = "") -> dict:
    """The plan after all the steps; an error names the step it happened in."""
    p = plans.clean(json.loads(json.dumps(plan)))
    for i, q in enumerate(steps):
        try:
            p = _step(p, q, mod_id)
        except (KeyError, IndexError, TypeError) as ex:
            raise ValueError(f"Крок {i} ({q.get('op')}): бракує або зайве {ex}") from ex
        except ValueError as ex:
            raise ValueError(f"Крок {i} ({q.get('op')}): {ex}") from ex
    return plans.clean(p)


@history.undoable
def plan_draw(mod_id: str, steps: list[dict], id: str | None = None, name: str | None = None, w: int = 16, h: int = 14, level: int = 0) -> dict:
    """Draw in a new building or in one of the project, and keep it."""
    got = plan_api.plan_get(mod_id, id)["plan"] if id else plans.new(name or "Будинок", w, h, level)
    if name:
        got["name"] = name
    r = plan_api.plan_save(mod_id, draw(got, steps, mod_id), id)["result"]
    return {**describe(mod_id, r["plan"]["id"]), "result": {k: v for k, v in r.items() if k != "plan"}}


def describe(mod_id: str, id: str, things: bool = False, z: int | None = None) -> dict:
    """A building in short: rooms with their squares, doors, windows, stairs, the check; with things also the furniture."""
    r = planstore.record(placement.open_project(mod_id), id)
    p = planstore.load(mod_id, r["file"])
    v = plans.View(p)
    moved, placed = planstore.uses(placement.open_project(mod_id), id)
    out = {**r, "size": [p["w"], p["h"]], "check": plans.check(p), "roof": p["roof"], "style": p["style"],
           "on_map": [m["to"] for m in moved] + [[q["x"], q["y"]] for q in placed],
           "parts": [{"room": n, "name": p["rooms"][n]["name"], "z": k, "squares": len(s), "rects": plans._rects(s)}
                     for n, k, s in v.parts() if z is None or k == z][:400],
           "doors": [k for k, e in p["edges"].items() if e["kind"] == "door"][:400], "stairs": p["stairs"], "things_count": len(p["things"])}
    if r["kind"] == "basement":
        out["basement"] = planstore.name_of(mod_id, id)
    if things:
        out["things"] = [{"thing": i, **t, "en": plan_api._thing(t["tile"])["en"]} for i, t in enumerate(p["things"]) if z is None or t["z"] == z][:600]
    return out


def register(mcp) -> None:
    from mcp.server.fastmcp import Image as McpImage

    @mcp.tool(name="editor_plan_catalog")
    def _catalog(what: str = "rooms", find: str = "", limit: int = 60) -> dict:
        """What a building can be made of. what: rooms (names; the name decides the loot), outer, inner (walls), doors, windows,
        stairs, roofs, flat (flat roof tiles), types (roof types). Furniture: editor_decor_find."""
        rows = plan_api.plan_catalog()[what]
        if what == "rooms":
            rows = [q for q in rows if find.lower() in f"{q['id']} {q['uk']} {q['en']}".lower()]
        return {"total": len(rows), what: rows[:limit]}

    @mcp.tool(name="editor_plan_draw")
    def _draw(mod_id: str, steps: list[dict], id: str | None = None, name: str | None = None, w: int = 16, h: int = 14, level: int = 0) -> dict:
        """Draw a house, basement or bunker of the project with steps; without id a new one on a sheet w x h (level -1 = a basement).
        x grows east, y south, z: 0 = ground floor, -1 = first basement. Walls between different rooms appear by themselves. Steps:
        {"op":"room","name":"kitchen","rect":[x,y,w,h],"z":0} (or "room": number to go on with a room), {"op":"erase","rect":…,"z"},
        {"op":"door"|"window"|"wall"|"open"|"auto","x","y","side":"N|W|S|E","length":1,"z","tile"} (open = no wall, auto = as usual),
        {"op":"stairs","x","y","z","dir":"N"|"W"} (x,y = the top end, 5 squares south / east from it, up to z+1),
        {"op":"thing","x","y","z","tile"}, {"op":"move","thing":n,"x","y","tile"}, {"op":"remove","rect","z"} (furniture there),
        {"op":"floor","rect","z","tile"}, {"op":"level","z","copy":0,"things":false}, {"op":"roof","type":"gable|hip|shed|flat|none","sheet"},
        {"op":"style","outer","door_out","door_in","window"}, {"op":"openings","z"}, {"op":"furniture","z","room":n,"seed"}, {"op":"turn"},
        {"op":"join","basement":name} (puts a basement or bunker under the house, one building from then on; the place for its stairs is found, or x,y,dir).
        A usual order: rooms, stairs, openings, furniture, roof. A building that stands on the map changes there too."""
        return plan_draw(mod_id, steps, id, name, w, h, level)

    @mcp.tool(name="editor_plan_open")
    def _open(mod_id: str, x: int | None = None, y: int | None = None, basement: str = "", name: str = "") -> dict:
        """Take a ready building into the project to change it: the game's house on x,y or a basement/bunker by its catalog name
        (with x,y: the one the project has there). A house comes together with the basement the project has under it."""
        got = plan_api.plan_from(x, y, basement, mod_id)
        p = got["plan"]
        p["name"] = name or p["name"]
        r = describe(mod_id, plan_api.plan_save(mod_id, p, got.get("id"))["result"]["plan"]["id"])
        return {**r, **({"note": got["note"]} if got.get("note") else {})}

    @mcp.tool(name="editor_plan_import")
    def _import(mod_id: str, path: str, under: bool = False) -> dict:
        """Take a building from a file into the project: the editor's own .pzbuilding.json, BuildingEd .tbx, TileZed .tmx or a .pzby basement.
        under = every floor of it is below the ground. A name without a folder is looked for in the person's library (editor_plan_library)."""
        f = Path(path) if Path(path).name != path else exchange.LIBRARY / path
        if not f.is_file():
            raise ValueError(f"no file {f}")
        plan, notes = exchange.read(f.name, f.read_bytes(), under)
        return {**describe(mod_id, plan_api.plan_save(mod_id, plan)["result"]["plan"]["id"]), "not_taken_over": notes}

    @mcp.tool(name="editor_plan_export")
    def _export(mod_id: str, id: str, kind: str = "own") -> dict:
        """Write a building of the project to a new file: own (keeps everything), tbx (BuildingEd), tmx (TileZed), pzby (a basement of the game),
        library (the person's library, for any project)."""
        plan = plan_api.plan_get(mod_id, id)["plan"]
        return exchange.library_add(plan) if kind == "library" else exchange.write(plan, kind)

    @mcp.tool(name="editor_plan_library")
    def _library(search: str = "") -> dict:
        """The person's library of buildings: files with names, sizes, floors and rooms."""
        return plan_api.plan_library(search)

    @mcp.tool(name="editor_plan_describe")
    def _describe(mod_id: str, id: str, things: bool = False, z: int | None = None) -> dict:
        """A building of the project: rooms (numbers, rectangles), doors, stairs, what the check says; things = also the furniture list."""
        return describe(mod_id, id, things, z)

    @mcp.tool(name="editor_plan_ready")
    def _ready() -> dict:
        """What the editor draws by itself: purposes, shapes, styles, layouts of blocks of flats, ready buildings, parts."""
        return plan_api.plan_ready()

    @mcp.tool(name="editor_plan_make")
    def _make(mod_id: str, how: str = "design", options: dict | None = None, name: str = "") -> dict:
        """Draw a furnished building and keep it in the project (then editor_plan_put puts it on the map). how and options:
        design {kind, w, h, floors, basements, shape, style, seed}; flats {entrances, floors, flats, layout, style, seed, basement}; ready {id, seed}."""
        got = plan_api.plan_make(how, **(options or {}))
        if name:
            got["plan"]["name"] = name
        r = plan_api.plan_save(mod_id, got["plan"])
        return {"id": r["id"], "check": got["check"], "w": got["plan"]["w"], "h": got["plan"]["h"], "levels": sorted(map(int, got["plan"]["levels"]))}

    @mcp.tool(name="editor_plan_attach")
    def _attach(mod_id: str, id: str, part: str, x: int, y: int, z: int = 0, turns: int = 0, flip: bool = False) -> dict:
        """Put a ready part (editor_plan_ready: parts) to a building of the project, its north-west corner on x,y of the sheet."""
        got = plan_api.plan_attach(plan_api.plan_get(mod_id, id)["plan"], x, y, z, part, None, turns, flip)
        plan_api.plan_save(mod_id, got["plan"], id)
        return {"id": id, "check": got["check"], "w": got["plan"]["w"], "h": got["plan"]["h"]}

    @mcp.tool(name="editor_plan_picture")
    def _picture(mod_id: str, id: str, z: int = 0, roof: bool = False, walls: str = "near", scale: float = 0.4):
        """A building of the project as the game shows it: floor z or whole with its roof. walls: all, near (without the near outer ones), low or none."""
        r = plan_api.plan_picture(plan_api.plan_get(mod_id, id)["plan"], z, roof=roof, walls=walls, scale=scale, mod_id=mod_id, id=id)
        f = RUNS_DIR / "_worlded-editor" / f"plan-{mod_id}-{id}.jpg"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(base64.b64decode(r["jpg"]))
        return [McpImage(path=str(f)), json.dumps({"file": str(f), "size": r["size"], "missing_tiles": r["missing"]}, ensure_ascii=False)]

    @mcp.tool(name="editor_plan_put")
    def _put(mod_id: str, id: str, x: int | None = None, y: int | None = None, only_check: bool = False) -> dict:
        """Put a house of the project on the map, its north-west corner on x,y (a basement: editor_place with its "basement" name).
        Without x,y a changed house of the game takes the place of the old one."""
        from . import editor_api
        if x is None or y is None:
            return plan_api.plan_replace(mod_id, id)["result"]
        if only_check:
            return editor_api.house_move_check(0, 0, x, y, mod_id, source={"plan": id})
        return editor_api.house_move(mod_id, 0, 0, x, y, source={"plan": id})["result"]

    @mcp.tool(name="editor_plan_remove")
    def _remove(mod_id: str, id: str) -> dict:
        """Take a building out of the project (first off the map)."""
        return plan_api.plan_remove(mod_id, id)["result"]
