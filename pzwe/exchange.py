"""Buildings to files and back: the editor's own file, BuildingEd (.tbx), TileZed (.tmx), the game's basements (.pzby),
and the person's own library of buildings.

TBX and TMX go through squares ({(x, y, z): (room, [tiles bottom to top])}): the picture and the rooms stay the same,
the recipe (which roof, which style) does not; the editor's own file keeps everything.
What is opened comes from strangers: no entities, no other files or addresses are read, sizes are limited."""
from __future__ import annotations

import base64
import colorsys
import json
import re
import shutil
import struct
import tempfile
import time
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.parsers import expat
from xml.sax.saxutils import quoteattr

from . import config, plans, tileprops

FORMAT, VERSION = "pz-world-editor-building", 1
MAX_FILE, MAX_NODES, MAX_DEPTH, MAX_VALUES = 24 << 20, 300_000, 16, 12_000_000
LAYERS = ("Floor FloorGrime FloorGrime2 FloorFurniture Walls WallTrim Walls2 WallTrim2 RoofCap RoofCap2 WallOverlay WallOverlay2 "
          "WallGrime WallGrime2 WallFurniture WallFurniture2 Frames Doors Windows Curtains Furniture Furniture2 Furniture3 Furniture4 "
          "Curtains2 WallFurniture3 WallFurniture4 WallOverlay3 WallOverlay4 Roof Roof2 RoofTop").split()
_AT = {n: i for i, n in enumerate(LAYERS)}
GROUND = "FloorsUnderGround"  # a property of the building: BuildingEd keeps it, it has no floors below the ground itself
_TILE = re.compile(r"^([A-Za-z0-9_\-]{1,90})_(\d{1,6})$")
LIBRARY = config.ZOMBOID_ROOT / "projects" / "worlded-library"
EXPORTS = config.ZOMBOID_ROOT / "projects" / "worlded-exports"
KINDS = ("own", "tbx", "tmx", "pzby")
ENDS = {"own": ".pzbuilding.json", "tbx": ".tbx", "tmx": ".tmx", "pzby": ".pzby"}


# ---------------------------------------------------------------- reading XML of strangers

def _xml(data: bytes) -> ET.Element:
    if len(data) > MAX_FILE:
        raise ValueError(f"Файл завеликий: щонайбільше {MAX_FILE >> 20} МБ")
    depth = nodes = 0
    p = expat.ParserCreate()

    def start(name, attrs):
        nonlocal depth, nodes
        depth, nodes = depth + 1, nodes + 1
        if depth > MAX_DEPTH or nodes > MAX_NODES or len(attrs) > 40 or any(len(v) > 8192 for v in attrs.values()):
            raise ValueError("Файл надто складний: це не будівля")

    def end(name):
        nonlocal depth
        depth -= 1

    def no(*_):
        raise ValueError("Файл має власні визначення (DTD): такі файли не відкриваю")
    p.StartElementHandler, p.EndElementHandler, p.StartDoctypeDeclHandler, p.EntityDeclHandler = start, end, no, no
    try:
        p.Parse(data, True)
        return ET.fromstring(data)
    except (expat.ExpatError, ET.ParseError, LookupError) as ex:
        raise ValueError(f"Файл пошкоджено: {ex}") from ex


def _tile(name: str) -> str:
    """«floors_01_040» of BuildingEd is «floors_01_40» of the game."""
    m = _TILE.match((name or "").strip())
    if not m:
        raise ValueError(f"Файл пошкоджено: {str(name)[:60]!r}")
    return f"{m[1]}_{int(m[2])}"


def _int(e: ET.Element, key: str, default: int | None = None) -> int:
    v = e.get(key)
    try:
        return default if v is None and default is not None else int(v)
    except (TypeError, ValueError) as ex:
        raise ValueError(f"Файл пошкоджено: {e.tag} {key}={str(v)[:40]}") from ex


def _csv(text: str | None, *sizes: int) -> list[int]:
    try:
        v = [int(q) for q in (text or "").replace("\n", "").replace("\r", "").split(",") if q.strip()]
    except ValueError as ex:
        raise ValueError("Файл пошкоджено: у сітці не числа") from ex
    if len(v) not in sizes or any(q < 0 for q in v):
        raise ValueError(f"Файл пошкоджено: у сітці {len(v)} значень замість {sizes[0]}")
    return v


