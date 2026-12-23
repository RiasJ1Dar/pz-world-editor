"""Properties of the game's tiles (media/**/*.tiles, format "tdef" 1): is a tile a floor, does it block, is it a container…

File: "tdef", int 1, int tilesets; per tileset: name\\n, image name\\n, int columns, int rows, int number, int tiles;
per tile: int properties, then key\\n value\\n of each. Whole numbers are 32-bit little-endian.
"""
from __future__ import annotations

import struct
from functools import lru_cache
from pathlib import Path

from .config import GAME_DIR


def sheets(path: Path) -> dict[str, dict]:
    """One .tiles file: {tileset: {image, columns, rows, number, count, tiles: [{property: value}]}}."""
    b, at = Path(path).read_bytes(), 8
    if b[:4] != b"tdef" or struct.unpack_from("<i", b, 4)[0] != 1:
        raise ValueError(f"не файл властивостей плиток: {path}")

    def num() -> int:
        nonlocal at
        at += 4
        return struct.unpack_from("<i", b, at - 4)[0]

    def text() -> str:
        nonlocal at
        end = b.index(b"\n", at)
        s = b[at:end].decode("utf-8", "replace").strip()
        at = end + 1
        return s

    out: dict[str, dict] = {}
    try:
        for _ in range(num()):
            name = text()
            s = out[name] = {"image": text(), "columns": num(), "rows": num(), "number": num(), "count": num(), "tiles": []}
            for _ in range(s["count"]):
                props = {}
                for _ in range(num()):
                    k = text()
                    props[k] = text()
                s["tiles"].append(props)
    except (struct.error, ValueError):
        raise ValueError(f"файл властивостей плиток обірваний: {path}") from None
    return out


def read(path: Path) -> dict[str, dict[str, str]]:
    """{tile name: {property: value}} of one .tiles file; tiles without properties are left out."""
    return {f"{name}_{i}": p for name, s in sheets(path).items() for i, p in enumerate(s["tiles"]) if p}


@lru_cache(maxsize=1)
def _sizes() -> dict[str, int]:
    """{tileset: how many tiles} of the game."""
    out: dict[str, int] = {}
    for f in (GAME_DIR / "media").glob("**/*.tiles"):
        for name, s in sheets(f).items():
            out[name] = max(out.get(name, 0), s["columns"] * s["rows"], s["count"])
    return out


# Tilesets that are not the game's (owntiles.py): {set: {tiles: {tile: properties}, mod: id or None, files: {tile: picture}}}
EXTRA: dict[str, dict] = {}


def register(name: str, tiles: dict[str, dict[str, str]], mod: str | None = None, files: dict | None = None) -> None:
    from . import access
    EXTRA[name] = {"tiles": tiles, "mod": mod, "files": files or {}}
    access._flags.cache_clear()
    from . import lotbin
    lotbin.tile_flags.cache_clear()


def register_file(path: Path) -> None:
    """The tilesets of a mod's .tiles file."""
    for name, s in sheets(path).items():
        register(name, {f"{name}_{i}": p for i, p in enumerate(s["tiles"])}, mod=path.stem)


def exists(tile: str) -> bool:
    """The game, the project or another mod it uses has a tile with this name."""
    name, _, n = tile.rpartition("_")
    return n.isdigit() and int(n) < _sizes().get(name, 0) or tile in EXTRA.get(name, {"tiles": ()})["tiles"]


@lru_cache(maxsize=1)
def game() -> dict[str, dict[str, str]]:
    """The properties of all the game's own tiles (a .patch.tiles file changes those before it)."""
    out: dict[str, dict[str, str]] = {}
    files = sorted((GAME_DIR / "media").glob("**/*.tiles"), key=lambda f: (f.name.endswith(".patch.tiles"), f.name))
    for f in files:
        for k, v in read(f).items():
            out[k] = {**out.get(k, {}), **v}
    return out


def props(tile: str) -> dict[str, str]:
    p = game().get(tile)
    if p is None and EXTRA:
        p = EXTRA.get(tile.rpartition("_")[0], {"tiles": {}})["tiles"].get(tile)
    return p or {}


def is_floor(tile: str) -> bool:
    return "solidfloor" in props(tile)


def is_water(tile: str) -> bool:
    return "water" in props(tile) or tile.startswith("blends_natural_02")


def blocks(tile: str) -> bool:
    """Nobody can stand on a square with it (furniture, a tree, a solid block). Walls stand on an edge: they do not block."""
    p = props(tile)
    return "solid" in p or "solidtrans" in p or "tree" in p or tile.startswith("jumbo_tree")
