"""Generate Lots through WorldEd's window (the editor has no command-line switch for it).

Steps: write the export folder into the .pzw (GenerateLots/exportdir), start
PZWorldEd.exe with the project, wait until its tilesets are loaded, open
File > Generate Lots 8x8 > All Cells..., press OK in the "Generate Lots" dialog,
wait for the result message box, read its text, close the editor without saving and
list the files written.

UI Automation is used to find menus, dialogs and buttons. Items that open a modal
dialog are pressed with a real mouse click at the control's position: a UIA Invoke on
them does not return until the dialog (or the whole Generate Lots run) ends, and the
editor then answers no UIA call for about a minute.
"""
from __future__ import annotations

import glob
import os
import re
import subprocess
import time
from pathlib import Path

from . import pzw
from .config import EDITOR_LOGS, WORLDED_EXE, check_writable

MAIN_TITLE = re.compile(r".* - PZWorldEd")
OK_TITLES = ("Generate Lot Files", "Mod Export Complete")
ERRORS_TITLE = "Generate Lots Errors"  # some cells were made and some were not: a list, one line for each that was not
RESULT_TITLES = OK_TITLES + (ERRORS_TITLE, "Lot Generation Failed!", "Lot Generation Error", "Missing TMX References",
                             "Mod Export Failed!", "Invalid Hole Fill Tile", "Missing References Removed")


class GuiError(RuntimeError):
    pass


def _desktop():
    from pywinauto import Desktop
    return Desktop(backend="uia")


def _windows(pid: int):
    try:
        return _desktop().windows(process=pid)
    except Exception:
        return []


def _alive(pid: int) -> bool:
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    return str(pid).encode() in out  # bytes: the words around it are in the language of Windows


def _wait(fn, timeout: float, what: str, step: float = 0.5, pid: int | None = None):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = fn()
        if r:
            return r
        if pid is not None and not _alive(pid):
            raise GuiError(f"WorldEd exited while waiting for {what}")
        time.sleep(step)
    raise GuiError(f"timed out after {timeout:.0f}s waiting for {what}")


def _log_file(pid: int) -> Path | None:
    hits = glob.glob(str(EDITOR_LOGS / f"PZWorldEd-*-{pid}.log"))
    return Path(hits[0]) if hits else None


def _log_text(pid: int) -> str:
    f = _log_file(pid)
    return f.read_text(encoding="utf-8", errors="replace") if f else ""


def _main_window(pid: int):
    for w in _windows(pid):
        if MAIN_TITLE.match(w.window_text() or ""):
            return w
    return None


def _foreground(handle) -> None:
    import win32con
    import win32gui
    try:
        if win32gui.IsIconic(handle):
            win32gui.ShowWindow(handle, win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(handle)
    except Exception:
        pass


def _click(ctrl) -> None:
    """A real left click in the middle of a control; the cursor is put back afterwards."""
    import ctypes
    import win32api
    import win32con
    ctypes.windll.user32.SetProcessDPIAware()
    r = ctrl.rectangle()
    x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
    old = win32api.GetCursorPos()
    win32api.SetCursorPos((x, y))
    time.sleep(0.15)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0)
    time.sleep(0.15)
    win32api.SetCursorPos(old)


def _menu_item(parent, pid: int, name: str):
    """Qt shows a submenu under its menu item, or as a separate popup window."""
    try:
        for i in parent.descendants(control_type="MenuItem"):
            if i.window_text() == name:
                return i
    except Exception:
        pass
    for w in _windows(pid):
        if MAIN_TITLE.match(w.window_text() or ""):
            continue
        try:
            for i in w.descendants(control_type="MenuItem"):
                if i.window_text() == name:
                    return i
        except Exception:
            continue
    return None


def _choose_menu(pid: int, path: list[str]) -> None:
    main = _main_window(pid)
    _foreground(main.handle)
    bars = [m for m in main.descendants(control_type="MenuBar")
            if any(c.window_text() == path[0] for c in m.children())]
    if not bars:
        raise GuiError("menu bar not found")
    parent = next(c for c in bars[0].children() if c.window_text() == path[0])
    parent.expand()
    for i, name in enumerate(path[1:], start=1):
        item = _wait(lambda: _menu_item(parent, pid, name), 10, f"menu item {name!r}")
        if i < len(path) - 1:
            item.expand()
            parent = item
            time.sleep(0.4)
        else:
            _click(item)


def _find_dialog(pid: int, titles):
    for w in _windows(pid):
        t = w.window_text() or ""
        if t in titles:
            return w
        if MAIN_TITLE.match(t):  # modal dialogs show up under the main window (message boxes under the dialog)
            try:
                for d in w.descendants(control_type="Window"):
                    if (d.window_text() or "") in titles:
                        return d
            except Exception:
                pass
    return None


def _dialog_text(d) -> str:
    parts = []
    for c in d.descendants(control_type="Text"):
        t = c.window_text()
        if t and t not in parts:
            parts.append(t)
    return "\n".join(parts)


def _dialog_list(d) -> list[str]:
    return [t for c in d.descendants(control_type="ListItem") if (t := c.window_text())]


def _press(d, names, main_handle=None) -> bool:
    for b in d.descendants(control_type="Button"):
        if b.window_text() in names:
            if main_handle:
                _foreground(main_handle)
            _click(b)
            return True
    return False