class _Notes:
    """What did not come over, each thing once with how many times."""

    def __init__(self):
        self.n: dict[str, int] = {}

    def add(self, text: str, n: int = 1):
        self.n[text] = self.n.get(text, 0) + n

    def list(self) -> list[str]:
        return [f"{k}: {v}" for k, v in list(self.n.items())[:60]]


def _room_name(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_\-]", "", name or "")[:60]
    return s if s.strip("_-") else "room"


def _plan(name: str, w: int, h: int, squares: dict, rooms: list[str], notes: _Notes) -> dict:
    """Squares of a file as a plan: without the tiles this game does not have and without empty rows around."""
    gone: dict[str, int] = {}
    for k, (r, ts) in squares.items():
        bad = [t for t in ts if not tileprops.exists(t)]
        if bad:
            for t in bad:
                gone[t] = gone.get(t, 0) + 1
            squares[k] = (r, [t for t in ts if t not in bad])
    if gone:
        some = sorted(gone)
        notes.add(f"Плитки, яких немає в грі ({', '.join(some[:6])}{'…' if len(some) > 6 else ''})", sum(gone.values()))
    if not any(r >= 0 for r, _ in squares.values()):
        raise ValueError("У файлі немає жодної кімнати")
    if w > plans.MAX or h > plans.MAX:
        raise ValueError(f"Завелика будівля: редактор бере до {plans.MAX}×{plans.MAX} квадратів")
    names = [_room_name(q) for q in rooms]
    changed = sum(a != b for a, b in zip(names, rooms))
    if changed:
        notes.add("Назви кімнат виправлено під правила гри", changed)
    return plans.from_squares((name or "Будинок")[:80], w, h, squares, names)


# ---------------------------------------------------------------- BuildingEd

def _entry(entries: list, n: int, form: str) -> str:
    return entries[n - 1].get(form, "") if 0 < n <= len(entries) else ""


