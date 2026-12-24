"""Things put on the map with the mouse: trees, bushes, street furniture, any object of the game, always whole.

An object of several squares is one group in the game's tile definitions: tiles of one sheet with the same GroupName,
CustomName and Facing, each with its place in SpriteGridPos ("x,y" or "x,y,z").
project["decor"] = [{"x", "y", "z", "tile", "parts": [[dx, dy, dz, tile], ...]}]
"""
from __future__ import annotations

from functools import lru_cache

from . import lotsrc, objects, tileprops

C = lotsrc.CELL
MAP = "Muldraugh, KY"
MAX = 50_000
CATS = {"trees": ("Дерева", "Trees"), "plants": ("Кущі й рослини", "Bushes and plants"), "street": ("Вулиця", "Street"),
        "furniture": ("Меблі й речі", "Furniture and things"), "other": ("Інше", "Other")}
TREE = ("vegetation_trees", "e_", "jumbo_tree")
PLANT = TREE + ("vegetation_", "f_", "d_plants", "d_generic", "d_wallcracks", "d_floorleaves", "d_streetcracks", "blends_grassoverlays")
SPECIES = {"americanholly": ("Падуб", "American holly"), "americanlinden": ("Липа", "American linden"),
           "canadianhemlock": ("Тсуга", "Canadian hemlock"), "carolinasilverbell": ("Галезія", "Carolina silverbell"),
           "cockspurhawthorn": ("Глід", "Cockspur hawthorn"), "dogwood": ("Дерен", "Dogwood"),
           "easternredbud": ("Багряник", "Eastern redbud"), "redmaple": ("Червоний клен", "Red maple"),
           "riverbirch": ("Береза", "River birch"), "virginiapine": ("Сосна", "Virginia pine"), "yellowwood": ("Жовтодерев", "Yellowwood")}
EVERGREEN = ("americanholly", "canadianhemlock", "virginiapine")
_NOT = ("walls_", "roofs_", "blends_", "floors_", "floor_", "ceilings_", "overlay_", "invisible_", "preset_", "z_", "damaged_",
        "vegetation_trees", "animaltracks", "clothing", "weapons", "food", "underground", "f_wallvines", "d_wallcracks", "object_",
        "rooftop", "e_", "fixtures_doors", "fixtures_windows", "fixtures_stairs", "fixtures_escalators", "ramps")
_WALLS = ("WallN", "WallW", "WallNW", "WallSE", "WallNTrans", "WallWTrans", "WallNWTrans", "DoorWallN", "DoorWallW", "doorN", "doorW",
          "WindowN", "WindowW", "windowN", "windowW", "solidfloor", "stairsBN", "stairsBW", "stairsMN", "stairsMW", "stairsTN", "stairsTW")


def _groups(g: dict[str, dict[str, str]]) -> dict[str, list[list]]:
    """{tile: parts of its object} for the tiles of objects that take several squares."""
    sets: dict[tuple, list[dict]] = {}
    for t, p in sorted(g.items(), key=lambda q: (q[0].rpartition("_")[0], int(q[0].rpartition("_")[2]))):
        s = p.get("SpriteGridPos")
        if not s or s == "None":
            continue
        try:
            pos = tuple(int(v) for v in s.split(","))
        except ValueError:
            continue
        pos = (pos + (0, 0, 0))[:3]
        k = (t.rpartition("_")[0], p.get("GroupName", ""), p.get("CustomName", ""), p.get("Facing", ""))
        have = sets.setdefault(k, [{}])
        if pos in have[-1]:  # the same thing drawn once more further on the sheet
            have.append({})
        have[-1][pos] = t
    out = {}
    for variants in sets.values():
        for v in variants:
            x0, y0, z0 = (min(q[i] for q in v) for i in range(3))
            parts = [[x - x0, y - y0, z - z0, t] for (x, y, z), t in sorted(v.items(), key=lambda q: (q[0][2], q[0][1], q[0][0]))]
            for t in v.values():
                out[t] = parts
    return out


@lru_cache(maxsize=1)
def _game_groups() -> dict[str, list[list]]:
    return _groups(tileprops.game())


_SHEETS: dict[str, tuple] = {}  # sheet of a mod or of the project -> (its tiles as text, groups, floors, list)


