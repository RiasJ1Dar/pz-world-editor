"""Buildings from other people's map mods: open a mod (a .zip or a folder), list the buildings of its map
cells, and hand one building to house moving (house_copy) so it can be put into the user's own mod.

Map mods come in two lot formats:
  B42 ("LOTH" magic, version 1): 256x256 cells of 32x32 chunks of 8x8 squares; read with lotsrc (editor export).
  B41 (no magic, version 0):     300x300 cells of 30x30 chunks of 10x10 squares. B42 does not load these at all
                                  (it wants 8x8 chunks), so they are read here, square by square, in world
                                  coordinates; a building then lands in B42 cells through house moving.
Both keep world coordinates (x = cell * size + local), so one building has the same x,y in either format.

An opened mod lives in temp\\worlded-imports\\<slug>\\: a .zip is unpacked there (map files and mod.info
only), a B42 map is copied there (the editor export writes text sources next to the lots), and
catalog.json lists the buildings. A folder (for example a Workshop item) is only read.
"""
from __future__ import annotations

import json
import re
import shutil
import struct
import zipfile
from functools import lru_cache
from pathlib import Path

from . import lotsrc, placement
from .config import GAME_DIR, ZOMBOID_ROOT, check_readable, check_writable

IMPORTS = ZOMBOID_ROOT / "temp" / "worlded-imports"
WORKSHOP = GAME_DIR.parent.parent / "workshop" / "content" / "108600"
LOCAL_MODS = ZOMBOID_ROOT / "mods"
# Workshop items fetched with SteamCMD (+force_install_dir temp\downloads\workshop)
DOWNLOADED = ZOMBOID_ROOT / "temp" / "downloads" / "workshop" / "steamapps" / "workshop" / "content" / "108600"
ZIP_LIMIT = 4 << 30  # unpacked bytes
_I = struct.Struct("<i")


# ------------------------------------------------------------------ B41 lots

class _Reader:
    def __init__(self, data: bytes):
        self.b, self.i = data, 0

    def int(self) -> int:
        v = _I.unpack_from(self.b, self.i)[0]
        self.i += 4
        return v

    def line(self) -> str:
        j = self.b.index(b"\n", self.i)
        s = self.b[self.i:j].decode("utf-8", "replace").strip()
        self.i = j + 1
        return s


def lot_format(header: Path) -> str:
    """'b42' (LOTH magic, 8x8 chunks), 'b41' (version 0, 10x10 chunks) or 'unknown'."""
    b = header.read_bytes()[:64]
    if b[:4] == b"LOTH":
        return "b42"
    try:
        r = _Reader(header.read_bytes())
        if r.int() != 0:
            return "unknown"
        for _ in range(r.int()):
            r.line()
        r.i += 1
        w, h = r.int(), r.int()
    except (struct.error, ValueError):
        return "unknown"
    return "b41" if (w, h) == (10, 10) else ("b42" if (w, h) == (8, 8) else "unknown")


