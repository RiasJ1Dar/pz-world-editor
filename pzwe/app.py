"""«Редактор світу» — the window (local web UI). Every call goes to pzwe.editor_api, the same functions
Claude uses as MCP tools (editor_*), so the window and Claude work on the same project files.

Run:  .venv\\Scripts\\python.exe -I worldeditor.py              (opens its own Edge app window)
      .venv\\Scripts\\python.exe -I worldeditor.py --no-window  (server only, http://127.0.0.1:48790)
Listens on 127.0.0.1 only.
"""
from __future__ import annotations

import argparse
import json
import hmac
import os
import secrets
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__
from . import editor_api as E
from . import inside
from . import leftovers
from . import plan_api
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

# The contract with programs that host the editor (the server configurator). Raise API_VERSION only when an
# existing endpoint, argument or message changes incompatibly; new endpoints keep the number.
API_VERSION = 1
# embedded: started by another program (--embedded): no window, no tour, no update check, every request needs
# the token (header X-PZWE-Token), the page talks to the parent window with postMessage
STATE: dict = {"embedded": False, "token": None, "origins": set()}
TOKEN_HEADER = "X-PZWE-Token"


LANGS = ("uk", "en")  # app/i18n/<lang>.json; the page language comes from ?lang= (default uk)


def version_info() -> dict:
    return {"app": "PzWorldEditor", "version": __version__, "api": API_VERSION, "embedded": STATE["embedded"],
            "langs": list(LANGS)}