def _sheet(name: str) -> tuple:
    """The groups of an own sheet, counted again only when its tiles changed."""
    tiles = tileprops.EXTRA[name]["tiles"]
    sign = str(id(tiles)) if tileprops.EXTRA[name]["mod"] else str(tiles)  # those of a mod do not change, and there may be thousands
    if _SHEETS.get(name, ("",))[0] != sign:
        _SHEETS[name] = (sign, _groups(tiles))
        _SHEETS[name] += ([{"tile": t, "uk": objects.tile_name(t), "en": objects.tile_name(t, "EN")}
                           for t, p in tiles.items() if "solidfloor" in p], _list(tiles))
    return _SHEETS[name]


def _own_rows(i: int, mod: str = "") -> list[dict]:
    """Of the project's own sheets, or of those of another mod: only what it has a picture of, the named things first."""
    out = [q for name in list(tileprops.EXTRA) if (tileprops.EXTRA[name]["mod"] or "") == mod for q in _sheet(name)[i]]
    if mod:
        from . import owntiles
        seen = owntiles.pictured(mod)
        out = sorted((q for q in out if (q["tiles"][0] if i == 3 else q["tile"]) in seen), key=lambda q: q["uk"] == (q["tiles"][0] if i == 3 else q["tile"]))
    return out


def row_of(tile: str) -> dict | None:
    """The line of the list with a tile that is not the game's."""
    name = tile.rpartition("_")[0]
    return next((q for q in _sheet(name)[3] if tile in q["tiles"]), None) if name in tileprops.EXTRA else None


def parts_of(tile: str) -> list[list]:
    """The whole object a tile belongs to: [[dx, dy, dz, tile], ...]."""
    name = tile.rpartition("_")[0]
    q = (_sheet(name)[1] if name in tileprops.EXTRA else _game_groups()).get(tile)
    return [list(v) for v in q] if q else [[0, 0, 0, tile]]


def category(tile: str, p: dict[str, str]) -> str:
    if tile.startswith(TREE):
        return "trees"
    if tile.startswith(("vegetation_", "f_", "d_", "boulders")):
        return "plants"
    if tile.startswith(("street_", "lighting_outdoor", "fencing_", "signs_", "advertising", "trashcontainers", "construction_",
                        "location_community_park")):
        return "street"
    return "furniture" if p.get("CustomName") else "other"


def _list(g: dict[str, dict[str, str]]) -> list[dict]:
    out: dict = {}
    for t in g:
        p = g[t]
        if t.startswith(_NOT) or any(k in p for k in _WALLS) or not t.rpartition("_")[2].isdigit():
            continue
        parts = parts_of(t)
        if parts[0][3] != t:
            continue
        name, cat = (p.get("GroupName", ""), p.get("CustomName", "")), category(t, p)
        # the turned variants of a named thing are one line of the list; nameless tiles each have their own
        key = (t.rpartition("_")[0], *name, len(parts)) if name[1] and p.get("Facing") else (t,)
        q = out.setdefault(key, {"tiles": [], "dirs": [], "cat": cat, "uk": objects.tile_name(t), "en": objects.tile_name(t, "EN"),
                                 "size": [max(v[i] for v in parts) + 1 for i in range(3)]})
        q["tiles"].append(t)
        q["dirs"].append(p.get("Facing", ""))
    order = list(CATS)
    return sorted(out.values(), key=lambda q: (order.index(q["cat"]), q["uk"] == q["tiles"][0], q["uk"][:1].isascii(), q["uk"].lower(), q["tiles"][0]))


@lru_cache(maxsize=1)
def _all() -> tuple[dict, ...]:
    return tuple(_trees() + _list(tileprops.game()))


def _trees() -> list[dict]:
    """One line for a kind of tree, its sizes are the variants: the same tiles as on the game's own map."""
    out = []
    for k, (uk, en) in SPECIES.items():
        big = 0 if k in EVERGREEN else 3
        tiles = [t for t in (f"e_{k}_1_1", f"e_{k}_1_2", f"e_{k}_1_3", f"e_{k}JUMBO_1_0", f"e_{k}JUMBO_1_1",
                             f"e_{k}JUMBOXL_1_{big}", f"e_{k}JUMBOXXL_1_{big}") if tileprops.exists(t)]
        out.append({"tiles": tiles, "dirs": [""] * len(tiles), "cat": "trees", "uk": uk, "en": en, "size": [1, 1, 1]})
    return sorted(out, key=lambda q: q["uk"])


