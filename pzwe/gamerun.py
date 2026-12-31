"""Built-in game launcher (from the workspace's `pzmod run`, so the editor needs no pzmod install).

Runs the real Project Zomboid client with chosen mods in a throw-away profile under <work>\\temp\\runs
(the player's profile is never used):
  run(mod_dirs, probe=None, timeout=180, shot="shot.png", lang="UA", tag="run", world=False, args=None)
- mod_dirs: mod folders (with 42/mod.info or mod.info) or folders that contain mods; all are activated in order.
- probe: Lua file added in a QA mod. It may use PZMOD.run(fn) (main menu) or PZMOD.world(loc, fn, opts)
  (a new debug world, no zombies, player at loc) and PZMOD.report(key, value).
- The game window is captured after the probe finishes; console.txt is scanned. Result: <profile>/RESULT.json.
Window capture and clicks use pywin32 / pywinauto, so nothing outside the editor is needed.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .config import GAME_DIR, PLAYER_PROFILE, RES, RUNS_DIR

SEED = RES / "pzwe" / "data" / "profile_seed"
if not SEED.exists():
    SEED = Path(__file__).resolve().parent / "data" / "profile_seed"
GAME = GAME_DIR
QA = "PZModProbe"
HELPER = r'''PZMOD = PZMOD or {}
local rows = {}
local function clean(v) return (tostring(v):gsub("[\t\r\n]", " ")) end
function PZMOD.report(k, v) table.insert(rows, clean(k) .. "\t" .. clean(v)) end
function PZMOD.finish(ok, err)
    local w = getFileWriter("pzmod_result.txt", true, false)
    w:write(table.concat(rows, "\n") .. "\n")
    w:write(ok and "done\tPASS\n" or ("error\t" .. clean(err) .. "\n")); w:close()
end
function PZMOD.run(fn)
    Events.OnMainMenuEnter.Add(function()
        local ok, err = pcall(fn)
        -- error("__pending__") means: the probe finishes later itself (e.g. after OnConnected)
        if not ok and string.find(tostring(err), "__pending__", 1, true) then return end
        PZMOD.finish(ok, err)
    end)
end
-- World test (needs -debug): a new world through the game's debug scenario launcher, the player at loc;
-- fn(player) runs opts.waitTicks ticks after OnGameStart (default 300), then the result is written.
function PZMOD.world(loc, fn, opts)
    opts = opts or {}
    local launched = false
    local function launch()
        if launched then return true end
        if not (DebugScenarios and DebugScenarios.instance) then return false end
        launched = true
        DebugScenarios.instance:launchScenario({ name = "PZMOD world test", startLoc = loc,
            setSandbox = function()
                SandboxVars.Zombies = opts.zombies or 6          -- 6 = none (see vanilla AiteronScenario)
                SandboxVars.VehicleEasyUse = opts.easyVehicles ~= false
                if opts.sandbox then opts.sandbox() end
            end,
            onStart = function() if opts.onStart then opts.onStart() end end })
        return true
    end
    Events.OnMainMenuEnter.Add(function()
        if not getDebug() then PZMOD.finish(false, "world test needs -debug"); return end
        if not launch() then
            local poll; poll = function() if launch() then Events.OnFETick.Remove(poll) end end
            Events.OnFETick.Add(poll)
        end
    end)
    PZMOD.started(fn, opts.waitTicks)
end
function PZMOD.started(fn, wait)
    local ticks, tick = 0, nil
    tick = function()
        ticks = ticks + 1
        if ticks == (wait or 300) then
            Events.OnTick.Remove(tick)
            local ok, err = pcall(fn, getPlayer())
            PZMOD.finish(ok, err)
        end
    end
    Events.OnGameStart.Add(function() PZMOD.report("world", "started"); Events.OnTick.Add(tick) end)
end
-- the same for a world that was played before: what the button «Continue» of the main menu does
function PZMOD.continue(mode, name, fn, opts)
    local gone, poll = false, nil
    poll = function()
        if gone or not (MainScreen and MainScreen.instance and MainScreen.instance.bottomPanel) then return end
        gone = true
        Events.OnFETick.Remove(poll)
        MainScreen.continueLatestSave(mode, name)
    end
    Events.OnMainMenuEnter.Add(function() if not gone then Events.OnFETick.Add(poll) end end)
    PZMOD.started(fn, (opts or {}).waitTicks)
end
'''
DEFAULT_PROBE = r'''PZMOD.run(function()
    PZMOD.report("version", getCore():getVersion())
    PZMOD.report("language", Translator.getLanguage():name())
    local mods = getActivatedMods()
    for i = 0, mods:size() - 1 do PZMOD.report("mod" .. i, mods:get(i)) end
end)
'''
# vanilla noise in console.txt (appears without any mod too)
NOISE = [r"AngelCodeFont failed to load page", r"Sanitizing container name", r"Lua\(Vanilla\)",
         r"Recipe Piano missing UiConfigScript", r"Basements\.mergeRoomsOntoMetaCell", r"BuildingRoomsEditor\.checkBuildingAndRoomIDs",
         # ^ both come from the game's own basement at 10707,9484 (Muldraugh) in every new world, with or without mods
         r"missing tile vegetation_groundcover_01_",
         r"duplicate RoomDef\.metaID for room",  # any mod with a cell of the game; what it does harm to is mended by doubles.py
         r"invalid room metaID #\d+ in cell 25,33 while reading map_meta.bin"]  # any continued save (18.12.2026)


# Lua for the test games: the player holds a lit flashlight, so dark rooms and basements are seen on the pictures
TORCH_LUA = """local torchItem = nil
local function torch(player, on)
    if not on then
        if torchItem then torchItem:setActivated(false) end
        return "torch off"
    end
    torchItem = torchItem or player:getInventory():AddItem("Base.HandTorch")
    pcall(function() torchItem:setCurrentUsesFloat(1.0) end)
    player:setPrimaryHandItem(torchItem)
    torchItem:setActivated(true)
    return "torch on"
