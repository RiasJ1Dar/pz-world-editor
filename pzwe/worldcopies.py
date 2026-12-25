"""The copies worlds.py keeps of a player's worlds, and the way back. change() is the only thing that writes into a world: it copies
first, prepares every new file beside the old one, and puts all back when anything fails. restore() undoes the newest change of a world
(also after more play: only what the change has brought is taken out again) or brings back a world that was put away whole."""
from __future__ import annotations

import filecmp
import hashlib
import json
import re
import shutil
import time
from pathlib import Path

from . import config, savefix

OLD = "worlded-old-worlds"  # beside Saves
ABOUT = "worlded-copy.json"  # in the copy of changed files: what was changed, and whether it has been undone
SPARE = 20 * 10 ** 6  # bytes to leave free on the disk
NAME = re.compile(r"(.+)-(\d{8}-\d{6})(-chunks)?(-\d+)?")


def folder(root: Path, mode: str, name: str, end: str = "") -> Path:
    """A place for a new copy that is not there yet."""
    first = to = root / OLD / mode / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}{end}"
    n = 2
    while to.exists():
        to, n = first.with_name(f"{first.name}-{n}"), n + 1
    return to


def _put(b: bytes | Path, to: Path) -> Path:
    """The new file beside its place."""
    t = to.with_name(to.name + ".new")
    to.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(b, Path):
        shutil.copy2(b, t)
    else:
        t.write_bytes(b)
    return t


def _print(b: bytes) -> str:
    return hashlib.sha1(b).hexdigest()


def change(d: Path, back: Path, new: dict[str, bytes | Path], gone: list[Path], about: dict) -> None:
    """Write the new files into the world and take the gone ones out of it. What is touched is copied to `back` first."""
    had = [f for n in new if (f := d / n).exists()] + gone
    need = sum(f.stat().st_size for f in had) + sum(b.stat().st_size if isinstance(b, Path) else len(b) for b in new.values()) + SPARE
    if need > (free := shutil.disk_usage(d).free):
        raise ValueError(f"Світ не змінено. На диску замало місця для копії: потрібно {need // 10**6 + 1} МБ, вільно {free // 10**6} МБ")
    try:
        for f in had:
            to = back / f.relative_to(d)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, to)
        back.mkdir(parents=True, exist_ok=True)
        (back / ABOUT).write_text(json.dumps({**about, "at": int(time.time()), "files": [f.relative_to(d).as_posix() for f in had],
                                               "wrote": {n: _print(b) for n, b in new.items() if isinstance(b, bytes)}}), encoding="utf-8")
    except OSError as e:
        shutil.rmtree(back, ignore_errors=True)  # half a copy is none
        raise ValueError(f"Світ не змінено: не вдалося зробити копію ({e.strerror or e})") from None
    fresh = [d / n for n in new if not (d / n).exists()]
    try:
        ready = [(_put(b, d / n), d / n) for n, b in new.items()]
        for t, to in ready:
            config.swap(t, to)
        for f in gone:
            f.unlink()
    except OSError as e:
        bad = _undo(d, back, had, [d / n for n in new], fresh)
        if bad:
            raise ValueError(f"Світ змінено лише частково: файлів, які не вдалося повернути, {bad}. Не заходьте в нього: закрийте гру або сервер "
                             f"і скопіюйте файли назад із {back}") from None
        shutil.rmtree(back, ignore_errors=True)
        raise ValueError(f"Світ не змінено, старі файли повернуто: {e.strerror or e}") from None


def _undo(d: Path, back: Path, had: list[Path], new: list[Path], fresh: list[Path]) -> int:
    """Everything as it was, one file at a time; how many would not go back."""
    bad = 0
    for f in new:
        f.with_name(f.name + ".new").unlink(missing_ok=True)
    for f in fresh:
        try:
            f.unlink(missing_ok=True)
        except OSError:
            bad += 1
    for f in had:
        old = back / f.relative_to(d)
        try:
            if not f.exists() or not filecmp.cmp(old, f, shallow=False):
                config.swap(_put(old, f), f)
        except OSError:
            bad += 1
    return bad


def born(d: Path) -> int:
    """A world of the same name made later is another world."""
    return int(getattr(d.stat(), "st_birthtime", 0))


