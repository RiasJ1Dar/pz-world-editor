"""Backups made before every change.

A file `dir/name` is copied to `<backup dir of dir>/<stamp>/name` before it is changed. One stamp groups all
files of one operation, so a multi-file change (for example importing a lot triplet) can be restored at once.

The backup dir of a folder is `dir/.worlded-mcp-backup`, except inside a mod (ZOMBOID_ROOT\\mods): there it is
`ZOMBOID_ROOT\\temp\\worlded-backups\\<the folder's path under mods>`. A backup must never sit in a mod: the game
runs every .lua under media/lua, sub-folders included, so an old Basements.lua in a backup would run too
(found 17.12.2026), and a published mod would carry its backups.
"""
from __future__ import annotations

import datetime as _dt
import filecmp
import os
import re
import shutil
from pathlib import Path

from .config import BACKUP_DIR_NAME, ZOMBOID_ROOT, check_writable

MODS_ROOT = ZOMBOID_ROOT / "mods"
MOD_BACKUPS = ZOMBOID_ROOT / "temp" / "worlded-backups"
KEEP = 20  # backups kept per mod folder (temp\worlded-backups); older ones are removed
_STAMP = re.compile(r"^\d{8}-\d{6}(-\d+)?$")


def _stamps(root: Path) -> list[Path]:
    """The backup (stamp) folders of a backup dir, oldest first."""
    return sorted(d for d in root.iterdir() if d.is_dir() and _STAMP.match(d.name)) if root.is_dir() else []


def _store(src: Path, dest: Path) -> None:
    """Copy `src` to `dest`; when the newest earlier backup of that file is the same, a hard link to it instead
    (one copy on disk; lots of a moved house are tens of MB and most saves do not change them)."""
    prev = next((d / src.name for d in reversed(_stamps(dest.parent.parent))
                 if d != dest.parent and (d / src.name).is_file()), None)
    if prev and prev.stat().st_size == src.stat().st_size and filecmp.cmp(prev, src, shallow=False):
        try:
            os.link(prev, dest)
            return
        except OSError:
            pass
    shutil.copy2(src, dest)


def prune(root: Path, keep: int = KEEP) -> list[str]:
    """Remove all but the newest `keep` backups of a mod folder's backup dir (only under temp\\worlded-backups)."""
    root = Path(root).resolve()
    try:
        root.relative_to(MOD_BACKUPS.resolve())
    except ValueError:
        return []
    old = _stamps(root)[:-keep] if keep > 0 else []
    for d in old:
        shutil.rmtree(d, ignore_errors=True)
    return [d.name for d in old]


def dedupe(root: Path = MOD_BACKUPS) -> dict:
    """Replace identical copies in backups by hard links to one file (the newest backups stay readable as before)."""
    saved = linked = 0
    for dirpath, _dirs, _files in os.walk(root):
        stamps = _stamps(Path(dirpath))
        last: dict[str, Path] = {}
        for d in stamps:
            for f in d.iterdir():
                if not f.is_file():
                    continue
                prev = last.get(f.name)
                if prev and not os.path.samefile(prev, f) and prev.stat().st_size == f.stat().st_size \
                        and filecmp.cmp(prev, f, shallow=False):
                    size = f.stat().st_size
                    tmp = f.with_name(f.name + ".tmp-link")
                    os.link(prev, tmp)
                    tmp.replace(f)
                    saved += size
                    linked += 1
                last[f.name] = f
    return {"linked": linked, "bytes_saved": saved}


def new_stamp() -> str:
    return _dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]


def backup_dir(folder) -> Path:
    """Where the backups of the files in `folder` go."""
    folder = Path(folder).resolve()
    try:
        rel = folder.relative_to(MODS_ROOT.resolve())
    except ValueError:
        return folder / BACKUP_DIR_NAME
    return MOD_BACKUPS / rel


