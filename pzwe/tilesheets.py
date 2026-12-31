"""Build the tileset sheets TileZed/WorldEd/BuildingEd need (Tiles/2x/<tileset>.png)
directly from the game's PZPK texture packs.

Sheet layout: one cell per tile, cell = the sprite's frame (128x256 for
regular 2x tiles, bigger for jumbo trees). Tile N sits at column N % cols, row N // cols.
Columns and rows come from the editor's config/Tilesets.txt (mostly 8 columns), else from the
game's tile definitions (media/tile_definitions/*.tiles.txt,
or media/*.tiles.txt on older builds). Either way tile N gets index N in the editor
(row * columns + column), so tile names match the game.

Pages are decoded one at a time; a sheet is written as soon as all its pages are done.
Usage: python -m pzwe.tilesheets <out Tiles dir> [--game DIR] [--only REGEX] [--force]
"""
from __future__ import annotations

import argparse
import io
import json
import re
import struct
import sys
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from PIL import Image

from . import config

I32 = struct.Struct("<i")
E8 = struct.Struct("<8i")
SPRITE = re.compile(r"^(.+)_(\d+)$")
# The game's own load order (GameWindow.enter). Sprites go into one name -> texture map,
# so a later pack replaces a sprite of the same name from an earlier one; we do the same.
PACK_ORDER = ["Tiles2x.pack", "Overlays2x.pack", "JumboTrees2x.pack", "JumboTreesBigs2x.pack",
              "Tiles2x.floor.pack", "B42ChunkCaching2x.pack", "B42ChunkCaching2x.floor.pack"]


@dataclass
class Page:
    pack: Path
    index: int
    png_offset: int
    png_length: int
    sprites: list = field(default_factory=list)  # (tileset, tile, x, y, w, h, offX, offY, frameW, frameH)


# Columns and frame size of every sheet, next to the 2x folder (the editors ignore it).
LAYOUT_FILE = "tilesheets.json"


def tile_definitions(game: Path) -> dict[str, tuple[int, int]]:
    """tileset name -> (columns, rows) from every *.tiles.txt of the game."""
    media = game / "media"
    files = sorted((media / "tile_definitions").glob("*.tiles.txt")) or sorted(media.glob("*.tiles.txt"))
    sizes: dict[str, tuple[int, int]] = {}
    name = None
    for f in files:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if s.startswith("file = "):
                name = s[7:].strip()
            elif s.startswith("size = ") and name:
                c, r = (int(v) for v in s[7:].split(","))
                sizes.setdefault(name, (c, r))
                name = None
    return sizes


def editor_tilesets(editor_root: Path | None = None) -> dict[str, tuple[int, int]]:
    """tileset name -> (columns, rows) from the editor's config/Tilesets.txt.

    The editor and its metadata (Tilesets.txt, TileProperties) expect these layouts, mostly
    8 columns, even where the game's own definitions use another width. The tile number is
    the same either way (row * columns + column), so following the editor keeps names right."""
    root = editor_root or config.EDITOR_ROOT
    path = root / "config" / "Tilesets.txt"
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8", errors="replace")
    return {m.group(1).split("/")[-1]: (int(m.group(2)), int(m.group(3)))
            for m in re.finditer(r"file\s*=\s*(\S+)\s*\n\s*size\s*=\s*(\d+)\s*,\s*(\d+)", text)}


END = b"\xef\xbe\xad\xde"


def index_pack(path: Path) -> list[Page]:
    """Read the page tables without decoding any PNG."""
    data = path.read_bytes()
    old = data[:4] != b"PZPK"  # mods made for older builds: no header, and a mark after each picture instead of its length
    if not old and I32.unpack_from(data, 4)[0] != 1 or old and not 0 < I32.unpack_from(data, 0)[0] < 10000:
        raise ValueError(f"{path.name}: not a PZPK v1 pack")
    pos = 0 if old else 8
    pages: list[Page] = []

    def num():
        nonlocal pos
        v = I32.unpack_from(data, pos)[0]
        pos += 4
        return v

    def text():
        nonlocal pos
        n = num()
        s = data[pos:pos + n].decode("utf-8")
        pos += n
        return s

    for i in range(num()):
        text()  # page name
        count = num()
        num()  # mask
        sprites = []
        for _ in range(count):
            key = text()
            m = E8.unpack_from(data, pos)
            pos += 32
            hit = SPRITE.match(key)
            if hit:
                sprites.append((hit.group(1), int(hit.group(2)), *m))
        if old:
            length = data.find(END, pos) - pos
            if length < 0:
                raise ValueError(f"{path.name}: a page without an end")
        else:
            length = num()
        pages.append(Page(path, i, pos, length, sprites))
        pos += length + 4 * old
    if pos != len(data):
        raise ValueError(f"{path.name}: trailing bytes")
    return pages