class B41Cell:
    """One B41 cell (X_Y.lotheader + world_X_Y.lotpack), in world coordinates."""
    SIZE, CH, PER = 300, 10, 30

    def __init__(self, folder: Path, cx: int, cy: int):
        self.folder, self.cx, self.cy = folder, cx, cy
        r = _Reader((folder / f"{cx}_{cy}.lotheader").read_bytes())
        if r.int() != 0:
            raise ValueError("not a B41 lotheader")
        self.tiles = [r.line() for _ in range(r.int())]
        r.i += 1
        if (r.int(), r.int()) != (10, 10):
            raise ValueError("not a B41 lotheader (chunk size)")
        self.levels = r.int()
        ox, oy = cx * self.SIZE, cy * self.SIZE
        self.rooms = []  # (name, level, [(x,y,w,h) world], [(type,x,y) world])
        for _ in range(r.int()):
            name, level = r.line(), r.int()
            rects = [(r.int() + ox, r.int() + oy, r.int(), r.int()) for _ in range(r.int())]
            objs = [(r.int(), r.int() + ox, r.int() + oy) for _ in range(r.int())]
            self.rooms.append((name, level, rects, objs))
        self.buildings = [[r.int() for _ in range(r.int())] for _ in range(r.int())]
        d = r.b[r.i:r.i + self.PER * self.PER]  # zombie density per 10x10 chunk, index wx * 30 + wy
        self.density = list(d) if len(d) == self.PER * self.PER else None
        self._pack = None
        self._chunks: dict[int, dict] = {}

    def chunk(self, wx: int, wy: int) -> dict:
        """Squares of chunk wx,wy (cell-local chunk numbers): {(X, Y, z): (room, [tiles])}."""
        idx = wx * self.PER + wy
        if idx in self._chunks:
            return self._chunks[idx]
        if self._pack is None:
            self._pack = (self.folder / f"world_{self.cx}_{self.cy}.lotpack").read_bytes()
        b = self._pack
        pos = _I.unpack_from(b, 4 + idx * 8)[0]
        r = _Reader(b)
        r.i = pos
        out = {}
        skip = 0
        X0, Y0 = self.cx * self.SIZE + wx * self.CH, self.cy * self.SIZE + wy * self.CH
        for z in range(self.levels):
            for x in range(self.CH):
                for y in range(self.CH):
                    if skip > 0:
                        skip -= 1
                        continue
                    count = r.int()
                    if count == -1:
                        skip = r.int()
                        if skip > 0:
                            skip -= 1
                            continue
                    if count > 1:
                        room = r.int()
                        out[(X0 + x, Y0 + y, z)] = (room, [self.tiles[r.int()] for _ in range(count - 1)])
        self._chunks[idx] = out
        return out

    def square(self, X: int, Y: int, z: int):
        lx, ly = X - self.cx * self.SIZE, Y - self.cy * self.SIZE
        if not (0 <= lx < self.SIZE and 0 <= ly < self.SIZE):
            return None
        return self.chunk(lx // self.CH, ly // self.CH).get((X, Y, z))


class B42Cell:
    """A B42 cell through lotsrc, with the same interface as B41Cell."""
    SIZE = lotsrc.CELL

    def __init__(self, folder: Path, cx: int, cy: int):
        self.cx, self.cy = cx, cy
        self.hdr, self.pack = lotsrc.load_header(folder, cx, cy), lotsrc.load_pack(folder, cx, cy)
        ox, oy = cx * self.SIZE, cy * self.SIZE
        self.tiles = self.hdr.tiles
        self.levels = self.pack.max_level + 1
        self.rooms = [(r.name, r.level, [(a + ox, b + oy, w, h) for (a, b, w, h) in r.rects],
                       [(t, a + ox, b + oy) for (t, a, b) in r.objects]) for r in self.hdr.rooms]
        self.buildings = self.hdr.buildings

    def square(self, X: int, Y: int, z: int):
        lx, ly = X - self.cx * self.SIZE, Y - self.cy * self.SIZE
        if not (0 <= lx < self.SIZE and 0 <= ly < self.SIZE) or not (self.pack.min_level <= z <= self.pack.max_level):
            return None
        return self.pack.chunks[lotsrc.chunk_index(lx // 8, ly // 8)].get(lotsrc._pos(z, lx % 8, ly % 8, self.pack.min_level))


# ------------------------------------------------------------------ opening a mod

def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", s).strip("_")[:60] or "mod"


def _mod_info(root: Path) -> dict:
    for f in sorted(root.rglob("mod.info"), key=lambda p: (len(p.parts), "42" not in p.parts)):
        info = {}
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            k, _, v = line.partition("=")
            if v:
                info.setdefault(k.strip().lower(), v.strip())
        return info
    return {}


def _map_dirs(root: Path) -> list[Path]:
    return sorted({f.parent for f in root.rglob("*.lotheader")}, key=lambda p: str(p))


def _unzip(zpath: Path, dest: Path) -> None:
    keep = re.compile(r"(^|/)(mod\.info|poster\.png|preview\.png)$|/media/maps/[^/]+/[^/]+$", re.I)
    with zipfile.ZipFile(zpath) as z:
        names = [i for i in z.infolist() if not i.is_dir() and keep.search("/" + i.filename.replace("\\", "/"))]
        if sum(i.file_size for i in names) > ZIP_LIMIT:
            raise ValueError("Архів завеликий (понад 4 ГБ у розпакованому вигляді)")
        for i in names:
            rel = Path(i.filename.replace("\\", "/"))
            if rel.drive or rel.root or ".." in rel.parts:
                continue
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)


def _tilesets() -> set[str]:
    global _TS
    try:
        return _TS
    except NameError:
        from .tilesheets import tile_definitions
        _TS = set(tile_definitions(GAME_DIR))
        return _TS


def _tileset(tile: str) -> str:
    return tile.rsplit("_", 1)[0]


# Tiles without a picture that are right as they are: marks the game grows plants on (the tree marks of
# vegetation_trees_01 are known by their "tree" property)...
_PLANT_MARKS = {"vegetation_foliage_01": range(17), "vegetation_groundcover_01": range(16, 24)}
# ...and old names the game changes itself, but only on a map whose map.info does not say fixed2x=true.
_GAME_RENAMES = {"vegetation_groundcover_01": (*range(6), 44, 45, 46),
                 "floors_exterior_natural_01": (0, 1, 2), "location_restaurant_pie_01": (22, 23),
                 "location_pizzawhirled_01": (32, 34), "location_shop_fossoil_01": (46,),
                 "location_shop_greenes_01": (15, 21, 22, 23)}
# Pieces B42 draws under another number of the same set: the middles and corners of the long red office desks (their
# old pictures are empty, which cut each desk in two) and the box office windows, which are walls as well.
_MOVED = {"location_business_office_generic_01": {2: 73, 3: 171, 4: 76, 9: 81, 11: 84, 12: 84},
          "location_entertainment_theatre_01": {26: 24, 27: 25}}
_GROUND = {"Grass": "blends_natural_01_16", "Dirt": "blends_natural_01_64", "Sand": "blends_natural_01_0"}


@lru_cache(maxsize=None)
def _drawn(t: str, renames: bool) -> str | None:
    """A tile B42 still lists but has no picture for (the game would draw its "missing tile" sign): the same kind
    of ground, or the nearest floor of the same set and material; None for anything that is not a floor."""
    from . import tileprops, tilesheets
    pics = tilesheets.pictures(GAME_DIR)
    ts, n = t.rsplit("_", 1)
    if n.isdigit() and int(n) in _MOVED.get(ts, ()) and f"{ts}_{_MOVED[ts][int(n)]}" in pics:
        return f"{ts}_{_MOVED[ts][int(n)]}"
    if not pics or t in pics or not n.isdigit() or int(n) in _PLANT_MARKS.get(ts, ()) \
            or renames and int(n) in _GAME_RENAMES.get(ts, ()) or "tree" in tileprops.props(t):
        return t
    if ts == "vegetation_trees_01":  # the game grows a tree on any of these; the marks it still uses are 8..11
        return f"{ts}_{8 + int(n) % 4}"
    inside = ts.startswith("floors_interior_")
    if not inside and not tileprops.is_floor(t):
        return None
    made_of = tileprops.props(t).get("FootstepMaterial")
    if not inside and made_of in _GROUND:  # plain ground, not the furrows of a field that share its material
        return _GROUND[made_of]
    near = [q for q in pics if _tileset(q) == ts and tileprops.is_floor(q)
            and (inside or tileprops.props(q).get("FootstepMaterial") == made_of)]
    return min(near, key=lambda q: (abs(int(q.rsplit("_", 1)[1]) - int(n)), q)) if near else None


# B41 tiles that B42 no longer has, and what stands in for them. Old jumbo trees become B42 tree markers
# (vegetation_trees_01_8..11: the game picks the kind of tree when the chunk loads).
def b42_tile(t: str, old: bool = False, renames: bool = False) -> str | None:
    """The B42 name for tile t, or None when the game has nothing like it (the mod's own tiles are kept by the
    caller if the mod's tiles go along). old=True: a tile of a B41 map, which B42 may know by name only;
    renames=True: the map goes on without fixed2x=true, so the game changes old names itself."""
    ts = _tileset(t)
    if ts in _tilesets():
        return _drawn(t, renames) if old else t
    if ts.startswith("jumbo_tree_"):
        try:
            return f"vegetation_trees_01_{8 + int(t.rsplit('_', 1)[1]) % 4}"
        except ValueError:
            return "vegetation_trees_01_8"
    return None


def _cell_class(fmt: str):
    return B41Cell if fmt == "b41" else B42Cell


def _cells(folder: Path) -> list[tuple[int, int]]:
    out = []
    for f in folder.glob("*.lotheader"):
        m = re.match(r"^(-?\d+)_(-?\d+)\.lotheader$", f.name)
        if m:
            out.append((int(m.group(1)), int(m.group(2))))
    return sorted(out)


def open_mod(path: str, refresh: bool = False) -> dict:
    """Open a map mod (a .zip or a folder) and list its buildings. The list is kept in
    temp\\worlded-imports\\<slug>\\catalog.json; opening it again reads that file unless refresh."""
    src = check_readable(path)
    if not src.exists():
        raise FileNotFoundError(path)
    slug = _slug(src.stem if src.is_file() else (src.name if src.parent != WORKSHOP else src.name))
    if src.is_dir() and src.parent in (WORKSHOP, DOWNLOADED):
        info0 = _mod_info(src)
        slug = _slug(f"{info0.get('id') or info0.get('name') or src.name}-{src.name}")
    home = check_writable(IMPORTS / slug)
    cat = home / "catalog.json"
    stamp = src.stat().st_mtime
    if cat.exists() and not refresh:
        c = json.loads(cat.read_text(encoding="utf-8"))
        if c.get("source") == str(src) and c.get("stamp") == stamp:
            return c
    home.mkdir(parents=True, exist_ok=True)
    if src.is_file():
        if src.suffix.lower() != ".zip":
            raise ValueError("Потрібен .zip мода або тека мода")
        files = home / "files"
        if files.exists():
            shutil.rmtree(files)
        _unzip(src, files)
        root = files
    else:
        root = src
    info = _mod_info(root)
    maps, buildings, problems = [], [], []
    known = _tilesets()
    for d in _map_dirs(root):
        cells = _cells(d)
        if not cells:
            continue
        fmt = lot_format(d / f"{cells[0][0]}_{cells[0][1]}.lotheader")
        if fmt == "unknown":
            problems.append(f"{d.name}: невідомий формат лотів")
            continue
        read_dir = d
        if fmt == "b42":  # the editor export writes text sources next to the lots: work on a copy
            read_dir = home / "maps" / d.name
            read_dir.mkdir(parents=True, exist_ok=True)
            for f in d.iterdir():
                if f.is_file() and (f.suffix in (".lotheader", ".lotpack", ".bin") or f.name == "map.info"):
                    t = read_dir / f.name
                    if not t.exists() or t.stat().st_size != f.stat().st_size:
                        shutil.copy2(f, t)
        maps.append({"name": d.name, "format": fmt, "dir": str(read_dir), "cells": [list(c) for c in cells],
                     "cell_size": _cell_class(fmt).SIZE})
        for (cx, cy) in cells:
            try:
                cell = _cell_class(fmt)(read_dir, cx, cy)
            except Exception as e:  # noqa: BLE001
                problems.append(f"{d.name} {cx},{cy}: {e}")
                continue
            for bi, ridx in enumerate(cell.buildings):
                buildings.append(_describe(d.name, fmt, cell, bi, ridx, known))
    for b in buildings:
        b["vanilla"] = _is_vanilla(b)
    c = {"slug": slug, "source": str(src), "stamp": stamp, "root": str(root), "name": info.get("name") or src.stem,
         "id": info.get("id"), "maps": maps, "buildings": buildings, "problems": problems,
         "counts": {"buildings": len(buildings), "new": sum(1 for b in buildings if not b["vanilla"])}}
    cat.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    return c


def _describe(map_name: str, fmt: str, cell, bi: int, ridx: list[int], known: set[str]) -> dict:
    rooms = [cell.rooms[i] for i in ridx if 0 <= i < len(cell.rooms)]
    real = [r for r in rooms if r[0] != "emptyoutside"] or rooms
    xs = [a for r in real for (a, b, w, h) in r[2]]
    ys = [b for r in real for (a, b, w, h) in r[2]]
    x2 = [a + w for r in real for (a, b, w, h) in r[2]]
    y2 = [b + h for r in real for (a, b, w, h) in r[2]]
    bbox = [min(xs), min(ys), max(x2) - min(xs), max(y2) - min(ys)] if xs else [0, 0, 0, 0]
    levels = sorted({r[1] for r in rooms})
    counts: dict[str, int] = {}
    for r in real:
        counts[r[0]] = counts.get(r[0], 0) + 1
    # tiles the building uses (squares of its rooms), to find tilesets the game does not have
    used: set[str] = set()
    for r in rooms:
        for (a, b, w, h) in r[2]:
            for X in range(a, a + w):
                for Y in range(b, b + h):
                    e = cell.square(X, Y, r[1])
                    if e:
                        used.update(_tileset(t) for t in e[1])
    missing = sorted(t for t in used if t not in known)
    return {"key": f"{map_name}:{cell.cx}_{cell.cy}:{bi}", "map": map_name, "format": fmt, "cell": [cell.cx, cell.cy],
            "building": bi, "bbox": bbox, "levels": levels, "floors": max(1, max(levels) + 1) if levels else 1,
            "basement": bool(levels and min(levels) < 0), "rooms": counts, "n_rooms": sum(counts.values()),
            "type": placement.building_type([r[0] for r in real]), "missing_tilesets": missing}


def _is_vanilla(b: dict) -> bool:
    """The game has a building with the same rooms on the same spot (map mods often ship whole game cells)."""
    if not b["n_rooms"]:
        return False
    x, y, w, h = b["bbox"]
    for (px, py) in ((x + w // 2, y + h // 2), (x, y), (x + w - 1, y + h - 1)):
        try:
            v = placement.building_at(px, py)
        except Exception:  # noqa: BLE001
            return False
        if v:
            vx, vy, vw, vh = v["bbox"]
            same_box = abs(vx - x) <= 1 and abs(vy - y) <= 1 and abs(vw - w) <= 2 and abs(vh - h) <= 2
            vr = {k: n for k, n in v["rooms"].items() if k != "emptyoutside"}
            if same_box and set(vr) == set(b["rooms"]):
                return True
    return False


def opened() -> list[dict]:
    """Mods opened before (their catalog.json), newest first."""
    out = []
    if IMPORTS.exists():
        for f in sorted(IMPORTS.glob("*/catalog.json"), key=lambda p: -p.stat().st_mtime):
            try:
                c = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            out.append({"slug": c["slug"], "name": c["name"], "id": c.get("id"), "source": c["source"],
                        "counts": c["counts"], "maps": [m["name"] + " (" + m["format"] + ")" for m in c["maps"]]})
    return out


def available() -> list[dict]:
    """Map mods already on this computer: Workshop items (Steam's and the ones fetched with SteamCMD) and
    mods\\ folders that have lots. Each folder is looked at once; the answer is kept in available.json."""
    cache_f = IMPORTS / "available.json"
    try:
        cache = json.loads(cache_f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    out, new_cache = [], {}
    for base, where in ((WORKSHOP, "workshop"), (DOWNLOADED, "downloaded"), (LOCAL_MODS, "local")):
        if not base.exists():
            continue
        for d in sorted(base.iterdir()):
            if not d.is_dir():
                continue
            stamp = d.stat().st_mtime
            hit = cache.get(str(d))
            if not hit or hit.get("stamp") != stamp:
                heads = next(d.rglob("*.lotheader"), None)
                info = _mod_info(d) if heads else {}
                hit = {"stamp": stamp, "map": bool(heads), "name": info.get("name") or d.name, "id": info.get("id"),
                       "format": lot_format(heads) if heads else None}
            new_cache[str(d)] = hit
            if hit["map"]:
                out.append({"path": str(d), "where": where, "name": hit["name"], "id": hit["id"], "format": hit["format"]})
    IMPORTS.mkdir(parents=True, exist_ok=True)
    cache_f.write_text(json.dumps(new_cache, ensure_ascii=False), encoding="utf-8")
    return out


def catalog(slug: str) -> dict:
    f = IMPORTS / slug / "catalog.json"
    if not f.exists():
        raise ValueError(f"Мод «{slug}» ще не відкрито")
    return json.loads(f.read_text(encoding="utf-8"))


def find(slug: str, key: str) -> tuple[dict, dict]:
    c = catalog(slug)
    for b in c["buildings"]:
        if b["key"] == key:
            m = next(m for m in c["maps"] if m["name"] == b["map"])
            return b, m
    raise ValueError(f"У моді «{slug}» немає будівлі {key}")


def homes(slug: str, sheets) -> tuple[dict[str, str], list[str]]:
    """The mods on this computer that bring tiles the game does not have: ({sheet: mod id}, sheets nobody here has).
    The mod the building comes from and those it requires go first: another mod may have a sheet of the same name."""
    from . import owntiles
    have, found, lost = owntiles.sheet_homes(), {}, []
    first = owntiles.needed_by((catalog(slug).get("id") or "").lstrip("\\"))
    for s in sorted(sheets):
        mods = have.get(s, ())
        if mods:
            found[s] = next((m for m in first if m in mods), mods[0])
        else:
            lost.append(s)
    return found, lost


def whose_tiles(slug: str) -> dict:
    """The catalog, where a building of tiles that are not the game's says which mods have them ("tiles_from") and which sheets
    nobody here has ("no_tiles"): it cannot be placed because of these."""
    c = catalog(slug)
    found, lost = homes(slug, {s for b in c["buildings"] for s in b["missing_tilesets"]})
    return {**c, "buildings": [{**b, "tiles_from": sorted({found[s] for s in b["missing_tilesets"] if s in found}),
                                "no_tiles": [s for s in b["missing_tilesets"] if s in lost]} if b["missing_tilesets"] else b for b in c["buildings"]]}


def brings(slug: str) -> set[str]:
    """The sheets of tiles in the files of an opened mod itself, whether the game can see it or not."""
    from . import tileprops
    root = Path(catalog(slug)["root"])
    # a mod folder, a version of it (42, common), a Workshop item (mods/<name>), a version of a mod in it
    return {s for d in ("media", "*/media", "*/*/media", "*/*/*/media") for f in root.glob(d + "/*.tiles") for s in tileprops.sheets(f)}


def foreign(ext: dict) -> set[str]:
    """The sheets of a building and its yard (extract) that are neither the game's nor replaced by its own."""
    return {_tileset(t) for (_, tiles) in ext["squares"].values() for t in tiles
            if _tileset(t) not in _tilesets() and b42_tile(t) is None}


def blank(ext: dict, found: dict[str, str]) -> list[str]:
    """The tiles of a building (extract) that the mods they come from (homes) have no picture of: the game shows nothing there."""
    from . import owntiles
    has: dict = {}
    for m in set(found.values()):
        try:
            has[m] = owntiles.pictured(m)
        except (OSError, ValueError, struct.error):  # its pack cannot be read: nothing is known, and a warning must not stop the work
            has[m] = {}
    return sorted({t for _, tiles in ext.get("squares", {}).values() for t in tiles if (m := found.get(_tileset(t))) and has[m] and t not in has[m]})


def extract(slug: str, key: str, margin: int = 6) -> dict:
    """One building of an opened mod with its yard (`margin` squares around), in world coordinates:
    rooms [(name, level, rects, objects)] and squares {(X, Y, z): (room index in rooms or -1, tiles)}."""
    b, m = find(slug, key)
    cls = _cell_class(m["format"])
    folder = Path(m["dir"])
    cells: dict[tuple[int, int], object] = {}

    def cell(cx, cy):
        if (cx, cy) not in cells:
            cells[(cx, cy)] = cls(folder, cx, cy) if (folder / f"{cx}_{cy}.lotheader").exists() else None
        return cells[(cx, cy)]

    home = cell(*b["cell"])
    ridx = home.buildings[b["building"]]
    rooms = [home.rooms[i] for i in ridx]
    own = {i: k for k, i in enumerate(ridx)}
    x, y, w, h = b["bbox"]
    rect = (x - margin, y - margin, w + 2 * margin, h + 2 * margin)
    S = cls.SIZE
    zs = range(min([0] + b["levels"]), max([0] + b["levels"]) + 1)
    squares = {}
    for X in range(rect[0], rect[0] + rect[2]):
        for Y in range(rect[1], rect[1] + rect[3]):
            c = cell(X // S, Y // S)
            if c is None:
                continue
            for z in zs:
                e = c.square(X, Y, z)
                if e and e[1]:
                    room = own.get(e[0], -1) if c is home else -1
                    squares[(X, Y, z)] = (room, list(e[1]))
    return {"building": b, "rooms": rooms, "rect": list(rect), "levels": [zs.start, zs.stop - 1], "squares": squares}
