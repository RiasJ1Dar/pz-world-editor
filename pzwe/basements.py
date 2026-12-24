"""Basement / bunker mods for Build 42 (Basements API v1), without touching map cells.

How the game does it (zombie.basements.Basements, media/lua/shared/ProceduralBasements):
- On OnLoadMapZones every handler may call Basements.getAPIv1():
  addBasementDefinitions(mapID, {name = {width, height, stairx, stairy, stairDir}}),
  addAccessDefinitions(mapID, {...}) and addSpawnLocations(mapID, {{x, y, z, stairDir, choices, access}}).
  The vanilla per-map files media/maps/<map>/basements.lua are run by the same event, so a
  mod adds its own handler and never replaces that file.
- A definition's building is read from media/binmap/<name>.pzby (access pieces from
  media/basement_access/<name>.pzby); a mod can ship its own .pzby files there.
- x,y of a spawn location is the world square of the top of the stairs; the basement is put at
  (x - stairx, y - stairy) and z - levels. stairDir must match the definition, the square must be
  in a cell of that map, and it must not overlap another basement.
- Placements are computed once, when a world is created, and stored in the save
  (map_basements.bin). Existing saves do not get new basements.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from .backup import backup_files
from .config import BACKUP_DIR_NAME, EDITOR_ROOT, GAME_DIR, GAME_MAPS, check_writable

VANILLA_LUA = GAME_MAPS / "Muldraugh, KY" / "basements.lua"
_DEF_RE = re.compile(r'^\s*(--)?\s*([A-Za-z0-9_]+)\s*=\s*\{\s*width\s*=\s*(\d+),\s*height\s*=\s*(\d+),'
                     r'\s*stairx\s*=\s*(\d+),\s*stairy\s*=\s*(\d+),\s*stairDir\s*=\s*"(\w*)"\s*\}', re.M)
_ID_RE = re.compile(r"^[A-Za-z0-9_\-]+$")


def pzby_levels(path) -> int | None:
    """Number of levels in a .pzby (header: PZBY, version, tile names, width, height, levels)."""
    import struct
    try:
        b = Path(path).read_bytes()
    except OSError:
        return None
    if b[:4] != b"PZBY":
        return None
    o = 8
    n = struct.unpack_from("<i", b, o)[0]; o += 4
    for _ in range(n):
        o = b.index(b"\n", o) + 1
    return struct.unpack_from("<i", b, o + 8)[0]


OWN: dict[str, dict] = {}  # bunkers drawn in the open project (plans.use): name -> definition with its .pzby


def pzby_file(name: str, d: dict | None = None) -> Path:
    return Path((d or OWN.get(name) or {}).get("pzby") or GAME_DIR / "media" / "binmap" / f"{name}.pzby")


def _parse_vanilla() -> dict:
    text = VANILLA_LUA.read_text(encoding="utf-8", errors="replace")
    access_start = text.find("procedural_basement_access")
    spawn_start = text.find("procedural_basement_spawn_locations")
    out = {"basements": {}, "access": {}}
    for m in _DEF_RE.finditer(text):
        kind = "access" if m.start() > access_start > 0 else "basements"
        if kind == "basements" and spawn_start > 0 and m.start() > spawn_start and m.start() < access_start:
            continue
        out[kind][m.group(2)] = {"width": int(m.group(3)), "height": int(m.group(4)), "stairx": int(m.group(5)),
                                 "stairy": int(m.group(6)), "stairDir": m.group(7),
                                 "registered_by_game": m.group(1) is None}
    out["basements"].update(OWN)
    for name, fix in STAIR_FIXES.items():
        if name in out["basements"]:
            out["basements"][name].update(fix, stair_fixed=True)
    return out


# Commented-out vanilla definitions whose stairs are not where the .pzby has them (checked against the
# .tbx/.pzby: rooms and stair tiles). Without the fix the entrance lands beside the stairs.
STAIR_FIXES = {
    # stairs (W, 2 wide) are at x=22, y=59..60 in the .pzby, not y=57: the 17.12.2026 game test found
    # grass at the spawn point and no stairs under it
    "lot_basement_government_06_secret": {"stairy": 59},
}


def catalog(pattern: str = "", limit: int = 400) -> dict:
    """Vanilla basements and access pieces: size, stairs, whether the game registers them itself,
    the .pzby in the game and the editable .tbx source in the editor (pzby_tbx)."""
    v = _parse_vanilla()
    rx = re.compile(pattern, re.I) if pattern else None
    res = {}
    for kind, folder, src in (("basements", "binmap", "binmap"), ("access", "basement_access", "basement_access")):
        items = []
        for name, d in sorted(v[kind].items()):
            if rx and not rx.search(name):
                continue
            tbx = EDITOR_ROOT / "pzby_tbx" / src / f"{name}.tbx"
            f = pzby_file(name, d) if kind == "basements" else GAME_DIR / "media" / folder / f"{name}.pzby"
            items.append({"name": name, **d, "levels": pzby_levels(f), "pzby": f.exists(), "own": name in OWN,
                          "source_tbx": str(tbx) if tbx.exists() else None})
        res[kind] = items[:limit]
    res["note"] = ("registered_by_game=false: the game ships the .pzby but places it only as a lot in WorldEd; "
                   "basement_mod_write adds its definition for you.")
    return res


def _lua_table(d: dict) -> str:
    return (f'{{ width={d["width"]}, height={d["height"]}, stairx={d["stairx"]}, '
            f'stairy={d["stairy"]}, stairDir="{d["stairDir"]}" }}')


def write_mod(out_dir: str, mod_id: str, placements: list[dict], name: str | None = None,
              custom: dict | None = None, map_id: str = "Muldraugh, KY", overwrite: bool = False,
              lift: bool = True, more_lifts: list[dict] | tuple = ()) -> dict:
    """Write a B42 mod that places basements.
    lift: also add the bunker lift (right-click near the stairs or inside: ride to the surface or a floor
      with rooms, taking the items lying on the floor around you) for basements with floors below -1.

    placements: [{x, y, z=0, stairDir: "N"|"W", basement: name or [names], access: optional name}]
      x,y = world square of the top of the stairs.
    custom: {name: {pzby: path, width, height, stairx, stairy, stairDir}} for your own basements
      (export the .pzby from BuildingEd / TileZed).
    """
    if not _ID_RE.match(mod_id):
        raise ValueError("mod_id: letters, digits, _ and - only")
    if not placements:
        raise ValueError("give at least one placement")
    vanilla = _parse_vanilla()
    names = {n for p in placements for n in (p["basement"] if isinstance(p["basement"], list) else [p["basement"]])}
    custom = {**{n: d for n, d in OWN.items() if n in names}, **(custom or {})}
    root = check_writable(Path(out_dir) / mod_id)
    v42 = root / "42"
    lua = v42 / "media" / "lua" / "shared" / mod_id / "Basements.lua"
    if root.exists() and not overwrite:
        raise FileExistsError(f"{root} exists; pass overwrite=true to rewrite its files (backed up first)")

    defs: dict[str, dict] = {}
    access_defs: dict[str, dict] = {}
    report = []
    warnings = []
    for i, p in enumerate(placements):
        x, y, z = int(p["x"]), int(p["y"]), int(p.get("z", 0))
        names = p["basement"] if isinstance(p["basement"], list) else [p["basement"]]
        stair = p.get("stairDir", "")
        foot = []
        for n in names:
            d = custom.get(n) or vanilla["basements"].get(n)
            if d is None:
                raise ValueError(f"unknown basement {n!r}: not in the game's list and not in custom")
            if n in custom:
                defs[n] = d
            elif not d["registered_by_game"]:
                defs[n] = d
            if (d["stairDir"] == "N") != (stair == "N"):
                warnings.append(f"placement {i}: stairDir {stair!r} does not match {n} ({d['stairDir']!r}); "
                                f"the game will skip it")
            src = EDITOR_ROOT / "pzby_tbx" / "binmap" / f"{n}.tbx"
            if src.exists() and 'InternalName="emptyoutside"' in src.read_text(encoding="utf-8", errors="replace"):
                note = (f"{n} has an 'emptyoutside' room: with -debug the game logs 'roomDef missing from "
                        f"IsoMetaCell.RoomList' (checkBuildingAndRoomIDs); harmless, the basement works")
                if note not in warnings:
                    warnings.append(note)
            lv = pzby_levels(d.get("pzby") or GAME_DIR / "media" / "binmap" / f"{n}.pzby")
            foot.append({"basement": n, "x": x - d["stairx"], "y": y - d["stairy"], "w": d["width"],
                         "h": d["height"], "levels": lv,
                         "z_range": [z - lv, z - 1] if lv else None})
        cx, cy = x // 256, y // 256
        if not (GAME_MAPS / map_id / f"{cx}_{cy}.lotheader").exists() and map_id == "Muldraugh, KY":
            warnings.append(f"placement {i}: cell {cx},{cy} is not a cell of {map_id}; the game will skip it")
        acc = p.get("access")
        if acc:
            if acc in custom:
                access_defs[acc] = custom[acc]
            elif acc not in vanilla["access"]:
                raise ValueError(f"unknown access piece {acc!r} (see basements_catalog)")
            elif not vanilla["access"][acc]["registered_by_game"]:
                access_defs[acc] = vanilla["access"][acc]
        report.append({"x": x, "y": y, "z": z, "stairDir": stair, "choices": names, "access": acc,
                       "footprints": foot})

    files = []
    stamp = None
    if root.exists():
        # only the files this writes: not older backups (they nested into each other) and not the map cells of
        # moved houses (house_copy.rebuild_cell backs those up itself)
        maps = v42 / "media" / "maps"
        existing = [f for f in root.rglob("*") if f.is_file() and BACKUP_DIR_NAME not in f.parts
                    and maps not in f.parents]
        stamp = backup_files(existing)["stamp"] if existing else None
    for sub in (root / "common", lua.parent, v42 / "media" / "binmap"):
        sub.mkdir(parents=True, exist_ok=True)
    info = v42 / "mod.info"
    info.write_text(f"name={name or mod_id}\nid={mod_id}\ndescription=Adds basements with the Basements API "
                    f"(new saves only).\nversionMin=42.0\nmodversion=0.1.0\n", encoding="utf-8")
    files.append(str(info))
    for n, d in {**custom}.items():
        src = d.get("pzby")
        if src:
            folder = "basement_access" if n in access_defs else "binmap"
            dst = v42 / "media" / folder / f"{n}.pzby"
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            files.append(str(dst))

    lines = [f"-- {mod_id}: basements placed with the Basements API (Build 42).",
             "-- Generated by the worlded MCP bridge. Placements are fixed when a world is created:",
             "-- existing saves do not change.", "",
             "local MAP = " + _lua_str(map_id), ""]
    if defs:
        lines.append("local definitions = {")
        lines += [f"    {n} = {_lua_table(d)}," for n, d in sorted(defs.items())]
        lines += ["}", ""]
    if access_defs:
        lines.append("local accessDefinitions = {")
        lines += [f"    {n} = {_lua_table(d)}," for n, d in sorted(access_defs.items())]
        lines += ["}", ""]
    # a spawn on a cell this mod's own map overrides (a moved house) must be added under that map:
    # the game places a spawn only when its cell comes from the map it was added for
    own_maps = [d for d in sorted((root / "42" / "media" / "maps").glob("*")) if (d / "map.info").exists()]

    def spawn_map(r):
        for d in own_maps:
            if (d / f"{r['x'] // 256}_{r['y'] // 256}.lotheader").exists():
                return d.name
        return map_id
    maps = sorted({spawn_map(r) for r in report}) or [map_id]
    extra = [m for m in maps if m != map_id]
    # ...and the game looks the basement up in the definitions of that map only: a mod map has none of the
    # game's own, so every basement its spawns use is defined for it, the game's own ones too
    own_defs = {n: custom.get(n) or vanilla["basements"][n]
                for r in report if spawn_map(r) != map_id for n in r["choices"]}
    if extra:
        lines.append("local ownDefinitions = {  -- for this mod's own map: it has none of the game's")
        lines += [f"    {n} = {_lua_table(d)}," for n, d in sorted(own_defs.items())]
        lines += ["}", ""]
    if extra:
        lines.insert(lines.index("local MAP = " + _lua_str(map_id)) + 1,
                     "local OWN_MAPS = { " + ", ".join(_lua_str(m) for m in extra) + " }  -- this mod's own map cells")
    lines.append("local spawnLocations = {")
    for r in report:
        if spawn_map(r) != map_id:
            continue
        parts = [f"x={r['x']}", f"y={r['y']}"]
        if r["z"]:
            parts.append(f"z={r['z']}")
        parts.append(f'stairDir="{r["stairDir"]}"')
        parts.append("choices={" + ", ".join(_lua_str(c) for c in r["choices"]) + "}")
        if r["access"]:
            parts.append(f'access={_lua_str(r["access"])}')
        lines.append("    { " + ", ".join(parts) + " },")
    lines += ["}", ""]
    if extra:
        lines.append("local ownSpawnLocations = {")
        for m in extra:
          lines.append(f"    [{_lua_str(m)}] = {{")
          for r in report:
            if spawn_map(r) != m:
                continue
            parts = [f"x={r['x']}", f"y={r['y']}"] + ([f"z={r['z']}"] if r["z"] else []) + [f'stairDir="{r["stairDir"]}"']
            parts.append("choices={" + ", ".join(_lua_str(c) for c in r["choices"]) + "}")
            if r["access"]:
                parts.append(f'access={_lua_str(r["access"])}')
            lines.append("        { " + ", ".join(parts) + " },")
          lines.append("    },")
        lines += ["}", ""]
    lines += ["local function addBasements()",
              "    local api = Basements.getAPIv1()"]
    if defs:
        lines.append("    api:addBasementDefinitions(MAP, definitions)")
    if access_defs:
        lines.append("    api:addAccessDefinitions(MAP, accessDefinitions)")
    lines.append("    api:addSpawnLocations(MAP, spawnLocations)")
    if extra:
        lines += ["    for _, m in ipairs(OWN_MAPS) do",
                  "        api:addBasementDefinitions(m, ownDefinitions)"]
        if access_defs:
            lines.append("        api:addAccessDefinitions(m, accessDefinitions)")
        lines += ["        api:addSpawnLocations(m, ownSpawnLocations[m])",
                  "    end"]
    lines += ["end", "",
              "Events.OnLoadMapZones.Add(addBasements)", ""]
    lua.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    files.append(str(lua))
    # the lift used to live inside each mod (single player, then shared/server parts): now it is the Bunker Lift
    # mod, so those old copies go (backed up above); the same list as PZ Server Studio's BasementLifts.AllPaths
    for rel in (("client", "BunkerLift.lua"), ("shared", "BunkerLiftCore.lua"), ("server", "BunkerLiftServer.lua")):
        if mod_id != LIFT_MOD_ID:  # these are the Bunker Lift mod's own files
            (v42 / "media" / "lua" / rel[0] / mod_id / rel[1]).unlink(missing_ok=True)
    lf = v42 / "media" / "lua" / "shared" / mod_id / "BunkerLiftData.lua"
    if not lift:
        lf.unlink(missing_ok=True)
    else:
        lifts = [l for l in (lift_data(r, custom.get(r["choices"][0]) or vanilla["basements"].get(r["choices"][0]))
                             for r in report if len(r["choices"]) == 1) if l] + list(more_lifts)
        if write_lifts(root, mod_id, lifts):
            files.append(str(lf))
            warnings.append(f"bunker lift: {len(lifts)} stop list(s) written; the lift works only with the Bunker Lift "
                            f"mod (id {LIFT_MOD_ID}) enabled as well")
    return {"mod": str(root), "files": files, "placements": report, "definitions_added": sorted(defs),
            "access_added": sorted(access_defs), "warnings": warnings, "backup_stamp": stamp,
            "next": ["render_world_area around each footprint (levels [0]) to see what is above",
                     "game_preview(x, y, z=-1, mods=[mod]) to check it in a new world"]}


def write_lifts(root: Path, mod_id: str, lifts: list[dict]) -> str | None:
    f = root / "42" / "media" / "lua" / "shared" / mod_id / "BunkerLiftData.lua"
    if not lifts:
        f.unlink(missing_ok=True)
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(lift_lua(lifts, mod_id), encoding="utf-8", newline="\n")
    return str(f)


def lift_data(r: dict, d: dict | None) -> dict | None:
    """Where the bunker lift stops for one placement: the surface by the stairs and, on every level with
    rooms (not just the stair shaft), the room square nearest the stairs. None for one-level basements."""
    if not d:
        return None
    name = r["choices"][0]
    h = d.get("header") or pzby_header(d.get("pzby") or GAME_DIR / "media" / "binmap" / f"{name}.pzby")
    if not h or h["levels"] < 2:
        return None
    x, y, z0 = r["x"], r["y"], r["z"]
    ox, oy, zb = x - d["stairx"], y - d["stairy"], z0 - h["levels"]
    per_level: dict[int, list] = {}
    for room in h["rooms"]:
        if room["name"] == "emptyoutside":  # the concrete ceiling slab, not a room
            continue
        per_level.setdefault(room["level"], []).append(room)
    area = {lv: sum(w * hh for rm in rs for (_, _, w, hh) in rm["rects"]) for lv, rs in per_level.items()}
    big = max(area.values(), default=0)
    floors = []
    for lv in sorted(per_level, reverse=True):
        if area[lv] < max(12, big // 5):
            continue  # stair shaft only
        best = None
        for rm in per_level[lv]:
            pen = 0 if rm["name"] != "elevator" else 1000
            for (rx, ry, w, hh) in rm["rects"]:
                cx = min(max(d["stairx"], rx), rx + w - 1)
                cy = min(max(d["stairy"], ry), ry + hh - 1)
                dist = abs(cx - d["stairx"]) + abs(cy - d["stairy"]) + pen
                if best is None or dist < best[0]:
                    best = (dist, cx, cy)
        if best:
            floors.append({"z": zb + lv, "x": ox + best[1], "y": oy + best[2]})
    if len(floors) < 1 or (len(floors) == 1 and h["levels"] < 3):
        return None
    sx, sy = (x - 1, y) if d["stairDir"] == "W" else (x, y - 1)
    return {"name": name, "x1": ox, "y1": oy, "x2": ox + d["width"], "y2": oy + d["height"], "zmin": zb, "zmax": z0,
            "surface": {"x": sx, "y": sy, "z": z0}, "floors": floors}


# The lift itself is the separate, optional Bunker Lift mod (id BunkerLift, <work>\mods\BunkerLift),
# the same one PZ Server Studio uses: it works in single player and multiplayer. A basement mod only lists
# its stops in 42/media/lua/shared/<mod id>/BunkerLiftData.lua (format in that mod's README).
LIFT_MOD_ID = "BunkerLift"
LIFT_WORKSHOP_ID = "3857720053"  # Steam Workshop item of the Bunker Lift mod


def with_lift_mod(mods: list[str]) -> list[str]:
    """The mod folders plus the Bunker Lift mod when one of them lists lift stops (BunkerLiftData.lua) and the
    lift mod is not among them: a test world then has a working lift."""
    mods = [str(m) for m in mods]
    if any(Path(m).name == LIFT_MOD_ID for m in mods):
        return mods
    if not any(next(Path(m).glob("42/media/lua/shared/*/BunkerLiftData.lua"), None) for m in mods):
        return mods
    from .config import ZOMBOID_ROOT
    for d in (ZOMBOID_ROOT / "mods" / LIFT_MOD_ID / "Contents" / "mods" / LIFT_MOD_ID, ZOMBOID_ROOT / "mods" / LIFT_MOD_ID):
        if (d / "42" / "mod.info").exists():
            return mods + [str(d)]
    return mods


def lift_lua(lifts: list[dict], mod_id: str) -> str:
    def tbl(v):
        if isinstance(v, dict):
            return "{ " + ", ".join(f"{k} = {tbl(x)}" for k, x in v.items()) + " }"
        if isinstance(v, list):
            return "{ " + ", ".join(tbl(x) for x in v) + " }"
        return _lua_str(v) if isinstance(v, str) else str(v)
    head = [f"-- {mod_id}: bunker lift stops (generated by the worlded MCP bridge). The lift itself is the Bunker Lift "
            f"mod ({LIFT_MOD_ID}).",
            "BunkerLift = BunkerLift or { lifts = {} }",
            "BunkerLift.added = BunkerLift.added or {}  -- the game may run this file twice; add each lift once"]
    for i, l in enumerate(lifts):
        key = f"{mod_id}:{i}"
        head.append(f'if not BunkerLift.added["{key}"] then BunkerLift.added["{key}"] = true; '
                    f"table.insert(BunkerLift.lifts, {tbl({'key': key, **l})}) end")
    return "\n".join(head) + "\n"


def _lua_str(s: str) -> str:
    """A Lua string. The game's Lua reader keeps one byte of every letter, so letters outside ASCII are written as
    their UTF-8 bytes (\\208\\162): those it reads back whole."""
    s = str(s).replace("\\", "\\\\").replace('"', '\\"')
    return '"' + "".join(c if " " <= c <= "~" else "".join(f"\\{b:03d}" for b in c.encode("utf-8")) for c in s) + '"'


def register(mcp) -> None:
    @mcp.tool(name="basements_catalog")
    def _catalog(pattern: str = "", limit: int = 400) -> dict:
        """The game's basements and stair-access pieces (e.g. pattern 'bunker'): size, stair position and
        direction, whether the game places it on its own, and the editable .tbx source for BuildingEd."""
        return catalog(pattern, limit)

    @mcp.tool(name="basement_mod_write")
    def _write(out_dir: str, mod_id: str, placements: list[dict], name: str | None = None,
               custom: dict | None = None, map_id: str = "Muldraugh, KY", overwrite: bool = False) -> dict:
        """Write a Build 42 mod that adds basements/bunkers through the Basements API (no map cells changed).
        placements: [{x, y, z, stairDir, basement, access}], x,y = world square of the top of the stairs.
        custom: own basements {name: {pzby, width, height, stairx, stairy, stairDir}}.
        out_dir must be writable (e.g. <work>\\mods). Works only for new saves."""
        return write_mod(out_dir, mod_id, placements, name, custom, map_id, overwrite)


def pzby_header(path) -> dict | None:
    """Header of a .pzby, read like the game does: PZBY, version, tile names (lines), width and height in
    8x8 chunks, levels, then rooms (name line, level 0..levels-1 counted from the bottom, rects, objects)
    and buildings. A room on file level L ends up at z = L - levels relative to the top of the stairs."""
    import struct
    try:
        b = Path(path).read_bytes()
    except OSError:
        return None
    if b[:4] != b"PZBY":
        return None
    o = 4

    def i32():
        nonlocal o
        v = struct.unpack_from("<i", b, o)[0]
        o += 4
        return v

    def line():
        nonlocal o
        e = b.index(b"\n", o)
        s = b[o:e].decode("utf-8", "replace").strip()
        o = e + 1
        return s

    version = i32()
    tiles = [line() for _ in range(i32())]
    w, h, levels = i32(), i32(), i32()
    rooms = []
    for _ in range(i32()):
        name = line()
        level = i32()
        rects = [(i32(), i32(), i32(), i32()) for _ in range(i32())]
        nobj = i32()
        o += nobj * 12
        rooms.append({"name": name, "level": level, "z": level - levels, "rects": rects})
    buildings = [[i32() for _ in range(i32())] for _ in range(i32())]
    return {"version": version, "tiles": len(tiles), "width_chunks": w, "height_chunks": h, "levels": levels,
            "rooms": rooms, "buildings": buildings}