def _about(c: Path) -> dict:
    try:
        return json.loads((c / ABOUT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _bytes(d: Path) -> int:
    return sum(f.stat().st_size for f in d.rglob("*") if f.is_file())


def _of(root: Path, mode: str, name: str) -> list[tuple[Path, str, bool]]:
    """The copies of a world, the newest first: (folder, time, whole)."""
    out = []
    for c in (root / OLD / mode).glob("*"):
        if (m := NAME.fullmatch(c.name)) and m[1] == name and c.is_dir() and not c.is_symlink() and not c.is_junction():
            out.append((c, m[2] + f"{int((m[4] or '-1')[1:]):04}", not m[3]))
    return sorted(out, key=lambda q: q[1], reverse=True)


def _can(root: Path, mode: str, name: str) -> dict[str, str]:
    """What can be done with each copy of a world: '' it can come back now, else why not."""
    d, out, first = root / "Saves" / mode / name, {}, True
    for c, _, whole in _of(root, mode, name):
        a = _about(c)
        if whole:
            out[c.name] = ""
        elif not a:
            out[c.name] = "byhand"  # made before 0.7.2
        elif a.get("undone") or a.get("undo"):
            out[c.name] = "done"
        elif not d.is_dir() or a.get("born") != born(d):
            out[c.name] = "other"
        else:
            out[c.name], first = "" if first else "later", False
    return out


def copies(profile: Path | None = None) -> dict:
    """All copies: {copies: [{mode, name, copy, whole, at, bytes, why, mod}], bytes, folder}."""
    root = Path(profile or config.PLAYER_PROFILE)
    out, names = [], set()
    for c in (root / OLD).glob("*/*"):
        if m := NAME.fullmatch(c.name):
            names.add((c.parent.name, m[1]))
    for mode, name in sorted(names):
        can = _can(root, mode, name)
        for c, at, whole in _of(root, mode, name):
            out.append({"mode": mode, "name": name, "copy": c.name, "whole": whole, "at": int(time.mktime(time.strptime(at[:15], "%Y%m%d-%H%M%S"))),
                        "bytes": _bytes(c), "why": can[c.name], "mod": _about(c).get("mod", "")})
    return {"copies": sorted(out, key=lambda q: -q["at"]), "bytes": sum(q["bytes"] for q in out), "folder": str(root / OLD)}


def restore(mode: str, name: str, copy: str, sure: str = "", profile: Path | None = None) -> dict:
    """Bring a world back from a copy. sure: the name of the world once more. What is there now is kept as a copy too."""
    from . import worlds
    if sure != name:
        raise ValueError("Повернення світу треба підтвердити")
    root = Path(profile or config.PLAYER_PROFILE)
    if {mode, name} & {"", ".", ".."} or any(Path(q).name != q for q in (mode, name)):
        raise ValueError(f"Немає такого світу: {name}")
    can = _can(root, mode, name)
    if copy not in can:
        raise ValueError(f"Немає такої копії: {copy}")
    if can[copy]:
        raise ValueError({"byhand": "Цю копію зробила старіша версія програми, без опису змін: її можна повернути лише вручну, скопіювавши файли",
                          "done": "Цю копію вже повернуто", "other": "Ця копія належить іншому світу з такою самою назвою",
                          "later": "Спершу поверніть новішу копію цього світу"}[can[copy]])
    c, d = root / OLD / mode / copy, root / "Saves" / mode / name
    if d.is_symlink() or d.is_junction():
        raise PermissionError(f"{d}: це посилання на іншу теку, його не чіпаємо")
    if d.is_dir():
        worlds._free(d)
    if not NAME.fullmatch(copy)[3]:
        return {"name": name, "whole": True, "files": 0, "backup": _whole(root, mode, name, c, d)}
    a = _about(c)
    new: dict = {f: c / f for f in a["files"] if f.startswith("map/")}
    # whoever has gone there since the change saw it as the change has made it: such places are made anew as well
    gone = [f for f in savefix.visited(d, a["plan"]) if f.relative_to(d).as_posix() not in new]
    same = {n for n, p in a["wrote"].items() if n in a["files"] and (d / n).exists() and _print((d / n).read_bytes()) == p}  # nobody has written there since
    if a["basements"] and (f := d / "map_basements.bin").exists():
        new[f.name] = savefix.unmerge(f.read_bytes(), a["basements"])
    if a["maps"] and (d / "map_ver.bin").exists():
        new["map_ver.bin"] = worlds._with_maps(d, [m for m in worlds._list(d) or [] if m not in a["maps"]])
    if a["mods"] and (d / "mods.txt").exists():
        new["mods.txt"] = worlds._without_mods(d, a["mods"])
    new |= {n: c / n for n in same & new.keys()}
    note = worlds._note(d)
    note.pop(a["mod"], None)
    new[worlds.NOTE] = json.dumps(note | ({a["mod"]: a["note"]} if a["note"] else {}), indent=1).encode("utf-8")
    back = folder(root, mode, name, "-chunks")
    change(d, back, new, gone, {"mod": a["mod"], "undo": copy, "born": born(d)})
    (c / ABOUT).write_text(json.dumps(a | {"undone": int(time.time())}), encoding="utf-8")
    return {"name": name, "whole": False, "files": len([f for f in new if f.startswith("map/")]) + len(gone), "backup": str(back)}


def _whole(root: Path, mode: str, name: str, c: Path, d: Path) -> str:
    """A world put away comes back; the one that has its place now is put away instead."""
    away = folder(root, mode, name) if d.exists() else None
    try:
        if away:
            d.rename(away)
        try:
            c.rename(d)
        except OSError:
            if away:
                away.rename(d)
            raise
    except OSError:
        raise ValueError("Світ зараз відкритий: закрийте гру або сервер і спробуйте ще раз") from None
    return str(away) if away else ""