def catalog(search: str = "", cat: str = "", offset: int = 0, limit: int = 60, mod: str = "") -> dict:
    """Pages of the objects that can be put on the map; the project's own tiles first, or those of another mod."""
    words = search.lower().split()
    rows = [q for q in (_own_rows(3, mod) if mod else [*_own_rows(3), *_all()]) if (mod or not cat or q["cat"] == cat)
            and all(w in f"{q['uk']} {q['en']} {q['tiles'][0]}".lower() for w in words)]
    return {"total": len(rows), "offset": offset, "items": [{**q, "parts": [parts_of(t) for t in q["tiles"]]}
                                                             for q in rows[offset:offset + min(limit, 200)]],
            "cats": [{"id": k, "uk": uk, "en": en} for k, (uk, en) in CATS.items()]}


@lru_cache(maxsize=1)
def _floors() -> tuple[dict, ...]:
    from .ground import ground_of
    return tuple({"tile": t, "uk": objects.tile_name(t), "en": objects.tile_name(t, "EN")} for t, p in tileprops.game().items()
                 if "solidfloor" in p and not t.startswith(("walls_", "roofs_", "invisible", "underground", "ceilings", "ramps"))
                 and (not t.startswith("blends_") or ground_of(t)))


def floors(search: str = "", offset: int = 0, limit: int = 60, mod: str = "") -> dict:
    """Floors that can be painted on the ground."""
    words = search.lower().split()
    rows = [q for q in (_own_rows(2, mod) if mod else [*_own_rows(2), *_floors()]) if all(w in f"{q['uk']} {q['en']} {q['tile']}".lower() for w in words)]
    return {"total": len(rows), "offset": offset, "items": rows[offset:offset + min(limit, 200)]}


# ---------------------------------------------------------------- one object

def make(tile: str, x: int, y: int, z: int = 0) -> dict:
    if not tileprops.exists(tile):
        raise ValueError(f"У грі немає плитки «{tile}»")
    if tileprops.is_floor(tile):
        raise ValueError("Це підлога: її кладуть пензлем землі")
    parts = parts_of(tile)
    return {"x": int(x), "y": int(y), "z": int(z), "tile": parts[0][3], "parts": parts}


def squares(q: dict) -> list[tuple[int, int, int, str]]:
    return [(q["x"] + dx, q["y"] + dy, q["z"] + dz, t) for dx, dy, dz, t in q["parts"]]


def is_tree(tile: str) -> bool:
    return tile.startswith(TREE) or "tree" in tileprops.props(tile)