def read_tbx(data: bytes, name: str = "", under: bool = False) -> tuple[dict, list[str]]:
    """A building of BuildingEd: drawn tiles and the tools' own walls, doors, windows, stairs and furniture."""
    root = _xml(data)
    if root.tag != "building":
        raise ValueError("Це не будівля BuildingEd (.tbx)")
    if not 1 <= _int(root, "version") <= 7:
        raise ValueError(f"Невідома версія файлу: {root.get('version')}")
    w, h, notes = _int(root, "width"), _int(root, "height"), _Notes()
    if not (0 < w <= plans.MAX and 0 < h <= plans.MAX):
        raise ValueError(f"Завелика будівля: редактор бере до {plans.MAX}×{plans.MAX} квадратів")
    entries = [{t.get("enum", ""): _tile(t.get("tile")) for t in e.findall("tile") if t.get("tile") and t.get("tile") != "none"}
               for e in root.findall("tile_entry")]
    furniture = [(f.get("layer") or "Furniture",
                  {e.get("orient", ""): [(_int(t, "x"), _int(t, "y"), _tile(t.get("name"))) for t in e.findall("tile") if t.get("name")]
                   for e in f.findall("entry")}) for f in root.findall("furniture")]
    user = [_tile(t.get("tile")) for t in root.findall("user_tiles/tile")]
    rooms = root.findall("room")
    names = [r.get("InternalName") or r.get("Name") or "" for r in rooms]
    props = {p.get("name"): p.get("value", "") for p in root.findall("properties/property")}
    floors = root.findall("floor")
    if not 1 <= len(floors) <= plans.MAX_Z - plans.MIN_Z + 1:
        raise ValueError("У файлі немає жодного поверху")
    low = -len(floors) if under or "PZBYLevels" in props else -int(props[GROUND]) if props.get(GROUND, "").isdigit() else 0
    if low < plans.MIN_Z or low + len(floors) - 1 > plans.MAX_Z:
        raise ValueError(f"Поверхи: від {plans.MIN_Z} до {plans.MAX_Z}")
    glob = lambda key: _int(root, key, 0)  # noqa: E731
    squares: dict = {}
    stairs, roof, values = [], [], 0
    for n, f in enumerate(floors):
        z = low + n
        grid = _csv(f.findtext("rooms"), w * h) if f.find("rooms") is not None else [0] * (w * h)
        if any(v > len(rooms) for v in grid):
            raise ValueError("Файл пошкоджено: кімнати з таким номером немає")
        room = lambda x, y: grid[y * w + x] if 0 <= x < w and 0 <= y < h else 0  # noqa: E731
        sq: dict = {}  # (x, y) -> {layer: tile}

        def put(x, y, layer, tile, free=True):
            if not tile or not (-1 <= x <= w + 1 and -1 <= y <= h + 1):
                return
            q = sq.setdefault((x, y), {})
            i = _AT.get(layer, _AT["Furniture"])
            while free and i in q and i < len(LAYERS) - 1:
                i += 1
            q[i] = tile
        walls: dict = {}
        for y in range(h + 1):
            for x in range(w + 1):
                r = room(x, y)
                if r:
                    put(x, y, "Floor", _entry(entries, _int(rooms[r - 1], "Floor", 0), "Floor"))
                for s, o in (("North", room(x, y - 1)), ("West", room(x - 1, y))):
                    if r != o:
                        walls[x, y, s] = _int(rooms[r - 1], "InteriorWall", 0) if r and o else glob("ExteriorWall")
        rest = []
        for o in f.findall("object"):
            if o.get("type") != "wall":
                rest.append(o)
                continue
            s, x, y = "North" if o.get("dir") == "W" else "West", _int(o, "x"), _int(o, "y")
            for i in range(min(_int(o, "length", 1), plans.MAX)):
                walls[(x + i, y, s) if s == "North" else (x, y + i, s)] = _int(o, "Tile", 0)
        form, more = {}, []
        for o in rest:
            kind, x, y, d = o.get("type"), _int(o, "x"), _int(o, "y"), o.get("dir")
            if kind in ("door", "window"):
                s = "North" if d == "N" else "West"
                form[x, y, s] = kind
                own = _int(o, "Tile", 0) or glob("Door" if kind == "door" else "Window")
                more.append((x, y, "Doors" if kind == "door" else "Windows", _entry(entries, own, s)))
                if kind == "door":
                    more.append((x, y, "Frames", _entry(entries, _int(o, "FrameTile", 0), s)))
                elif _int(o, "CurtainsTile", 0) or _int(o, "ShuttersTile", 0):
                    notes.add("Штори й віконниці не перенесено")
            elif kind == "stairs":
                stairs.append((x, y, z, "W" if d == "W" else "N", _entry(entries, _int(o, "Tile", 0) or glob("Stairs"), "West1")))
            elif kind == "furniture":
                i = _int(o, "FurnitureTiles")
                if not 0 <= i < len(furniture):
                    raise ValueError("Файл пошкоджено: меблів із таким номером немає")
                layer, turns = furniture[i]
                parts = turns.get(o.get("orient", ""))
                if not parts:
                    notes.add("Меблі без такого повороту пропущено")
                more += [(x + a, y + b, layer, t) for a, b, t in parts or ()]
            elif kind == "roof":
                roof.append((_int(o, "width", 1) * _int(o, "height", 1), o.get("RoofType", "")))
            else:
                notes.add("Невідомі об'єкти пропущено")
        for (x, y, s), n_ in walls.items():
            tile = _entry(entries, n_, s + form.get((x, y, s), "").title()) or _entry(entries, n_, s)
            put(x, y, "Walls" if s == "North" else "Walls2", tile)
        for q in more:
            put(*q)
        drawn = set()
        for layer in f.findall("tiles"):
            v = _csv(layer.text, (w + 1) * (h + 1), w * h)
            values += len(v)
            if values > MAX_VALUES:
                raise ValueError("Файл надто складний: це не будівля")
            gw = w + 1 if len(v) == (w + 1) * (h + 1) else w
            name_ = layer.get("layer") or "Furniture"
            for i, q in enumerate(v):
                if q > len(user):
                    raise ValueError("Файл пошкоджено: плитки з таким номером немає")
                if q:
                    k = (i % gw, i // gw)
                    drawn.add((k, name_, user[q - 1]))
                    if name_ == "Walls":
                        sq.get(k, {}).pop(_AT["Walls2"], None)  # the tools' two walls of a square give way to the drawn one
        order = {q.get("layer") or "Furniture": i for i, q in enumerate(f.findall("tiles"))}
        for k, name_, t in sorted(drawn, key=lambda q: (order[q[1]], q)):
            i = _AT.get(name_)
            sq.setdefault(k, {})[i if i is not None else {"FloorOverlay": 0.1, "Vegetation": 3.5}.get(name_, 100 + order[name_])] = t
        for (x, y), q in sq.items():
            squares[x, y, z] = (room(x, y) - 1, [q[i] for i in sorted(q)])
        for y in range(h):
            for x in range(w):
                if room(x, y):
                    squares.setdefault((x, y, z), (room(x, y) - 1, []))
    sets = plans.stair_sets()
    for x, y, z, d, t in stairs:  # BuildingEd keeps the same corner and direction as a plan does
        n = next((n for n, q in sets.items() if t in q["W"] or t in q["N"]), plans.STAIRS)
        for i, step in enumerate(sets[n][d]):
            k = (x + (i + 1 if d == "W" else 0), y + (i + 1 if d == "N" else 0), z)
            r, ts = squares.get(k, (-1, []))
            squares[k] = (r, [*ts, step])
    plan = _plan(name or "BuildingEd", w, h, squares, names, notes)
    if roof and plan["roof"]["type"] == "none":
        t = max(roof)[1]
        plan["roof"]["type"] = "flat" if "Flat" in t else "shed" if t.startswith(("Slope", "Shallow")) else "gable"
        notes.add("Дах BuildingEd замінено дахом редактора")
    return plans.clean(plan), notes.list()


def _stack(ts: list[str], notes: _Notes) -> list[tuple[int, str]]:
    """Tiles of a square on BuildingEd's layers: the usual layer when the order from bottom to top allows it."""
    from .plan_api import _hangs, _is_wall
    doors, out, last = plans._openings(), [], -1
    for n, t in enumerate(ts):
        p = tileprops.props(t)
        if t.startswith("roofs_"):
            fam = ("Roof", "Roof2", "RoofTop")
        elif "solidfloor" in p or "FloorOverlay" in p or t.startswith(("floors_", "blends_")):
            fam = ("Floor", "FloorGrime", "FloorGrime2", "FloorFurniture")
        elif t in doors:
            fam = ("Doors",) if doors[t][0] == "door" else ("Windows",)
        elif t.startswith("fixtures_doors_frames"):
            fam = ("Frames",)
        elif _is_wall(t):
            fam = ("Walls", "Walls2", "WallTrim2", "RoofCap", "RoofCap2")
        elif _hangs(t):
            fam = ("WallOverlay", "WallOverlay2", "WallFurniture", "WallFurniture2", "WallFurniture3", "WallFurniture4")
        else:
            fam = ("Furniture", "Furniture2", "Furniture3", "Furniture4")
        i = next((_AT[q] for q in fam if _AT[q] > last), last + 1)
        out.append((i, t))
        last = i
    if last >= len(LAYERS):
        if len(ts) > len(LAYERS):
            notes.add("Забагато предметів на одному квадраті, верхні пропущено", len(ts) - len(LAYERS))
        out = list(enumerate(ts[:len(LAYERS)]))
    return out


def _sheets(plan: dict, notes: _Notes) -> dict:
    """The plan ready to be written: size with everything that stands out, per level {layer: {(x, y): tile}} and rooms."""
    b = plans.build(plan)
    sq = {k: ts for k, (_, ts) in b["squares"].items() if ts}
    if not any(any(map(any, g)) for g in plan["levels"].values()):
        raise ValueError("У будівлі ще немає жодної кімнати")
    x0, y0 = min(0, *(k[0] for k in sq)), min(0, *(k[1] for k in sq))
    w, h = max(plan["w"], *(k[0] for k in sq)) - x0, max(plan["h"], *(k[1] for k in sq)) - y0
    low, high = min(0, *(k[2] for k in sq)), max(0, *(k[2] for k in sq))
    out = {z: {} for z in range(low, high + 1)}
    for (x, y, z), ts in sorted(sq.items()):
        for i, t in _stack(ts, notes):
            out[z].setdefault(i, {})[x - x0, y - y0] = t
    rooms = {z: {(x - x0, y - y0): v for y, row in enumerate(plan["levels"].get(str(z), ())) for x, v in enumerate(row) if v} for z in out}
    return {"w": w, "h": h, "low": low, "levels": out, "rooms": rooms}


def _grid(cells: dict, num, w: int, h: int) -> str:
    rows = [",".join(str(num(cells[x, y]) if (x, y) in cells else 0) for x in range(w)) for y in range(h)]
    return "\n" + ",\n".join(rows) + "\n"


def _colour(i: int) -> tuple[int, int, int]:
    return tuple(int(255 * v) for v in colorsys.hls_to_rgb(i * 0.618 % 1, 0.55, 0.45))


def write_tbx(plan: dict) -> tuple[str, list[str]]:
    """The plan for BuildingEd: every tile drawn on its layer, so BuildingEd adds nothing of its own."""
    notes = _Notes()
    s = _sheets(plan, notes)
    w, h = s["w"], s["h"]
    tiles = sorted({t for lv in s["levels"].values() for c in lv.values() for t in c.values()})
    num = {t: i + 1 for i, t in enumerate(tiles)}
    zero = " ".join(f'{k}="0"' for k in ("ExteriorWall", "ExteriorWallTrim", "Door", "DoorFrame", "Window", "Curtains", "Shutters", "Stairs",
                                         "RoofCap", "RoofSlope", "RoofTop", "GrimeWall"))
    out = ['<?xml version="1.0" encoding="UTF-8"?>', f'<building version="4" width="{w}" height="{h}" {zero}>']
    if s["low"]:
        out += [" <properties>", f'  <property name="{GROUND}" value="{-s["low"]}"/>', " </properties>"]
    out += [" <user_tiles>", *(f"  <tile tile={quoteattr(t)}/>" for t in tiles), " </user_tiles>", " <used_tiles></used_tiles>", " <used_furniture></used_furniture>"]
    for i, r in enumerate(plan["rooms"]):
        out.append(f' <room Name={quoteattr(r["name"])} InternalName={quoteattr(r["name"])} Color="{" ".join(map(str, _colour(i)))}" InteriorWall="0" '
                   f'InteriorWallTrim="0" Floor="0" GrimeFloor="0" GrimeWall="0"/>')
    for z, layers in s["levels"].items():
        out += [" <floor>", f'  <rooms>{_grid(s["rooms"][z], lambda v: v, w, h)}</rooms>']
        out += [f'  <tiles layer="{LAYERS[i]}">{_grid(layers[i], num.__getitem__, w + 1, h + 1)}</tiles>' for i in sorted(layers)]
        out.append(" </floor>")
    return "\n".join([*out, "</building>", ""]), notes.list()


# ---------------------------------------------------------------- TileZed

def write_tmx(plan: dict) -> tuple[str, list[str]]:
    """The plan as a map of TileZed: signed levels, rooms in the RoomDefs groups. The sheets' pictures are TileZed's own."""
    notes = _Notes()
    s = _sheets(plan, notes)
    w, h = s["w"] + 1, s["h"] + 1
    top: dict[str, int] = {}
    for lv in s["levels"].values():
        for c in lv.values():
            for t in c.values():
                a, i = plans._split(t)
                top[a] = max(top.get(a, 0), i)
    first, at = {}, 1
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           f'<map version="2.0" orientation="levelisometric" width="{w}" height="{h}" tilewidth="64" tileheight="32">']
    for a in sorted(top):
        rows = top[a] // 8 + 1
        first[a] = at
        out += [f' <tileset firstgid="{at}" name={quoteattr(a)} tilewidth="64" tileheight="128">',
                f'  <image source={quoteattr(a + ".png")} width="512" height="{rows * 128}"/>', " </tileset>"]
        at += rows * 8

    def gid(t):
        a, i = plans._split(t)
        return first[a] + i
    for z, layers in s["levels"].items():
        for i in sorted(layers):
            out += [f' <layer name="{LAYERS[i]}" level="{z}" width="{w}" height="{h}">',
                    f'  <data encoding="csv">{_grid(layers[i], gid, w, h)}</data>', " </layer>"]
    n = 0
    for z, cells in s["rooms"].items():
        if not cells:
            continue
        out.append(f' <objectgroup name="RoomDefs" level="{z}" width="{w}" height="{h}">')
        for r in sorted(set(cells.values())):
            n += 1
            for x, y, a, b in plans._rects({k for k, v in cells.items() if v == r}):
                out.append(f'  <object name={quoteattr(plan["rooms"][r - 1]["name"] + f"#{n}")} type="room" x="{x * 64}" y="{y * 32}" width="{a * 64}" height="{b * 32}"/>')
        out.append(" </objectgroup>")
    return "\n".join([*out, "</map>", ""]), notes.list()