def ensure_zombie_spawn_map(pzw_path: Path, density: int | None = None) -> dict:
    """The project's Zombie Spawn Map image (red channel = zombies per chunk, one pixel per chunk,
    world cells x 32 wide). If the project has none, or `density` is given, write
    <project>_zombies.png filled with that density (default 0 = no zombies)."""
    from PIL import Image
    w = pzw.describe_world(pzw_path, cells_limit=0)
    current = (w["generate_lots"].get("ZombieSpawnMap") or {}).get("path_abs")
    if current and Path(current).exists() and density is None:
        return {"path": current, "created": False}
    per_cell = 32 if w["world"].get("cellFormat", "native-256") == "native-256" else 30
    size = (int(w["world"]["width"]) * per_cell, int(w["world"]["height"]) * per_cell)
    d = max(0, min(255, int(density or 0)))
    f = check_writable(Path(pzw_path).with_name(Path(pzw_path).stem + "_zombies.png"))
    Image.new("RGB", size, (d, 0, 0)).save(f)
    return {"path": str(f), "created": True, "size": list(size), "density": d}


def generate_lots(pzw_path: str, export_dir: str, timeout: int = 1800, keep_open: bool = False,
                  tiledef_folder: str | None = None, zombie_density: int | None = None) -> dict:
    """Run File > Generate Lots 8x8 > All Cells... for a project and return the result."""
    p = check_writable(pzw_path)
    out = check_writable(export_dir)
    out.mkdir(parents=True, exist_ok=True)
    before = {f.name: f.stat().st_mtime for f in out.iterdir() if f.is_file()}
    spawn = ensure_zombie_spawn_map(p, zombie_density)
    settings = pzw.set_generate_lots(p, export_dir=str(out), tiledef_folder=tiledef_folder,
                                     zombie_spawn_map=spawn["path"])
    t0 = time.time()
    proc = subprocess.Popen([str(WORLDED_EXE), str(p)], cwd=str(WORLDED_EXE.parent))
    pid = proc.pid
    steps: list[str] = []
    result = {"pid": pid, "pzw": str(p), "export_dir": str(out), "zombie_spawn_map": spawn,
              "settings": settings["generate_lots"]}
    try:
        main = _wait(lambda: _main_window(pid), 240, "the WorldEd main window", pid=pid)
        steps.append(f"window {time.time() - t0:.0f}s")
        _wait(lambda: "Tileset readiness check" in _log_text(pid), 300, "tilesets to load", 1, pid)
        steps.append(f"tilesets {time.time() - t0:.0f}s")
        time.sleep(1)
        _choose_menu(pid, ["File", "Generate Lots 8x8", "All Cells..."])
        dlg = _wait(lambda: _find_dialog(pid, ("Generate Lots",)), 60, "the Generate Lots dialog", 1, pid)
        steps.append(f"dialog {time.time() - t0:.0f}s")
        time.sleep(1)
        if not _press(dlg, ("OK",), main.handle):
            raise GuiError("OK button not found in the Generate Lots dialog")
        box = _wait(lambda: _find_dialog(pid, RESULT_TITLES), timeout, "the result of Generate Lots", 2, pid)
        title = box.window_text()
        time.sleep(0.5)
        text = _dialog_text(box)
        steps.append(f"result {time.time() - t0:.0f}s")
        result.update({"ok": title in OK_TITLES, "message_title": title, "message": text})
        if title == ERRORS_TITLE:
            result["errors"] = _dialog_list(box)[:50]
            result["hint"] = ("the cells named in errors were not written, the others were; a missing tileset means that the "
                              "building or cell uses tiles that WorldEd does not find in the game: change or remove it")
        if title == "Missing TMX References":
            result["hint"] = "the project points to .tmx files that do not exist; fix the cells (world_cell) first"
            _press(box, ("Cancel",), main.handle)
        else:
            _press(box, ("OK",), main.handle)
        time.sleep(1)
    except Exception as ex:  # noqa: BLE001
        result.update({"ok": False, "error": f"{type(ex).__name__}: {ex}"})
    finally:
        log = _log_text(pid)
        result["log"] = [line.split("] ", 2)[-1] for line in log.splitlines()
                         if any(k in line for k in ("LOT export", "[WARNING]", "[ERROR]", "[CRITICAL]"))
                         and "Missing tileset images" not in line][-25:]
        result["log_file"] = str(_log_file(pid) or "")
        if not keep_open:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            result["editor_closed"] = True
        result["steps"] = steps
        result["seconds"] = round(time.time() - t0, 1)
    files = sorted(f.name for f in out.iterdir() if f.is_file() and before.get(f.name) != f.stat().st_mtime)
    result["written_files"] = files[:200]
    result["written_count"] = len(files)
    return result


def register(mcp) -> None:
    if os.name != "nt":
        return
    import pywinauto  # noqa: F401  (fail early so worlded_status reports it)

    @mcp.tool(name="world_generate_lots")
    def _generate_lots(pzw_path: str, export_dir: str, timeout: int = 1800, tiledef_folder: str | None = None,
                       zombie_density: int | None = None) -> dict:
        """Generate Lots for every cell of a .pzw by driving WorldEd's window (File > Generate Lots 8x8 >
        All Cells...). Writes lotheader/lotpack/chunkdata into export_dir (a writable folder), then closes
        the editor without saving. One cell takes about a minute. A WorldEd window appears on screen
        and the mouse is moved for a moment to press its buttons; the user should not click in it.
        zombie_density 0..255: writes a uniform Zombie Spawn Map (<project>_zombies.png); without it the
        project's own map is used, or an empty one (no zombies) is made."""
        return generate_lots(pzw_path, export_dir, timeout, False, tiledef_folder, zombie_density)
