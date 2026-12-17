"""«Редактор світу» — the window (local web UI). Every call goes to pzwe.editor_api, the same functions
Claude uses as MCP tools (editor_*), so the window and Claude work on the same project files.

Run:  .venv\\Scripts\\python.exe -I worldeditor.py              (opens its own Edge app window)
      .venv\\Scripts\\python.exe -I worldeditor.py --no-window  (server only, http://127.0.0.1:48790)
Listens on 127.0.0.1 only.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import subprocess
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from . import editor_api as E
from . import worldvec
from .config import RUNS_DIR
from .modimport import IMPORTS

from .config import RES

STATIC = RES / "app"
EDGE = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft" / "Edge" / "Application" / "msedge.exe"

_i = int
_EMPTY_PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                           "1f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082")
WINDOW_TITLE = "Редактор світу — Project Zomboid"  # <title> of app/index.html: the Edge app window's caption
_GOTO = {"seq": 0, "mod": None, "x": None, "y": None}


def _to_front() -> bool:
    """Bring the editor window to the front (restore it if minimised)."""
    try:
        import win32api
        import win32con
        import win32gui
    except ImportError:
        return False
    found = []

    def cb(h, _):
        if win32gui.IsWindowVisible(h) and win32gui.GetWindowText(h) == WINDOW_TITLE:
            found.append(h)
        return True
    win32gui.EnumWindows(cb, None)
    for h in found[:1]:
        try:
            if win32gui.IsIconic(h):
                win32gui.ShowWindow(h, win32con.SW_RESTORE)
            # Windows lets only the foreground process change the foreground window; a lone Alt press unlocks it
            win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
            win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
            win32gui.SetForegroundWindow(h)
            return True
        except Exception:
            win32gui.FlashWindow(h, True)
    return False


def goto(mod: str | None = None, x: int | None = None, y: int | None = None, **_) -> dict:
    """From another program (the server configurator): open project `mod` and/or go to x,y; window to the front.
    The page picks the request up within ~1.5 s (goto_poll)."""
    _GOTO.update(seq=_GOTO["seq"] + 1, mod=mod or None, x=int(x) if x is not None else None,
                 y=int(y) if y is not None else None)
    return {"ok": True, "seq": _GOTO["seq"], "front": _to_front()}


GET = {  # name -> (function, {param: type})
    "ping": (lambda: {"ok": True}, {}),
    "goto_poll": (lambda: dict(_GOTO), {}),
    "setup": (lambda: __import__("pzwe.firstrun", fromlist=["status"]).status(), {}),
    "info": (E.info, {}),
    "extras": (E.extras_catalog, {}),
    "update": (lambda: __import__("pzwe.updates", fromlist=["check"]).check(), {}),
    "towns": (lambda: {"towns": E.towns()}, {}),
    "buildings": (lambda: {"buildings": [{"t": b["t"], "p": b["p"]} for b in worldvec.vec().buildings]}, {}),
    "cell3d": (lambda cx, cy: {"cx": cx, "cy": cy, "buildings": E.cell_buildings(cx, cy)}, {"cx": _i, "cy": _i}),
    "at": (E.building_at, {"x": _i, "y": _i, "mod_id": str}),
    "catalog": (E.catalog, {"search": str, "group": str, "sort": str, "size": str}),
    "projects": (lambda: {"projects": E.projects_list()}, {}),
    "project": (E.project_open, {"mod_id": str}),
    "project_mtime": (lambda mod_id: {"mtime": E.placement.project_mtime(mod_id)}, {"mod_id": str}),
    "project_checks": (lambda mod_id: {"checks": E.project_checks(mod_id)}, {"mod_id": str}),
    "test": (E.test_status, {"id": str}),
    "house_basements": (E.house_basements, {"x": _i, "y": _i, "mod_id": str}),
    "houses": (E.houses, {"search": str, "group": str, "sort": str, "size": str, "floors": _i,
                          "garage": lambda v: v in ("1", "true"), "limit": _i}),
    "house_places": (E.house_places, {"design_id": str}),
    "house_spots": (E.house_spots, {"x": _i, "y": _i, "name": str, "mod_id": str}),
    "house_views": (E.house_views, {"x": _i, "y": _i, "mod_id": str}),
    "kits": (lambda basement, limit=200: __import__("pzwe.kits", fromlist=["kits"]).kits(basement, limit),
             {"basement": str, "limit": _i}),
}
POST = {
    "goto": goto,
    "setup_start": lambda: __import__("pzwe.firstrun", fromlist=["start"]).start(),
    "check": E.check, "find_spots": E.find_spots, "project_new": E.project_new, "project_set": E.project_set,
    "project_add": E.project_add, "project_move": E.project_move, "project_remove": E.project_remove,
    "build": E.project_build, "install_game": E.install_to_game, "extra_add": E.extra_add, "extra_remove": E.extra_remove,
    "bunker_furnish": E.bunker_furnish, "test": E.test_start, "closeup": E.closeup, "view": E.view,
    "mods_available": E.mods_available, "mod_open": E.mod_open, "mod_buildings": E.mod_buildings,
    "mod_building_preview": E.mod_building_preview, "mod_convert": E.mod_convert,
    "workshop_list": E.workshop_list, "workshop_download": E.workshop_download, "workshop_status": E.workshop_status, "workshop_info": E.workshop_info,
    "mod_convert_start": E.mod_convert_start, "mod_convert_status": E.mod_convert_status,
    "workshop_updates": E.workshop_updates,
    "house_move_check": E.house_move_check, "house_move": E.house_move, "house_move_remove": E.house_move_remove,
    "house_demolish_check": E.house_demolish_check, "house_demolish": E.house_demolish,
    "house_demolish_remove": E.house_demolish_remove,
    "area_clear_check": E.area_clear_check, "area_clear": E.area_clear, "area_clear_remove": E.area_clear_remove,
}


class Handler(BaseHTTPRequestHandler):
    server_version = "WorldEditor/" + __version__

    def log_message(self, fmt, *args):
        pass

    def _send(self, code: int, body: bytes, ctype: str, cache: bool = False):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _file(self, f: Path, cache: bool = False):
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype == "application/javascript":
            ctype += "; charset=utf-8"
        self._send(200, f.read_bytes(), ctype, cache)

    def _route(self, method: str):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        parts = [p for p in u.path.split("/") if p]
        try:
            if method == "GET" and (not parts or parts[0] == "index.html"):
                return self._file(STATIC / "index.html")
            if method == "GET" and parts[0] == "static":
                f = (STATIC / "/".join(parts[1:])).resolve()
                if STATIC.resolve() in f.parents and f.is_file():
                    return self._file(f)
                return self._send(404, b"not found", "text/plain")
            if method == "GET" and parts[0] == "tile" and len(parts) == 4:
                data = E.tile(int(parts[1]), int(parts[2]), int(parts[3].split(".")[0]))
                return self._send(200, data or _EMPTY_PNG, "image/png", cache=True)
            if method == "GET" and parts[0] == "house_preview":
                return self._file(Path(E.house_preview(q["id"])), cache=True)
            if method == "GET" and parts[0] == "preview":
                return self._file(Path(E.catalog_preview(q["name"], int(q.get("level", 0)))), cache=True)
            if method == "GET" and parts[0] == "file":
                f = Path(q["path"]).resolve()
                if not any(r.resolve() in f.parents for r in (RUNS_DIR, IMPORTS)) or f.suffix.lower() not in (".png", ".jpg"):
                    return self._send(403, b"forbidden", "text/plain")
                return self._file(f)
            if parts[0] == "api" and len(parts) == 2:
                name = parts[1]
                if method == "GET" and name in GET:
                    fn, types = GET[name]
                    return self._json(fn(**{k: t(q[k]) for k, t in types.items() if k in q}))
                if method == "POST" and name in POST:
                    n = int(self.headers.get("Content-Length") or 0)
                    body = json.loads(self.rfile.read(n) or b"{}")
                    return self._json(POST[name](**body))
            self._send(404, b"not found", "text/plain")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._json({"error": str(e)}, 500)

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")


def serve(port: int = E.APP_PORT) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=worldvec.vec, daemon=True).start()   # warm up the map data
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(description="Редактор світу (Project Zomboid)")
    ap.add_argument("--port", type=int, default=E.APP_PORT)
    ap.add_argument("--no-window", action="store_true")
    ap.add_argument("--open", default="", help="query for the page: mod=..&x=..&y=..")
    a = ap.parse_args(argv)
    url = f"http://127.0.0.1:{a.port}/" + (f"?{a.open}" if a.open else "")
    if E.app_running(a.port) and not a.no_window:  # already running: just open one more window on it
        if EDGE.exists():
            subprocess.run([str(EDGE), f"--app={url}", f"--user-data-dir={RUNS_DIR / '_worlded-app-window'}",
                            "--window-size=1500,950", "--no-first-run", "--no-default-browser-check"])
        else:
            import webbrowser
            webbrowser.open(url)
        return 0
    srv = serve(a.port)
    print("Редактор світу:", url, flush=True)
    if a.no_window or not EDGE.exists():
        if not a.no_window:
            import webbrowser
            webbrowser.open(url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
    else:
        profile = RUNS_DIR / "_worlded-app-window"
        profile.mkdir(parents=True, exist_ok=True)
        # its own window profile: closing the window ends the app; the user's Edge is not touched
        subprocess.run([str(EDGE), f"--app={url}", f"--user-data-dir={profile}", "--window-size=1500,950",
                        "--no-first-run", "--no-default-browser-check"])
    srv.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