def _data(e: ET.Element, n: int) -> list[int]:
    enc, comp = e.get("encoding"), e.get("compression") or ""
    if e.find("chunk") is not None:
        raise ValueError("Карта без меж (infinite) не підтримується: збережіть її зі сталим розміром")
    if enc == "csv":
        return _csv(e.text, n)
    if enc is None:
        v = [_int(t, "gid", 0) for t in e.findall("tile")]
    elif enc == "base64" and comp in ("", "zlib", "gzip"):
        try:
            raw = base64.b64decode("".join((e.text or "").split()), validate=True)
            if comp:
                d = zlib.decompressobj(15 if comp == "zlib" else 31)
                raw = d.decompress(raw, n * 4 + 1)
        except (ValueError, zlib.error) as ex:
            raise ValueError("Файл пошкоджено: шар не розпаковується") from ex
        v = [int.from_bytes(raw[i:i + 4], "little") for i in range(0, len(raw), 4)] if len(raw) == n * 4 else []
    else:
        raise ValueError(f"Невідоме стиснення шару: {str(enc)[:20]} {comp[:20]}")
    if len(v) != n:
        raise ValueError(f"Файл пошкоджено: у сітці {len(v)} значень замість {n}")
    return v


def read_tmx(data: bytes, name: str = "", under: bool = False) -> tuple[dict, list[str]]:
    """A building drawn in TileZed: every layer in its order, rooms from the RoomDefs groups. A big map is cut to its rooms."""
    root = _xml(data)
    if root.tag != "map":
        raise ValueError("Це не карта TileZed (.tmx)")
    shape, notes = root.get("orientation"), _Notes()
    if shape not in ("levelisometric", "isometric", "orthogonal") or root.get("infinite", "0") not in ("0", "false"):
        raise ValueError(f"Такі карти не підтримуються: {str(shape)[:30]}")
    w, h = _int(root, "width"), _int(root, "height")
    if not (1 < w <= 1200 and 1 < h <= 1200):
        raise ValueError("Файл надто складний: це не будівля")
    sets = []
    for t in root.findall("tileset"):  # an outside .tsx is never read: its name is the name of the sheet
        a = t.get("name") or Path((t.get("source") or "").replace("\\", "/")).stem
        if not re.fullmatch(r"[A-Za-z0-9_\-]{1,90}", a):
            raise ValueError(f"Файл пошкоджено: набір плиток {a[:60]!r}")
        sets.append((_int(t, "firstgid"), a))
    sets.sort(reverse=True)

    def tile(g):
        if g >> 28:
            raise ValueError("Повернуті й віддзеркалені плитки не підтримуються")
        q = next(((n, a) for n, a in sets if n <= g), None)
        if not q:
            raise ValueError("Файл пошкоджено: плитки з таким номером немає")
        return f"{q[1]}_{g - q[0]}"

    def level(e):
        m = re.match(r"^(-?\d+)_(.+)$", e.get("name") or "")
        return (int(m[1]), m[2]) if m and e.get("level") is None else (_int(e, "level", 0), m[2] if m else e.get("name") or "")
    grids, zones, values = [], [], 0
    for e in root:
        if e.tag == "group":
            raise ValueError("Вкладені групи шарів не підтримуються")
        if e.tag == "layer":
            z, layer = level(e)
            d = e.find("data")
            if d is None or (_int(e, "width", w), _int(e, "height", h)) != (w, h):
                raise ValueError("Файл пошкоджено: шар іншого розміру, ніж карта")
            values += w * h
            if values > MAX_VALUES:
                raise ValueError("Файл надто складний: це не будівля")
            if e.get("visible") == "0" and "NoRender" in layer:
                continue
            grids.append((z, _data(d, w * h)))
        elif e.tag == "objectgroup":
            z, group = level(e)
            if group != "RoomDefs":
                notes.add("Інші групи об'єктів пропущено")
                continue
            for o in e.findall("object"):
                sx, sy = (32, 32) if shape == "isometric" else (64, 32)
                try:
                    x, y, a, b = (float(o.get(k, "0")) for k in ("x", "y", "width", "height"))
                    x, y, a, b = round(x / sx), round(y / sy), round(a / sx), round(b / sy)
                except (ValueError, OverflowError) as ex:
                    raise ValueError("Файл пошкоджено: кімната без місця") from ex
                if a < 1 or b < 1 or x < 0 or y < 0 or x + a > w or y + b > h:
                    notes.add("Кімнати поза картою пропущено")
                    continue
                zones.append((z, o.get("name") or "room", x, y, a, b))
    zs = sorted({z for z, *_ in grids} | {z for z, *_ in zones})
    if not zones:
        raise ValueError("У файлі немає жодної кімнати")
    if shape == "isometric" and len(zs) > 1:
        raise ValueError("Стара карта з кількома поверхами: спершу збережіть її в TileZed як LevelIsometric")
    down = -(zs[-1] + 1) if under and zs[-1] >= 0 else 0
    if zs[0] + down < plans.MIN_Z or zs[-1] + down > plans.MAX_Z:
        raise ValueError(f"Поверхи: від {plans.MIN_Z} до {plans.MAX_Z}")
    x0 = y0 = 0
    if w - 1 > plans.MAX or h - 1 > plans.MAX:  # a whole cell: only what is around its rooms
        x0, y0 = max(0, min(q[2] for q in zones) - 1), max(0, min(q[3] for q in zones) - 1)
        x1, y1 = max(q[2] + q[4] for q in zones) + 1, max(q[3] + q[5] for q in zones) + 1
        if x1 - x0 > plans.MAX or y1 - y0 > plans.MAX:
            raise ValueError(f"Завелика будівля: редактор бере до {plans.MAX}×{plans.MAX} квадратів")
        notes.add("Велику карту обрізано до місця навколо кімнат")
    else:
        x1, y1 = w - 1, h - 1
        x1, y1 = max(x1, *(q[2] + q[4] for q in zones)), max(y1, *(q[3] + q[5] for q in zones))
    names, number, where = [], {}, {}
    for z, full, x, y, a, b in zones:
        r = number.setdefault((z, full), len(number))
        if r == len(names):
            names.append(full.split("#")[0])
        where.update({(i, j, z): r for i in range(x, x + a) for j in range(y, y + b)})
    squares = {(x - x0, y - y0, z + down): (r, []) for (x, y, z), r in where.items()}
    seen: dict[int, str] = {}
    for z, g in grids:
        for j in range(y0, min(y1 + 1, h)):
            for i in range(x0, min(x1 + 1, w)):
                v = g[j * w + i]
                if v:
                    if v not in seen:
                        seen[v] = tile(v)
                    squares.setdefault((i - x0, j - y0, z + down), (-1, []))[1].append(seen[v])
    return _plan(name or "TileZed", x1 - x0, y1 - y0, squares, names, notes), notes.list()