def backup_files(paths, stamp: str | None = None, prune_old: bool = True) -> dict:
    """Copy existing files into their folder's backup dir. Returns {stamp, files}."""
    stamp = stamp or new_stamp()
    saved, roots = [], set()
    for raw in paths:
        p = check_writable(raw)
        if not p.is_file():
            continue
        dest_dir = backup_dir(p.parent) / stamp
        dest_dir.mkdir(parents=True, exist_ok=True)
        _store(p, dest_dir / p.name)
        saved.append(str(dest_dir / p.name))
        roots.add(dest_dir.parent)
    for r in (roots if prune_old else ()):
        prune(r)
    return {"stamp": stamp, "files": saved}


def write_text_with_backup(path, text: str, stamp: str | None = None, newline: str = "\n") -> dict:
    p = check_writable(path)
    info = backup_files([p], stamp)
    tmp = p.with_name(p.name + ".tmp-worlded-mcp")
    with open(tmp, "w", encoding="utf-8", newline=newline) as f:
        f.write(text)
    tmp.replace(p)
    return info


def list_backups(path) -> list[dict]:
    """Backups for a file, or for every file of a folder, newest first."""
    p = Path(path).resolve()
    folder = p if p.is_dir() else p.parent
    root = backup_dir(folder)
    if not root.is_dir():
        return []
    out = []
    for stamp_dir in sorted((d for d in root.iterdir() if d.is_dir()), reverse=True):
        files = [f.name for f in stamp_dir.iterdir() if f.is_file()]
        if p.is_file():
            files = [f for f in files if f == p.name]
        if files:
            out.append({"stamp": stamp_dir.name, "files": sorted(files)})
    return out


def restore_backup(path, stamp: str) -> dict:
    """Restore the files saved under `stamp` (for a file: only that file).

    The current versions are backed up first, so a restore can itself be undone."""
    p = Path(path).resolve()
    folder = p if p.is_dir() else p.parent
    src_dir = backup_dir(folder) / stamp
    if not src_dir.is_dir():
        raise FileNotFoundError(f"no backup {stamp} for {folder}")
    names = [p.name] if p.is_file() or (not p.is_dir() and p.suffix) else [f.name for f in src_dir.iterdir() if f.is_file()]
    targets = [folder / n for n in names if (src_dir / n).is_file()]
    if not targets:
        raise FileNotFoundError(f"backup {stamp} has none of {names}")
    undo = backup_files(targets, prune_old=False)  # keep the backup being restored
    for t in targets:
        check_writable(t)
        shutil.copy2(src_dir / t.name, t)
    from . import crowd
    crowd.forget(folder)
    return {"restored": [str(t) for t in targets], "from": stamp, "previous_saved_as": undo["stamp"]}


def move_mod_backups(mods_root: Path = MODS_ROOT, dry_run: bool = True) -> dict:
    """Move the old in-mod backup folders (<mod>/**/.worlded-mcp-backup) to temp\\worlded-backups. Nothing is
    deleted: a folder lands at <its parent's path under mods>/<stamp>/... unchanged, nested old backups included."""
    moved, size = [], 0
    for d in sorted(mods_root.rglob(BACKUP_DIR_NAME)):
        if not d.is_dir() or any(part == BACKUP_DIR_NAME for part in d.relative_to(mods_root).parts[:-1]):
            continue  # nested ones travel with their outer folder
        dest = backup_dir(d.parent)
        n = sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
        moved.append({"from": str(d), "to": str(dest), "bytes": n})
        size += n
        if not dry_run:
            dest.mkdir(parents=True, exist_ok=True)
            for stamp_dir in d.iterdir():
                target = dest / stamp_dir.name
                if target.exists():
                    target = dest / (stamp_dir.name + "-moved")
                shutil.move(str(stamp_dir), str(target))
            d.rmdir()
    return {"dry_run": dry_run, "folders": len(moved), "bytes": size, "moved": moved}
