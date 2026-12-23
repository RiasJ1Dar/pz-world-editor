"""What the program keeps only to be quicker the next time does not grow for ever: old files of its caches go when it starts."""
from __future__ import annotations

import threading
import time
from pathlib import Path

DAYS = 60       # an answer or a map file nobody asked for so long
HALF_DAYS = 7   # a download that was never finished


def sweep(folder: Path, days: float = DAYS, keep: tuple[str, ...] = ()) -> int:
    """Delete the files of a cache that are older; never those in the folders `keep`. Returns the bytes."""
    now, out = time.time(), 0
    if not folder.is_dir():
        return 0
    for f in folder.rglob("*"):
        try:
            if f.relative_to(folder).parts[0] in keep or f.is_symlink() or not f.is_file():
                continue
            s = f.stat()
            old = (now - max(s.st_mtime, s.st_atime)) / 86400
            if old > (HALF_DAYS if f.suffix in (".part", ".tmp", ".etag") else days):
                f.unlink()
                out += s.st_size
        except OSError:  # held by another copy of the program
            continue
    return out


def tidy() -> None:
    from . import basecell, osm
    sweep(osm.CACHE, keep=("files",))
    sweep(basecell.BLANK_DIR)


def later() -> None:
    """In the background, a while after the start."""
    def run():
        time.sleep(60)
        tidy()
    threading.Thread(target=run, daemon=True, name="leftovers").start()