# ---------------------------------------------------------------- the game's basement file and the editor's own

def read_pzby(data: bytes, name: str = "") -> tuple[dict, list[str]]:
    from . import pzby
    notes = _Notes()
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "a.pzby"
        f.write_bytes(data)
        try:
            r = pzby.read(f)
        except (IndexError, KeyError, UnicodeDecodeError, OverflowError, struct.error) as ex:
            raise ValueError("Це не файл підвалу гри (.pzby)") from ex
    where = {(a + i, c + j, level): n for n, (_, level, rects, _) in enumerate(r["rooms"]) for a, c, w, h in rects for i in range(w) for j in range(h)}
    used = [*r["squares"], *where] or [(0, 0, 0)]
    squares = {k: (n, []) for k, n in where.items()}
    squares.update({k: (where.get(k, -1), list(ts)) for k, ts in r["squares"].items()})
    squares = {(x, y, z - r["levels"]): q for (x, y, z), q in squares.items()}
    return _plan(name or "Basement", max(k[0] for k in used) + 1, max(k[1] for k in used) + 1, squares, [q[0] for q in r["rooms"]], notes), notes.list()


def _bare(plan: dict) -> dict:
    """Without where it stood in a project: that means nothing in another one."""
    return {k: v for k, v in plans.clean(plan).items() if k not in ("from", "off")}


