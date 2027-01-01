"""Room in the game's world for new maps: beside the game's map, in the place of a town of the game, or a world of their own;
and moving a finished map to another place."""
from __future__ import annotations

import os
import re
import shutil
import time

from . import newmap

C = 256
SAMPLES = (("Нижанковичі", "Nyzhankovychi", 3072), ("Чортків", "Chortkiv", 6144), ("Тернопіль", "Ternopil", 15360), ("Львів", "Lviv", 17408))


def _box(at, n: int) -> set[tuple[int, int]]:
    return {(x, y) for x in range(at[0], at[0] + n) for y in range(at[1], at[1] + n)}


def ways(n: int, but: str = "") -> dict:
    """How a map of n x n cells can be played: beside (newmap.room), instead: the town of the game whose place takes the fewest of
    the game's houses and none of the other maps made here ({id, name, name_en, at, houses, others}) or None. Alone always goes."""
    from . import replaced
    r = newmap.room(n, but)
    own = set().union(*(q["cells"] for q in newmap._own_maps(but)))
    fit = [t for t in replaced.towns(n) if t["whole"] and not _box(t["at"], n) & own]
    best = min(fit, key=lambda t: (t["houses"], t["id"])) if fit else None
    return {"size": n * C, "beside": r, "instead": {k: best[k] for k in ("id", "name", "name_en", "at", "houses", "others")} if best else None}