def page(lang: str | None) -> bytes:
    """index.html with the texts of the chosen language put into it (no extra request, no flash of Ukrainian)."""
    lang = lang if lang in LANGS else "uk"
    texts = json.loads((STATIC / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    data = json.dumps(texts, ensure_ascii=False).replace("</", "<\\/")
    js = f"<script>window.PZWE_TEXTS={data};window.PZWE_EMBEDDED={'true' if STATE['embedded'] else 'false'};</script>"
    html = (STATIC / "index.html").read_text(encoding="utf-8").replace('<html lang="uk">', f'<html lang="{lang}">', 1)
    return html.replace("<!--PZWE_TEXTS-->", js, 1).encode("utf-8")


def _info() -> dict:
    return {**E.info(), **version_info()}


def _update() -> dict:
    if STATE["embedded"]:  # the host program checks for updates itself
        return {"current": __version__, "newer": False, "disabled": "embedded"}
    return __import__("pzwe.updates", fromlist=["check"]).check()


def _shutdown() -> dict:
    """Embedded only: the host asks the editor to stop (it also stops by itself when the host process ends)."""
    if not STATE["embedded"]:
        return {"error": "Лише у вбудованому режимі."}
    threading.Timer(0.3, lambda: os._exit(0)).start()
    return {"ok": True}


def _watch_parent(pid: int) -> None:
    """Exit when the host process ends (so no editor is left running after the configurator closes or crashes)."""
    if sys.platform != "win32":
        return
    import ctypes
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not h:
        os._exit(0)  # the parent is already gone

    def wait():
        k32.WaitForSingleObject(h, 0xFFFFFFFF)
        os._exit(0)
    threading.Thread(target=wait, daemon=True).start()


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


class HttpError(Exception):
    """An answer with this status and {"error": message} (a bad request, not a fault of the editor)."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


MAX_BODY = 32 << 20  # POST bodies: the page sends small JSON; anything bigger is refused


def goto(mod: str | None = None, x: int | None = None, y: int | None = None, **_) -> dict:
    """From another program (the server configurator): open project `mod` and/or go to x,y; window to the front.
    The page picks the request up within ~1.5 s (goto_poll)."""
    from .placement import MODS_DIR, PROJECT_FILE
    if mod and not (MODS_DIR / str(mod) / PROJECT_FILE).is_file():
        raise HttpError(404, f"Немає проєкту {mod}")
    _GOTO.update(seq=_GOTO["seq"] + 1, mod=mod or None, x=int(x) if x is not None else None,
                 y=int(y) if y is not None else None)
    return {"ok": True, "seq": _GOTO["seq"], "front": _to_front()}


GET = {  # name -> (function, {param: type})
    "ping": (lambda: {"ok": True}, {}),
    "version": (version_info, {}),
    "i18n_missing": (lambda: {"missing": __import__("pzwe.i18n_en", fromlist=["missing"]).missing()}, {}),
    "goto_poll": (lambda: dict(_GOTO), {}),
    "setup": (lambda: __import__("pzwe.firstrun", fromlist=["status"]).status(), {}),
    "info": (_info, {}),
    "extras": (E.extras_catalog, {}),
    "zones": (E.zones_catalog, {}),
    "room_names": (E.room_names, {}),
    "building_rooms": (E.building_rooms, {"x": int, "y": int, "mod_id": str}),
    "density_cells": (E.density_cells, {"cells": str, "mod_id": str}),
    "ground": (E.ground_catalog, {"mod_id": str}), "lines": (E.lines_catalog, {}), "map_kinds": (E.map_catalog, {}), "district_kinds": (E.district_catalog, {}),
    "floors": (E.floors_catalog, {"search": str, "offset": _i, "mod_id": str, "source": str}),
    **plan_api.ROUTES_GET, "decor": (E.decor_catalog, {"search": str, "cat": str, "offset": _i, "mod_id": str, "source": str}),
    "spawns": (E.spawns_catalog, {}),
    "objects": (E.objects_catalog, {}),
    "models": (E.models, {"search": str, "source": str, "offset": _i, "limit": _i}),
    "model_info": (E.model_info, {"id": str, "mod": str}),
    "photos": (E.photos, {"mod_id": str}),
    "photo_where": (E.photo_where, {"mod_id": str, "x": _i, "y": _i, "lat": float, "lon": float}),
    "model_look": (E.model_look, {"id": str, "mod": str, "rot": _i, "scale": float, "item": lambda v: v in ("1", "true")}),
    "light": (E.light_check, {"x": _i, "y": _i, "z": _i, "size": _i, "time": str, "sky": str, "power": lambda v: v in ("1", "true"),
                              "mod_id": str}),
    "town_truth": (E.town_truth, {"mod_id": str}), "town_rings": (E.town_rings, {"mod_id": str, "area": lambda v: [int(q) for q in v.split(",")]}),
    "town_doubts": (E.town_doubts, {"mod_id": str, "offset": _i, "count": _i, "what": str}), "town_house": (E.town_house, {"mod_id": str, "x": _i, "y": _i, "id": str}),
    "place_needs": (E.place_needs, {}), "place_estimate": (E.place_estimate, {"size": _i, "alone": lambda v: v in ("1", "true"), "over": lambda v: v in ("1", "true"), "mod_id": str, "cells": _i}), "map_ways": (E.map_ways, {"mod_id": str, "size": _i}), "world_copies": (E.world_copies, {}), "worlds": (E.worlds_look, {"mod_id": str, "every": lambda v: v in ("1", "true")}), "job": (E.job_status, {}),
    "own_tiles": (E.own_tiles, {"mod_id": str}),
    "mod_tiles": (E.mod_tiles, {"id": str}),
    "doctor": (E.doctor, {"mod_id": str}),
    "reach": (E.reach, {"x": int, "y": int, "z": int, "mod_id": str}),
    "update": (_update, {}),
    "towns": (lambda: {"towns": E.towns()}, {}),
    "buildings": (lambda: {"buildings": [{"t": b["t"], "p": b["p"]} for b in worldvec.vec().buildings]}, {}),
    "cell3d": (lambda cx, cy: {"cx": cx, "cy": cy, "buildings": E.cell_buildings(cx, cy)}, {"cx": _i, "cy": _i}),
    "at": (E.building_at, {"x": _i, "y": _i, "mod_id": str}),
    "catalog": (E.catalog, {"search": str, "group": str, "sort": str, "size": str}),
    "projects": (lambda: {"projects": E.projects_list()}, {}),
    "project": (E.project_open, {"mod_id": str}),
    "project_history": (E.project_history, {"mod_id": str}),
    "project_mtime": (lambda mod_id: {"mtime": E.placement.project_mtime(mod_id)}, {"mod_id": str}),
    "project_checks": (lambda mod_id: {"checks": E.project_checks(mod_id)}, {"mod_id": str}),
    "test": (E.test_status, {"id": str}), "test_now": (E.test_now, {}),
    "house_basements": (E.house_basements, {"x": _i, "y": _i, "mod_id": str}),
    "houses": (E.houses, {"search": str, "group": str, "sort": str, "size": str, "floors": _i,
                          "garage": lambda v: v in ("1", "true"), "limit": _i}),
    "house_places": (E.house_places, {"design_id": str}),
    "inside": (inside.info, {"kind": str, "id": str, "slug": str}),
    "house_spots": (E.house_spots, {"x": _i, "y": _i, "name": str, "mod_id": str}),
    "house_views": (E.house_views, {"x": _i, "y": _i, "mod_id": str}),
    "kits": (lambda basement, limit=200: __import__("pzwe.kits", fromlist=["kits"]).kits(basement, limit),
             {"basement": str, "limit": _i}),
}
POST = {
    "goto": goto,
    "shutdown": _shutdown,
    "game_folder": lambda path: __import__("pzwe.firstrun", fromlist=["game_folder"]).game_folder(path),
    "setup_start": lambda: __import__("pzwe.firstrun", fromlist=["start"]).start(),
    "check": E.check, "find_spots": E.find_spots, "project_new": E.project_new, "project_set": E.project_set,
    "project_add": E.project_add, "project_move": E.project_move, "project_remove": E.project_remove,
    "project_undo": E.project_undo, "project_redo": E.project_redo,
    "build": E.project_build, "install_game": E.install_to_game, "extra_add": E.extra_add, "extra_remove": E.extra_remove,
    "density_add": E.density_add, "density_edit": E.density_edit, "density_paint": E.density_paint,
    "density_remove": E.density_remove, "room_rename_check": E.room_rename_check, "room_rename": E.room_rename,
    "room_rename_remove": E.room_rename_remove,
    **plan_api.ROUTES_POST, "layer_lock": E.layer_lock, "map_preview": E.map_preview, "map_new": E.map_new, "place_search": E.place_search, "place_file": E.place_file, "place_preview": E.place_preview, "place_new": E.place_new, "place_start": E.place_start, "town_fix": E.town_fix, "job_stop": E.job_stop,
    "map_change": E.map_change, "map_link": E.map_link, "world_renew": E.world_renew, "world_restore": E.world_restore, "world_refresh": E.world_refresh, "district_plan": E.district_plan, "district_put": E.district_put, "district_remove": E.district_remove, "ground_paint": E.ground_paint, "line_check": E.line_check, "line_add": E.line_add, "line_edit": E.line_edit,
    "line_remove": E.line_remove, "line_template": E.line_template, "template_check": E.template_check, "decor_check": E.decor_check, "decor_add": E.decor_add, "decor_move": E.decor_move,
    "decor_remove": E.decor_remove,
    "zone_check": E.zone_check, "zone_add": E.zone_add, "zone_edit": E.zone_edit, "zone_remove": E.zone_remove,
    "spawn_check": E.spawn_check, "spawn_add": E.spawn_add, "spawn_edit": E.spawn_edit, "spawn_remove": E.spawn_remove,
    "object_check": E.object_check, "object_add": E.object_add, "object_edit": E.object_edit, "object_remove": E.object_remove,
    "own_tile_fit": E.own_tile_fit, "own_tile_add": E.own_tile_add, "own_tile_edit": E.own_tile_edit,
    "own_tile_remove": E.own_tile_remove,
    "bunker_furnish": E.bunker_furnish, "test": E.test_start, "tour": E.tour_start, "test_stop": E.test_stop, "closeup": E.closeup, "view": E.view,
    "mods_available": E.mods_available, "mod_open": E.mod_open, "mod_tiles_needed": E.mod_tiles_needed, "mod_tiles_ready": E.mod_tiles_ready, "mod_buildings": E.mod_buildings,
    "mod_building_preview": E.mod_building_preview, "mod_convert": E.mod_convert,
    "workshop_list": E.workshop_list, "workshop_download": E.workshop_download, "workshop_status": E.workshop_status, "workshop_info": E.workshop_info,
    "mod_convert_start": E.mod_convert_start, "mod_convert_status": E.mod_convert_status,
    "workshop_updates": E.workshop_updates,
    "house_move_check": E.house_move_check, "house_move": E.house_move, "house_move_remove": E.house_move_remove,
    "house_demolish_check": E.house_demolish_check, "house_demolish": E.house_demolish,
    "house_demolish_remove": E.house_demolish_remove,
    "photo_add": E.photo_add, "photo_edit": E.photo_edit, "photo_remove": E.photo_remove, "photo_search": E.photo_search, "photo_import": E.photo_import,
    "area_clear_check": E.area_clear_check, "area_clear": E.area_clear, "area_clear_remove": E.area_clear_remove,
    "check_mods": lambda dirs: __import__("pzwe.modcheck", fromlist=["check"]).check(list(dirs)),
    "mod_spawns": lambda dir: __import__("pzwe.modcheck", fromlist=["mod_spawns"]).mod_spawns(str(dir)),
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
        if getattr(self, "lang", "uk") == "en":  # the modules write Ukrainian; English is put in here
            from .i18n_en import translate
            obj = translate(obj)
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _file(self, f: Path, cache: bool = False):
        ctype = TYPES.get(f.suffix.lower(), "application/octet-stream")
        if ctype.startswith("text/") or ctype == "application/javascript":
            ctype += "; charset=utf-8"
        self._send(200, f.read_bytes(), ctype, cache)

    def _allowed(self) -> bool:
        """The local API is open to programs on this PC, not to web pages: a page on any site could otherwise
        call http://127.0.0.1:<port>. Host must be this server (no DNS rebinding); a browser request from
        another site carries a foreign Origin; embedded mode needs the host's token on every request."""
        port = self.server.server_address[1]
        if (self.headers.get("Host") or "").lower() not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return False
        if STATE["token"]:
            return hmac.compare_digest(self.headers.get(TOKEN_HEADER) or "", STATE["token"])
        origin = self.headers.get("Origin")
        if not origin and self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site") and self.headers.get("Sec-Fetch-Mode") != "navigate":
            return False  # a picture or a script on a page of another site
        return not origin or origin.lower() in (f"http://127.0.0.1:{port}", f"http://localhost:{port}") \
            or origin in STATE["origins"]

    def _route(self, method: str):
        if not self._allowed():
            n = int(self.headers.get("Content-Length") or 0)
            if 0 < n <= MAX_BODY:
                self.rfile.read(n)  # read the refused body: otherwise Windows resets the connection
            self.close_connection = True
            return self._send(403, b"forbidden", "text/plain")
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        self.lang = (self.headers.get("X-PZWE-Lang") or q.pop("lang", None) or "uk").lower()
        parts = [p for p in u.path.split("/") if p]
        try:
            if method == "GET" and (not parts or parts[0] == "index.html"):
                return self._send(200, page(self.lang), "text/html; charset=utf-8")
            if method == "GET" and parts[0] == "static":
                f = (STATIC / "/".join(parts[1:])).resolve()
                if STATIC.resolve() in f.parents and f.is_file():
                    return self._file(f)
                return self._send(404, b"not found", "text/plain")
            if method == "GET" and parts[0] == "tile" and len(parts) == 4:
                data = E.tile(int(parts[1]), int(parts[2]), int(parts[3].split(".")[0]))
                return self._send(200, data or _EMPTY_PNG, "image/png", cache=True)
            if method == "GET" and parts[0] == "city_tile" and len(parts) == 6:  # a town made by the program (bigmap.py)
                from . import bigmap
                return self._send(200, bigmap.picture(parts[1], parts[2], int(parts[3]), int(parts[4]), int(parts[5].split(".")[0])) or _EMPTY_PNG, "image/png", cache=True)
            if method == "GET" and parts[0] == "city_view" and len(parts) == 2:  # the whole map as the game shows it (cityview.py)
                from . import cityview
                f = cityview.file(parts[1], q.get("part") == "1")
                return self._file(f) if f.is_file() else self._send(404, b"not found", "text/plain")
            if method == "GET" and parts[0] == "place_tile" and len(parts) == 4:  # a picture of OpenStreetMap, only after a yes
                return self._send(200, E.place_tile(int(parts[1]), int(parts[2]), int(parts[3].split(".")[0]), q.get("agree") == "1"), "image/png", cache=True)
            if method == "GET" and parts[0] == "sprite":  # one game tile as a picture
                from .tileprops import EXTRA  # own tiles may change under the same name
                return self._send(200, E.sprite(q["name"], bool(q.get("whole"))) or _EMPTY_PNG, "image/png",
                                  cache=q["name"].rpartition("_")[0] not in EXTRA)
            if method == "GET" and parts[0] in ("model_mesh", "model_texture", "model_thumb"):  # pzwe/models.py
                from . import models
                if parts[0] == "model_thumb":
                    f = models.thumbs([q["id"]], q.get("mod")).get(q["id"])
                    return self._file(Path(f), cache=True) if f else self._send(200, _EMPTY_PNG, "image/png")
                kind = "application/octet-stream" if parts[0] == "model_mesh" else "image/png"
                return self._send(200, (models.mesh if parts[0] == "model_mesh" else models.texture)(q["id"], q.get("mod")), kind, cache=True)
            if method == "GET" and parts[0] == "model_look":
                return self._file(Path(E.model_look(q["id"], q.get("mod", ""), int(q.get("rot", 0)), float(q.get("scale", 1)), q.get("item") == "1")["file"]), cache=True)
            if method == "GET" and parts[0] == "photo":  # pzwe/photos.py
                return self._file(E.photo(q["mod_id"], q["id"]))
            if method == "GET" and parts[0] == "inside_picture":  # pzwe/inside.py
                return self._file(inside.picture(q["kind"], q["id"], int(q.get("z", 0)), q.get("walls", "low"), q.get("slug", "")), cache=q["kind"] == "house")
            if method == "GET" and parts[0] == "house_preview":
                return self._file(Path(E.house_preview(q["id"])), cache=True)
            if method == "GET" and parts[0] == "preview":
                return self._file(Path(E.catalog_preview(q["name"], int(q.get("level", 0)))), cache=not q["name"].startswith("we_"))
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
                    if n > MAX_BODY:
                        # read it away first (Windows resets a socket closed with unread data, and the client would
                        # see a broken connection instead of this answer); past 512 MB just drop the connection
                        left = n if n <= 16 * MAX_BODY else 0
                        while left > 0:
                            left -= len(self.rfile.read(min(left, 1 << 16)) or b"x" * left)
                        self.close_connection = True
                        raise HttpError(413, "Запит завеликий (понад 32 МБ)")
                    try:
                        body = json.loads(self.rfile.read(n) or b"{}")
                    except ValueError as e:  # not JSON, or not UTF-8
                        raise HttpError(400, f"Тіло запиту — не JSON: {e}") from None
                    if not isinstance(body, dict):
                        raise HttpError(400, "Тіло запиту має бути об'єктом JSON")
                    return self._json(POST[name](**body))
            self._send(404, b"not found", "text/plain")
        except HttpError as e:
            self._json({"error": str(e)}, e.code)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._json({"error": str(e)}, 500)

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")


# not from Python's mimetypes: it reads the whole registry of Windows, in every thread that asks at the start, and other programs change it
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".json": "application/json", ".txt": "text/plain", ".ico": "image/x-icon", ".svg": "image/svg+xml",
         ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif", ".woff2": "font/woff2", ".wasm": "application/wasm",
         ".ogg": "audio/ogg", ".wav": "audio/wav", ".mp3": "audio/mpeg", ".mp4": "video/mp4", ".webm": "video/webm", ".pdf": "application/pdf", ".zip": "application/zip"}


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # on Windows it would let two copies of the program share a port
    request_queue_size = 128   # the default 5 drops connections when the page asks for many things at once


def serve(port: int = E.APP_PORT) -> ThreadingHTTPServer:
    srv = Server(("127.0.0.1", port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    threading.Thread(target=worldvec.vec, daemon=True).start()   # warm up the map data
    return srv


def _embedded(a) -> int:
    """Run for a host program. Contract (docs/INTEGRATION.md): the host passes PZWE_TOKEN in the environment
    and --parent-pid; the editor prints one line `PZWE_READY {json}` to stdout (and writes --ready-file),
    then serves until the host ends or calls POST /api/shutdown."""
    STATE["embedded"] = True
    given = os.environ.pop("PZWE_TOKEN", "")  # popped: the game and other children do not inherit it
    STATE["token"] = given or secrets.token_urlsafe(32)
    if a.parent_pid:
        _watch_parent(a.parent_pid)
    port = a.port if a.port != E.APP_PORT else 0  # the default fixed port belongs to the standalone window
    srv = serve(port)
    leftovers.later()
    from .config import ZOMBOID_ROOT
    from .placement import MODS_DIR
    # work: where the editor keeps PZ Mapping Tools, caches and projects (PZWE_ZOMBOID_ROOT sets it);
    # mods_dir: where it builds mods (the «install» message names a folder inside it)
    ready = {**version_info(), "port": srv.server_address[1], "pid": os.getpid(),
             "work": str(ZOMBOID_ROOT), "mods_dir": str(MODS_DIR)}
    if not given:
        ready["token"] = STATE["token"]  # the host did not choose one: tell it (stdout and the file are its own)
    if a.ready_file:  # first the file, then the line: a host that waits for the line may read the file at once
        f = Path(a.ready_file)
        tmp = f.with_suffix(f.suffix + ".tmp")
        tmp.write_text(json.dumps(ready), encoding="utf-8")
        os.replace(tmp, f)  # the host never reads a half-written file
    try:
        print("PZWE_READY " + json.dumps(ready), flush=True)
    except (OSError, ValueError, AttributeError):
        pass  # no stdout (a windowed exe started without pipes): the ready file still works
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    srv.shutdown()
    return 0


def _window(url: str) -> list[str]:
    """The command that opens the editor in a window of its own. Its own profile: closing the window ends the app, and the person's Edge is
    not touched. Edge signs a new profile in with the account of Windows and brings all the person's extensions there, and those open pages
    of their own beside the editor: so no extensions and no sync in this window."""
    profile = RUNS_DIR / "_worlded-app-window"
    profile.mkdir(parents=True, exist_ok=True)
    return [str(EDGE), f"--app={url}", f"--user-data-dir={profile}", "--window-size=1500,950", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--disable-sync", "--disable-background-mode"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Редактор світу (Project Zomboid)")
    ap.add_argument("--port", type=int, default=E.APP_PORT)
    ap.add_argument("--no-window", action="store_true")
    ap.add_argument("--open", default="", help="query for the page: mod=..&x=..&y=..")
    ap.add_argument("--embedded", action="store_true",
                    help="started by another program: no window, free port (--port 0), token from PZWE_TOKEN")
    ap.add_argument("--parent-pid", type=int, default=0, help="exit when this process ends")
    ap.add_argument("--ready-file", default="", help="write {port, api, version, pid} here when ready")
    ap.add_argument("--allow-origin", action="append", default=[], help="another page origin allowed to call the API")
    a = ap.parse_args(argv)
    STATE["origins"] = set(a.allow_origin)
    if a.embedded:
        return _embedded(a)
    url = f"http://127.0.0.1:{a.port}/" + (f"?{a.open}" if a.open else "")
    if E.app_running(a.port) and not a.no_window:  # already running: just open one more window on it
        if EDGE.exists():
            subprocess.run(_window(url))
        else:
            import webbrowser
            webbrowser.open(url)
        return 0
    srv = serve(a.port)
    leftovers.later()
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
        subprocess.run(_window(url))
    srv.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
