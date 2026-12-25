"""Checking a map change in the real game.

WorldEd's own "Play Map Source" (--play-map-source) only accepts the 42.22.2 game JAR
(it compares a SHA-256), so on 42.23 it refuses to start. This module uses the
Zomboid workspace's test launcher instead: `pzmod run --world` starts the game with a
throw-away profile in temp\\runs, the given mods enabled, a new debug-scenario world
with the player at x,y,z; a probe reports what is on that square and nearby, and a
screenshot of the game window is taken. The player profile is never used.
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

from .config import RUNS_DIR, ZOMBOID_ROOT


PROBE = r"""
local X, Y, Z = %(x)d, %(y)d, %(z)d
local R = %(radius)d
local LEVELS = { %(levels)s }
local function sprites(sq)
    local out = {}
    local objs = sq:getObjects()
    for i = 0, objs:size() - 1 do
        local s = objs:get(i):getSprite()
        out[#out + 1] = s and s:getName() or "?"
    end
    return table.concat(out, ",")
end
%(torch)s
local WORLD = %(world)s
if WORLD then  -- mod maps go in front of the game's own map; some are a world of their own
    Events.OnMainMenuEnter.Add(function()
        if DebugScenarios and not DebugScenarios.worldedPatched then
            DebugScenarios.worldedPatched = true
            local orig = DebugScenarios.launchScenario
            DebugScenarios.launchScenario = function(self, sc) sc.world = WORLD; return orig(self, sc) end
        end
    end)
end
PZMOD.world({ x = X, y = Y, z = Z }, function(player)
    pcall(torch, player, true)
    if %(hide_ui)s then  -- clean screenshot: hide the HUD, debug log and other panels
        local ui = UIManager.getUI()
        for i = ui:size() - 1, 0, -1 do ui:get(i):setVisible(false) end
    end
    PZMOD.report("player", math.floor(player:getX()) .. "," .. math.floor(player:getY()) .. "," .. math.floor(player:getZ()))
    local sq = getCell():getGridSquare(X, Y, Z)
    if not sq then PZMOD.report("square", "not loaded"); return end
    local room = sq:getRoom()
    PZMOD.report("room", room and room:getName() or "outside")
    local b = sq:getBuilding()
    PZMOD.report("building", b and ("rooms=" .. tostring(b:getDef():getRooms():size())) or "none")
    PZMOD.report("tiles", sprites(sq))
    local rooms, seen = {}, {}
    local squares = {}
    for _, lz in ipairs(LEVELS) do
        local n = 0
        for dx = -R, R do
            for dy = -R, R do
                local s = getCell():getGridSquare(X + dx, Y + dy, lz)
                if s and s:getFloor() then n = n + 1 end
                local r = s and s:getRoom()
                if r and not seen[r:getName() .. "@" .. lz] then
                    seen[r:getName() .. "@" .. lz] = true
                    rooms[#rooms + 1] = r:getName() .. "@" .. lz
                end
            end
        end
        squares[#squares + 1] = lz .. ":" .. n
    end
    local trees = 0
    for dx = -R, R do
        for dy = -R, R do
            local s = getCell():getGridSquare(X + dx, Y + dy, 0)
            if s and s:HasTree() then trees = trees + 1 end
        end
    end
    PZMOD.report("trees_nearby", trees)
    PZMOD.report("vehicles_loaded", getCell():getVehicles():size())
    local regions = {}
    for _, r in ipairs(SpawnRegionMgr.getSpawnRegions() or {}) do  -- name=how many different points
        local seen, n = {}, 0
        for _, list in pairs(r.points or {}) do
            for _, q in ipairs(list) do
                local k = tostring(q.posX) .. "," .. tostring(q.posY) .. "," .. tostring(q.posZ)
                if not seen[k] then seen[k] = true; n = n + 1 end
            end
        end
        local name = {}  -- the game's file writer keeps one byte of a letter: write the others as &#1052;
        for i = 1, #tostring(r.name) do
            local c = string.byte(tostring(r.name), i)
            name[i] = c < 128 and string.char(c) or "&#" .. c .. ";"
        end
        regions[#regions + 1] = table.concat(name) .. "=" .. n
    end
    PZMOD.report("spawn_regions", table.concat(regions, "|"))
    PZMOD.report("rooms_nearby", table.concat(rooms, " "))
    PZMOD.report("floor_squares_by_level", table.concat(squares, " "))
    for _, c in ipairs({ %(probes)s }) do
        local s = getCell():getGridSquare(c[1], c[2], c[3])
        local key = c[1] .. "," .. c[2] .. "," .. c[3]
        PZMOD.report("sq " .. key, s and sprites(s) or "nil")
        if s then
            local n, box = 0, false
            local objs = s:getObjects()
            for i = 0, objs:size() - 1 do
                local ct = objs:get(i):getContainer()
                if ct then box = true; n = n + ct:getItems():size() end
            end
            if box then PZMOD.report("items " .. key, n) end
            local zs, names = getWorld():getMetaGrid():getZonesAt(c[1], c[2], c[3]), {}
            for i = 0, zs:size() - 1 do names[#names + 1] = zs:get(i):getType() .. "=" .. zs:get(i):getName() end
            local vz = getWorld():getMetaGrid():getVehicleZoneAt(c[1], c[2], c[3])
            if vz then names[#names + 1] = vz:getType() .. "=" .. vz:getName() end
            PZMOD.report("zones " .. key, table.concat(names, " "))
            local v = s:getVehicleContainer()
            if v then PZMOD.report("vehicle " .. key, v:getScriptName()) end
        end
    end
    for _, o in ipairs({ %(objects)s }) do  -- the project's objects (pzwe/objects.py)
        local s = getCell():getGridSquare(o.x, o.y, o.z)
        local got = "far"
        if s then
            got = "missing"
            local objs = s:getObjects()
            for i = 0, objs:size() - 1 do
                local ob = objs:get(i)
                local ct = ob:getContainer()
                if o.kind == "door" and (instanceof(ob, "IsoDoor") or (instanceof(ob, "IsoThumpable") and ob:isDoor()))
                        and ob:getNorth() == (o.dir == "N") then
                    got = (ob:getKeyId() == o.key and ob:isLockedByKey() == o.locked and ob:IsOpen() == o.open and "ok " or "wrong ")
                        .. "key=" .. ob:getKeyId() .. " locked=" .. tostring(ob:isLockedByKey()) .. " open=" .. tostring(ob:IsOpen())
                elseif o.kind == "model" and o.item and instanceof(ob, "IsoWorldInventoryObject") and ob:getItem():getFullType() == o.item then
                    got = "ok item"
                elseif o.model and ob:getName() == "World Editor model" then
                    got = (ob:getSpriteModel() and "ok " or "wrong ") .. "solid=" .. tostring(not s:isFree(false))
                        .. (ct and " items=" .. ct:getItems():size() .. " capacity=" .. ct:getCapacity() or "")
                elseif o.kind == "container" and ct and not o.model and (not o.tile or (ob:getSprite() and ob:getSprite():getName() == o.tile)) then
                    got = "ok items=" .. ct:getItems():size() .. " capacity=" .. ct:getCapacity()
                elseif o.kind == "obstacle" and ob:getSprite() and ob:getSprite():getName() == o.tile then
                    got = "ok solid=" .. tostring(not s:isFree(false))
                elseif o.kind == "key" then
                    local items = {}
                    if ct then for k = 0, ct:getItems():size() - 1 do items[#items + 1] = ct:getItems():get(k) end end
                    if instanceof(ob, "IsoWorldInventoryObject") then items[1] = ob:getItem() end
                    for _, it in ipairs(items) do
                        if it:getKeyId() == o.key then got = ct and "ok container" or "ok floor" end
                    end
                end
            end
            if o.kind == "light" then
                local ls = getCell():getLamppostPositions()
                for i = 0, ls:size() - 1 do
                    local l = ls:get(i)
                    if l:getX() == o.x and l:getY() == o.y and l:getZ() == o.z and l:getRadius() == o.radius then
                        got = "ok active=" .. tostring(l:isActive())
                    end
                end
            end
        end
        PZMOD.report("object " .. o.id, got)
    end
end, { waitTicks = %(wait)d, onStart = function()
    if %(hour)d >= 0 then getGameTime():setTimeOfDay(%(hour)d) end
end })
"""


def _objects_lua(rows: list[dict]) -> list[str]:
    from .objects import _lua
    return ["{ " + ", ".join(f"{k} = {_lua(v)}" for k, v in o.items() if k != "items") + " }" for o in rows]


def game_preview(x: int, y: int, z: int = 0, mods: list[str] | None = None, radius: int = 12,
                 wait_ticks: int = 300, timeout: int = 420, lang: str = "EN",
                 levels: list[int] | None = None, squares: list[list[int]] | None = None,
                 hour: int = 12, hide_ui: bool = True, objects: list[dict] | None = None) -> dict:
    """levels: z levels scanned for rooms/floors (default z-1..z+1); squares: [[x,y,z],...] whose tiles are listed."""
    """Start the game in a throw-away profile at x,y,z with the given mod folders and report."""
    from .basements import with_lift_mod
    mods = with_lift_mod([str(Path(m)) for m in (mods or [])])
    for m in mods:
        if not Path(m).exists():
            raise FileNotFoundError(m)
    work = RUNS_DIR / "worlded-preview"
    work.mkdir(parents=True, exist_ok=True)
    probe = work / f"probe_{x}_{y}_{z}.lua"
    levels = levels or [z - 1, z, z + 1]
    probes = ", ".join("{%d, %d, %d}" % tuple(int(v) for v in sq) for sq in (squares or []))
    from . import newmap
    own = newmap.start_world(mods)
    from . import gamerun  # built-in copy of `pzmod run --world`
    probe.write_text(PROBE % {"torch": gamerun.TORCH_LUA, "world": f'"{own}"' if own else "nil", "x": x, "y": y, "z": z, "radius": radius, "wait": wait_ticks,
                              "levels": ", ".join(str(int(l)) for l in levels), "probes": probes,
                              "objects": ",\n        ".join(_objects_lua(objects or [])),
                              "hour": int(hour), "hide_ui": "true" if hide_ui else "false"}, encoding="utf-8")
    started = time.time()
    # pzmod needs at least one mod folder; an empty folder means "vanilla only".
    if not mods:
        empty = work / "no-mods"
        empty.mkdir(exist_ok=True)
        mods = [str(empty)]
    try:
        res = gamerun.run(mods, probe=str(probe), timeout=timeout, shot="shot.png", lang=lang, tag="worlded-preview",
                          world=True)
    except gamerun.Halted:
        raise
    except Exception as ex:  # no game, launch failed
        return {"exit_code": 2, "x": x, "y": y, "z": z, "mods": mods, "output": [f"{type(ex).__name__}: {ex}"]}
    out = {"exit_code": 0 if res.get("ok") else 1, "x": x, "y": y, "z": z, "mods": mods,
           "output": [res.get("status", "?")] + res.get("console", [])[-20:],
           "profile": res.get("profile"), "result": res, "screenshot": res.get("shot")}
    return out


def register(mcp) -> None:
    from mcp.server.fastmcp import Image as McpImage

    @mcp.tool(name="game_preview")
    def _game_preview(x: int, y: int, z: int = 0, mods: list[str] | None = None, radius: int = 12,
                      wait_ticks: int = 300, timeout: int = 420, levels: list[int] | None = None,
                      squares: list[list[int]] | None = None, hour: int = 12, hide_ui: bool = True):
        """Check a place in the real game: new debug world (no zombies) in a throw-away profile in
        temp\\runs, with the given mod folders (e.g. a basement mod or a map mod), player at x,y,z.
        Reports the room, tiles and rooms nearby, plus a screenshot. Takes 2-5 minutes; the game
        window opens on screen. Never touches the player's own profile.
        hour: game time for the screenshot (-1 keeps the scenario time); hide_ui hides HUD and debug panels.
        levels: z levels to scan (e.g. [-4,-3,-2,-1,0] for a deep bunker); squares: [[x,y,z]] to list tiles of.
        Note: basements and other map changes appear only where the world is generated fresh."""
        r = game_preview(x, y, z, mods, radius, wait_ticks, timeout, levels=levels, squares=squares, hour=hour,
                         hide_ui=hide_ui)
        parts = [json.dumps(r, ensure_ascii=False)]
        if r.get("screenshot"):
            parts.insert(0, McpImage(path=r["screenshot"]))
        return parts
