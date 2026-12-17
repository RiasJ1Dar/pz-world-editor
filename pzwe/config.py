"""Paths and write-safety rules for the World Editor.

Every path can be overridden through environment variables (PZWE_*). Without them:
- the work folder (ZOMBOID_ROOT, with mods\\, temp\\runs\\, tools\\) is the folder above apps\\ when the editor
  lives in <work>\\apps\\world-editor-mcp, otherwise %USERPROFILE%\\PZWorldEditor;
- PZ Mapping Tools are expected in <work>\\tools\\PZ_Mapping_Tools;
- the game in the default Steam folder, the player's profile in %USERPROFILE%\\Zomboid (read only).
"""
from __future__ import annotations

import os
from pathlib import Path


def _env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name, default))


_APP = Path(__file__).resolve().parent.parent
_WORK = _APP.parent.parent if _APP.parent.name.lower() == "apps" else Path.home() / "PZWorldEditor"
ZOMBOID_ROOT = _env_path("PZWE_ZOMBOID_ROOT", str(_WORK))

EDITOR_ROOT = _env_path("PZWE_EDITOR_ROOT", str(ZOMBOID_ROOT / "tools" / "PZ_Mapping_Tools"))
WORLDED_EXE = EDITOR_ROOT / "bin" / "PZWorldEd.exe"
TILEZED_EXE = EDITOR_ROOT / "bin" / "TileZed.exe"
BUILDINGED_EXE = EDITOR_ROOT / "bin" / "BuildingEd.exe"
EDITOR_SETTINGS = EDITOR_ROOT / "settings"
EDITOR_LOGS = EDITOR_SETTINGS / "logs"
SHARED_INI = EDITOR_SETTINGS / "PZTools.ini"

GAME_DIR = _env_path("PZWE_GAME_DIR", r"C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid")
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


def shared_tiles_dir() -> str | None:
    """The Tiles folder the editors use (PZTools.ini, Paths/TilesDirectory)."""
    if not SHARED_INI.exists():
        return None
    for line in SHARED_INI.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("TilesDirectory="):
            return line.split("=", 1)[1].strip()
    return None