def write_own(plan: dict) -> str:
    return json.dumps({"format": FORMAT, "version": VERSION, "plan": _bare(plan)}, ensure_ascii=False, separators=(",", ":"))


def read_own(data: bytes) -> dict:
    if len(data) > MAX_FILE:
        raise ValueError(f"Файл завеликий: щонайбільше {MAX_FILE >> 20} МБ")
    try:
        q = json.loads(data.decode("utf-8-sig"))
        if not isinstance(q, dict) or q.get("format") != FORMAT:
            raise ValueError
    except (ValueError, RecursionError) as ex:
        raise ValueError("Це не файл будівлі цього редактора") from ex
    if not isinstance(q.get("version"), int) or q["version"] > VERSION:
        raise ValueError("Файл із новішої версії редактора: оновіть редактор")
    try:
        return _bare(q["plan"])
    except (KeyError, TypeError, AttributeError, IndexError) as ex:
        raise ValueError(f"Файл пошкоджено: {ex}") from ex


# ---------------------------------------------------------------- both ways by the kind of the file

def read(name: str, data: bytes, under: bool = False) -> tuple[dict, list[str]]:
    """A building from a file by its name and bytes: (plan, what did not come over)."""
    low, stem = name.lower(), re.sub(r"(\.pzbuilding)?\.[^.]+$", "", Path(name.replace("\\", "/")).name)
    if low.endswith(".tbx"):
        return read_tbx(data, stem, under)
    if low.endswith(".tmx"):
        return read_tmx(data, stem, under)
    if low.endswith(".pzby"):
        return read_pzby(data, stem)
    if low.endswith(".json"):
        return read_own(data), []
    raise ValueError("Відкриваю файли .pzbuilding.json, .tbx, .tmx і .pzby")


