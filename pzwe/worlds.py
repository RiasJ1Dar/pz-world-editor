"""The worlds on this computer that already use a mod: can its changes just be added, must the places seen before be made again, or does
it take a new world. Looking only reads; renew() and refresh() work on the user's double yes in the window and keep the old files.

A single player's world keeps the list of its maps in map_ver.bin from the day it was made: a map that came later is not read at
all, not even where nobody was, until its folder is written into that list (refresh). A server has the list in Map= of its .ini."""
from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import time
from pathlib import Path

from . import config, savefix, worldcopies
from .basecell import MAP as OWN

OLD = worldcopies.OLD
MULTI = "Multiplayer"
NOTE = "worlded.json"  # in a world: {mod id: {map, zones, marks}} of the plan (savefix.plan) that refresh() has brought into it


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


def _list(save: Path) -> list[str] | None:
    """The map folders a world reads. None: not known, or all there are (DEFAULT)."""
    f, ini = save / "map_ver.bin", save.parents[2] / "Server" / f"{save.name}.ini"
    if save.parent.name == MULTI:
        line = next((v[4:] for v in ini.read_text(encoding="utf-8", errors="replace").splitlines() if v.startswith("Map=")), "") if ini.exists() else ""
    else:
        b = f.read_bytes() if f.exists() else b""
        n = int.from_bytes(b[4:8], "big")
        line = b[8:8 + 2 * n].decode("utf-16-be", errors="replace") if len(b) >= 8 + 2 * n else ""
    out = [q.strip() for q in line.split(";") if q.strip()]
    return None if not out or out == ["DEFAULT"] else out