end
Events.EveryTenMinutes.Add(function()  -- the battery never runs out
    if torchItem then pcall(function() torchItem:setCurrentUsesFloat(1.0) end) end
end)"""


def findings(path, extra_noise=()) -> list[str]:
    """ERROR / exception lines of a profile's console.txt, minus known vanilla noise."""
    p = Path(path)
    p = p / "console.txt" if p.is_dir() else p
    if not p.exists():
        return [f"{p} missing"]
    noise = NOISE + list(extra_noise)
    out = []
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        hit = line.startswith("ERROR") or "Exception" in line or ("MOD:" in line and ("ERROR" in line or "WARN" in line))
        if hit and not any(re.search(n, line) for n in noise):
            out.append(line[:300])
    return out


def find_mods(dirs) -> list[Path]:
    out = []
    for d in map(Path, dirs):
        if (d / "42/mod.info").exists() or (d / "mod.info").exists():
            out.append(d)
        else:
            out += sorted(p for p in d.iterdir() if p.is_dir() and ((p / "42/mod.info").exists() or (p / "mod.info").exists()))
    return out


def mod_id(d: Path) -> str:
    info = d / "42/mod.info" if (d / "42/mod.info").exists() else d / "mod.info"
    for line in info.read_text(encoding="utf-8-sig").splitlines():
        if line.strip().startswith("id="):
            return line.split("=", 1)[1].strip()
    return d.name


def _unused(mod: Path):
    """What the game never reads: the editor's own copies of a big map (gigabytes) beside the mod's files."""
    return lambda folder, names: {"worlded-base", "view.jpg", "view-part.jpg"} & set(names) if Path(folder) == mod else set()