def _file(folder: Path, name: str, end: str) -> Path:
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" ._")[:80] or "building"
    if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", stem):
        stem += "_"
    return folder / (stem + end)


def _new(f: Path, end: str) -> Path:
    n, stem = 2, f.name[:-len(end)]
    while f.exists():
        f, n = f.with_name(f"{stem} ({n}){end}"), n + 1
    return f


def write(plan: dict, kind: str, folder: Path | None = None) -> dict:
    """The plan as a new file: {file, notes}. Nothing that is there is overwritten."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}, there are {', '.join(KINDS)}")
    plan, notes = plans.clean(plan), []
    folder = config.check_writable(folder or EXPORTS)
    f = _new(_file(folder, plan["name"], ENDS[kind]), ENDS[kind])
    if kind == "pzby" and not plans.is_basement(plan):
        raise ValueError("Файл .pzby — лише для підвалу чи бункера зі сходами нагору")
    if kind != "pzby":
        text, notes = {"own": lambda p: (write_own(p), []), "tbx": write_tbx, "tmx": write_tmx}[kind](plan)
    folder.mkdir(parents=True, exist_ok=True)
    if kind == "pzby":
        plans.write_basement(plan, f)
    else:
        f.write_text(text, encoding="utf-8", newline="\n")
    return {"file": str(f), "notes": notes}


# ---------------------------------------------------------------- the person's library

def library(search: str = "") -> list[dict]:
    """Buildings kept for any project; every word of the search has to be in the name, the kind or a room."""
    out = []
    for f in sorted(LIBRARY.glob("*" + ENDS["own"]), key=lambda q: -q.stat().st_mtime) if LIBRARY.is_dir() else ():
        try:
            p = _peek(str(f), f.stat().st_mtime_ns)
        except (ValueError, OSError) as ex:
            out.append({"file": f.name, "name": f.name, "error": str(ex)})
            continue
        text = " ".join((p["name"], p["kind"], *p["rooms"])).lower()
        if all(q in text for q in search.lower().split()):
            out.append({"file": f.name, **p, "saved": time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))})
    return out


_SEEN: dict[tuple[str, int], dict] = {}


def _peek(file: str, stamp: int) -> dict:
    if (file, stamp) not in _SEEN:
        p = read_own(Path(file).read_bytes())
        _SEEN[file, stamp] = {"name": p["name"], "w": p["w"], "h": p["h"], "levels": sorted(map(int, p["levels"])),
                              "kind": "basement" if plans.is_basement(p) else "house", "rooms": sorted({q["name"] for q in p["rooms"]})}
    return _SEEN[file, stamp]


def _kept(file: str) -> Path:
    f = LIBRARY / file
    if f.parent != LIBRARY or Path(file).name != file or not file.endswith(ENDS["own"]) or not f.is_file():
        raise ValueError("Такої будівлі в бібліотеці немає")
    return f


def library_add(plan: dict) -> dict:
    return write(plan, "own", LIBRARY)


def library_get(file: str) -> dict:
    return read_own(_kept(file).read_bytes())


def library_remove(file: str) -> dict:
    """Out of the library, but not gone: the file goes to its folder «removed»."""
    f = _kept(file)
    (LIBRARY / "removed").mkdir(exist_ok=True)
    to = _new(LIBRARY / "removed" / f.name, ENDS["own"])
    shutil.move(f, to)
    return {"file": str(to)}
