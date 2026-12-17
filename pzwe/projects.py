"""Finding editor projects (.pzw/.tbx/.tmx), lot folders and the game's map folders."""
from __future__ import annotations

import os
import re
from pathlib import Path

from .config import BACKUP_DIR_NAME, GAME_MAPS, RUNS_DIR, ZOMBOID_ROOT, check_readable

CELL = 256
CHUNK = 8
KINDS = {".pzw": "world", ".tbx": "building", ".tmx": "cell_map"}
SKIP_DIRS = {".git", "node_modules", "bin", "obj", "artifacts", "__pycache__", ".venv", BACKUP_DIR_NAME}
_LOT_RE = re.compile(r"^(-?\d+)_(-?\d+)\.lotheader$")


def default_roots() -> list[Path]:
    return [ZOMBOID_ROOT / "projects", ZOMBOID_ROOT / "mods", RUNS_DIR]


def list_projects(roots: list[str] | None = None, kinds: list[str] | None = None,
                  max_depth: int = 7, limit: int = 300) -> dict:
    """Editor files and lot folders under the given folders (default: projects, mods, temp\\runs)."""
    want = set(kinds or ["world", "building", "cell_map", "lots"])
    paths = [Path(r) for r in roots] if roots else default_roots()
    found: list[dict] = []
    truncated = False
    for root in paths:
        if not root.is_dir():
            continue
        base_depth = len(root.parts)
        for cur, dirs, files in os.walk(root):
            depth = len(Path(cur).parts) - base_depth
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")] if depth < max_depth else []
            lot_cells = 0
            for f in files:
                ext = os.path.splitext(f)[1].lower()
                if ext in KINDS and KINDS[ext] in want:
                    p = Path(cur) / f
                    found.append({"kind": KINDS[ext], "path": str(p), "bytes": p.stat().st_size})
                elif _LOT_RE.match(f):
                    lot_cells += 1
            if lot_cells and "lots" in want:
                sources = sum(1 for f in files if f.endswith(".lotheader.source"))
                found.append({"kind": "lots", "path": cur, "cells": lot_cells, "cells_with_text_sources": sources})
            if len(found) >= limit:
                truncated = True
                break
        if truncated:
            break
    return {"roots": [str(p) for p in paths], "items": found[:limit], "truncated": truncated}


def _map_info(folder: Path) -> dict:
    f = folder / "map.info"
    out = {}
    if f.exists():
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                out.setdefault(k.strip(), v.strip())
    return out


def list_game_maps(maps_dir: str | None = None) -> dict:
    """The game's (or a mod's) media/maps folders: title, lots list, number of cells and cell range."""
    root = Path(maps_dir) if maps_dir else GAME_MAPS
    check_readable(root)
    out = []
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        cells = [(int(m.group(1)), int(m.group(2))) for m in (_LOT_RE.match(f) for f in os.listdir(d)) if m]
        info = _map_info(d)
        item = {"folder": d.name, "title": info.get("title"), "lots": info.get("lots"),
                "cells": len(cells), "files": sorted(f for f in os.listdir(d) if not _LOT_RE.match(f)
                                                      and not f.startswith(("world_", "chunkdata_")))[:40]}
        if cells:
            xs, ys = [c[0] for c in cells], [c[1] for c in cells]
            item["cell_range"] = {"x": [min(xs), max(xs)], "y": [min(ys), max(ys)]}
        out.append(item)
    return {"maps_dir": str(root), "maps": out}


def world_coords(x: int | None = None, y: int | None = None, cell_x: int | None = None,
                 cell_y: int | None = None, local_x: int = 0, local_y: int = 0) -> dict:
    """Convert world tile coordinates to cell / local / chunk and back."""
    if x is None or y is None:
        if cell_x is None or cell_y is None:
            raise ValueError("give world x,y or cell_x,cell_y (+ local_x,local_y)")
        x, y = cell_x * CELL + local_x, cell_y * CELL + local_y
    cx, cy = x // CELL, y // CELL
    lx, ly = x - cx * CELL, y - cy * CELL
    return {"world": [x, y], "cell": [cx, cy], "local": [lx, ly],
            "chunk_in_cell": [lx // CHUNK, ly // CHUNK], "world_chunk": [x // CHUNK, y // CHUNK],
            "lot_files": [f"{cx}_{cy}.lotheader", f"world_{cx}_{cy}.lotpack", f"chunkdata_{cx}_{cy}.bin"]}