def check(q: dict, project: dict | None = None, skip=()) -> dict:
    """-> {status, problems, warnings, object}"""
    from . import placement
    problems, warnings = [], []
    todo = squares(q)
    taken = {s[:3] for i, o in enumerate((project or {}).get("decor", [])) if i not in skip for s in squares(o)}
    solid = any(tileprops.blocks(t) for *_, t in todo)
    cells = {c: placement._cell(*c, MAP, (project or {}).get("mod_id")) for c in {(x // C, y // C) for x, y, *_ in todo} if min(c) >= 0}
    standing = {s for i in skip for s in squares(project["decor"][i])}  # the mod's cell still has a moved thing in its old place
    for x, y, z, t in todo:
        if not cells.get((x // C, y // C)):
            problems.append("Предмет виходить за край карти.")
            continue
        ts = [v for v in placement._square_tiles(cells, x, y, z) if (x, y, z, v) not in standing]
        if (x, y, z) in taken:
            problems.append("Тут уже стоїть ваш предмет.")
        if any(tileprops.is_water(v) for v in ts):
            problems.append("Предмет потрапляє у воду.")
        if z == q["z"] and not any(tileprops.is_floor(v) for v in ts):
            problems.append("Тут немає підлоги чи землі.")
        block = next((v for v in ts if tileprops.blocks(v)), None)
        if block and is_tree(block):
            if solid:
                warnings.append("Дерево на цьому місці буде прибрано.")
        elif block and solid:
            problems.append(f"Тут уже щось стоїть: {objects.tile_name(block)}.")
        if solid and z == 0 and any((int(s["x"]), int(s["y"])) == (x, y) for s in (project or {}).get("spawn_points", []) if "x" in s):
            problems.append("Тут ваша точка появи: гравець опинився б у предметі.")
    problems, warnings = list(dict.fromkeys(problems)), list(dict.fromkeys(warnings))
    return {"status": "block" if problems else "warn" if warnings else "ok", "problems": problems, "warnings": warnings, "object": q}


def add(p: dict, items: list[dict]) -> int:
    """Put objects [{tile, x, y, z}] down together: all of them or none."""
    new = []
    have = p.setdefault("decor", [])
    if len(have) + len(items) > MAX:
        raise ValueError(f"Забагато предметів у проєкті: найбільше {MAX}")
    for it in items:
        q = make(it["tile"], it["x"], it["y"], it.get("z", 0))
        r = check(q, {**p, "decor": have + new})
        if r["status"] == "block":
            raise ValueError(" ".join(r["problems"]))
        new.append(q)
    have.extend(new)
    return len(new)


def _chosen(p: dict, index) -> list[int]:
    ids = sorted({int(i) for i in (index if isinstance(index, (list, tuple)) else [index])})
    if not ids or ids[0] < 0 or ids[-1] >= len(p.get("decor", [])):
        raise ValueError("Немає такого предмета в проєкті")
    return ids


def move(p: dict, index, dx: int, dy: int) -> int:
    """Shift objects together: all of them or none."""
    ids = _chosen(p, index)
    new = [{**p["decor"][i], "x": p["decor"][i]["x"] + int(dx), "y": p["decor"][i]["y"] + int(dy)} for i in ids]
    for q in new:
        r = check(q, p, skip=ids)
        if r["status"] == "block":
            raise ValueError(" ".join(r["problems"]))
    for i, q in zip(ids, new):
        p["decor"][i] = q
    return len(ids)


def remove(p: dict, index) -> int:
    ids = _chosen(p, index)
    p["decor"] = [q for i, q in enumerate(p["decor"]) if i not in ids]
    return len(ids)


def inside(p: dict, rect: list[int]) -> list[int]:
    """Numbers of the objects with any square in a rectangle [x, y, w, h]."""
    x, y, w, h = (int(v) for v in rect)
    return [i for i, q in enumerate(p.get("decor", [])) if any(x <= X < x + w and y <= Y < y + h for X, Y, *_ in squares(q))]


# ---------------------------------------------------------------- the cells of the mod

def cells(p: dict) -> dict[tuple[int, int], list]:
    out: dict = {}
    for q in p.get("decor", []):
        for c in {(x // C, y // C) for x, y, *_ in squares(q)}:
            out.setdefault(c, []).append(["decor", q])
    return out


def apply(pk: lotsrc.Pack, p: dict, cx: int, cy: int) -> int:
    """Put the objects of a cell on top of what its squares have; a tree gives way to a solid thing."""
    from . import house_copy
    todo = [(x - cx * C, y - cy * C, z, t) for q in p.get("decor", []) for x, y, z, t in squares(q) if (x // C, y // C) == (cx, cy)]
    if not todo:
        return 0
    zs = [z for _, _, z, _ in todo]
    if min(zs) < pk.min_level or max(zs) > pk.max_level:
        house_copy._relevel(pk, min(pk.min_level, *zs), max(pk.max_level, *zs))
    for x, y, z, t in todo:
        room, ts = house_copy._get(pk, x, y, z) or (-1, [])
        if tileprops.blocks(t):
            ts = [v for v in ts if not is_tree(v)]
        house_copy._set(pk, x, y, z, (room, [*ts, t]))
    return len(todo)


def tidy(p: dict) -> None:
    if not p.get("decor"):
        p.pop("decor", None)


def has_any(p: dict) -> bool:
    return bool(p.get("decor"))


def summary(p: dict) -> list[str]:
    return [f"Предмети й рослини на карті: {len(p['decor'])}"] if p.get("decor") else []
