"""Zombie density and room names of the map: what a project changes in the headers of the map's cells.

project["density"]     {"areas": [{rect | points, rects, value}], "paint": {"bx,by": value}}: an area gives its value to
                       its squares (a later area wins), a painted block of 8x8 squares wins over areas
project["room_names"]  [{at: [x, y] | rect | points, from, to, level, mode, cells}]: rooms get another name and with it
                       other loot, zombies and sounds; `at` = the building on that square, an area = the rooms in it
Nothing is burned in: house_copy.rebuild_cell takes the game's cell and applies all of this again, so taking a record
out gives the old numbers and names back. The game keeps 0…10 in its own files and reads 0…255.
"""
from __future__ import annotations

import re
from functools import lru_cache

from . import basecell, crowd, lotbin, lotsrc, newmap, zones
from .config import GAME_DIR, GAME_MAPS

C = lotsrc.CELL
BLOCK = 8
USUAL = 10       # the game's own maps never go higher
MAX_CELLS = 256   # cells of the map one record may touch: each is written again
PAINT_MAX = 65536
MAP = "Muldraugh, KY"
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")


# ------------------------------------------------------------------ density

def value(v) -> int:
    v = int(v)
    if not 0 <= v <= 255:
        raise ValueError("Густина зомбі: число від 0 до 255")
    return v