def _put(src, dst):
    """The files of a map are only read by the game: a second name for the same file is there at once, a copy of
    a big town takes many minutes. Everything else, and a map on another disk, is copied."""
    if str(src).endswith((".lotpack", ".lotheader")) or Path(src).name.startswith("chunkdata_"):
        try:
            os.link(src, dst)
            return dst
        except OSError:
            pass
    return shutil.copy2(src, dst)


def add(profile: Path, mods: list[Path]) -> list[str]:
    """Put mods into a test profile, those it has already anew: they may have been saved again since; their ids."""
    for m in mods:
        shutil.rmtree(profile / "mods" / m.name, ignore_errors=True)
        shutil.copytree(m, profile / "mods" / m.name, copy_function=_put, ignore=_unused(m), dirs_exist_ok=True)
    return [mod_id(m) for m in mods]


def active(ids: list[str]) -> str:
    """The game's list of mods: mods/default.txt of a profile, mods.txt of a world."""
    return "VERSION = 1,\n\nmods\n{\n" + "".join(f"    mod = {i},\n" for i in ids) + "}\n\nmaps\n{\n}\n"


def prepare(profile: Path, mods: list[Path], probe, lang: str, args: dict | None = None) -> list[str]:
    (profile / "mods").mkdir(parents=True)
    (profile / "home").mkdir()
    (profile / "temp").mkdir()
    ids = add(profile, mods)
    if probe is not False:
        qa = profile / "mods" / QA
        (qa / "common").mkdir(parents=True)
        client = qa / "42/media/lua/client"
        client.mkdir(parents=True)
        (qa / "42/mod.info").write_text(f"name=PZMod probe (local test)\nid={QA}\nversionMin=42.0\n", encoding="ascii")
        body = Path(probe).read_text(encoding="utf-8") if probe else DEFAULT_PROBE
        argl = "PZMOD_ARGS = {" + ", ".join(f"[{json.dumps(k)}] = {json.dumps(v, ensure_ascii=False)}"
                                           for k, v in (args or {}).items()) + "}\n"
        (client / "zzz_pzmod_probe.lua").write_text(HELPER + argl + body, encoding="utf-8")
        ids.append(QA)
    (profile / "mods/default.txt").write_text(active(ids), encoding="utf-8")
    opts = (SEED / "options.ini").read_text(encoding="utf-8").splitlines()
    (profile / "options.ini").write_text("\n".join(f"language={lang}" if l.startswith("language=") else l for l in opts) + "\n",
                                         encoding="utf-8")
    shutil.copyfile(SEED / "reset-mods-42_00.txt", profile / "mods/reset-mods-42_00.txt")
    return ids


def command(profile: Path, lang: str, debug: bool) -> list[str]:
    return [str(GAME.resolve() / "jre64/bin/java.exe"), "-Djava.awt.headless=true", "--enable-native-access=ALL-UNNAMED",
            "--add-exports=java.base/jdk.internal.misc=ALL-UNNAMED", "-Dzomboid.steam=0", f"-Duser.language={lang}",
            f"-Duser.home={profile / 'home'}", f"-Djava.io.tmpdir={profile / 'temp'}",
            f"-XX:ErrorFile={profile / 'jvm-error-%p.log'}", "-XX:-CreateCoredumpOnCrash", "-Xmx3072m",
            "-Djava.library.path=./win64/;./", "-cp", "./;projectzomboid.jar", "zombie.gameStates.MainScreenState",
            f"-cachedir={profile}", "-nosteam"] + (["-debug"] if debug else [])


def result_file(profile: Path, ids=None) -> Path | None:
    """42.23+: getFileWriter -> mod_storage/<mod id lower>/; older builds -> Lua/"""
    for p in [profile / "mod_storage" / QA.lower() / "pzmod_result.txt", profile / "Lua/pzmod_result.txt"]:
        if p.exists():
            return p
    return None


# ------------------------------------------------------------------ the game window (pywin32)

