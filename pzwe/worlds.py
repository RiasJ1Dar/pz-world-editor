"""The worlds on this computer that already use a mod: can its changes just be added, must the places seen before be made again, or does
it take a new world. Looking only reads; renew() and refresh() work on the user's double yes in the window and keep the old files."""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from . import config, savefix

OLD = "worlded-old-worlds"  # beside Saves: whole worlds put away by renew()
MULTI = "Multiplayer"


def _mods(save: Path) -> set[str]:
    """The mods a world is played with: mods.txt of a single player's world, Mods= of the server for a world hosted from the game."""
    f = save / "mods.txt"
    if f.exists():
        return {q.strip().lstrip("\\") for q in re.findall(r"^\s*mod\s*=\s*([^,\r\n]+)", f.read_text(encoding="utf-8", errors="replace"), re.M)}
    ini = save.parents[2] / "Server" / f"{save.name}.ini"
    if save.parent.name == MULTI and ini.exists():
        line = next((v for v in ini.read_text(encoding="utf-8", errors="replace").splitlines() if v.startswith("Mods=")), "Mods=")
        return {q.strip().lstrip("\\") for q in line[5:].split(";") if q.strip()}
    return set()


def _saves(profile: Path) -> list[Path]:
    return [d for d in sorted((profile / "Saves").glob("*/*")) if d.is_dir() and (d / "map").is_dir()]


def stamp(root: Path, mod_id: str, profile: Path | None = None) -> None:
    """Before a mod goes into the game: since when the game has this very map and these zones (kept while they do not change)."""
    f = Path(root) / "42" / savefix.RESET_FILE
    if not f.exists():
        return
    pl, old = json.loads(f.read_text(encoding="utf-8")), _seen(mod_id, Path(profile or config.PLAYER_PROFILE))
    pl["seen"] = {k: old[k] if (old.get(k) or {}).get("id") == i else {"id": i, "at": int(time.time())}
                  for k, i in pl.get("ids", {}).items() if i}
    f.write_text(json.dumps(pl, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


def _seen(mod_id: str, profile: Path) -> dict:
    """Since when the game has the map and the zones of a mod. One copied into the game by hand has no such note: the time of its file."""
    f = profile / "mods" / mod_id / "42" / savefix.RESET_FILE
    try:
        pl, q = json.loads(f.read_text(encoding="utf-8")), f.stat()
        at = int(max(q.st_mtime, getattr(q, "st_birthtime", 0)))
        return pl.get("seen") or {k: {"id": i, "at": at} for k, i in pl.get("ids", {}).items() if i}
    except (OSError, ValueError):
        return {}


def _for(d: Path, mod_id: str, pl: dict) -> dict:
    """What the mod changes for this world: less when the world was made with the map already in the game."""
    at = [d.stat().st_mtime, getattr(d.stat(), "st_birthtime", d.stat().st_mtime)]
    if (f := d / "map_basements.bin").exists():  # written when a world is made
        at.append(f.stat().st_mtime)
    return savefix.later(pl, _seen(mod_id, d.parents[2]), min(at))


def look(mod_id: str, pl: dict, profile: Path | None = None) -> list[dict]:
    """The worlds with this mod: {mode, name, server, played (time of the last play), level, visited, basements, why} (savefix.check)."""
    out = []
    for d in _saves(Path(profile or config.PLAYER_PROFILE)):
        if mod_id in _mods(d):
            q = savefix.check(d, _for(d, mod_id, pl))
            at = max((f.stat().st_mtime for f in (d / "map_t.bin", d / "players.db", d) if f.exists()), default=0)
            out.append({"mode": d.parent.name, "name": d.name, "server": d.parent.name == MULTI, "played": int(at), **q})
    return sorted(out, key=lambda q: -q["played"])


def _find(mode: str, name: str, mod_id: str, profile: Path) -> Path:
    d = next((d for d in _saves(profile) if d.parent.name == mode and d.name == name), None)
    if not d:
        raise ValueError(f"Немає такого світу: {name}")
    if d.is_symlink() or d.is_junction():
        raise PermissionError(f"{d}: це посилання на іншу теку, його не чіпаємо")
    if mod_id not in _mods(d):
        raise ValueError(f"У світі «{name}» немає цього мода")
    return d


def _free(d: Path) -> None:
    """The game or a server that has the world open holds its files."""
    for f in (d / "players.db", d / "vehicles.db", d / "map_t.bin"):
        if f.exists():
            try:
                f.rename(f)
            except OSError:
                raise ValueError("Світ зараз відкритий: закрийте гру або сервер і спробуйте ще раз") from None


def renew(mode: str, name: str, mod_id: str, sure: str = "", profile: Path | None = None) -> dict:
    """Put a world away so that the game makes it anew. sure: the name of the world once more (the second yes). Nothing is erased: the
    old world goes to <profile>\\worlded-old-worlds\\<mode>\\<name>-<time>."""
    if sure != name:
        raise ValueError("Перестворення світу треба підтвердити двічі")
    root = Path(profile or config.PLAYER_PROFILE)
    d = _find(mode, name, mod_id, root)
    _free(d)
    to = root / OLD / mode / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}"
    to.parent.mkdir(parents=True, exist_ok=True)
    try:
        d.rename(to)
    except OSError:
        raise ValueError("Світ зараз відкритий: закрийте гру або сервер і спробуйте ще раз") from None
    return {"name": name, "server": mode == MULTI, "moved": str(to)}


def refresh(mode: str, name: str, mod_id: str, pl: dict, profile: Path | None = None) -> dict:
    """Let a world take the changes of the mod: the chunks seen before are forgotten (the game makes them again) and new basements are
    written in. The files it touches are copied first."""
    root = Path(profile or config.PLAYER_PROFILE)
    d = _find(mode, name, mod_id, root)
    _free(d)
    pl = _for(d, mod_id, pl)
    files = savefix.visited(d, pl) + [f for f in (d / "map_basements.bin",) if f.exists()]
    back = root / OLD / mode / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}-chunks"
    for f in files:
        to = back / f.relative_to(d)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, to)
    r = savefix.apply(d, pl, dry_run=False, allowed=True)
    return {"name": name, "chunks": len(r["chunks_deleted"]), "basements": len(r["basements"]["added"]), "refused": r["basements"]["refused"],
            "backup": str(back)}


def plan(mod_id: str) -> dict:
    from . import placement
    f = placement.MODS_DIR / mod_id / "42" / savefix.RESET_FILE
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else savefix.plan(placement.open_project(mod_id))
