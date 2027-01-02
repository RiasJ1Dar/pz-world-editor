"""A big map of a real place, made in parts and joined into one.

The whole plan (streets, houses, what stands where) is made for the city at once, so nothing breaks at a seam. The squares are made
in parts of 4x4 cells, by several helpers at a time (workers.py), and kept in mods/<mod>/worlded-base/<name>: the base of the map,
which the editor treats as it treats the game's own cells. So the project file stays small, and what a person changes later lies on
top. A part that is ready is never made again: after a stop, a crash or a lack of memory the work goes on from there."""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
from collections import Counter
from pathlib import Path

from . import basecell, placement

DIR = "worlded-base"
STEP = 4  # cells in a side of a part
PIECE = 16  # cells in a side of what one go of an ordinary computer is: 4 x 4 km
C = 256
NEAR = 20  # squares round a part whose lines still count in it


def folder(p: dict) -> Path | None:
    name = (p.get("new_map") or {}).get("city")
    return placement.MODS_DIR / p["mod_id"] / DIR / name if name else None


def _save(f: Path, data) -> None:
    t = f.with_name(f.name + ".tmp")
    t.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    t.replace(f)


def _load(f: Path):
    return json.loads(f.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- the plan in parts

FEATURES = "features.json.gz"
FRESH = "not-in-the-mod"  # an empty file in the base while its cells are not in the mod yet


def split(p: dict, m: dict, q: dict, old: Path | None = None, only: set[str] | None = None) -> str:
    """Write what each part needs to be made on its own. Returns the name of the base.
    only: just these parts ("i-j") are new (q has what is near them and all the houses), the cells of the others are those of the base old."""
    from . import ground, roads
    name = f"{time.time_ns() // 1000000:x}"
    d = placement.check_writable(placement.MODS_DIR / p["mod_id"] / DIR / name)
    d.mkdir(parents=True)
    (d / FRESH).write_text("", encoding="utf-8")
    from . import newmap
    x0, y0, n = *m["cells"][:2], m["size"] // C
    own = newmap.own_cells({"new_map": m})
    raster = q["raster"]
    rows = {}
    for i in range(n):
        for j in range(n):
            if (x0 + i, y0 + j) not in own or only and not any(f"{(i + a) // STEP * STEP}-{(j + b) // STEP * STEP}" in only for a in (-1, 0, 1) for b in (-1, 0, 1)):
                continue
            raw = raster.crop((i * C, j * C, i * C + C, j * C + C)).tobytes()
            if any(raw):
                rows[x0 + i, y0 + j] = ground.pack(raw)
    parts = [(i, j) for j in range(0, n, STEP) for i in range(0, n, STEP)]
    put: dict = {k: {"cells": [], "ground": {}, "lines": [], "yard": [], "decor": [], "houses": []} for k in parts}
    for (i, j), v in put.items():
        v["cells"] = [[x0 + a, y0 + b] for b in range(j, min(n, j + STEP)) for a in range(i, min(n, i + STEP)) if (x0 + a, y0 + b) in own]
        v["ground"] = {f"{x},{y}": rows[x, y] for x in range(x0 + i - 1, x0 + i + STEP + 1) for y in range(y0 + j - 1, y0 + j + STEP + 1) if (x, y) in rows}

    put = {k: v for k, v in put.items() if v["cells"]}
    parts = [k for k in parts if k in put]
    if only:
        put = {k: v for k, v in put.items() if f"{k[0]}-{k[1]}" in only}

    def of(a, b, c, e, more):
        side = STEP * C
        return [k for k in ((i, j) for j in range(int(b - more) // side * STEP, int(e + more) // side * STEP + 1, STEP)
                            for i in range(int(a - more) // side * STEP, int(c + more) // side * STEP + 1, STEP)) if k in put]
    for kind in ("lines", "yard"):
        for r in q[kind]:
            xs, ys = [u[0] - x0 * C for u in r["points"]], [u[1] - y0 * C for u in r["points"]]
            for k in of(min(xs), min(ys), max(xs), max(ys), NEAR + r.get("width", 0) // 2 + r.get("walk", 0)):
                put[k][kind].append(r)
    for r in q["decor"]:
        for k in of(r["x"] - x0 * C, r["y"] - y0 * C, r["x"] - x0 * C, r["y"] - y0 * C, 4):
            put[k]["decor"].append(r)
    for h in q["houses"]:
        x, y, w, k_ = h["bbox"]
        for k in of(x - x0 * C, y - y0 * C, x - x0 * C + w, y - y0 * C + k_, NEAR):
            put[k]["houses"].append(h)
    signs, same = {}, _same({"m": m, "mod_id": p["mod_id"], "map": p.get("map", basecell.MAP)})
    for (i, j), v in put.items():
        f = d / f"part-{i}-{j}.json"
        _save(f, v)
        signs[f"{i}-{j}"] = hashlib.sha1(same + f.read_bytes()).hexdigest()
    more = [z for z in roads.zones_of({"lines": q["lines"] + q["yard"]})]
    from . import zones
    more += zones.wealth_zones({"moved": q["houses"]})
    here = [z for z in [*q["zones"], *more] if any((int(r[0]) // C, int(r[1]) // C) in own for r in z["rects"])]
    was = _load(old / "base.json") if only else {}
    if only:
        mine = {tuple(c) for v in put.values() for c in v["cells"]}
        new = lambda z: (int(z["rects"][0][0]) // C, int(z["rects"][0][1]) // C) in mine  # noqa: E731
        here = [z for z in (_load(old / "zones.json") if (old / "zones.json").exists() else []) if not new(z)] + [z for z in here if new(z)]
        signs = {**{k: v for k, v in was.get("signs", {}).items() if k not in only}, **signs}
        _take_rest(old, d, {(x0 + i, y0 + j) for i in range(n) for j in range(n)} & own - mine)
    _save(d / "zones.json", here)
    uses = Counter(tuple(h["own"]) for h in q["houses"] if h.get("own"))
    kinds = sorted(uses, key=str)
    _save(d / "base.json", {"m": m, "mod_id": p["mod_id"], "map": p.get("map", basecell.MAP), "parts": [f"{i}-{j}" for i, j in parts], "signs": signs,
                            "count": {**was["count"], "houses": len(q["houses"])} if only else q["count"], "streets": was.get("streets", []) if only else streets(q["lines"]), "taken": sorted({tuple(h["src"]) for h in q["houses"] if not h.get("own")}), "drawn": kinds, "uses": [uses[k] for k in kinds]})
    return name


def _take_rest(old: Path, d: Path, cells: set) -> None:
    """The ready cells of an earlier base for one in which only some parts are new."""
    from .quarter import link
    features = json.loads(gzip.decompress((old / FEATURES).read_bytes()))
    (d / "maps").mkdir(exist_ok=True)
    for x, y in sorted(cells):
        for n in (f"{x}_{y}.lotheader", f"world_{x}_{y}.lotpack", f"chunkdata_{x}_{y}.bin", f"maps/biomemap_{x}_{y}.png"):
            if (old / n).exists():
                link(old / n, d / n)
        _save(d / f"map-{x}-{y}.json", features.get(f"{x}-{y}", [[], []]))


LEVELS = 5


def pictures(d: Path, im, shape: list[str] | None = None) -> None:
    """The map as the window shows it: squares of 256 points, each level twice as coarse as the one before. What is not in the shape
    of the map stays clear."""
    from PIL import Image
    mask = None
    if shape:
        mask = Image.new("L", (len(shape[0]), len(shape)))
        mask.putdata([255 * int(v) for row in shape for v in row])
    out = d / "pic"
    out.mkdir(exist_ok=True)
    for level in range(LEVELS):
        if level:
            im = im.resize((max(1, im.width // 2), max(1, im.height // 2)), Image.BOX)
        clear = mask.resize(im.size, Image.NEAREST) if mask and level else None
        for j in range(0, im.height, C):
            for i in range(0, im.width, C):
                box, name = (i, j, min(i + C, im.width), min(j + C, im.height)), out / f"{level}-{i // C}-{j // C}.png"
                if mask and not level and shape[j // C][i // C] == "0" or clear and not clear.crop(box).getbbox():
                    continue
                one = im.crop(box)
                if clear:
                    one.putalpha(clear.crop(box))
                one.quantize(64, method=Image.Quantize.FASTOCTREE if clear else None).save(name)


def picture(mod_id: str, name: str, level: int, x: int, y: int) -> bytes | None:
    if not re.fullmatch(r"[0-9a-f]+", name) or not re.fullmatch(r"[\w-]+", mod_id):
        return None
    d = placement.MODS_DIR / mod_id / DIR / name
    with _drawing:
        if not (d / "pic").exists() and (d / "map.png").exists():  # made by an earlier version
            from PIL import Image
            Image.MAX_IMAGE_PIXELS = None
            with Image.open(d / "map.png") as im:
                n = _load(d / "base.json")["m"]["size"]
                pictures(d, im.convert("RGB").resize((n, n), Image.NEAREST))
    f = d / "pic" / f"{int(level)}-{int(x)}-{int(y)}.png"
    return f.read_bytes() if f.exists() else None


_drawing = threading.Lock()


def left(d: Path) -> list[str]:
    """The parts that are not ready yet."""
    return [k for k in _load(d / "base.json")["parts"] if (d / f"part-{k}.json").exists()]


def waits(d: Path) -> int:
    """How many steps are left till the map is in the mod: its parts and the last one, the joining."""
    return len(left(d)) + (d / FRESH).exists()


def lost(d: Path) -> int:
    """How many cells of the map are not in the mod though nothing says that it waits: the joining was cut off (a version before the
    mark, a crash, files deleted by hand)."""
    mod = d.parents[1]
    there = {f.name for f in (mod / "42" / "media" / "maps" / mod.name).glob("*.lotheader")}
    return sum(f.name not in there for f in d.glob("*.lotheader"))


def joined(d: Path) -> None:
    (d / FRESH).unlink(missing_ok=True)


def _same(about: dict) -> bytes:
    """What a part is made from besides its own file: the map as a whole, this program, the tiles of the game and the map its houses are from."""
    from . import __version__, realmap
    from .config import GAME_DIR
    m = {k: v for k, v in about["m"].items() if k not in ("city", "real")}  # what came of the real place is in the file of the part
    code = "" if getattr(sys, "frozen", False) else hashlib.sha1(b"".join(f.read_bytes() for f in sorted(Path(__file__).parent.glob("*.py")))).hexdigest()
    game = [[f.name, f.stat().st_size, f.stat().st_mtime_ns] for f in sorted((GAME_DIR / "media" / "tile_definitions").glob("*.tiles"))]
    folder = basecell.game_dir(about["map"])
    game += sorted([q.name, q.stat().st_size, q.stat().st_mtime_ns] for q in os.scandir(folder) if q.name.endswith((".lotheader", ".lotpack"))) if folder.is_dir() else []
    return json.dumps([m, about["mod_id"], about["map"], __version__, realmap.MADE, code, game], sort_keys=True, ensure_ascii=False).encode()


def reuse(d: Path) -> int:
    """Parts that are the same as in an earlier map of this mod are taken from there. How many."""
    signs, count = _load(d / "base.json").get("signs", {}), 0
    want = {signs[k]: k for k in left(d) if k in signs}
    for old in sorted((q for q in d.parent.iterdir() if q != d and (q / FEATURES).exists()), reverse=True):
        about, features = _load(old / "base.json"), None
        for k, sign in about.get("signs", {}).items():
            if sign not in want or (old / f"part-{k}.json").exists():
                continue
            cells = _load(d / f"part-{want[sign]}.json")["cells"]
            files = [n for x, y in cells for n in (f"{x}_{y}.lotheader", f"world_{x}_{y}.lotpack", f"chunkdata_{x}_{y}.bin")]
            if not all((old / n).exists() for n in files):
                continue
            features = features if features is not None else json.loads(gzip.decompress((old / FEATURES).read_bytes()))
            for n in files + [f"maps/biomemap_{x}_{y}.png" for x, y in cells]:
                if (old / n).exists():
                    (d / n).parent.mkdir(exist_ok=True)
                    shutil.copy2(old / n, d / n)  # with its time: the mod has the same file already
            for x, y in cells:
                _save(d / f"map-{x}-{y}.json", features.get(f"{x}-{y}", [[], []]))
            (d / f"part-{want.pop(sign)}.json").unlink()
            count += 1
    return count


def build_part(where: str, k: str) -> int:
    """Make the cells of one part (a job of workers.py)."""
    from . import atlas, biome, district, house_copy, lotbin, newmap, planstore, realmap
    d = Path(where)
    q, about = _load(d / f"part-{k}.json"), _load(d / "base.json")
    m = {**about["m"]}
    m.pop("city", None)
    p = {"mod_id": about["mod_id"], "map": about["map"], "placements": [], "new_map": m}
    if q["ground"]:
        p["ground"] = {"cells": q["ground"]}
    drawn: dict = {}
    for h in q["houses"]:
        if key := h.pop("own", None):
            key = tuple(key)
            if key not in drawn:
                pl = realmap.own_plan(key)
                name = "own" + str(len(drawn))
                planstore.GIVEN[name] = pl
                drawn[key] = name, planstore.building(pl)
            name, b = drawn[key]
            realmap._where(h, b)
            h |= {"src": h["bbox"][:2], "source": {"plan": name, "file": name, "name": name}, "type": b["type"], "floors": b["floors"], "rooms": sum(b["rooms"].values())}
    realmap.lay(p, q)
    cells = [tuple(c) for c in q["cells"]]
    for m_ in p.get("moved", []):  # the houses of the cells round the part have done their work: they bared the ground
        m_["cell"] = tuple(m_["cell"])
    for c in cells:
        hdr, pack, _ = house_copy.compose({**p, "moved": [{**r, "cell": list(r["cell"])} for r in p.get("moved", []) if c in house_copy.cells_of(r)]}, *c, about["map"], whole=p)
        lotbin.save(d, *c, hdr, pack, base=basecell.folder(basecell.world(p), *c))
        fs, wood = newmap.features(p, *c)
        for r in p.get("moved", []):
            if r["cell"] == c:
                fs += atlas.moved_features({**r, "cell": list(c)}, hdr, about["map"])
        _save(d / f"map-{c[0]}-{c[1]}.json", [fs, wood])
    for r in p.get("moved", []):
        r["cell"] = list(r["cell"])
    biome.update(d, p, about["map"], only=set(cells))
    planstore.GIVEN.clear()
    (d / f"part-{k}.json").unlink()
    return len(cells)


def finish(d: Path, tell=None) -> None:
    """Make what is not ready, then the paper map of the whole."""
    from . import atlas, district, house_copy, realmap, shelf, workers
    about = _load(d / "base.json")
    say = tell or (lambda *a: None)
    reuse(d)
    realmap.drawn_ahead(lambda a, n: say("draw", a, n))
    todo = left(d)
    if todo:
        cuts: dict = {}
        need = [h for k in todo for h in _load(d / f"part-{k}.json")["houses"]]  # one part of a town does not need the plans of all of it
        taken = {tuple(h["src"]) for h in need if not h.get("own")}
        own = {tuple(h["own"]) for h in need if h.get("own")}
        for x, y in (q for q in about["taken"] if tuple(q) in taken):
            if not house_copy.cut_file(x, y, district.MARGIN, about["map"]).exists():
                cuts.setdefault((x // C, y // C), []).append([x, y, district.MARGIN])
        workers.run("cut", [[about["map"], v] for v in cuts.values()], lambda a, n: say("take", a, n))
        kept = shelf.names(realmap.own_shelf())
        fresh = [k for k in map(tuple, about["drawn"]) if k in own and realmap.own_name(k) not in kept]
        for news in workers.run("plan", realmap.own_jobs(fresh), lambda a, n: say("draw", a, n)):
            realmap.own_heard(news)
        full, was = len(about["parts"]), len(about["parts"]) - len(todo)
        workers.run("part", [[str(d), k] for k in todo], lambda a, n: say("parts", was + a, full))
        shelf.tidy(realmap.own_shelf())
    if todo or not (d / LESS).exists():
        _simple(d, about)
    if not (d / atlas.FILES[0]).exists():
        say("paper")
        maps, wood, kept = {}, {}, {}
        for f in d.glob("map-*.json"):
            x, y = map(int, f.stem.split("-")[1:])
            fs, w = kept[f"{x}-{y}"] = _load(f)
            one = lambda q: (q[0], [[tuple(v) for v in r] for r in q[1]], [tuple(v) for v in q[2]])  # noqa: E731
            if fs:
                maps[x, y] = [one(v) for v in fs]
            if w:
                wood[x, y] = [one(v) for v in w]
        (d / FEATURES).write_bytes(gzip.compress(json.dumps(kept, separators=(",", ":")).encode(), 6))  # for reuse() by the next map
        atlas.write(d, atlas.FILES[1], wood)
        maps = atlas.spread(maps, [tuple(map(int, k.split("-"))) for k in kept])
        atlas.write(d, atlas.FILES[0], maps)  # the last: when it is there, all is
        for f in d.glob("map-*.json"):
            f.unlink()


LESS = "simpler.json"


def _simple(d: Path, about: dict) -> None:
    """Keep which of its buildings are drawn simpler than they are: the plans of the parts taken from an earlier map may be gone."""
    from . import realmap, shelf
    kept = shelf.names(realmap.own_shelf())
    before = {tuple(k) for f in d.parent.glob("*/" + LESS) for k in _load(f)}
    _save(d / LESS, [k for k in map(tuple, about["drawn"]) if realmap.less(k, kept) or k in before and realmap.own_name(k) not in kept])


def simpler(d: Path) -> list[str]:
    """realmap.simpler() of a big map that is ready."""
    from . import realmap
    about = _load(d / "base.json")
    known = {tuple(k) for k in _load(d / LESS)} if (d / LESS).exists() else set()
    return realmap.simpler([(tuple(k), n) for k, n in zip(about["drawn"], about.get("uses", ()))], known)


# ---------------------------------------------------------------- the base under the project

def streets(lines: list[dict]) -> list:
    """The asphalt streets [[points, width]]: a road to the game's world starts from them."""
    return [[q["points"], q["width"]] for q in lines if q["kind"] == "road" and q.get("width", 0) >= 4 and str(q.get("surface", "")).startswith("asphalt")]


def mains(d: Path) -> dict:
    """{lines: the streets of the map, houses: how many buildings it has}. The parts of a map are gone once it is drawn, so its
    streets are written in base.json at the start (maps of older versions have none)."""
    about = _load(d / "base.json")
    if "streets" not in about:
        seen = {json.dumps(q[0]): q[1] for f in d.glob("part-*.json") for q in streets(_load(f)["lines"])}
        if not seen:
            return {"lines": [], "houses": int((about.get("count") or {}).get("buildings", 0))}
        about["streets"] = [[json.loads(k), w] for k, w in seen.items()]
        about.pop("mains", None)
        _save(d / "base.json", about)
    return {"lines": about["streets"], "houses": int((about.get("count") or {}).get("buildings", 0))}


def ready(p: dict) -> bool:
    d = folder(p)
    return bool(d) and (d / "base.json").exists() and not left(d)


def zones_of(p: dict) -> list[dict]:
    d = folder(p)
    return _zones(str(d / "zones.json")) if d and (d / "zones.json").exists() else []


def _zones(path: str, _cache: dict = {}) -> list[dict]:  # noqa: B006
    if path not in _cache:
        _cache.clear()
        _cache[path] = _load(Path(path))
    return _cache[path]


def copy_cells(p: dict, out: Path, cells: list, tell=None) -> int:
    """Cells of the base nobody changed go to the mod as they are."""
    d, n = folder(p), 0
    for i, (x, y) in enumerate(cells):
        for name in (f"{x}_{y}.lotheader", f"world_{x}_{y}.lotpack", f"chunkdata_{x}_{y}.bin"):
            a, b = d / name, out / name
            s = a.stat()
            if not b.exists() or b.stat().st_mtime_ns != s.st_mtime_ns or b.stat().st_size != s.st_size:
                shutil.copy2(a, b)
                n += 1
        if tell and i % 16 == 0:
            tell("join", i, len(cells))
    return n


def moved(p: dict, dx: int, dy: int) -> str:
    """The base of the project under other cells: its new name."""
    from . import worldroom
    d = folder(p)
    if waits(d):
        raise ValueError("Карту міста ще не доробили: спершу натисніть «Продовжити»")
    name = worldroom.stamp()
    worldroom.base(d, name, dx, dy)
    return name


# ---------------------------------------------------------------- will it fit

def estimate(size: int, buildings: int | None = None, alone: bool = False, cells: int | None = None) -> dict:
    """Before anything is downloaded: does a map of this size fit now, in how many pieces it will be made, and how long it takes."""
    from . import newmap, workers
    n = size // C
    many = cells or n * n  # a town taken by its border has fewer cells than its square
    now = workers.power()
    pieces = max(1, -(-many // PIECE ** 2))
    houses = buildings if buildings is not None else round(many / 16 * 330)
    memory = 350e6 + size * size * 2.6 + houses * 14_000  # the plan of the whole city lies in the memory of one process
    disk = int(many * 600_000 + 150e6)
    mods = placement.MODS_DIR
    room = shutil.disk_usage(next(d for d in (mods, *mods.parents) if d.is_dir())).free  # the folder may not be there yet
    speed = max(.2, now["speed"])
    seconds = (houses * .012 + min(houses * .24, 4000) * 1.0 / now["helpers"] + many * 1.3 / now["helpers"] + houses * .05 / now["helpers"]) / speed + 40
    why = []
    if now["memory"] and memory > now["memory"] * .8:
        why.append("memory")
    if disk > room * .9:
        why.append("disk")
    beside = True
    if not alone:
        try:
            newmap.suggest(n, False)
        except ValueError:
            beside = False
    return {"size": size, "cells": many, "pieces": pieces, "parts": -(-many // STEP ** 2), "houses": houses, "memory": int(memory), "disk": disk, "disk_free": room,
            "minutes": max(1, round(seconds / 60)), "fits": not why, "why": why, "beside": beside, "power": now, "records": size <= RECORDS}


RECORDS = 1024  # up to this size every house stays a record of the project that can be taken by itself
