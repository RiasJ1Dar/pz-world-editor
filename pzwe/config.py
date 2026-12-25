"""Paths and write-safety rules for the World Editor.

Every path can be overridden through environment variables (PZWE_*). Without them:
- the work folder (ZOMBOID_ROOT, with mods\\, temp\\runs\\, tools\\) is the folder above apps\\ when the editor
  lives in <work>\\apps\\world-editor-mcp, otherwise %USERPROFILE%\\PZWorldEditor;
- PZ Mapping Tools are expected in <work>\\tools\\PZ_Mapping_Tools;
- the game in the default Steam folder, the player's profile in %USERPROFILE%\\Zomboid (read only).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name, default))


FROZEN = bool(getattr(sys, "frozen", False))  # running as PzWorldEditor.exe (PyInstaller)
# the program's folder (the exe's folder when frozen) and its bundled files (app\, pzwe\data\)
_APP = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
RES = Path(getattr(sys, "_MEIPASS", _APP))
MARKER = "PzWorldEditor.json"  # written by the installer next to the installed exe: that folder is the work folder
_marker: dict = {}
if FROZEN and (_APP / MARKER).exists():
    try:
        import json as _json
        _marker = _json.loads((_APP / MARKER).read_text(encoding="utf-8"))
    except ValueError:
        _marker = {}
if FROZEN and (_APP / MARKER).exists():
    _WORK = _APP
elif _APP.name.lower() == "apps":
    _WORK = _APP.parent
elif _APP.parent.name.lower() == "apps":
    _WORK = _APP.parent.parent
else:
    _WORK = Path.home() / "PZWorldEditor"
ZOMBOID_ROOT = _env_path("PZWE_ZOMBOID_ROOT", str(_WORK))

EDITOR_ROOT = _env_path("PZWE_EDITOR_ROOT", str(ZOMBOID_ROOT / "tools" / "PZ_Mapping_Tools"))
WORLDED_EXE = EDITOR_ROOT / "bin" / "PZWorldEd.exe"
TILEZED_EXE = EDITOR_ROOT / "bin" / "TileZed.exe"
BUILDINGED_EXE = EDITOR_ROOT / "bin" / "BuildingEd.exe"
EDITOR_SETTINGS = EDITOR_ROOT / "settings"
EDITOR_LOGS = EDITOR_SETTINGS / "logs"
SHARED_INI = EDITOR_SETTINGS / "PZTools.ini"

_STEAM_DEFAULT = Path(r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid")


def find_game() -> Path | None:
    """Project Zomboid in any Steam library (registry SteamPath + libraryfolders.vdf)."""
    roots = [Path(r"C:\Program Files (x86)\Steam")]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            roots.insert(0, Path(winreg.QueryValueEx(k, "SteamPath")[0]))
    except OSError:
        pass
    libs = []
    for r in roots:
        libs.append(r)
        vdf = r / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            import re
            libs += [Path(m.replace("\\\\", "\\")) for m in
                     re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="replace"))]
    for lib in libs:
        g = lib / "steamapps" / "common" / "ProjectZomboid"
        if (g / "projectzomboid.jar").exists():
            return g
    return None


GAME_FILE = ZOMBOID_ROOT / "PzWorldEditor.game.txt"  # the folder of the game a person chose in the window


def is_game(d: Path) -> bool:
    return (d / "projectzomboid.jar").exists()


def _chosen() -> Path | None:
    try:
        d = Path(GAME_FILE.read_text(encoding="utf-8").strip())
        return d if is_game(d) else None
    except (OSError, ValueError):
        return None


GAME_DIR = Path(os.environ["PZWE_GAME_DIR"]) if os.environ.get("PZWE_GAME_DIR") else _chosen() or Path(_marker["game_dir"]) \
    if _marker.get("game_dir") and Path(_marker["game_dir"], "projectzomboid.jar").exists() else (
    _STEAM_DEFAULT if _STEAM_DEFAULT.exists() else (find_game() or _STEAM_DEFAULT))
GAME_MAPS = GAME_DIR / "media" / "maps"
PLAYER_PROFILE = _env_path("PZWE_PLAYER_PROFILE", str(Path.home() / "Zomboid"))

RUNS_DIR = ZOMBOID_ROOT / "temp" / "runs"

# Folders where the bridge may change files. Everything else is read-only.
_default_roots = os.pathsep.join(
    str(ZOMBOID_ROOT / sub) for sub in ("mods", "projects", r"temp\runs", r"temp\worlded-imports")
)
WRITE_ROOTS = [Path(p) for p in os.environ.get("PZWE_WRITE_ROOTS", _default_roots).split(os.pathsep) if p]

# Never writable, even if listed in WRITE_ROOTS.
# (folders reached through junctions are caught too: check_writable compares the real paths)
FORBIDDEN_ROOTS = [GAME_DIR, GAME_DIR.parent.parent / "workshop" / "content" / "108600", PLAYER_PROFILE,
                   ZOMBOID_ROOT / "projects" / "translation-ua", ZOMBOID_ROOT / "tools" / "pzmod",
                   ZOMBOID_ROOT / "apps" / "server-config"]
FORBIDDEN_ROOTS += [Path(p) for p in os.environ.get("PZWE_PROTECTED", "").split(os.pathsep) if p]

BACKUP_DIR_NAME = ".worlded-mcp-backup"


class SafetyError(PermissionError):
    pass


def _resolve(path: str | os.PathLike) -> Path:
    return Path(os.path.abspath(os.fspath(path)))


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.relative_to(_resolve(root))
        return True
    except ValueError:
        return False


def check_writable(path: str | os.PathLike) -> Path:
    """Return the absolute path if the bridge may write it, else raise SafetyError."""
    p = _resolve(path)
    # junctions and symlinks: mods\UACompletionB42* point into projects\translation-ua, so check where
    # the path really leads too (realpath resolves the existing part of a path that does not exist yet)
    real = Path(os.path.realpath(p))
    for root in FORBIDDEN_ROOTS:
        real_root = Path(os.path.realpath(_resolve(root)))
        if _is_under(p, root) or _is_under(real, root) or _is_under(real, real_root):
            raise SafetyError(f"{p} is inside a protected folder ({root}); work on a copy in {RUNS_DIR}")
    if not any(_is_under(p, root) for root in WRITE_ROOTS):
        roots = "; ".join(str(r) for r in WRITE_ROOTS)
        raise SafetyError(f"{p} is outside the writable folders ({roots}). Copy it there first.")
    return p


def check_readable(path: str | os.PathLike) -> Path:
    p = _resolve(path)
    if not p.exists():
        raise FileNotFoundError(str(p))
    return p


TILES_DIR = _env_path("PZWE_TILES", str(ZOMBOID_ROOT / "tools" / "PZ_Tiles"))  # built by pzwe.tilesheets


def shared_tiles_dir() -> str | None:
    """The Tiles folder the editors use (PZTools.ini, Paths/TilesDirectory), else <work>\\tools\\PZ_Tiles."""
    if SHARED_INI.exists():
        for line in SHARED_INI.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("TilesDirectory="):
                v = line.split("=", 1)[1].strip()
                if v and Path(v).is_dir():
                    return v
    return str(TILES_DIR) if (TILES_DIR / "2x").is_dir() else None


def swap(new: Path, old: Path) -> None:
    """Put a finished file in the place of the old one; an antivirus may hold it for a moment."""
    import time
    for wait in (.05, .1, .2, .4, 0):
        try:
            new.replace(old)
            return
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)