def window(pid: int) -> int:
    """The visible top-level window of a process (0 if none yet)."""
    import win32gui
    import win32process
    found = []

    def cb(h, _):
        if win32gui.IsWindowVisible(h) and win32process.GetWindowThreadProcessId(h)[1] == pid and win32gui.GetWindowText(h):
            found.append(h)
        return True
    win32gui.EnumWindows(cb, None)
    return found[0] if found else 0


def capture(pid: int, out: Path, hwnd: int | None = None) -> str | None:
    """Save the game window's picture to `out` (or the window `hwnd`); None on success, else the reason."""
    import ctypes

    import win32gui
    import win32ui
    from PIL import Image, ImageGrab
    h = hwnd or window(pid)
    if not h:
        return f"no window for pid {pid}"
    l, t, r, b = win32gui.GetClientRect(h)
    w, hh = r - l, b - t
    if w <= 0 or hh <= 0:
        return "window has no size (minimised?)"
    img = None
    hdc = win32gui.GetWindowDC(h)
    src = win32ui.CreateDCFromHandle(hdc)
    mem = src.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    try:
        bmp.CreateCompatibleBitmap(src, w, hh)
        mem.SelectObject(bmp)
        if ctypes.windll.user32.PrintWindow(h, mem.GetSafeHdc(), 3):  # PW_CLIENTONLY | PW_RENDERFULLCONTENT
            bi = bmp.GetInfo()
            img = Image.frombuffer("RGB", (bi["bmWidth"], bi["bmHeight"]), bmp.GetBitmapBits(True), "raw", "BGRX", 0, 1)
    finally:
        win32gui.DeleteObject(bmp.GetHandle())
        mem.DeleteDC()
        src.DeleteDC()
        win32gui.ReleaseDC(h, hdc)
    if img is None or max(img.convert("L").getextrema()) < 8:  # OpenGL windows may come out black: grab the screen
        try:
            win32gui.SetForegroundWindow(h)
            time.sleep(0.5)
        except Exception:
            pass
        x0, y0 = win32gui.ClientToScreen(h, (0, 0))
        img = ImageGrab.grab((x0, y0, x0 + w, y0 + hh), all_screens=True)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return None


def click(pid: int, x: int, y: int) -> bool:
    """Click a point of the game window (client coordinates)."""
    h = window(pid)
    if not h:
        return False
    from pywinauto import Application
    w = Application(backend="win32").connect(handle=h).window(handle=h)
    try:
        w.set_focus()
    except Exception:
        pass
    w.click_input(coords=(int(x), int(y)))
    return True


def post_click(pid: int, x: int, y: int) -> bool:
    """Press the left button in the game window by window messages: needs neither focus nor the real mouse, so it
    works while someone uses the computer or another window covers the game."""
    import win32api
    import win32con
    import win32gui
    h = window(pid)
    if not h:
        return False
    lp = win32api.MAKELONG(int(x), int(y))
    win32gui.PostMessage(h, win32con.WM_MOUSEMOVE, 0, lp)
    win32gui.PostMessage(h, win32con.WM_LBUTTONDOWN, win32con.MK_LBUTTON, lp)
    time.sleep(0.4)  # the loading screen reads "button is down" once a frame
    win32gui.PostMessage(h, win32con.WM_LBUTTONUP, 0, lp)
    return True


def start_screen(profile: Path) -> bool:
    """The world has loaded and the game waits for a click on its loading screen."""
    con = profile / "console.txt"
    if not con.exists():
        return False
    t = con.read_text(encoding="utf-8", errors="replace")
    return "game loading took" in t and "exit zombie.gameStates.GameLoadingState" not in t