def samples(but: str = "") -> list[dict]:
    """Known towns as examples: how each could be added to the world as it is now."""
    from . import bigmap
    return [{"name": uk, "name_en": en, "pieces": max(1, -(-(size // C) // bigmap.PIECE)) ** 2,
             **ways(size // C, but)} for uk, en, size in SAMPLES]


def check(p: dict) -> dict | None:
    """What stands in the way of the project's new map in one world with the game and the other maps made here. None: nothing.
    {kind: game (it lies on the game's map) | maps (on other maps made here), maps, ways}."""
    m = p.get("new_map")
    if not m or m.get("alone"):
        return None
    mine, me = newmap.own_cells(p), p.get("mod_id", "")
    on = [q["name"] for q in newmap._own_maps(me) if q["cells"] & mine]
    game = not m.get("over") and bool(mine & newmap._game_cells())
    if not on and not game:
        return None
    return {"kind": "maps" if on else "game", "maps": on, "ways": ways(max(m["cells"][2:]), me)}


def say(p: dict) -> list[str]:
    """The same as check() in words: the warnings of a build."""
    q = check(p)
    if not q:
        return []
    w = q["ways"]
    text = f"Карта лежить на карті «{', '.join(q['maps'])}»: разом в одному світі вони не працюватимуть." if q["maps"] else \
        "Карта лежить на карті гри: виберіть для неї інше місце."
    if w["beside"]["at"]:
        text += " Поруч із картою гри є вільне місце."
    else:
        text += f" Вільного місця поруч із картою гри не вистачить: найбільша карта, що ще влізе, — {w['beside']['biggest'] * C} × {w['beside']['biggest'] * C}."
    if w["instead"]:
        text += f" Влізе замість міста гри: {w['instead']['name']} (зникне будинків гри: {w['instead']['houses']})."
    return [text + " Змінити місце можна на вкладці «Проєкт», «Де грати»."]


# ---------------------------------------------------------------- moving

_XY, _RECT, _RECTS = ("to", "at"), ("rect", "bbox", "deep"), ("rects", "lots")
_KINDS = ("placements", "objects", "spawn_points", "stashes", "vehicles", "safe_zones", "lines", "decor", "districts", "game_zones", "moved",
          "demolished", "cleared")


def _shift(q: dict, dx: int, dy: int) -> dict:
    """A record of a project (dx, dy) cells further."""
    X, Y, out = dx * C, dy * C, dict(q)
    if "x" in q and "y" in q:
        out["x"], out["y"] = q["x"] + X, q["y"] + Y
    if q.get("src") and q["src"] == q.get("to"):  # a drawn house is its own source
        out["src"] = [q["src"][0] + X, q["src"][1] + Y]
    for k in _XY + _RECT:
        if q.get(k):
            out[k] = [q[k][0] + X, q[k][1] + Y, *q[k][2:]]
    for k in _RECTS + ("points",):
        if q.get(k):
            out[k] = [[r[0] + X, r[1] + Y, *r[2:]] for r in q[k]]
    if q.get("cell"):
        out["cell"] = [q["cell"][0] + dx, q["cell"][1] + dy]
    if q.get("cells"):
        out["cells"] = [[c[0] + dx, c[1] + dy] for c in q["cells"]]
    return out


def _middle(q: dict) -> tuple[int, int] | None:
    for k in ("to", "at", "rect", "bbox"):
        if q.get(k):
            return int(q[k][0]) // C, int(q[k][1]) // C
    for k in ("points", "rects"):
        if q.get(k):
            return int(q[k][0][0]) // C, int(q[k][0][1]) // C
    return (int(q["x"]) // C, int(q["y"]) // C) if "x" in q else None


def shift(p: dict, dx: int, dy: int) -> None:
    """Move the new map of a project and all that is on it by whole cells; what is on the game's map stays."""
    if not dx and not dy:
        return
    from . import bigmap
    own = newmap.own_cells(p)
    if p["new_map"].get("city"):
        p["new_map"]["city"] = bigmap.moved(p, dx, dy)
    for kind in (*_KINDS, "room_names"):
        if p.get(kind):
            p[kind] = [_shift(q, dx, dy) if _middle(q) in own else q for q in p[kind]]
    if p.get("spawn") and _middle(p["spawn"]) in own:
        p["spawn"] = _shift(p["spawn"], dx, dy)
    d = p.get("density") or {}
    if d.get("areas"):
        d["areas"] = [_shift(q, dx, dy) if _middle(q) in own else q for q in d["areas"]]
    if d.get("paint"):  # blocks of 32 x 32 squares, 8 in a cell
        n, out = C // 32, {}
        for k, v in d["paint"].items():
            x, y = (int(i) for i in k.split(","))
            out[f"{x + dx * n},{y + dy * n}" if (x // n, y // n) in own else k] = v
        d["paint"] = out
    g = p.get("ground", {}).get("cells")
    if g:
        out = {}
        for k, v in g.items():
            c = tuple(int(i) for i in k.split(","))
            out[f"{c[0] + dx},{c[1] + dy}" if c in own else k] = v
        p["ground"]["cells"] = out
    x, y, w, h = p["new_map"]["cells"]
    p["new_map"]["cells"] = [x + dx, y + dy, w, h]


def put(p: dict, where: str) -> dict:
    """Another way to play a finished map: "alone", "beside" (the game's map, in a free place) or the id of a town of the game whose
    place it takes. The map goes there with all that is on it."""
    from . import replaced
    m = p.get("new_map")
    if not m:
        raise ValueError("У цьому проєкті немає нової карти")
    n, me = max(m["cells"][2:]), p.get("mod_id", "")
    from . import link
    link.drop(p)
    if where == "alone":
        newmap._only_own(p, m)
        m.pop("over", None)
        m["alone"] = True
        return {"cells": m["cells"]}
    if where == "beside":
        here = newmap.own_cells(p)
        fine = not here & newmap._game_cells() and not any(q["cells"] & here for q in newmap._own_maps(me))
        at, over = (m["cells"][:2] if fine else newmap.suggest(n, but=me)), None
    else:
        town = next((t for t in replaced.towns(n) if t["id"] == where), None)
        if not town:
            raise ValueError("Такого міста у грі немає")
        on = [q["name"] for q in newmap._own_maps(me) if q["cells"] & _box(town["at"], n)]
        if on:
            raise ValueError("На цьому місці вже стоїть інша ваша карта: " + ", ".join(on))
        at, over = town["at"], where
    shift(p, at[0] - m["cells"][0], at[1] - m["cells"][1])
    m["alone"] = False
    m.pop("over", None)
    if over:
        m["over"] = over
    return {"cells": m["cells"]}


def base(d, to: str, dx: int, dy: int):
    """A copy of the base of a big map (bigmap.py) under other cells; the files are the same ones on the disk (links), so it is quick
    and takes no room, and undo still finds the old one."""
    from . import atlas, bigmap
    from .config import check_writable
    out = check_writable(d.with_name(to))

    def link(a, b):
        try:
            os.link(a, b)
        except OSError:  # another disk or a file system without links
            shutil.copy2(a, b)

    def name(f: str) -> str:
        return re.sub(r"(?<!\d)(\d+)_(\d+)(?=\.)", lambda q: f"{int(q[1]) + dx}_{int(q[2]) + dy}", f)
    (out / "maps").mkdir(parents=True)
    for f in d.iterdir():
        if f.is_file() and f.suffix in (".lotheader", ".lotpack", ".bin") and not f.name.startswith("worldmap"):
            link(f, out / name(f.name))
    for f in (d / "maps").glob("*") if (d / "maps").is_dir() else ():
        link(f, out / "maps" / name(f.name))
    for f in (d / "map.png", d / "town.json", d / "places.json", d / "names.json"):
        if f.exists():
            link(f, out / f.name)
    if (d / "pic").is_dir():
        (out / "pic").mkdir()
        for f in (d / "pic").iterdir():
            link(f, out / "pic" / f.name)
    for xml in ("worldmap.xml", "worldmap-forest.xml"):
        f = d / f"{xml}.bin"
        if f.exists():
            atlas.write(out, xml, {(x + dx, y + dy): atlas.read_cell(f, x, y) for x, y in atlas.cells(f)})
    if (d / "zones.json").exists():
        bigmap._save(out / "zones.json", [_shift(z, dx, dy) for z in bigmap._load(d / "zones.json")])
    bigmap.mains(d)
    about = bigmap._load(d / "base.json")
    if "streets" in about:
        about["streets"] = [[[[x + dx * C, y + dy * C] for x, y in q], w] for q, w in about["streets"]]
    x, y, w, h = about["m"]["cells"]
    about["m"]["cells"] = [x + dx, y + dy, w, h]
    bigmap._save(out / "base.json", about)
    return out


def stamp() -> str:
    return f"{time.time_ns() // 1000000:x}"