def _with_maps(save: Path, maps: list[str]) -> bytes:
    """map_ver.bin with this list: int version, int length, UTF-16BE; before version 244 more text follows."""
    b, line = (save / "map_ver.bin").read_bytes(), ";".join(maps).encode("utf-16-be")
    n = int.from_bytes(b[4:8], "big")
    return b[:4] + (len(line) // 2).to_bytes(4, "big") + line + b[8 + 2 * n:]


def _folders(mod_id: str, profile: Path) -> list[str]:
    """The map folders of the mod in the game that lie over the game's map (not worlds of their own)."""
    from . import newmap
    return [d.name for d in sorted((profile / "mods" / mod_id / "42" / "media" / "maps").glob("*")) if (d / "map.info").exists() and not newmap.alone(d)]


def _missing(d: Path, mod_id: str) -> list[str]:
    """The map folders of the mod that this world does not read."""
    has = _list(d)
    return [] if has is None else [m for m in _folders(mod_id, d.parents[2]) if m not in has]


def _marks(pl: dict) -> dict:
    """What a plan puts on each chunk (one written before 0.7.1 only names them)."""
    return pl.get("marks") or {f"{x},{y}": "" for x, y in pl.get("chunks", []) + pl.get("inside", [])}


def _note(d: Path) -> dict:
    try:
        return json.loads((d / NOTE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _saves(profile: Path) -> list[Path]:
    return [d for d in sorted((profile / "Saves").glob("*/*")) if d.is_dir() and (d / "map").is_dir()]


def _where(profile: Path) -> str:
    """Which game a note is about: a mod carried to a server takes the note of its maker's computer along."""
    return hashlib.sha1(os.path.normcase(os.path.abspath(profile)).encode()).hexdigest()[:12]


def stamp(root: Path, mod_id: str, profile: Path | None = None) -> None:
    """Before a mod goes into the game: since when the game has this very map and these zones (kept while they do not change)."""
    f = Path(root) / "42" / savefix.RESET_FILE
    if not f.exists():
        return
    pl, old = json.loads(f.read_text(encoding="utf-8")), _seen(mod_id, Path(profile or config.PLAYER_PROFILE))
    pl["seen"] = {k: old[k] if (old.get(k) or {}).get("id") == i else {"id": i, "at": int(time.time())}
                  for k, i in pl.get("ids", {}).items() if i}
    pl["where"] = _where(Path(profile or config.PLAYER_PROFILE))
    f.write_text(json.dumps(pl, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


def _seen(mod_id: str, profile: Path) -> dict:
    """Since when the game has the map and the zones of a mod. One copied into the game by hand has no such note: the time of its file."""
    f = profile / "mods" / mod_id / "42" / savefix.RESET_FILE
    try:
        pl, q = json.loads(f.read_text(encoding="utf-8")), f.stat()
        at = int(max(q.st_mtime, getattr(q, "st_birthtime", 0)))
        ours = pl.get("where", _where(config.PLAYER_PROFILE)) == _where(profile)  # older notes: of the player's own game
        return ours and pl.get("seen") or {k: {"id": i, "at": at} for k, i in pl.get("ids", {}).items() if i}
    except (OSError, ValueError):
        return {}


def _for(d: Path, mod_id: str, pl: dict) -> dict:
    """What the mod changes for this world: less when the world was made with the map already in the game."""
    at = [d.stat().st_mtime, getattr(d.stat(), "st_birthtime", d.stat().st_mtime)]
    if (f := d / "map_basements.bin").exists():  # written when a world is made
        at.append(f.stat().st_mtime)
    if _missing(d, mod_id) or mod_id not in _mods(d):
        return pl  # made with the mod in the game but not switched on, or before it: nothing of the map is there
    done, seen = _note(d).get(mod_id, {}), _seen(mod_id, d.parents[2])
    seen.update({k: {"id": i, "at": 0} for k, i in pl.get("ids", {}).items() if i and done.get(k) == i})
    out = savefix.later(pl, seen, min(at))
    if "marks" in done:  # brought up to date before: only what has changed since, also where the project has nothing any more
        old, new, whole = done["marks"], _marks(pl), set(map(tuple, out.get("cells", [])))
        diff = [tuple(map(int, c.split(","))) for c in old.keys() | new.keys() if old.get(c) != new.get(c)]
        out["chunks"] = sorted([x, y] for x, y in diff if (x // 32, y // 32) not in whole)
    return out


def look(mod_id: str, pl: dict, profile: Path | None = None, every: bool = False) -> list[dict]:
    """The worlds with this mod: {mode, name, server, played (time of the last play), level, visited, basements, why (savefix.check),
    maps: its map folders the world does not read yet, has: is the mod on in it}. every: a single player's worlds without it too."""
    out = []
    for d in _saves(Path(profile or config.PLAYER_PROFILE)):
        has = mod_id in _mods(d)
        if has or every and d.parent.name != MULTI:
            try:
                q = savefix.check(d, _for(d, mod_id, pl))
            except (OSError, ValueError, IndexError, struct.error):
                continue  # a broken world is not ours to judge
            q.update(maps=_missing(d, mod_id), has=has)
            if q["maps"] and OWN not in _list(d):
                q["why"], q["level"] = [{"id": "other", "text": "Цей світ зроблено на іншій карті, без карти гри."}], "new"
            elif (q["maps"] or not has) and q["level"] == "free":
                q["level"] = "old"
            at = max((f.stat().st_mtime for f in (d / "map_t.bin", d / "players.db", d) if f.exists()), default=0)
            out.append({"mode": d.parent.name, "name": d.name, "server": d.parent.name == MULTI, "played": int(at), **q})
    return sorted(out, key=lambda q: -q["played"])


def _find(mode: str, name: str, mod_id: str, profile: Path, add: bool = False) -> Path:
    d = next((d for d in _saves(profile) if d.parent.name == mode and d.name == name), None)
    if not d:
        raise ValueError(f"Немає такого світу: {name}")
    if d.is_symlink() or d.is_junction():
        raise PermissionError(f"{d}: це посилання на іншу теку, його не чіпаємо")
    if mod_id not in _mods(d) and not (add and mode != MULTI):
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
    to = worldcopies.folder(root, mode, name)
    to.parent.mkdir(parents=True, exist_ok=True)
    try:
        d.rename(to)
    except OSError:
        raise ValueError("Світ зараз відкритий: закрийте гру або сервер і спробуйте ще раз") from None
    return {"name": name, "server": mode == MULTI, "moved": str(to)}


def _needs(mod_id: str, profile: Path) -> list[str]:
    """The mod and those it does not work without: require= of its mod.info, Bunker Lift for a deep bunker when the game has it."""
    from . import basements
    root = profile / "mods" / mod_id / "42"
    info = (root / "mod.info").read_text(encoding="utf-8", errors="replace") if (root / "mod.info").exists() else ""
    out = [q.strip().lstrip("\\") for v in re.findall(r"^require=(.*)$", info, re.M) for q in v.split(",") if q.strip()]
    shop = config.GAME_DIR.parent.parent / "workshop" / "content" / "108600" / basements.LIFT_WORKSHOP_ID
    if next(root.glob("media/lua/shared/*/BunkerLiftData.lua"), None) and (shop.is_dir() or (profile / "mods" / basements.LIFT_MOD_ID).is_dir()):
        out.append(basements.LIFT_MOD_ID)
    return list(dict.fromkeys([*out, mod_id]))


def _with_mods(d: Path, ids: list[str]) -> bytes:
    """mods.txt of a world with these mods added, the way the game writes it."""
    f = d / "mods.txt"
    t = f.read_text(encoding="utf-8", errors="replace") if f.exists() else "VERSION = 1,\n\nmods\n{\n}\n\nmaps\n{\n}\n"
    m = re.search(r"^mods\s*\{[^}]*?(?=^\})", t, re.M)
    if not m:
        raise ValueError(f"Не вдалося прочитати список модів світу: {f}")
    slash = "\\" if re.search(r"^\s*mod\s*=\s*\\", m.group(), re.M) else ""
    return (t[:m.end()] + "".join(f"    mod = {slash}{i},\n" for i in ids) + t[m.end():]).encode("utf-8")


def _without_mods(d: Path, ids: list[str]) -> bytes:
    """mods.txt of a world without these mods."""
    t = (d / "mods.txt").read_text(encoding="utf-8", errors="replace")
    return re.sub(r"^[ \t]*mod\s*=\s*\\?(" + "|".join(map(re.escape, ids)) + r")\s*,[ \t]*\r?\n", "", t, flags=re.M).encode("utf-8")


def refresh(mode: str, name: str, mod_id: str, pl: dict, profile: Path | None = None, add: bool = False) -> dict:
    """Let a world take the changes of the mod: its map goes into the world's list of maps, the chunks seen before are forgotten (the
    game makes them again) and new basements are written in. add: switch the mod on in this world first. The files it touches are
    copied first; when anything fails they are put back (worldcopies.change), and worldcopies.restore undoes it later."""
    root = Path(profile or config.PLAYER_PROFILE)
    d = _find(mode, name, mod_id, root, add)
    _free(d)
    maps, note = _missing(d, mod_id), {**_note(d), mod_id: {**pl.get("ids", {}), "marks": _marks(pl)}}
    if maps and mode == MULTI:
        raise ValueError(f"Спершу додайте карту в налаштування сервера, рядок Map=: {';'.join(maps)}")
    if maps and OWN not in _list(d):
        raise ValueError("Цей світ зроблено на іншій карті, без карти гри.")
    pl = _for(d, mod_id, pl)
    mods = [i for i in _needs(mod_id, root) if i not in _mods(d)] if mode != MULTI else []
    r = savefix.apply(d, pl)  # only looks
    f = d / "map_basements.bin"
    have = savefix.read_basements(f.read_bytes())["placements"] if pl["basements"] and f.exists() else None
    no = {(q["name"], q["x"], q["y"]) for q in [*(have or []), *r["basements"]["refused"]]}
    added = [q for q in pl["basements"] if (q["name"], q["x"], q["y"]) not in no] if have is not None else []
    new = {NOTE: json.dumps(note, indent=1).encode("utf-8"), **({"map_ver.bin": _with_maps(d, maps + _list(d))} if maps else {}),
           **({"mods.txt": _with_mods(d, mods)} if mods else {}), **({f.name: savefix.merge(f.read_bytes(), added)[0]} if added else {})}
    back = worldcopies.folder(root, mode, name, "-chunks")
    worldcopies.change(d, back, new, savefix.visited(d, pl), {"mod": mod_id, "born": worldcopies.born(d), "maps": maps, "mods": mods, "note": _note(d).get(mod_id),
                                                             "basements": added, "plan": {k: pl[k] for k in ("chunks", "cells") if k in pl}})
    return {"name": name, "maps": maps, "mods": mods, "chunks": len(r["chunks_deleted"]), "basements": len(added), "refused": r["basements"]["refused"],
            "backup": str(back)}


def plan(mod_id: str) -> dict:
    from . import placement
    f = placement.MODS_DIR / mod_id / "42" / savefix.RESET_FILE
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else savefix.plan(placement.open_project(mod_id))
