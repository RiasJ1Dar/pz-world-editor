"""A whole map from above at an angle, as the game shows it, straight from its files: no game needed.
Each cell is drawn with the game's tiles, made smaller and laid on one picture, the far cells first."""
from __future__ import annotations

import tempfile
from pathlib import Path

from PIL import Image, ImageChops

from . import placement, render, workers

C = 256
FINE = 1 / 32  # a square is 4×2 pixels before the picture is made smaller
UP = 32  # floors above the ground: as many as the game has
FILE, PART = "view.jpg", "view-part.jpg"
WIDTH = 7600  # phones and chats refuse pictures of more than 8000 pixels


def cell(mod_id: str, map_folder: str, cx: int, cy: int, scale: float, out: str) -> str | None:
    """The picture of one cell, kept in a file (a job of workers.py)."""
    most, render.MAX_SQUARES = render.MAX_SQUARES, C * C
    try:
        squares, _, used = render.lot_squares(cx * C, cy * C, C, C, list(range(UP)), None, map_folder, False, mod_id)
        if not used:
            return None
        s = max(scale, FINE)
        for z in (0, UP - 1):  # empty squares make every picture equally high
            squares.setdefault((cx * C, cy * C, z), [])
        im, _ = render.render_squares(squares, cx * C, cy * C, C, C, s, title="", back=(0, 0, 0, 0))
    finally:
        render.MAX_SQUARES = most
        render._lot_cache.clear()
    if s > scale:
        im = im.resize((round(im.width * scale / s), round(im.height * scale / s)), Image.BOX)
    f = Path(out) / f"{cx}_{cy}.png"
    im.save(f, compress_level=1)
    return str(f)


def file(mod_id: str, part: bool = False) -> Path:
    return placement.MODS_DIR / placement.open_project(mod_id)["mod_id"] / (PART if part else FILE)


def whole(mod_id: str, width: int = WIDTH, out: Path | None = None, progress=None, area: list | None = None) -> dict:
    """The picture of the project's own map, at most width pixels wide and high; area [x, y, w, h]: only the cells it touches, closer."""
    from . import basecell, newmap
    p = placement.open_project(mod_id)
    if not p.get("new_map"):
        raise ValueError("У проєкті немає нової карти")
    cells = sorted(newmap.own_cells(p), key=lambda c: (c[0] + c[1], c[0]))
    if area:
        x, y, w, h = (int(v) for v in area)
        cells = [c for c in cells if x < (c[0] + 1) * C and x + w > c[0] * C and y < (c[1] + 1) * C and y + h > c[1] * C]
        if not cells:
            raise ValueError("У цьому місці немає клітинок вашої карти")
    left, right = min(x - y for x, y in cells) - 1, max(x - y for x, y in cells) + 1
    top, low = cells[0][0] + cells[0][1], cells[-1][0] + cells[-1][1] + 2
    half = C * render.DW / 2  # half of a cell's width, before scaling
    head = render.LH * UP + 448
    width = max(400, min(WIDTH, int(width)))
    scale = min(.25, width / ((right - left) * half), width / ((low - top) * half / 2 + head))
    im = Image.new("RGBA", (round((right - left) * half * scale) + 8, round(((low - top) * half / 2 + head) * scale) + 8), (24, 26, 30, 255))
    empty = im.convert("RGB")
    out = Path(out) if out else file(mod_id, bool(area))
    with tempfile.TemporaryDirectory(prefix="pzwe-view-") as d:
        ready = workers.run("view", [[mod_id, p.get("map") or basecell.MAP, x, y, scale, d] for x, y in cells], progress)
        # the far ones first: high houses cover what is behind them; before that all of them a pixel aside, so that no seam shows
        for a, b in ((0, 1), (2, 1), (1, 0), (1, 2), (1, 1)):
            for (x, y), f in zip(cells, ready):
                if f:
                    with Image.open(f) as q:
                        im.alpha_composite(q.convert("RGBA"), (a + round((x - y - 1 - left) * half * scale), b + round((x + y - top) * half / 2 * scale)))
    im = im.convert("RGB")
    if box := ImageChops.difference(im, empty).getbbox():  # the sky kept for high houses
        im = im.crop(box)
    im.save(out, quality=90)
    return {"file": str(out), "size": list(im.size), "cells": sum(map(bool, ready)), "part": bool(area)}
