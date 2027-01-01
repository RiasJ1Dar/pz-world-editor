"""Where the drawn buildings of real towns are kept on this computer: one small database for a version of the program.

A big town has more than ten thousand of them. As files of their own in one folder they took longer to open than to use, and those of
older versions stayed for ever. Everything here may be lost at any time: what is not on the shelf is drawn again."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import zlib
from contextlib import closing
from pathlib import Path

OLD = 14 * 86400  # seconds the buildings of another version are left: another copy of the program may still use them
_tidied: set[Path] = set()


def _open(f: Path) -> sqlite3.Connection:
    """For one question only: nothing stays open, so the folder can be moved or removed."""
    db = sqlite3.connect(f, timeout=30, isolation_level=None)
    try:
        db.execute("PRAGMA journal_mode=PERSIST")  # a helper may be stopped at any moment
        db.execute("PRAGMA synchronous=OFF")
    except sqlite3.Error:
        db.close()
        raise
    return db


def _broken(f: Path, e: sqlite3.Error) -> None:
    if not isinstance(e, sqlite3.OperationalError):  # not a database any more; a busy one or a full disk is another matter
        for p in (f, f.with_name(f.name + "-journal")):
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass


def _ask(f: Path, what: str, *args) -> list[tuple]:
    if not f.is_file():
        return []
    try:
        with closing(_open(f)) as db:
            return db.execute(what, args).fetchall()
    except sqlite3.Error as e:
        _broken(f, e)
        return []


def get(f: Path, name: str) -> dict | None:
    for (z,) in _ask(f, "SELECT plan FROM drawn WHERE name = ?", name):
        try:
            return json.loads(zlib.decompress(z))
        except (ValueError, zlib.error):
            return None
    return None


def names(f: Path) -> dict[str, bool]:
    """All that is here: {name: is it simpler than the real building}"""
    return {n: bool(v) for n, v in _ask(f, "SELECT name, less FROM drawn")}


def put(f: Path, name: str, plan: dict, less: bool = False) -> bool:
    """-> was there a place for it: a full or a read-only disk stops nothing, but it has to be told"""
    z = zlib.compress(json.dumps(plan, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 1)
    try:
        if not f.is_file():
            f.parent.mkdir(parents=True, exist_ok=True)
        with closing(_open(f)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS drawn (name TEXT PRIMARY KEY, less INTEGER, plan BLOB) WITHOUT ROWID")
            db.execute("INSERT OR REPLACE INTO drawn VALUES (?, ?, ?)", (name, int(less), z))
        return True
    except sqlite3.Error as e:
        _broken(f, e)
    except OSError:
        pass
    return False


def tidy(f: Path, wait: bool = False) -> None:
    """Remove what older versions left beside f, once in a run of the program and without holding anybody up."""
    if f in _tidied:
        return
    _tidied.add(f)

    def work() -> None:
        try:
            for p in f.parent.glob("own-*"):
                if not p.name.startswith(f.name) and p.is_file() and time.time() - p.stat().st_mtime > OLD:
                    p.unlink(missing_ok=True)
        except OSError:
            pass
    t = threading.Thread(target=work, daemon=True)
    t.start()
    if wait:
        t.join()