def click_start(profile: Path, pid: int | None = None, attempt: int = 0) -> None:
    """after a world loads the game waits on the «Start game» button (bottom centre): click it. A window-message click
    first (the game takes a press anywhere in its window); from the third try also a real click, which needs focus."""
    w, h = 1280, 720
    for line in (profile / "options.ini").read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("width="):
            w = int(line.split("=")[1])
        if line.startswith("height="):
            h = int(line.split("=")[1])
    if pid is None:
        meta = profile / "worlded_session.json"
        pid = json.loads(meta.read_text(encoding="utf-8")).get("pid") if meta.exists() else None
    if pid:
        try:
            post_click(int(pid), w // 2, h - 55)
        except Exception:
            pass
        if attempt >= 2:
            try:
                click(int(pid), w // 2, h - 55)
            except Exception:
                pass


def close_window(pid: int) -> None:
    import win32con
    import win32gui
    h = window(pid)
    if h:
        win32gui.PostMessage(h, win32con.WM_CLOSE, 0, 0)


def stop(proc) -> None:
    if proc.poll() is not None:
        return
    try:
        close_window(proc.pid)
    except Exception:
        pass
    try:
        proc.wait(15)
    except subprocess.TimeoutExpired:
        proc.terminate()
        proc.wait(10)


class Halted(ValueError):
    """The person stopped the check."""


HALT = threading.Event()  # set by the "stop" of a check in the game: only the game started by run() is closed


def run(mod_dirs, probe=None, timeout=180, shot="shot.png", watch=0, lang="UA", tag="run", debug=False,
        interactive=False, world=False, args=None, capture_delay=3) -> dict:
    if not (GAME / "projectzomboid.jar").exists():
        raise FileNotFoundError(f"Project Zomboid not found in {GAME} (set PZWE_GAME_DIR)")
    mods = find_mods(mod_dirs)
    debug = debug or world  # world tests use the debug scenario launcher
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    profile = (RUNS_DIR / f"{tag}-{time.strftime('%Y%m%d-%H%M%S')}").resolve()  # no junctions: the game checks prefixes
    assert PLAYER_PROFILE.resolve() not in profile.parents and profile != PLAYER_PROFILE.resolve()
    ids = prepare(profile, mods, False if interactive else probe, lang, args)
    log = open(profile / "launcher.log", "wb")
    proc = subprocess.Popen(command(profile, lang, debug), cwd=GAME.resolve(), stdout=log, stderr=subprocess.STDOUT,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if interactive:
        return dict(status="started", pid=proc.pid, profile=str(profile), mods=ids)
    res = dict(status="?", profile=str(profile), mods=ids, values={})
    rows: list[str] = []
    try:
        deadline = time.monotonic() + timeout
        next_click, clicks = 0.0, 0
        while True:
            if HALT.is_set():
                raise Halted("Перевірку в грі зупинено")
            rf = result_file(profile, ids)
            if world and time.monotonic() > next_click and start_screen(profile):
                time.sleep(2 if not clicks else 0)
                click_start(profile, proc.pid, clicks)
                clicks += 1
                res["start_clicks"] = clicks
                next_click = time.monotonic() + 4
            if rf:
                rows = rf.read_text(encoding="utf-8").splitlines()
                if rows and (rows[-1] == "done\tPASS" or rows[-1].startswith("error\t")):
                    break
            if proc.poll() is not None:
                res["status"] = "client exited early (see launcher.log / console.txt)"
                break
            if time.monotonic() > deadline:
                res["status"] = "timeout: probe did not report"
                break
            time.sleep(0.5)
        if res["status"] == "?":
            res["values"] = dict(r.split("\t", 1) for r in rows if "\t" in r and not r.startswith("done\t"))
            res["status"] = "PASS" if rows[-1] == "done\tPASS" else "probe error: " + rows[-1]
            time.sleep(capture_delay)
            if shot:
                err = capture(proc.pid, profile / shot)
                res["shot"] = str(profile / shot) if not err else None
                res["shot_error"] = err
            if watch:
                time.sleep(watch)
    finally:
        stop(proc)
        log.close()
    res["console"] = findings(profile)
    res["ok"] = res["status"] == "PASS" and not res["console"]
    (profile / "RESULT.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res
