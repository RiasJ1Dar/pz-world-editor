"""What a world mod can carry besides basements and map edits: supply stashes, cars, zombie-free zones and the
start point of a new game.

All of it is one generated Lua file in the mod, 42/media/lua/shared/<mod id>/WorldEdExtras.lua. A stash or a car
is made once per save, the first time its square is loaded (a crate, carpentry_01_16, as the game's own debug
scenario does; a car with addVehicleDebug and its key in the glove box). Zones remove the zombies that walk in.
The start point moves the player on a new game, single player only: a server sets its own spawn points
(PZ Server Studio). Project fields: stashes [{x, y, z, kits}], vehicles [{x, y, z, script, dir}],
safe_zones [{x, y, r}], spawn {x, y, z}.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from . import basements, zones
from .config import EDITOR_ROOT, GAME_DIR

LUA_NAME = "WorldEdExtras.lua"
SPAWNS_FILE = "worlded-spawns.json"  # 42/<this>: where a player can appear in each basement (for a server's spawn points)

# (full type, count[, "petrol"]): every type checked against media/scripts of 42.23
KITS = {
    "food": {"uk": "Їжа", "en": "Food", "items": [
        ("Base.TinnedBeans", 6), ("Base.TinnedSoup", 6), ("Base.CannedCorn", 4), ("Base.CannedChili", 4),
        ("Base.CannedPeas", 4), ("Base.Crisps", 4), ("Base.TinOpener", 1)]},
    "water": {"uk": "Вода", "en": "Water", "items": [
        ("Base.WaterRationCan_Box", 2), ("Base.WaterRationCan", 6), ("Base.WaterPurificationTablets", 2)]},
    "medical": {"uk": "Ліки", "en": "Medicine", "items": [
        ("Base.Bandage", 10), ("Base.Disinfectant", 2), ("Base.Pills", 2), ("Base.Antibiotics", 2),
        ("Base.Splint", 2), ("Base.SutureNeedle", 4)]},
    "weapons": {"uk": "Зброя", "en": "Weapons", "items": [
        ("Base.Axe", 1), ("Base.BaseballBat", 1), ("Base.Machete", 1), ("Base.Shotgun", 1),
        ("Base.ShotgunShellsBox", 3), ("Base.Pistol", 1), ("Base.Bullets9mmBox", 3)]},
    "tools": {"uk": "Інструменти", "en": "Tools", "items": [
        ("Base.Hammer", 1), ("Base.NailsBox", 3), ("Base.Saw", 1), ("Base.Screwdriver", 1), ("Base.Shovel", 1),
        ("Base.Sledgehammer", 1), ("Base.DuctTape", 2), ("Base.Woodglue", 2), ("Base.Rope", 2), ("Base.Sheet", 4)]},
    "light": {"uk": "Світло й вогонь", "en": "Light and fire", "items": [
        ("Base.Torch", 2), ("Base.Battery", 6), ("Base.Matches", 2), ("Base.Lighter", 1)]},
    "bags": {"uk": "Рюкзаки", "en": "Bags", "items": [("Base.Bag_ALICEpack", 1), ("Base.Bag_BigHikingBag", 1)]},
    "generator": {"uk": "Генератор і бензин", "en": "Generator and petrol", "floor": True, "items": [
        ("Base.Generator", 1), ("Base.PetrolCan", 2, "petrol")]},
}
DEFAULT_KITS = ["food", "water", "medical", "weapons", "tools", "light"]

VEHICLES = [  # vanilla scripts of 42.23
    ("Base.SmallCar", "Мала легковичка", "Small car"), ("Base.CarNormal", "Легковик", "Sedan"),
    ("Base.CarStationWagon", "Універсал", "Station wagon"), ("Base.ModernCar", "Сучасне авто", "Modern car"),
    ("Base.CarLuxury", "Розкішне авто", "Luxury car"), ("Base.SportsCar", "Спорткар", "Sports car"),
    ("Base.SUV", "Позашляховик SUV", "SUV"), ("Base.OffRoad", "Позашляховик", "Off-road"),
    ("Base.PickUpTruck", "Пікап", "Pickup truck"), ("Base.PickUpVan", "Фургон-пікап", "Pickup van"),
    ("Base.Van", "Фургон", "Van"), ("Base.StepVan", "Вантажний фургон", "Step van"),
]
DIRS = ("N", "E", "S", "W")
ZONE_R = (5, 100)


def catalog() -> dict:
    """For the window: stash kits and cars to choose from."""
    return {"kits": [{"id": k, "uk": v["uk"], "en": v["en"], "items": [list(i[:2]) for i in v["items"]]}
                     for k, v in KITS.items()],
            "default_kits": DEFAULT_KITS,
            "vehicles": [{"script": s, "uk": uk, "en": en} for s, uk, en in VEHICLES],
            "dirs": list(DIRS), "zone_r": list(ZONE_R)}


def has_any(p: dict) -> bool:
    return bool(p.get("stashes") or p.get("vehicles") or p.get("safe_zones") or p.get("spawn"))


# ------------------------------------------------------------------ editing the project

def _xyz(x, y, z=0) -> dict:
    x, y, z = int(x), int(y), int(z)
    if not (0 <= x < zones.EDGE and 0 <= y < zones.EDGE and -32 <= z <= 31):
        raise ValueError(f"координати поза картою: {x},{y},{z}")
    return {"x": x, "y": y, "z": z}


def add(p: dict, kind: str, x: int, y: int, z: int = 0, kits: list[str] | None = None, script: str | None = None,
        dir: str = "S", r: int = 20) -> dict:
    """Add one extra to the project dict (in place). kind: stash | vehicle | zone | spawn (spawn replaces)."""
    at = _xyz(x, y, z)
    if kind == "stash":
        kits = [k for k in (kits or DEFAULT_KITS) if k in KITS]
        if not kits:
            raise ValueError("виберіть хоч один набір для схованки")
        p.setdefault("stashes", []).append({**at, "kits": kits})
    elif kind == "vehicle":
        script = script or VEHICLES[0][0]
        if script not in {v[0] for v in VEHICLES}:
            raise ValueError(f"невідома машина {script}")
        if dir not in DIRS:
            raise ValueError("напрям: N, E, S або W")
        if at["z"] != 0:
            raise ValueError("машину можна поставити лише на землю (рівень 0)")
        p.setdefault("vehicles", []).append({**at, "script": script, "dir": dir})
    elif kind == "zone":
        r = int(r)
        if not ZONE_R[0] <= r <= ZONE_R[1]:
            raise ValueError(f"радіус зони від {ZONE_R[0]} до {ZONE_R[1]} клітинок")
        p.setdefault("safe_zones", []).append({"x": at["x"], "y": at["y"], "r": r})
    elif kind == "spawn":
        p["spawn"] = at
    else:
        raise ValueError(f"невідомий вид: {kind}")
    return p


def remove(p: dict, kind: str, index: int = 0) -> dict:
    key = {"stash": "stashes", "vehicle": "vehicles", "zone": "safe_zones"}.get(kind)
    if kind == "spawn":
        p.pop("spawn", None)
    elif key:
        p.get(key, []).pop(int(index))
        if not p[key]:
            p.pop(key)
    else:
        raise ValueError(f"невідомий вид: {kind}")
    return p


def bunker_rooms(name: str, x: int, y: int, z: int = 0, d: dict | None = None) -> list[dict]:
    """Rooms of a placed basement in world squares: [{name, z, rects: [[x, y, w, h]], area}], top level first."""
    d = d or basements._parse_vanilla()["basements"].get(name)  # d: a mod's own definition of it
    if not d:
        return []
    h = basements.pzby_header(d.get("pzby") or GAME_DIR / "media" / "binmap" / f"{name}.pzby")
    if not h:
        return []
    ox, oy, zb = x - d["stairx"], y - d["stairy"], z - h["levels"]
    out = []
    for room in h["rooms"]:
        if room["name"] == "emptyoutside":
            continue
        rects = [[ox + a, oy + b, w, hh] for (a, b, w, hh) in room["rects"]]
        out.append({"name": room["name"], "z": zb + room["level"], "level": room["level"], "rects": rects,
                    "area": sum(w * hh for (_, _, w, hh) in rects), "origin": (ox, oy)})
    return sorted(out, key=lambda r: (-r["z"], -r["area"]))


def main_room(rooms: list[dict]) -> dict:
    """The biggest room of the first real level from the top (a level that is only a stairwell or a lift shaft is skipped)."""
    levels: dict[int, list] = {}
    for r in rooms:
        levels.setdefault(r["z"], []).append(r)
    big = max(sum(r["area"] for r in rs) for rs in levels.values())
    lv = next(z for z in sorted(levels, reverse=True)
              if sum(r["area"] for r in levels[z]) >= min(big, max(12, big // 5)))
    return max(levels[lv], key=lambda r: r["area"])


# tiles a player can stand on: floors, blends, dirt and grime decals, rugs, the ceiling of the level below.
# In these .tbx files the layers are only slots for the tiles of a square, so the tile's name decides, not the layer.
_WALKABLE = ("floors_", "blends_", "overlay_", "ceilings_", "rugs_", "d_", "f_wallvines", "brokenglass",
             "street_trafficlines", "papernotices")


def free_squares(name: str) -> dict[int, frozenset] | None:
    own = basements.OWN.get(name)
    return _free_own(own["pzby"]) if own else _free_game(name)


@lru_cache(maxsize=16)
def _free_own(path: str) -> dict[int, frozenset]:
    """free_squares of a basement drawn in the editor."""
    from . import pzby, tileprops
    r, out = pzby.read(path), {}
    for n, level, rects, _ in r["rooms"]:
        for a, b, w, h in rects:
            for q in ((x, y) for x in range(a, a + w) for y in range(b, b + h)):
                ts = r["squares"].get((*q, level), [])
                if ts and tileprops.is_floor(ts[0]) and all(t.startswith(_WALKABLE) for t in ts[1:]):
                    out.setdefault(level, set()).add(q)
    return {z: frozenset(s) for z, s in out.items()}


@lru_cache(maxsize=64)
def _free_game(name: str) -> dict[int, frozenset] | None:
    """Per basement level, the room squares with nothing on them but floor (no wall, door, stairs or furniture),
    in the basement's own coordinates; from its source .tbx (whose floors match the game's levels). None without one."""
    tbx = EDITOR_ROOT / "pzby_tbx" / "binmap" / f"{name}.tbx"
    if not tbx.exists():
        return None
    from . import xmlio
    r = xmlio.load(tbx).getroot()
    w, h = int(r.get("width")), int(r.get("height"))
    ut = r.find("user_tiles")
    names = [t.get("tile") or "" for t in (ut.findall("tile") if ut is not None else [])]
    cells = lambda el: [v.strip() for v in (el.text or "").replace("\n", "").split(",") if v.strip()] \
        if el is not None else []
    out = {}
    for i, f in enumerate(r.findall("floor")):
        rooms = cells(f.find("rooms"))
        if len(rooms) != w * h:
            return None  # a layout this reader does not know: better no answer than a wrong one
        room = {(k % w, k // w) for k, v in enumerate(rooms) if v != "0"}
        on: dict[tuple, set] = {}  # square -> tile names on it
        for layer in f.findall("tiles"):
            vals = cells(layer)
            stride = w + 1 if len(vals) == (w + 1) * (h + 1) else w if len(vals) == w * h else 0
            if not stride:
                return None
            for k, v in enumerate(vals):
                if v != "0" and 0 < int(v) <= len(names):
                    on.setdefault((k % stride, k // stride), set()).add(names[int(v) - 1])
        # a tile that covers much of the level is its floor whatever its name (some use a motel's or a factory's set)
        count: dict[str, int] = {}
        for q in room:
            for t in on.get(q, ()):
                count[t] = count.get(t, 0) + 1
        floor = {t for t, n in count.items() if n >= 0.4 * len(room)}
        out[i] = frozenset(q for q in room if all(t.startswith(_WALKABLE) or t in floor for t in on.get(q, ())))
    return out


def spawn_point(name: str, x: int, y: int, z: int = 0, avoid: frozenset = frozenset(),
                d: dict | None = None) -> dict | None:
    """Where a player can appear in a placed basement: a free square (floor only, the most free neighbours) near the
    middle of its main room; else in another room of that level, then of the other levels. {x, y, z, room, free};
    free=False: nothing could be checked (no source), the middle of the main room is given."""
    rooms = bunker_rooms(name, x, y, z, d)
    if not rooms:
        return None
    main = main_room(rooms)
    order = [main] + sorted((r for r in rooms if r is not main),
                            key=lambda r: (r["z"] != main["z"], abs(r["z"] - main["z"]), -r["area"]))
    fs = free_squares(name) or {}
    for room in order:
        free = fs.get(room["level"])
        if not free:
            continue
        ox, oy = room["origin"]
        rx, ry, w, h = max(room["rects"], key=lambda t: t[2] * t[3])
        cx, cy = rx + (w - 1) / 2, ry + (h - 1) / 2
        ok = [(X, Y) for (ax, ay, aw, ah) in room["rects"] for X in range(ax, ax + aw) for Y in range(ay, ay + ah)
              if (X - ox, Y - oy) in free and (X, Y) not in avoid]
        if ok:
            nb = lambda q: sum((q[0] + dx - ox, q[1] + dy - oy) in free for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            best = min(ok, key=lambda q: (-nb(q), abs(q[0] - cx) + abs(q[1] - cy), q))
            return {"x": best[0], "y": best[1], "z": room["z"], "room": room["name"], "free": True}
    rx, ry, w, h = max(main["rects"], key=lambda t: t[2] * t[3])
    squares = [(X, Y) for (ax, ay, aw, ah) in main["rects"] for X in range(ax, ax + aw) for Y in range(ay, ay + ah)]
    mid = (rx + w // 2, ry + h // 2)
    if mid in avoid:
        mid = next((q for q in squares if q not in avoid), mid)
    return {"x": mid[0], "y": mid[1], "z": main["z"], "room": main["name"], "free": False}


def write_spawns(root: Path, p: dict) -> str | None:
    """42/worlded-spawns.json in the built mod: a spawn point per placement, for a server (PZ Server Studio reads it;
    the project file is not copied onto a server), the start point first as kind start, the spawn points (house | point;
    the mod gives those to the game itself: region.self). Removed when there is none of them."""
    from . import spawns
    f = Path(root) / "42" / SPAWNS_FILE
    rows = []
    if p.get("spawn"):  # the project's start point («Облаштувати бункер»): a server puts players there first
        sp = p["spawn"]
        rows.append({"kind": "start", "x": sp["x"], "y": sp["y"], "z": sp.get("z", 0)})
    for i, q in enumerate(p.get("placements", [])):
        s = q.get("spawn")
        if s:
            rows.append({"kind": "basement", "index": i, "basement": q["basement"], "entry": {"x": q["x"], "y": q["y"], "z": q.get("z", 0)},
                         **{k: s[k] for k in ("x", "y", "z", "room", "free")}})
    rows += spawns.rows(p)
    m = p.get("new_map")
    if not rows and not m:
        f.unlink(missing_ok=True)
        return None
    region = {"region": {"name": spawns.region_name(p), "self": True}} if spawns.has_any(p) else {}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"api": 1, **region, **({"map": {"name": p["mod_id"], "alone": m["alone"], "cells": m["cells"]}} if m else {}), "spawns": rows}, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return str(f)


def furnish(p: dict, index: int, kits: list[str] | None = None, zone_r: int = 20, spawn: bool = True) -> dict:
    """«Облаштувати бункер»: the start point in the biggest room of the first real level, a stash in that room's
    corner away from the stairs and a zombie-free zone around the entrance. Returns what was added."""
    q = p["placements"][index]
    rooms = bunker_rooms(q["basement"], q["x"], q["y"], q.get("z", 0))
    if not rooms:
        raise ValueError("не вдалося прочитати кімнати цього підвалу")
    room = main_room(rooms)
    lv = room["z"]
    rx, ry, w, h = max(room["rects"], key=lambda t: t[2] * t[3])
    corners = [(rx, ry), (rx + w - 1, ry), (rx, ry + h - 1), (rx + w - 1, ry + h - 1)]
    stash = max(corners, key=lambda c: abs(c[0] - q["x"]) + abs(c[1] - q["y"]))
    sp = spawn_point(q["basement"], q["x"], q["y"], q.get("z", 0), avoid=frozenset({stash}))
    start = (sp["x"], sp["y"]) if sp else (rx + w // 2, ry + h // 2)
    if start == stash:
        start = min(corners, key=lambda c: abs(c[0] - q["x"]) + abs(c[1] - q["y"]))
    added = {"room": room["name"], "z": lv}
    add(p, "stash", stash[0], stash[1], lv, kits=kits)
    added["stash"] = {"x": stash[0], "y": stash[1], "z": lv}
    if spawn:
        add(p, "spawn", start[0], start[1], lv)
        added["spawn"] = p["spawn"]
    if zone_r:
        add(p, "zone", q["x"], q["y"], 0, r=zone_r)
        added["zone"] = {"x": q["x"], "y": q["y"], "r": zone_r}
    return added


# ------------------------------------------------------------------ the Lua file

def _lstr(s: str) -> str:
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def lua(p: dict, mod_id: str) -> str:
    from . import spawns
    st, fl = [], []
    for s in p.get("stashes", []):
        inside, floor = [], []
        for k in s["kits"]:
            for it in KITS[k]["items"]:
                (floor if KITS[k].get("floor") else inside).append(it)
        row = lambda t: "{" + ", ".join([_lstr(t[0]), str(t[1])] + ([_lstr(t[2])] if len(t) > 2 else [])) + "}"
        st.append(f'    {{ id = "s{s["x"]}_{s["y"]}_{s["z"]}", x = {s["x"]}, y = {s["y"]}, z = {s["z"]},\n'
                  f'      items = {{ {", ".join(row(t) for t in inside)} }},\n'
                  f'      floor = {{ {", ".join(row(t) for t in floor)} }} }},')
    for v in p.get("vehicles", []):
        fl.append(f'    {{ id = "v{v["x"]}_{v["y"]}_{v["z"]}", x = {v["x"]}, y = {v["y"]}, z = {v["z"]}, '
                  f'script = {_lstr(v["script"])}, dir = {_lstr(v["dir"])} }},')
    zones = [f'    {{ x1 = {zn["x"] - zn["r"]}, y1 = {zn["y"] - zn["r"]}, x2 = {zn["x"] + zn["r"] + 1}, '
             f'y2 = {zn["y"] + zn["r"] + 1} }},' for zn in p.get("safe_zones", [])]
    sp = p.get("spawn")
    spawn = f'{{ x = {sp["x"]}, y = {sp["y"]}, z = {sp["z"]} }}' if sp else "nil"
    return LUA_TEMPLATE.replace("%MOD%", _lstr(mod_id)).replace("%STASHES%", "\n".join(st)) \
        .replace("%VEHICLES%", "\n".join(fl)).replace("%ZONES%", "\n".join(zones)).replace("%SPAWN%", spawn) \
        .replace("%REGION%", _lstr(spawns.region_name(p)) if spawns.has_any(p) else "nil")


LUA_TEMPLATE = r'''-- World Editor: stashes, cars, zombie-free zones and the start point of this mod.
-- Generated by the editor (Редактор світу): change them there, not here.
local MOD = %MOD%
local STASHES = {
%STASHES%
}
local VEHICLES = {
%VEHICLES%
}
local ZONES = {
%ZONES%
}
local SPAWN = %SPAWN%
local REGION = %REGION%  -- this mod's own place in the list of places to start

-- a new game in single player starts at SPAWN (a server sets its own spawn points)
if SPAWN and not isClient() and not isServer() then
    Events.OnNewGame.Add(function(player)
        player = player or getPlayer()
        if not player then return end
        if REGION and getCore():getSelectedMap() == REGION then return end  -- the player chose a spawn point
        player:teleportTo(SPAWN.x + 0.5, SPAWN.y + 0.5, SPAWN.z)
        if SPAWN.z < 0 then  -- underground there is no light: a lit torch in hand, as the game's own bunker start
            local torch = player:getInventory():AddItem("Base.Torch")
            if torch then
                player:setSecondaryHandItem(torch)
                if torch.setActivated then torch:setActivated(true) end
            end
        end
    end)
end

if isClient() then return end  -- the rest runs in single player and on the server

local function state()
    return ModData.getOrCreate("WorldEd_" .. MOD)  -- per save: what is made already
end

local function petrol(item)
    if not (item and item.getFluidContainer and FluidType and FluidType.Petrol) then return end
    local fc = item:getFluidContainer()
    if fc then fc:addFluid(FluidType.Petrol, fc:getCapacity()) end
end

local function makeStash(s, sq)
    local crate = sq:addTileObject("carpentry_01_16")
    local c = crate and crate:getContainer()
    if not c then return false end
    c:clear()
    c:setExplored(true)
    for _, e in ipairs(s.items) do
        for _ = 1, e[2] do
            local it = c:AddItem(e[1])
            if e[3] == "petrol" then petrol(it) end
        end
    end
    for _, e in ipairs(s.floor) do
        for _ = 1, e[2] do
            local it = sq:AddWorldInventoryItem(e[1], ZombRandFloat(0.2, 0.8), ZombRandFloat(0.2, 0.8), 0)
            if e[3] == "petrol" then petrol(it) end
        end
    end
    if isServer() then crate:transmitCompleteItemToClients() end
    return true
end

local function makeVehicle(v, sq)
    local car = addVehicleDebug(v.script, IsoDirections[v.dir] or IsoDirections.S, nil, sq)
    if not car then return false end
    local tank = car:getPartById("GasTank")
    if tank then tank:setContainerContentAmount(tank:getContainerCapacity()) end
    car:addKeyToGloveBox()
    return true
end

local function pending(list, make, done)
    for _, e in ipairs(list) do
        if not done[e.id] then
            local sq = getCell():getGridSquare(e.x, e.y, e.z)
            if sq and sq:getFloor() then
                local ok, res = pcall(make, e, sq)
                done[e.id] = true  -- once, even if it failed: no crate or car pile-up
                if not ok or not res then print("WorldEd " .. MOD .. ": could not make " .. e.id .. " " .. tostring(res)) end
            end
        end
    end
end

local ticks = 0
local function tick()
    ticks = ticks + 1
    if ticks % 30 ~= 0 or not getCell() then return end
    if #ZONES > 0 then
        local list = getCell():getZombieList()
        for i = list:size() - 1, 0, -1 do
            local z = list:get(i)
            local x, y = z:getX(), z:getY()
            for _, r in ipairs(ZONES) do
                if x >= r.x1 and x < r.x2 and y >= r.y1 and y < r.y2 then
                    z:removeFromWorld()
                    z:removeFromSquare()
                    break
                end
            end
        end
    end
    if ticks % 60 == 0 and (#STASHES > 0 or #VEHICLES > 0) then
        local done = state()
        pending(STASHES, makeStash, done)
        pending(VEHICLES, makeVehicle, done)
    end
end
Events.OnTick.Add(tick)
'''


def write(root: Path, mod_id: str, p: dict) -> str | None:
    """Write (or remove when the project has none) the extras Lua of a mod folder."""
    f = Path(root) / "42" / "media" / "lua" / "shared" / mod_id / LUA_NAME
    if not has_any(p):
        f.unlink(missing_ok=True)
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(lua(p, mod_id), encoding="utf-8", newline="\n")
    return str(f)


def summary(p: dict) -> list[str]:
    """Plain words for the window and the in-game steps."""
    out = []
    for s in p.get("stashes", []):
        out.append(f"Схованка на {s['x']},{s['y']}" + (f" (рівень {s['z']})" if s["z"] else "") + ": "
                   + ", ".join(KITS[k]["uk"].lower() for k in s["kits"]))
    names = {v[0]: v[1] for v in VEHICLES}
    for v in p.get("vehicles", []):
        out.append(f"{names.get(v['script'], v['script'])} на {v['x']},{v['y']} (ключ у бардачку, повний бак)")
    for z in p.get("safe_zones", []):
        out.append(f"Без зомбі в радіусі {z['r']} клітинок від {z['x']},{z['y']}")
    if p.get("spawn"):
        s = p["spawn"]
        out.append(f"Старт нової одиночної гри на {s['x']},{s['y']}" + (f" (рівень {s['z']}, з увімкненим ліхтариком)" if s["z"] else ""))
    return out
