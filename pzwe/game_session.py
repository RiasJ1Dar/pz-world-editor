"""One game launch, many checks.

`start()` launches the real game once (throw-away profile in temp\\runs, like `pzmod run --world`), with
the given mods and the player at x,y,z in a new debug-scenario world. The game then polls a command
file a few times a second; `cmd()` writes a command and waits for the game's answer, `shot()` takes
a picture of the game window, `stop()` closes the game. So teleporting, looking at squares, walking
down stairs and screenshots all happen in one running game instead of a new launch for each.

Basements are placed when a world is created, so a changed basement mod still needs a new session.
`again()` goes on with the world of a closed session, also with other mods: how a change meets a world already played.

Commands (one line each; the answer is one line of text):
  tp X Y Z              move the player there
  pos                   where the player is (x,y,z, room)
  sq X Y Z              objects on a square, its room, whether it has a floor
  rooms X Y R Z1 Z2     rooms within R squares of X,Y on levels Z1..Z2 (name@z) and floor counts
  walk X Y Z            start walking there (path-finding, stairs included; a pause is ended); check later with pos
  hour H                set the time of day
  ui off | ui on        hide / show the game's panels (clean screenshots)
  doors open [R]        unlock and open every door within R squares on all levels, and doors that load later
                        ("doors unlock" only unlocks, "doors off" stops treating new ones)
  lights on [R]         switch on every light within R squares and the ones that load later ("lights off" stops)
  torch on | torch off  the lit flashlight in the player's hand (on from the start, a new battery each time)
  lua CODE            run Lua; the value of `return ...` is the answer
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

from .config import RUNS_DIR, ZOMBOID_ROOT


SESSION_LUA = r"""
local X, Y, Z = %(x)d, %(y)d, %(z)d
local HOUR = %(hour)d
local WORLD = %(world)s
local SAVE = %(save)s
%(torch)s
local function clean(v) return (tostring(v):gsub("[\t\r\n]", " ")) end
local function sprites(sq)
    local out = {}
    local objs = sq:getObjects()
    for i = 0, objs:size() - 1 do
        local s = objs:get(i):getSprite()
        out[#out + 1] = s and s:getName() or "?"
    end
    return table.concat(out, ",")
end
local function square(x, y, z) return getCell():getGridSquare(x, y, z) end
local C = {}
function C.tp(a)
    local p = getPlayer(); local x, y, z = tonumber(a[1]), tonumber(a[2]), tonumber(a[3] or 0)
    p:teleportTo(x, y, z); p:setX(x + 0.5); p:setY(y + 0.5)
    return "moved to " .. x .. "," .. y .. "," .. z
end
function C.pos()
    local p = getPlayer(); local sq = p:getCurrentSquare(); local r = sq and sq:getRoom()
    return math.floor(p:getX()) .. "," .. math.floor(p:getY()) .. "," .. math.floor(p:getZ()) ..
        " room=" .. (r and r:getName() or "outside")
end
function C.sq(a)
    local s = square(tonumber(a[1]), tonumber(a[2]), tonumber(a[3] or 0))
    if not s then return "not loaded" end
    local r = s:getRoom()
    return "floor=" .. tostring(s:getFloor() ~= nil) .. " room=" .. (r and r:getName() or "-") .. " objects=" .. sprites(s)
end
function C.rooms(a)
    local x, y, R = tonumber(a[1]), tonumber(a[2]), tonumber(a[3] or 16)
    local z1, z2 = tonumber(a[4] or -1), tonumber(a[5] or 0)
    local rooms, seen, floors = {}, {}, {}
    for z = z1, z2 do
        local n = 0
        for dx = -R, R do for dy = -R, R do
            local s = square(x + dx, y + dy, z)
            if s and s:getFloor() then n = n + 1 end
            local r = s and s:getRoom()
            if r and not seen[r:getName() .. "@" .. z] then
                seen[r:getName() .. "@" .. z] = true; rooms[#rooms + 1] = r:getName() .. "@" .. z
            end
        end end
        floors[#floors + 1] = z .. ":" .. n
    end
    return "rooms=" .. table.concat(rooms, " ") .. " floors=" .. table.concat(floors, " ")
end
function C.walk(a)
    local s = square(tonumber(a[1]), tonumber(a[2]), tonumber(a[3] or 0))
    if not s then return "target not loaded" end
    local p = getPlayer()
    local speed = UIManager.getSpeedControls()  -- nobody walks in a paused game
    if speed and speed:getCurrentGameSpeed() == 0 then speed:SetCurrentGameSpeed(1) end
    ISTimedActionQueue.clear(p)
    ISTimedActionQueue.add(ISWalkToTimedAction:new(p, s))
    return "walking"
end
function C.hour(a) getGameTime():setTimeOfDay(tonumber(a[1])); return "hour " .. a[1] end
local autoDoors = nil  -- "open" / "unlock": also treat doors on squares that load later
local function freeDoors(sq, open)
    local n = 0
    local objs = sq:getObjects()
    for i = 0, objs:size() - 1 do
        local o = objs:get(i)
        if instanceof(o, "IsoDoor") or (instanceof(o, "IsoThumpable") and o:isDoor()) then
            pcall(function() o:setLockedByKey(false) end)
            pcall(function() o:setIsLocked(false) end)
            if instanceof(o, "IsoDoor") then pcall(function() o:setLocked(false) end) end
            if open and not o:IsOpen() then pcall(function() o:ToggleDoorSilent() end) end
            n = n + 1
        end
    end
    return n
end
Events.LoadGridsquare.Add(function(sq) if autoDoors then freeDoors(sq, autoDoors == "open") end end)
function C.doors(a)  -- "doors open [R]" / "doors unlock [R]": all doors within R squares (default 100), all levels; "doors off"
    if a[1] == "off" then autoDoors = nil; return "doors: auto off" end
    local open = a[1] ~= "unlock"
    autoDoors = open and "open" or "unlock"
    local p = getPlayer(); local px, py = math.floor(p:getX()), math.floor(p:getY())
    local R, n = tonumber(a[2] or 100), 0
    for z = -32, 7 do
        for dx = -R, R do for dy = -R, R do
            local s = square(px + dx, py + dy, z)
            if s then n = n + freeDoors(s, open) end
        end end
    end
    return "doors " .. autoDoors .. ": " .. n .. " now, the rest as they load"
end
local autoLights = false
local function lightsOn(sq)
    local n = 0
    local objs = sq:getObjects()
    for i = 0, objs:size() - 1 do
        local o = objs:get(i)
        if instanceof(o, "IsoLightSwitch") then
            if not o:hasLightBulb() then pcall(function() o:setBulbItemRaw("Base.LightBulb") end) end
            local ok, on = pcall(function() return o:setActive(true) end)
            if ok and on then n = n + 1 end
        end
    end
    return n
end
Events.LoadGridsquare.Add(function(sq) if autoLights then lightsOn(sq) end end)
function C.lights(a)  -- "lights on [R]": switch on every light within R squares (default 100), all levels, and later ones; "lights off" stops
    if a[1] == "off" then autoLights = false; return "lights: auto off" end
    autoLights = true
    local p = getPlayer(); local px, py = math.floor(p:getX()), math.floor(p:getY())
    local R, n = tonumber(a[2] or 100), 0
    for z = -32, 7 do
        for dx = -R, R do for dy = -R, R do
            local s = square(px + dx, py + dy, z)
            if s then n = n + lightsOn(s) end
        end end
    end
    return "lights on: " .. n .. " now, the rest as they load"
end
function C.torch(a)  -- "torch on" (the start): a lit flashlight in the hand; "torch off"
    return torch(getPlayer(), a[1] ~= "off")
end
function C.ui(a)  -- "ui off": hide the HUD, debug log and other panels for clean screenshots; "ui on" shows them
    local show = a[1] == "on"
    local ui = UIManager.getUI()
    for i = ui:size() - 1, 0, -1 do ui:get(i):setVisible(show) end
    return "ui " .. (show and "on" or "off")
end
local function run(line)
    local name, rest = line:match("^(%%S+)%%s*(.*)$")
    if name == "lua" then
        local f, err = loadstring(rest)
        if not f then error(err) end
        return tostring(f())
    end
    local fn = C[name or ""]
    if not fn then error("unknown command: " .. tostring(name)) end
    local a = {}
    for w in rest:gmatch("%%S+") do a[#a + 1] = w end
    return fn(a)
end
local last, ticks = 0, 0
local function poll()
    ticks = ticks + 1
    if ticks %% 10 ~= 0 then return end
    local r = getFileReader("worlded_in.txt", false)
    if not r then return end
    local line = r:readLine(); r:close()
    if not line then return end
    local id, cmd = line:match("^(%%d+)\t(.*)$")
    id = tonumber(id)
    if not id or id <= last then return end
    last = id
    local ok, out = pcall(run, cmd)
    local w = getFileWriter("worlded_out.txt", true, false)
    w:write(id .. "\t" .. (ok and "ok" or "error") .. "\t" .. clean(out) .. "\n"); w:close()
end
-- what the menu of a new game does: the world gets the mods that are on (mods.txt), and with them, through the map groups, their maps
if not SAVE then
    Events.OnMainMenuEnter.Add(function()
        if DebugScenarios and not DebugScenarios.worldedPatched then
            DebugScenarios.worldedPatched = true
            local orig = DebugScenarios.launchScenario
            DebugScenarios.launchScenario = function(self, sc)
                ActiveMods.getById("currentGame"):copyFrom(ActiveMods.getById("default"))
                sc.world = WORLD
                return orig(self, sc)
            end
        end
    end)
end
local function ready(player)
    -- -debug stops the whole game in the Lua debugger on any error; a session must keep answering
    if UIManager.setShowLuaDebuggerOnError then UIManager.setShowLuaDebuggerOnError(false) end
    PZMOD.report("torch", tostring(select(2, pcall(torch, player, true))))
    PZMOD.report("player", C.pos())
    if SAVE then UIManager.getSpeedControls():SetCurrentGameSpeed(1) end  -- a loaded world starts paused: nothing would load round the player
    Events.OnTickEvenPaused.Add(poll)  -- the map and the menu pause the game; a session must answer then too
end
if SAVE then PZMOD.continue(SAVE[1], SAVE[2], ready, { waitTicks = 120 }) else
PZMOD.world({ x = X, y = Y, z = Z }, ready,
    { waitTicks = 120, zombies = %(zombies)d, onStart = function() if HOUR >= 0 then getGameTime():setTimeOfDay(HOUR) end end })
end
"""

_sessions: dict[str, dict] = {}
_lock = threading.Lock()


def _pz():
    from . import gamerun  # the built-in copy of pzmod's launcher: profile, launch command, window helpers
    return gamerun


def _storage(profile: Path) -> list[Path]:
    """getFileReader/getFileWriter use mod_storage/<mod id> in 42.23+, Lua/ in older builds."""
    return [profile / "mod_storage" / "pzmodprobe", profile / "Lua"]


def _with_needed(found: list[Path], mod_id) -> list[Path]:
    """The mods and those they require, the needed ones first. The game leaves out a mod whose require= it cannot find, with
    its map and all, and says nothing."""
    from . import objects, owntiles
    given, out, lost = {mod_id(m): m for m in found}, [], []

    def need(m: Path, way: tuple = ()) -> None:
        if m in out or m in way:
            return
        for r in ",".join(owntiles._info(m).get("require", [])).split(","):
            r = r.strip().lstrip("\\")
            if not r:
                continue
            d = given.get(r) or objects.mods_here().get(r)
            if d:
                need(Path(d), (*way, m))
            else:
                lost.append(f"{r} ({m.name})")
        out.append(m)
    for m in found:
        need(m)
    if lost:
        raise ValueError(f"Гра не ввімкне мод: на комп'ютері немає потрібних йому модів: {', '.join(dict.fromkeys(lost))}. "
                         "Встановіть їх і повторіть")
    return out


def start(mods: list[str], x: int, y: int, z: int = 0, hour: int = 12, timeout: int = 420, lang: str = "EN",
          wait: bool = True, zombies: int = 6) -> dict:
    """Launch the game once with these mod folders. wait=True: return when the world is running (or on
    failure); wait=False: return at once with state "starting" (poll info()). zombies: 6 = none, 4 = as in an ordinary game."""
    pz = _pz()
    from .basements import with_lift_mod
    mods = with_lift_mod(mods)
    bare = [Path(m).name for m in mods if not pz.find_mods([m])]
    if bare:  # the game would start without them and say nothing
        raise ValueError(f"Мод ще не збережено: {', '.join(bare)}. Натисніть «Зберегти мод» і повторіть")
    found = _with_needed(pz.find_mods(mods), pz.mod_id)
    profile = (RUNS_DIR / f"worlded-session-{time.strftime('%Y%m%d-%H%M%S')}").resolve()
    probe = RUNS_DIR / f"_session_{x}_{y}_{z}.lua"
    from . import newmap
    own = newmap.start_world(mods)
    world = f'"{own}"' if own else "nil"
    probe.write_text(SESSION_LUA % {"torch": pz.TORCH_LUA, "x": x, "y": y, "z": z, "hour": hour, "world": world, "save": "nil", "zombies": int(zombies)}, encoding="utf-8")
    ids = pz.prepare(profile, found, str(probe), lang)
    return _launch(pz, profile, ids, [x, y, z], lang, wait, timeout)


def again(sid: str, mods: list[str], lang: str = "EN", wait: bool = True, timeout: int = 420) -> dict:
    """Go on with the world of a closed session, now with these mods (all of them, the new ones too): how a world that was
    played takes a mod added later. The world keeps its own files; the player is where the session was left."""
    pz, profile = _pz(), (RUNS_DIR / sid).resolve()
    s = _get(sid)
    if not s or profile.parent != RUNS_DIR.resolve():
        raise ValueError(f"no such session: {sid}")
    if _alive(s):
        raise ValueError(f"the game of {sid} is still open")
    worlds = sorted((d for d in (profile / "Saves").glob("*/*") if (d / "map").is_dir()), key=lambda d: d.stat().st_mtime)
    if not worlds:
        raise ValueError(f"{sid} has no saved world")
    save = worlds[-1]
    from .basements import with_lift_mod
    ids = pz.add(profile, pz.find_mods(with_lift_mod(mods))) + [pz.QA]
    for f in (profile / "mods" / "default.txt", save / "mods.txt"):
        f.write_text(pz.active(ids), encoding="utf-8")
    probe = profile / "mods" / pz.QA / "42/media/lua/client/zzz_pzmod_probe.lua"
    probe.write_text(pz.HELPER + SESSION_LUA % {"torch": pz.TORCH_LUA, "x": 0, "y": 0, "z": 0, "hour": -1, "zombies": 6, "world": "nil",
                     "save": f"{{ {json.dumps(save.parent.name)}, {json.dumps(save.name)} }}"}, encoding="utf-8")
    for f in [d / n for d in _storage(profile) for n in ("worlded_in.txt", "worlded_out.txt", "pzmod_result.txt")] + [profile / "console.txt"]:
        f.unlink(missing_ok=True)
    return _launch(pz, profile, ids, s.get("at"), lang, wait, timeout)


def _launch(pz, profile: Path, ids: list[str], at, lang: str, wait: bool, timeout: int) -> dict:
    for d in _storage(profile):
        d.mkdir(parents=True, exist_ok=True)
    log = open(profile / "launcher.log", "wb")
    proc = subprocess.Popen(pz.command(profile, lang, True), cwd=pz.GAME.resolve(), stdout=log, stderr=subprocess.STDOUT,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    sid = profile.name
    (profile / "worlded_session.json").write_text(json.dumps({"pid": proc.pid, "mods": ids, "at": at}), encoding="utf-8")
    s = {"id": sid, "proc": proc, "pid": proc.pid, "profile": profile, "log": log, "seq": 0, "mods": ids,
         "at": at, "state": "starting"}
    with _lock:
        _sessions[sid] = s
    if not wait:
        threading.Thread(target=_wait_ready, args=(s, pz, ids, timeout), daemon=True).start()
        return info(sid)
    _wait_ready(s, pz, ids, timeout)
    return info(sid)


def _wait_ready(s: dict, pz, ids: list[str], timeout: int) -> None:
    profile = s["profile"]
    deadline = time.monotonic() + timeout
    next_click, clicks = 0.0, 0
    console = profile / "console.txt"
    while True:
        rf = pz.result_file(profile, ids)
        text = rf.read_text(encoding="utf-8") if rf else ""
        if "done\tPASS" in text:
            s["state"] = "running"
            s["player"] = next((l.split("\t", 1)[1] for l in text.splitlines() if l.startswith("player\t")), None)
            break
        if "error\t" in text:
            s["state"] = "error: " + text.strip().splitlines()[-1]
            break
        if not _alive(s):
            s["state"] = "game exited while loading (see console.txt)"
            break
        if time.monotonic() > deadline:
            s["state"] = "timeout while loading"
            break
        if time.monotonic() > next_click and "world\tstarted" not in text and pz.start_screen(profile):
            time.sleep(2 if not clicks else 0)
            pz.click_start(profile, attempt=clicks)
            clicks += 1
            next_click = time.monotonic() + 4
        time.sleep(0.5)


def _alive(s: dict) -> bool:
    if s.get("proc") is not None:
        return s["proc"].poll() is None
    import ctypes
    h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(s["pid"]))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(h)
    return code.value == 259  # STILL_ACTIVE


def _get(sid: str) -> dict | None:
    """A session of this process, or one started earlier (another process) whose game is still open."""
    if sid in _sessions:
        return _sessions[sid]
    f = RUNS_DIR / sid / "worlded_session.json"
    if not f.exists():
        return None
    d = json.loads(f.read_text(encoding="utf-8"))
    seq = 0
    for st in _storage(RUNS_DIR / sid):
        o = st / "worlded_out.txt"
        if o.exists():
            head = o.read_text(encoding="utf-8", errors="replace").split("\t", 1)[0]
            seq = max(seq, int(head) if head.isdigit() else 0)
    s = {"id": sid, "proc": None, "pid": d["pid"], "profile": RUNS_DIR / sid, "log": None, "seq": seq + 1000,
         "mods": d.get("mods"), "at": d.get("at"), "state": "running"}
    _sessions[sid] = s
    pz, ids = _pz(), d.get("mods") or []
    rf = pz.result_file(s["profile"], ids)
    if _alive(s) and not (rf and "done\tPASS" in rf.read_text(encoding="utf-8", errors="replace")):
        s["state"] = "starting"  # the process that launched it ended before the world was up: go on in its place
        threading.Thread(target=_wait_ready, args=(s, pz, ids, 420), daemon=True).start()
    return s


def info(sid: str) -> dict:
    s = _get(sid)
    if not s:
        return {"id": sid, "state": "unknown"}
    if s["state"] == "running" and not _alive(s):
        s["state"] = "game closed"
    return {k: (str(v) if isinstance(v, Path) else v) for k, v in s.items() if k not in ("proc", "log")}


def sessions() -> list[dict]:
    """Sessions of this process and earlier ones whose game is still open."""
    for f in RUNS_DIR.glob("worlded-session-*/worlded_session.json"):
        _get(f.parent.name)
    return [i for i in (info(k) for k in list(_sessions)) if i["state"] not in ("game closed", "stopped")]


def cmd(sid: str, command: str, timeout: float = 30) -> dict:
    """Send one command to the running game and wait for its answer."""
    s = _get(sid)
    if not s or info(sid)["state"] != "running":
        return {"ok": False, "answer": f"session {sid} is not running", "state": info(sid).get("state")}
    with _lock:
        s["seq"] += 1
        n = s["seq"]
    line = f"{n}\t{command.strip()}\n"
    for d in _storage(s["profile"]):
        (d / "worlded_in.txt").write_text(line, encoding="utf-8")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for d in _storage(s["profile"]):
            f = d / "worlded_out.txt"
            if f.exists():
                parts = f.read_text(encoding="utf-8", errors="replace").strip("\r\n").split("\t", 2)  # the answer may be empty
                if len(parts) == 3 and parts[0] == str(n):
                    return {"ok": parts[1] == "ok", "answer": parts[2]}
        if not _alive(s):
            return {"ok": False, "answer": "the game closed", "state": "game closed"}
        time.sleep(0.2)
    return {"ok": False, "answer": f"no answer in {timeout:.0f} s"}


def cmds(sid: str, commands: list[str], timeout: float = 30) -> list[dict]:
    return [{"command": c, **cmd(sid, c, timeout)} for c in commands]


def shot(sid: str, name: str | None = None) -> dict:
    s = _get(sid)
    if not s:
        return {"ok": False, "error": "no such session"}
    out = s["profile"] / (name or f"shot_{int(time.time())}.png")
    err = _pz().capture(s["pid"], out)
    return {"ok": err is None, "file": str(out) if err is None else None, "error": err}


def stop(sid: str) -> dict:
    s = _get(sid)
    if not s:
        return {"id": sid, "state": "unknown"}
    if s.get("proc") is not None:
        _pz().stop(s["proc"])
        s["log"].close()
    elif _alive(s):  # started by another process: close its window like pzmod does
        _pz().close_window(int(s["pid"]))
    s["state"] = "stopped"
    return info(sid)