def _cells(rects, world: str = MAP) -> list[list[int]]:
    out = sorted({(cx, cy) for x, y, w, h in rects for cx in range(x // C, (x + w - 1) // C + 1)
                  for cy in range(y // C, (y + h - 1) // C + 1)})
    if len(out) > MAX_CELLS:
        raise ValueError(f"Завелика ділянка: зачіпає {len(out)} клітинок карти, найбільше {MAX_CELLS}")
    return _on_map(out, world)


def _on_map(cells, world: str = MAP) -> list[list[int]]:
    for cx, cy in cells:
        if not basecell.has(world, cx, cy):
            raise ValueError(f"Клітинки карти {cx},{cy} немає в грі")
    return [list(c) for c in cells]


def density_area(v, rect=None, points=None, world: str = MAP) -> dict:
    a, rects = zones.area(rect, points)
    return {**a, "rects": rects, "value": value(v), "cells": _cells(rects, world)}


def paint(p: dict, blocks) -> list[list[int]]:
    """Paint blocks [[bx, by, value | None], …] (bx = x // 8); None takes the paint off. Returns the cells it touches."""
    if not blocks or len(blocks) > PAINT_MAX:
        raise ValueError(f"За один раз можна намалювати до {PAINT_MAX} блоків 8×8")
    new = {(int(bx), int(by)): None if v is None else value(v) for bx, by, v in blocks}
    cells = _on_map(sorted({(bx * BLOCK // C, by * BLOCK // C) for bx, by in new}), basecell.world(p))
    if len(cells) > MAX_CELLS:
        raise ValueError(f"Завелика ділянка: зачіпає {len(cells)} клітинок карти, найбільше {MAX_CELLS}")
    d = p.setdefault("density", {})
    done = d.setdefault("paint", {})
    for (bx, by), v in new.items():
        if v is None:
            done.pop(f"{bx},{by}", None)
        else:
            done[f"{bx},{by}"] = v
    _tidy(p)
    return cells


def _tidy(p: dict) -> None:
    d = p.get("density", {})
    for k in ("areas", "paint"):
        if not d.get(k):
            d.pop(k, None)
    if not d:
        p.pop("density", None)
    if not p.get("room_names"):
        p.pop("room_names", None)


@lru_cache(maxsize=256)
def game_density(cx: int, cy: int, map_folder: str = MAP) -> bytes | None:
    """The 1024 numbers of a game cell, block x * 32 + block y."""
    d = basecell.folder(map_folder, cx, cy)
    return (d / f"{cx}_{cy}.lotheader").read_bytes()[-lotbin.CHUNKS:] if d else None


def density(p: dict, cx: int, cy: int, map_folder: str = MAP) -> bytes | None:
    """The numbers of a cell with the project's changes. A block covered in part gets the mean of its 64 squares."""
    if (cx, cy) in newmap.own_cells(p):
        old = crowd.seen(p, p.get("mod_id", ""), cx, cy)
    else:
        old = game_density(cx, cy, map_folder)
    return painted(p, cx, cy, old) if old is not None else None


def painted(p: dict, cx: int, cy: int, old: bytes) -> bytes:
    """The numbers of a cell with the areas and the paint of the project on top."""
    out, d = bytearray(old), p.get("density", {})
    squares: dict[int, dict[int, int]] = {}  # block -> {square: value}
    for a in d.get("areas", []):
        if [cx, cy] not in a["cells"]:
            continue
        for x, y, w, h in a["rects"]:
            for X in range(max(x, cx * C), min(x + w, (cx + 1) * C)):
                for Y in range(max(y, cy * C), min(y + h, (cy + 1) * C)):
                    lx, ly = X - cx * C, Y - cy * C
                    squares.setdefault(lx // BLOCK * 32 + ly // BLOCK, {})[lx % BLOCK * BLOCK + ly % BLOCK] = a["value"]
    for i, sq in squares.items():
        out[i] = (sum(sq.values()) + old[i] * (64 - len(sq)) + 32) // 64
    for key, v in d.get("paint", {}).items():
        bx, by = (int(n) for n in key.split(","))
        if (bx // 32, by // 32) == (cx, cy):
            out[bx % 32 * 32 + by % 32] = v
    return bytes(out)


# ------------------------------------------------------------------ room names

@lru_cache(maxsize=1)
def _loot_rooms() -> frozenset[str]:
    """Rooms the game has its own loot for (the keys of Distributions.lua)."""
    f = GAME_DIR / "media" / "lua" / "server" / "Items" / "Distributions.lua"
    text = f.read_text(encoding="utf-8", errors="replace") if f.exists() else ""
    return frozenset(re.findall(r"^(?:\t| {4})(\w+) = \{", text, re.M))


@lru_cache(maxsize=1)
def room_names() -> list[dict]:
    """Every room name of the game's map, the commonest first: {id, uk, en, count, loot}."""
    from .room_words import word
    count: dict[str, int] = {}
    for f in (GAME_MAPS / MAP).glob("*.lotheader"):
        for r in lotbin.parse_header(f.read_bytes()).rooms:
            count[r.name] = count.get(r.name, 0) + 1
    loot = _loot_rooms()
    out = []
    for n in sorted(count, key=lambda n: (-count[n], n)):
        out.append({"id": n, "uk": word(n), "en": word(n, "en"), "count": count[n], "loot": n in loot})
    return out


def _known(name: str) -> bool:
    return any(r["id"] == name for r in room_names())


def room_rule(to: str, at=None, rect=None, points=None, source: str | None = None, level: int | None = None,
              mode: str = "intersects", world: str = MAP) -> dict:
    """A checked record; which rooms it hits: see hits."""
    to, source = str(to or "").strip(), (str(source).strip() or None) if source else None
    if not _NAME.fullmatch(to):
        raise ValueError("Виберіть нову назву кімнати")
    if not _known(to):
        raise ValueError(f"У грі немає кімнати «{to}»")
    if to == source:
        raise ValueError("Нова назва така сама, як стара")
    if mode not in ("intersects", "contained"):
        raise ValueError("mode: intersects | contained")
    if level is not None and not -32 <= int(level) <= 31:
        raise ValueError("Рівень має бути від -32 до 31")
    q: dict = {"to": to, "from": source, "level": None if level is None else int(level)}
    if at is not None:
        q["at"] = [int(at[0]), int(at[1])]
        return q
    a, rects = zones.area(rect, points)
    return {**q, **a, "rects": rects, "mode": mode, "cells": _cells(rects, world)}


def hits(h: lotsrc.Header, cx: int, cy: int, q: dict) -> list[int]:
    """The rooms of a cell a record renames. A room is one even when its outline is in several parts."""
    if "at" in q:
        x, y = q["at"][0] - cx * C, q["at"][1] - cy * C
        b = next((rooms for rooms in h.buildings for i in rooms
                  if any(a <= x < a + w and c <= y < c + d for a, c, w, d in h.rooms[i].rects)), [])
        ids = list(b)
    else:
        rects = [(x - cx * C, y - cy * C, w, d) for x, y, w, d in q["rects"]]
        ids = []
        for i, r in enumerate(h.rooms):
            size = sum(w * d for _, _, w, d in r.rects)
            inside = sum(max(0, min(a + w, x + ww) - max(a, x)) * max(0, min(c + d, y + dd) - max(c, y))
                         for a, c, w, d in r.rects for x, y, ww, dd in rects)
            if inside and (q.get("mode") != "contained" or inside >= size):
                ids.append(i)
    # "any room" leaves porches and sheds without walls (emptyoutside) alone: they are no rooms for the player
    return [i for i in ids if (h.rooms[i].name == q["from"] if q["from"] else h.rooms[i].name != "emptyoutside")
            and (q["level"] is None or h.rooms[i].level == q["level"]) and h.rooms[i].name != q["to"]]


# ------------------------------------------------------------------ into a cell

def cells(p: dict) -> dict[tuple[int, int], list]:
    """{cell: what the project changes in it}: a cell is built again when this differs (history.py)."""
    out: dict[tuple[int, int], list] = {}
    d = p.get("density", {})
    for a in d.get("areas", []):
        for c in a["cells"]:
            out.setdefault(tuple(c), []).append(["density", a])
    for key, v in sorted(d.get("paint", {}).items()):
        bx, by = (int(n) for n in key.split(","))
        out.setdefault((bx // 32, by // 32), []).append(["paint", key, v])
    for q in p.get("room_names", []):
        for c in q["cells"]:
            out.setdefault(tuple(c), []).append(["room", q])
    return out


def has_any(p: dict) -> bool:
    return bool(p.get("density") or p.get("room_names"))


def apply(h: lotsrc.Header, p: dict, cx: int, cy: int, map_folder: str = MAP) -> dict:
    """Change the header of a cell. Two records on one room: the later one wins."""
    renamed = 0
    if p.get("density"):
        h.density_text = lotsrc.density_text(density(p, cx, cy, map_folder))
    todo: dict[int, str] = {}
    for q in p.get("room_names", []):
        if [cx, cy] in q["cells"]:
            todo.update(dict.fromkeys(hits(h, cx, cy, q), q["to"]))
    for i, name in todo.items():
        h.rooms[i].name = name
        renamed += 1
    return {"rooms_renamed": renamed}


def old_cells(p: dict, map_folder: str = MAP) -> set[tuple[int, int]]:
    """The old 300x300 cells the mod must take over for the project's density and room names (lotbin.OLD)."""
    out = set()
    for cx, cy in cells(p):
        now, game = density(p, cx, cy, map_folder), game_density(cx, cy, map_folder)
        out |= {((cx * C + i // 32 * BLOCK) // lotbin.OLD, (cy * C + i % 32 * BLOCK) // lotbin.OLD)
                for i in range(lotbin.CHUNKS) if now[i] != game[i]} if now else set()
    for q in p.get("room_names", []):
        for cx, cy in q["cells"]:
            d = basecell.folder(map_folder, cx, cy)
            if "at" in q and "bbox" in q:
                out.add((q["bbox"][0] // lotbin.OLD, q["bbox"][1] // lotbin.OLD))
            elif d:
                h = lotbin.parse_header((d / f"{cx}_{cy}.lotheader").read_bytes())
                hit = set(hits(h, cx, cy, q))
                for b in h.buildings:
                    rects = [r for i in b for r in h.rooms[i].rects] if hit & set(b) else []
                    if rects:  # a building counts by its north-west corner
                        out.add(((cx * C + min(r[0] for r in rects)) // lotbin.OLD, (cy * C + min(r[1] for r in rects)) // lotbin.OLD))
    return out


def summary(p: dict) -> list[str]:
    d, out = p.get("density", {}), []
    if d:
        out.append(f"Густина зомбі: ділянок {len(d.get('areas', []))}, намальованих блоків {len(d.get('paint', {}))}")
    if p.get("room_names"):
        out.append(f"Перейменування кімнат: {len(p['room_names'])}")
    return out