@lru_cache(maxsize=4)
def pictures(game: Path) -> frozenset[str]:
    """The tiles the game has a picture for (empty when its texture packs are not there)."""
    packs = [game / "media" / "texturepacks" / n for n in (*PACK_ORDER, "Clock2x.pack")]
    return frozenset(f"{s[0]}_{s[1]}" for p in packs if p.exists() for page in index_pack(p) for s in page.sprites)


def build(out_tiles: Path, game: Path | None = None, only: str | None = None,
          force: bool = False, log=print) -> dict:
    game = game or config.GAME_DIR
    packs_dir = game / "media" / "texturepacks"
    out = Path(out_tiles) / "2x"
    out.mkdir(parents=True, exist_ok=True)
    game_sizes = tile_definitions(game)
    if not game_sizes:
        raise FileNotFoundError("No tile definitions found in the game folder")
    editor_sizes = editor_tilesets()
    # Layout: the editor's own config first, then the game's definitions.
    sizes = {**game_sizes, **editor_sizes}
    want = re.compile(only) if only else None
    t0 = time.time()

    # 1. Index: like the game, the last pack that has a sprite wins.
    owner: dict[tuple[str, int], int] = {}
    all_pages: list[Page] = []
    for name in PACK_ORDER:
        p = packs_dir / name
        if not p.exists():
            continue
        for page in index_pack(p):
            page.sprites = [s for s in page.sprites
                            if s[0] in sizes and not (want and not want.search(s[0]))]
            for s in page.sprites:
                owner[(s[0], s[1])] = id(page)
            all_pages.append(page)
    pages: list[Page] = []
    for page in all_pages:
        page.sprites = [s for s in page.sprites if owner[(s[0], s[1])] == id(page)]
        if page.sprites:
            pages.append(page)
    sheets: dict[str, dict] = {}
    for page in pages:
        for s in page.sprites:
            sh = sheets.setdefault(s[0], {"pages": set(), "frame": (s[8], s[9]), "max": 0})
            sh["pages"].add(id(page))
            sh["max"] = max(sh["max"], s[1])
    skipped = [ts for ts in sheets if not force and (out / f"{ts}.png").exists()]
    for ts in skipped:
        del sheets[ts]
    log(f"index: {len(pages)} pages, {len(sheets)} sheets to write, {len(skipped)} already present "
        f"({time.time() - t0:.1f}s)")

    # 2. Decode page by page, flush finished sheets.
    layout_file = Path(out_tiles) / LAYOUT_FILE
    try:
        layout = json.loads(layout_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        layout = {}
    canvases: dict[str, Image.Image] = {}
    written = 0
    peak = 0
    blobs: dict[Path, bytes] = {}
    for page in pages:
        todo = [s for s in page.sprites if s[0] in sheets]
        if not todo:
            continue
        blob = blobs.get(page.pack)
        if blob is None:
            blobs.clear()
            blob = blobs[page.pack] = page.pack.read_bytes()
        atlas = Image.open(io.BytesIO(blob[page.png_offset:page.png_offset + page.png_length])).convert("RGBA")
        for ts, n, x, y, w, h, ox, oy, fw, fh in todo:
            sh = sheets[ts]
            cw, ch = sh["frame"]
            cols, rows = sizes[ts]
            rows = max(rows, sh["max"] // cols + 1)
            canvas = canvases.get(ts)
            if canvas is None:
                canvas = canvases[ts] = Image.new("RGBA", (cols * cw, rows * ch), (0, 0, 0, 0))
            if w > 0 and h > 0:
                canvas.paste(atlas.crop((x, y, x + w, y + h)), ((n % cols) * cw + ox, (n // cols) * ch + oy))
        peak = max(peak, len(canvases))
        for ts in {s[0] for s in todo}:
            sh = sheets[ts]
            sh["pages"].discard(id(page))
            if not sh["pages"]:
                canvases.pop(ts).save(out / f"{ts}.png", compress_level=1)
                layout[ts] = {"cols": sizes[ts][0], "frame": list(sh["frame"])}
                del sheets[ts]
                written += 1
    layout_file.write_text(json.dumps(layout, indent=0, sort_keys=True), encoding="utf-8")
    absent = sorted(n for n in sizes if not (out / f"{n}.png").exists() and not (want and not want.search(n)))
    report = {"out": str(out), "written": written, "skipped_existing": len(skipped),
              "game_definitions": len(game_sizes), "editor_tilesets": len(editor_sizes),
              "not_in_game_packs": absent, "peak_open_sheets": peak,
              "seconds": round(time.time() - t0, 1)}
    log(json.dumps(report))
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path, help="Tiles folder; sheets go to <out>/2x")
    ap.add_argument("--game", type=Path, default=None)
    ap.add_argument("--only", help="regex on tileset names")
    ap.add_argument("--force", action="store_true", help="rewrite sheets that already exist")
    a = ap.parse_args(argv)
    build(a.out, a.game, a.only, a.force, log=lambda m: print(m, flush=True))


if __name__ == "__main__":
    sys.exit(main())
