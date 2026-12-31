"""Objects a mod puts on the map or changes there: locked doors with their own keys, containers with chosen loot,
lights and obstacles. Project field objects [{kind, x, y, z, …}]:

    door       dir N|W, key, locked, open; "tile" = a new door is hung there, without it the map's own door is used
    key        key: the number of the door it opens; lies in the container of its square, or on the floor
    container  tile (none = the map's own container of the square), fill kits|loot|empty, kits, loot, loot_mod, capacity, hp
    light      color [r, g, b] 0…1, radius, power always|grid, tile (an optional lamp to see)
    obstacle   tile, hp
    model      look, use scenery|item: a 3D model to look at, or a thing that lies there and can be taken

look = {model, mod, rot 0…359, scale, dx, dy, dz}: a 3D model (models.py) in place of the tile of a door, a container, a
light or an obstacle; dx, dy in squares from the middle of the square, dz in floors. cells = [[x, y], …]: more squares, seen
from its own, that a container or an obstacle with a model takes.

hp > 0: players and zombies can break it (the game's IsoThumpable); 0 or none: a plain piece of furniture of the game.
Written as 42/media/lua/shared/<mod>/WorldEdObjects.lua (everything is made once per save, when its square loads) and,
for loot lists, 42/media/lua/server/Items/<mod>_WorldEdLoot.lua; for models 42/media/scripts/<mod>_WorldEdModels.txt.
"""
from __future__ import annotations

import json
import re
import zlib
from functools import lru_cache
from pathlib import Path

from . import extras, tileprops
from .config import GAME_DIR

LUA_NAME = "WorldEdObjects.lua"
HIDDEN = "invisible_01_0"  # the game's empty tile: a model stands on it
BOX = 8  # a model takes at most BOX x BOX squares
KINDS = {"door": "Двері", "key": "Ключ", "container": "Контейнер", "light": "Світло", "obstacle": "Перешкода",
         "model": "3D-модель"}
MAX_OBJECTS = 5000
KEY_MAX, HP_MAX, CAPACITY, RADIUS = 2147483647, 2147483647, (1, 100), (1, 20)
LOOT = [  # lists worth offering first (each is in ProceduralDistributions of 42.23)
    ("GunStoreGuns", "Зброя з магазину", "Gun store"), ("ArmyStorageGuns", "Армійська зброя", "Army guns"),
    ("ArmyStorageAmmunition", "Армійські набої", "Army ammunition"), ("PoliceStorageGuns", "Зброя поліції", "Police guns"),
    ("MedicalStorageDrugs", "Ліки зі складу", "Medical storage"), ("MedicalClinicDrugs", "Ліки з клініки", "Clinic medicine"),
    ("KitchenCannedFood", "Консерви", "Canned food"), ("GigamartCannedFood", "Консерви з магазину", "Shop canned food"),
    ("CrateTools", "Інструменти", "Tools"), ("ToolStoreTools", "Інструменти з магазину", "Shop tools"),
    ("CampingStoreGear", "Спорядження для походу", "Camping gear"), ("CrateMechanics", "Автодеталі", "Car parts"),
    ("LibraryBooks", "Книжки", "Books"), ("WardrobeGeneric", "Одяг", "Clothes"),
    ("FirearmWeapons", "Вогнепальна зброя", "Firearms"), ("MeleeWeapons", "Холодна зброя", "Melee weapons"),
]


# ------------------------------------------------------------------ what there is to choose from

@lru_cache(maxsize=2)
def _names(lang: str) -> dict[str, str]:
    f = GAME_DIR / "media" / "lua" / "shared" / "Translate" / lang / "Moveables.json"
    try:
        return json.loads(f.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def tile_name(tile: str, lang: str = "UA") -> str:
    """The game's own name of a piece of furniture ("Світло-зелена бочка"); the tile itself when it has none."""
    p = tileprops.props(tile)
    name = " ".join(s for s in (p.get("GroupName"), p.get("CustomName")) if s)
    key = name.replace(" ", "_").replace("-", "_").replace("'", "")
    return (_names(lang).get(key) or name or tile) if name else tile


_SKIP = {"fruitbusha", "fruitbushb", "fruitbushc", "fruitbushd", "fruitbushe", "campfire", "composter", "plankstash", "trough"}


@lru_cache(maxsize=1)
def tiles() -> dict[str, list[dict]]:
    """One-square furniture of the game: containers and obstacles, the turned variants of a thing together."""
    return group(tileprops.game())


def group(g: dict[str, dict[str, str]]) -> dict[str, list[dict]]:
    """The things among tiles with these properties, by what they can be."""
    groups: dict[str, dict[tuple, dict]] = {"container": {}, "obstacle": {}, "door": {}, "lamp": {}}
    for t, p in g.items():
        name = (p.get("GroupName", ""), p.get("CustomName", ""))
        sheet, _, n = t.rpartition("_")
        if "doorW" in p and n.isdigit() and int(n) % 4 == 0 and "GarageDoor" not in p and "DoubleDoor" not in p \
                and "doorN" in g.get(f"{sheet}_{int(n) + 1}", {}):
            groups["door"][(t,)] = {"tiles": [t], "uk": tile_name(t), "en": tile_name(t, "EN"), "type": sheet}
        if not name[1] or "SpriteGridPos" in p or "water" in p:
            continue
        box = p.get("container", "")
        if box in _SKIP:
            continue
        kind = "container" if box else "obstacle" if tileprops.blocks(t) else "lamp" if "lightR" in p else None
        if kind:
            q = groups[kind].setdefault((*name, box), {"tiles": [], "uk": tile_name(t), "en": tile_name(t, "EN"), "type": box})
            q["tiles"].append(t)
    return {k: sorted(v.values(), key=lambda q: (q["uk"].isascii(), q["uk"].lower())) for k, v in groups.items()}


_TOKEN = re.compile(r"--\[(=*)\[.*?\]\1\]|--[^\n]*|\[(=*)\[.*?\]\2\]|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|[A-Za-z_]\w*|\S", re.S)


def loot_names(lua: str) -> list[str]:
    """Lists written out in a Lua file as ProceduralDistributions.list = { Name = {…} } or ….list.Name = …; the file is
    only read, never run: names made up while it runs are not seen. Lists with nothing in them (the game keeps some
    old ones: items = { }) are left out."""
    words = [m.group(0) for m in _TOKEN.finditer(lua)]
    words = [w for w in words if not w.startswith("--")]
    name = re.compile(r"[A-Za-z]\w{0,119}$")
    out, i = set(), 0

    def empty(k: int) -> bool:
        """The list whose "{" is words[k] has items = { }."""
        depth = 0
        for j in range(k, len(words)):
            depth += (words[j] == "{") - (words[j] == "}")
            if not depth:
                return False
            if depth == 1 and words[j:j + 4] == ["items", "=", "{", "}"]:
                return True
        return False

    while True:
        try:
            i = words.index("ProceduralDistributions", i) + 1
        except ValueError:
            return sorted(out)
        if words[i:i + 2] != [".", "list"]:
            continue
        j = i + 2
        if words[j:j + 1] == ["["] and words[j + 2:j + 3] == ["]"]:  # list["Name"] is list.Name
            words[j:j + 3] = [".", words[j + 1].strip("\"'") if words[j + 1][0] in "\"'" else "?"]
        if words[j:j + 1] == ["."] and words[j + 2:j + 3] == ["="] and words[j + 3:j + 4] != ["="]:
            if name.match(words[j + 1]) and not empty(j + 3):
                out.add(words[j + 1])
        elif words[j:j + 2] == ["=", "{"]:
            depth, j = 1, j + 2
            while j < len(words) and depth:
                w = words[j]
                if w == "{":
                    depth += 1
                elif w == "}":
                    depth -= 1
                elif depth == 1 and words[j + 1:j + 2] == ["="] and name.match(w):
                    if not empty(j + 2):
                        out.add(w)
                elif depth == 1 and w == "[" and words[j + 2:j + 4] == ["]", "="] and name.match(words[j + 1].strip("\"'")) \
                        and words[j + 1][0] in "\"'":
                    if not empty(j + 4):
                        out.add(words[j + 1].strip("\"'"))
                j += 1


def _mod_id(root: Path) -> str | None:
    for f in (*sorted(root.glob("42*/mod.info"), reverse=True), root / "common" / "mod.info", root / "mod.info"):
        if f.is_file():
            m = re.search(r"^id=(.+?)\s*$", f.read_text(encoding="utf-8", errors="replace"), re.M)
            if m:
                return m.group(1).lstrip("\\")
    return None


def _mod_roots() -> list[Path]:
    from . import config, oldtiles
    return [*(GAME_DIR.parent.parent / "workshop" / "content" / "108600").glob("*/mods/*"),
            *(config.PLAYER_PROFILE / "mods").glob("*"), *_downloaded().glob("*/mods/*"), *oldtiles.made()]


def _downloaded() -> Path:
    from . import modimport
    return modimport.DOWNLOADED


def only_here(mod: str) -> str:
    """The Workshop number of a mod the program downloaded and the game does not see yet, or ""."""
    root, own = mods_here().get(mod), _downloaded()
    return root.relative_to(own).parts[0] if root and root.is_relative_to(own) else ""


def forget_mods() -> None:
    """New mods have come to this computer."""
    from . import oldtiles, owntiles
    loot.cache_clear()
    for f in (oldtiles.old_mods, owntiles.tile_mods, owntiles.sheet_homes, owntiles.mod_tiles, owntiles._mod_sprites):
        f.cache_clear()


def mods_here() -> dict[str, Path]:
    """The mods the game can see on this computer: {id: folder}."""
    out: dict[str, Path] = {}
    for root in _mod_roots():
        m = _mod_id(root)
        if m:
            out.setdefault(m, root)
    return out


@lru_cache(maxsize=1)
def loot() -> list[dict]:
    """All loot lists of the game and of the mods on this computer: [{id, mod?, uk?, en?}]."""
    nice = {i: (uk, en) for i, uk, en in LOOT}
    out: dict[str, dict] = {}
    f = GAME_DIR / "media" / "lua" / "server" / "Items" / "ProceduralDistributions.lua"
    if f.is_file():
        for n in loot_names(f.read_text(encoding="utf-8", errors="replace")):
            out[n] = {"id": n}
    for root in _mod_roots():
        lua = [f for v in (*root.glob("42*"), root / "common") for f in v.glob("media/lua/server/Items/**/*.lua")]
        for f in lua:
            try:
                b = f.read_bytes()
            except OSError:
                continue
            if b"ProceduralDistributions" not in b or len(b) > 32 << 20:
                continue
            mod = _mod_id(root)
            for n in loot_names(b.decode("utf-8", "replace")) if mod else ():
                out.setdefault(n, {"id": n, "mod": mod})
    for n, (uk, en) in nice.items():
        if n in out:
            out[n].update(uk=uk, en=en)
    first = [out[n] for n in nice if n in out]
    return first + [v for k, v in sorted(out.items()) if k not in nice]


def catalog() -> dict:
    return {"kinds": [{"id": k, "uk": v, "en": {"door": "Door", "key": "Key", "container": "Container", "light": "Light",
                                                "obstacle": "Obstacle", "model": "3D model"}[k]} for k, v in KINDS.items()],
            "tiles": tiles(), "loot": loot(), "kits": extras.catalog()["kits"], "max": MAX_OBJECTS,
            "capacity": list(CAPACITY), "radius": list(RADIUS), "hp_max": HP_MAX}


# ------------------------------------------------------------------ one object

def _int(v, lo: int, hi: int, what: str) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, float)) and not str(v).lstrip("-").isdigit() or int(v) != float(v) \
            or not lo <= int(v) <= hi:
        raise ValueError(f"{what}: ціле число від {lo} до {hi}")
    return int(v)


def _tile(tile, kind: str) -> str:
    if any(tile in q["tiles"] for q in tiles()[kind]):
        return tile
    extra = tileprops.EXTRA.get(str(tile).rpartition("_")[0])  # own tiles and those of other mods
    if not extra or tile not in extra["tiles"] or not any(tile in q["tiles"] for q in group(extra["tiles"])[kind]):
        raise ValueError(f"Тайл {tile} сюди не підходить.")
    return tile


def _part(v, lo: float, hi: float, what: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise ValueError(f"{what}: число від {lo:g} до {hi:g}")
    return round(float(v), 3)


def _look(f: dict) -> dict:
    from . import models
    extra = set(f) - {"model", "mod", "rot", "scale", "dx", "dy", "dz"}
    if extra:
        raise ValueError(f"Зайві поля: {', '.join(sorted(extra))}")
    q = models.get(str(f.get("model") or ""), f.get("mod"))
    if "error" in q:
        raise ValueError(f"Модель {q['id']}: {q['error']}")
    out = {"model": q["id"], **({"mod": q["mod"]} if q["mod"] else {}), "rot": _int(f.get("rot") or 0, 0, 359, "Поворот моделі"),
           "scale": _part(f.get("scale", 1), .01, 20, "Розмір моделі")}
    for k, lo, hi, what in (("dx", -1, 1, "Зсув на схід"), ("dy", -1, 1, "Зсув на південь"), ("dz", 0, 1, "Висота над підлогою")):
        out[k] = _part(f.get(k) or 0, lo, hi, what)
    return out


def _mask(cells) -> list[list[int]]:
    """The other squares a model takes: together with its own one they hang together and fit into BOX x BOX."""
    out = sorted({(_int(a, -BOX, BOX, "Клітинки моделі"), _int(b, -BOX, BOX, "Клітинки моделі")) for a, b in cells} - {(0, 0)})
    every = {(0, 0), *out}
    if any(max(c) - min(c) >= BOX for c in zip(*every)):
        raise ValueError(f"Модель може зайняти щонайбільше {BOX}×{BOX} клітинок.")
    todo, seen = [(0, 0)], {(0, 0)}
    while todo:
        a, b = todo.pop()
        for c in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
            if c in every and c not in seen:
                seen.add(c)
                todo.append(c)
    if seen != every:
        raise ValueError("Клітинки моделі мають торкатися одна одної боками.")
    return [list(c) for c in out]


def solid(o: dict) -> bool:
    """Does this object of the project fill its square?"""
    if o["kind"] in ("door", "key", "model", "light"):
        return bool(o.get("tile")) and o["kind"] == "light" and tileprops.blocks(o["tile"])
    return "look" in o or bool(o.get("tile")) and tileprops.blocks(o["tile"])


def squares(o: dict) -> list[tuple[int, int, int]]:
    """The squares it takes, its own one first."""
    return [(o["x"], o["y"], o["z"]), *((o["x"] + a, o["y"] + b, o["z"]) for a, b in o.get("cells", ()))]


def make(kind: str, x: int, y: int, z: int = 0, **f) -> dict:
    """A checked object; fields that do not belong to its kind are refused."""
    if kind not in KINDS:
        raise ValueError(f"невідомий вид: {kind}")
    f = {k: v for k, v in f.items() if v is not None and v != ""}
    known = {"door": {"dir", "key", "locked", "open", "tile", "hp"}, "key": {"key"}, "light": {"color", "radius", "power", "tile"},
             "container": {"tile", "fill", "kits", "loot", "capacity", "hp", "cells"}, "obstacle": {"tile", "hp", "cells"},
             "model": {"use"}}[kind] | ({"look"} if kind != "key" else set())
    extra = set(f) - known
    if extra:
        raise ValueError(f"Зайві поля: {', '.join(sorted(extra))}")
    o = {"kind": kind, **extras._xyz(x, y, z)}
    if f.get("look"):
        if f.get("tile"):
            raise ValueError("Предмет має або плитку, або 3D-модель, а не обидві.")
        o["look"] = _look(f["look"])
        if f.get("cells") and [list(c) for c in f["cells"]] != [[0, 0]]:
            o["cells"] = _mask(f["cells"])
    elif f.get("cells"):
        raise ValueError("Кілька клітинок може займати лише 3D-модель.")
    if kind == "model":
        if "look" not in o:
            raise ValueError("Виберіть 3D-модель.")
        o["use"] = f.get("use") or "scenery"
        if o["use"] not in ("scenery", "item"):
            raise ValueError("3D-модель у грі: scenery або item")
    if kind in ("door", "key"):
        if kind == "key" or "key" in f:
            o["key"] = _int(f.get("key"), 1, KEY_MAX, "Номер ключа")
        else:  # a number of its own, the same each time
            o["key"] = 100000000 + zlib.crc32(f"{o['x']},{o['y']},{o['z']},{f.get('dir')}".encode()) % 1000000000
    if kind == "door":
        if f.get("dir") not in ("N", "W"):
            raise ValueError("Двері стоять на північному (N) або західному (W) краю клітинки.")
        o.update(dir=f["dir"], locked=bool(f.get("locked", True)), open=bool(f.get("open", False)))
        if f.get("tile"):
            o["tile"] = _tile(f["tile"], "door")
    if kind == "container":
        if f.get("tile"):
            o["tile"] = _tile(f["tile"], "container")
        o["fill"] = f.get("fill") or ("loot" if f.get("loot") else "kits" if f.get("kits") else "empty")
        if o["fill"] == "loot":
            hit = next((q for q in loot() if q["id"] == f.get("loot")), None)
            if not hit:
                raise ValueError(f"Списку луту «{f.get('loot')}» немає ні в грі, ні в модах на цьому комп'ютері.")
            o["loot"] = hit["id"]
            if hit.get("mod"):
                o["loot_mod"] = hit["mod"]
        elif o["fill"] == "kits":
            o["kits"] = [k for k in f.get("kits") or () if k in extras.KITS]
            if not o["kits"]:
                raise ValueError("Виберіть хоч один набір речей.")
        elif o["fill"] != "empty":
            raise ValueError("Вміст контейнера: kits, loot або empty")
        if f.get("capacity"):
            o["capacity"] = _int(f["capacity"], *CAPACITY, "Місткість")
    if kind == "light":
        c = f.get("color") or [1, 1, 1]
        if len(c) != 3 or not all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in c):
            raise ValueError("Колір світла: три числа від 0 до 1")
        o.update(color=[round(float(v), 3) for v in c], radius=_int(f.get("radius", 8), *RADIUS, "Радіус світла"),
                 power=f.get("power", "always"))
        if o["power"] not in ("always", "grid"):
            raise ValueError("Живлення світла: always або grid")
        if f.get("tile"):
            o["tile"] = _tile(f["tile"], "lamp")
    if kind == "obstacle" and "look" not in o:
        o["tile"] = _tile(f.get("tile"), "obstacle")
    if f.get("hp"):
        if not o.get("tile") and "look" not in o:
            raise ValueError("Міцність можна задати лише новому предмету.")
        o["hp"] = _int(f["hp"], 1, HP_MAX, "Міцність")
    from . import owntiles
    mod = owntiles.mod_of(o.get("tile") or "")
    if mod:
        o["tile_mod"] = mod
    return o


# ------------------------------------------------------------------ is the place good

def _cells(x: int, y: int, project: dict | None) -> dict:
    from . import lotsrc, placement
    C = lotsrc.CELL
    return {c: placement._cell(*c, "Muldraugh, KY", (project or {}).get("mod_id"))
            for c in {((x + dx) // C, (y + dy) // C) for dx in (-2, 2) for dy in (-2, 2)} if min(c) >= 0}


def _near(x: int, y: int, project: dict | None) -> dict:
    from . import lotsrc, placement
    c = (x // lotsrc.CELL, y // lotsrc.CELL)
    return {c: placement._cell(*c, "Muldraugh, KY", (project or {}).get("mod_id"))}


def _edge(ts: list[str], d: str) -> str:
    """What stands on the N or W edge of a square with these tiles: door | frame | wall | open."""
    p = [tileprops.props(t) for t in ts]
    if any(f"door{d}" in q for q in p):
        return "door"
    if any(f"DoorWall{d}" in q for q in p):
        return "frame"
    if any(k in q for q in p for k in (f"Wall{d}", "WallNW", f"Window{d}", f"window{d}", f"Wall{d}Trans", "WallNWTrans",
                                       f"collide{d}")):
        return "wall"
    return "open"


def doors_near(x: int, y: int, z: int = 0, project: dict | None = None) -> list[dict]:
    """Doors and empty door frames within a square of x, y: [{x, y, z, dir, what, name}], the nearest first."""
    from . import placement
    cells, out = _cells(x, y, project), []
    for dx in (0, 1, -1):
        for dy in (0, 1, -1):
            ts = placement._square_tiles(cells, x + dx, y + dy, z)
            for d in ("N", "W"):
                e = _edge(ts, d)
                if e in ("door", "frame"):
                    t = next((t for t in ts if f"door{d}" in tileprops.props(t)), "")
                    # the middle of the edge from the middle of the clicked square
                    far = abs(dx + (0 if d == "N" else -.5)) + abs(dy + (0 if d == "W" else -.5))
                    out.append((far, {"x": x + dx, "y": y + dy, "z": z, "dir": d, "what": e, "tile": t}))
    return [q for _, q in sorted(out, key=lambda q: q[0])]


def check(o: dict, project: dict | None = None, skip: int | None = None) -> dict:
    """-> {status, problems, warnings, object, levels, here}; here: what the map has on the square to use."""
    from . import lotsrc, placement
    x, y, z, kind = o["x"], o["y"], o["z"], o["kind"]
    problems, warnings, C = [], [], lotsrc.CELL
    cells = _cells(x, y, project)
    here = {"container": "", "doors": []}
    if not cells.get((x // C, y // C)):
        return {"status": "block", "problems": ["Місце лежить поза картою гри."], "warnings": [], "object": o,
                "levels": [], "here": here}
    at = lambda X, Y, Z=z: placement._square_tiles(cells, X, Y, Z)  # noqa: E731
    levels = [lv for lv in range(-32, 32) if any(tileprops.is_floor(t) for t in at(x, y, lv))]
    ts = at(x, y)
    here["container"] = next((t for t in ts if tileprops.props(t).get("container")), "")
    here["doors"] = doors_near(x, y, z, project)
    mine = [q for i, q in enumerate((project or {}).get("objects", [])) if i != skip and (q["x"], q["y"], q["z"]) == (x, y, z)]
    if kind == "door":
        e = _edge(ts, o["dir"])
        if any(q["kind"] == "door" and q["dir"] == o["dir"] for q in mine):
            problems.append("На цьому краю клітинки вже є ваші двері.")
        elif not o.get("tile") and "look" not in o:
            if e != "door":
                problems.append("На карті тут немає дверей: клацніть по самих дверях або повісьте нові.")
        elif e == "door":
            problems.append("Тут уже висять двері: їх можна замкнути своїм ключем.")
        elif e == "wall":
            problems.append("Тут стіна: нові двері вішають у порожній проріз.")
        elif e == "open":
            warnings.append("Тут немає одвірка, двері стоятимуть самі по собі.")
        if (o.get("tile") or "look" in o) and not problems and z not in levels:
            problems.append(f"На рівні {z} тут немає підлоги.")
    elif z not in levels:
        if z < 0 and (project or {}).get("placements"):
            warnings.append("Підвал з'явиться лише у грі, тож це місце тут не перевірено.")
        else:
            problems.append(f"На рівні {z} тут немає підлоги.")
    elif any(tileprops.is_water(t) for t in ts):
        problems.append("Тут вода.")
    own = bool(o.get("tile")) or "look" in o
    if kind == "container" and not own and not here["container"] and not problems:
        problems.append("На карті тут немає контейнера: виберіть, який поставити.")
    if own and kind in ("container", "obstacle") and not problems:
        if any(tileprops.blocks(t) for t in ts) or here["container"]:
            problems.append("Клітинка вже зайнята.")
        elif any(q["kind"] in ("container", "obstacle") and (q.get("tile") or "look" in q) for q in mine):
            problems.append("Тут уже стоїть ваш предмет.")
        elif solid(o) and any(
                _edge(at(x + a, y + b), d) in ("door", "frame") for a, b, d in ((0, 0, "N"), (0, 0, "W"), (0, 1, "N"), (1, 0, "W"))):
            warnings.append("Предмет стоїть просто біля дверей і може їх загородити.")
        for i, q in enumerate((project or {}).get("spawn_points", [])):
            if (q["x"], q["y"], q["z"]) == (x, y, z):
                problems.append(f"Тут уже є точка появи {i + 1}.")
    if o.get("cells") and not problems:
        taken = {s for i, q in enumerate((project or {}).get("objects", [])) if i != skip and solid(q) for s in squares(q)}
        taken |= {(q["x"], q["y"], q["z"]) for q in (project or {}).get("spawn_points", [])}
        for X, Y, _ in squares(o)[1:]:
            there = placement._square_tiles(cells, X, Y, z) if (X // C, Y // C) in cells else \
                placement._square_tiles(_near(X, Y, project), X, Y, z)
            if (X, Y, z) in taken or not any(tileprops.is_floor(t) for t in there) or any(
                    tileprops.blocks(t) or tileprops.is_water(t) for t in there):
                problems.append(f"Моделі не вистачає місця: клітинка {X}, {Y} зайнята або без підлоги.")
                break
    if kind == "container" and any(q["kind"] == "container" for q in mine) and not problems:
        problems.append("Тут уже стоїть ваш предмет.")
    if kind == "light" and any(q["kind"] == "light" for q in mine):
        problems.append("Тут уже є ваше світло.")
    if kind == "key" and not any(q["kind"] == "door" and q["key"] == o["key"] for q in (project or {}).get("objects", [])):
        warnings.append("У проєкті немає дверей із таким номером ключа.")
    if o.get("loot_mod"):
        warnings.append(f"Цей лут з іншого мода: без «{o['loot_mod']}» ваш мод не запуститься.")
    if o.get("look", {}).get("mod"):
        warnings.append(f"Ця модель з іншого мода: без «{o['look']['mod']}» ваш мод не запуститься.")
    if o.get("tile_mod"):
        warnings.append(f"Ця плитка з іншого мода: без «{o['tile_mod']}» ваш мод не запуститься.")
    return {"status": "block" if problems else "warn" if warnings else "ok", "problems": problems, "warnings": warnings,
            "object": o, "levels": levels, "here": here}


# ------------------------------------------------------------------ the project

def _put(p: dict, o: dict, index: int | None) -> dict:
    r = check(o, p, skip=index)
    if r["problems"]:
        raise ValueError(" ".join(r["problems"]))
    if index is None:
        if len(p.get("objects", [])) >= MAX_OBJECTS:
            raise ValueError(f"У проєкті вже {MAX_OBJECTS} предметів, більше не можна")
        p.setdefault("objects", []).append(o)
    else:
        p["objects"][index] = o
    return r


def _index(p: dict, index: int) -> int:
    i = int(index)
    if not 0 <= i < len(p.get("objects", [])):
        raise ValueError(f"Немає предмета {i + 1}")
    return i


def add(p: dict, kind: str, x: int, y: int, z: int = 0, **fields) -> dict:
    return _put(p, make(kind, x, y, z, **fields), None)


def edit(p: dict, index: int, x: int | None = None, y: int | None = None, z: int | None = None, kind: str | None = None,
         **fields) -> dict:
    """Object #index anew: fields replace all its settings (none given: only the place changes); kind: it becomes another
    kind of object."""
    i = _index(p, index)
    old = p["objects"][i]
    keep = {k: v for k, v in old.items() if k not in ("kind", "x", "y", "z", "loot_mod", "tile_mod")}
    fields = {k: v for k, v in fields.items() if v is not None}
    if kind and kind != old["kind"] and not fields:
        raise ValueError("Для іншого виду предмета потрібні його налаштування.")
    if fields and "key" not in fields and "key" in keep and (kind or old["kind"]) in ("door", "key"):
        fields["key"] = keep["key"]  # keys lying around must still fit
    return _put(p, make(kind or old["kind"], *(old[k] if v is None else v for k, v in (("x", x), ("y", y), ("z", z))),
                        **(fields or keep)), i)


def remove(p: dict, index: int) -> dict:
    p["objects"].pop(_index(p, index))
    if not p["objects"]:
        p.pop("objects")
    return p


def has_any(p: dict) -> bool:
    return bool(p.get("objects"))


def requires(p: dict) -> list[str]:
    """Mods whose loot lists, tiles or models are used: the mod cannot work without them (mod.info require=)."""
    os = p.get("objects", [])
    from . import owntiles
    return sorted({o[k] for o in os for k in ("loot_mod", "tile_mod") if o.get(k)} | set(owntiles.requires(p))
                  | {o["look"]["mod"] for o in os if o.get("look", {}).get("mod")})


def summary(p: dict) -> list[str]:
    out = []
    for o in p.get("objects", []):
        at = f"{o['x']},{o['y']}" + (f" (рівень {o['z']})" if o["z"] else "")
        what = KINDS[o["kind"]] if o["kind"] != "door" or o.get("tile") or "look" in o else "Двері на карті"
        out.append(f"{what} на {at}")
    return out


# ------------------------------------------------------------------ the Lua files

def _lua(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "{ " + ", ".join(_lua(i) for i in v) + " }"
    return extras._lstr(v)


def _row(o: dict) -> dict:
    r = {k: v for k, v in o.items() if k not in ("kits", "fill", "loot_mod", "look")}
    r["id"] = f"{o['kind']}{o.get('dir', '')}{o.get('key', '') if o['kind'] == 'key' else ''}_{o['x']}_{o['y']}_{o['z']}"
    if o["kind"] == "door" and o.get("tile"):
        sheet, _, n = o["tile"].rpartition("_")
        k = int(n) + (1 if o["dir"] == "N" else 0)  # a door is four tiles: west, north, west open, north open
        r["tile"], r["tile_open"] = f"{sheet}_{k}", f"{sheet}_{k + 2}"
    elif o.get("tile"):
        r["solid"] = tileprops.blocks(o["tile"])
    if "look" in o:
        r["solid"] = solid(o)
        r["model"] = pose(o["look"])
        if o["kind"] == "door":
            r["model_open"] = pose(opened(o))
        if o["kind"] == "model" and o["use"] == "item":
            q = o["look"]
            r.update(item=item_of(q), rot=(180 - q["rot"]) % 360, scale=q["scale"], dx=.5 + q["dx"], dy=.5 + q["dy"], dz=q["dz"])
    if o["kind"] == "container":
        r["items"] = [list(it) for k in o.get("kits", ()) for it in extras.KITS[k]["items"]]
        if o.get("loot"):
            r["list"] = "WorldEd_" + o["loot"]
    return r


def pose(q: dict) -> str:
    """The name of a model in this very pose; two alike share it."""
    return f"m{zlib.crc32(json.dumps(q, sort_keys=True).encode()):08x}"


def opened(o: dict) -> dict:
    """The look of an open door: turned by a quarter about its hinge, the north west corner of the square."""
    q = o["look"]
    a, b = q["dx"] + .5, q["dy"] + .5
    a, b, turn = (-b, a, 270) if o["dir"] == "N" else (b, -a, 90)
    return {**q, "dx": round(a - .5, 3), "dy": round(b - .5, 3), "rot": (q["rot"] + turn) % 360}


def item_of(q: dict) -> str:
    """What the player takes: the game's own thing that looks so, else one made for this mod."""
    from . import models
    return models.get(q["model"], q.get("mod")).get("item") or f"{{own}}.{re.sub(r'[^A-Za-z0-9]', '_', q['model'])}"


def _module(mod_id: str) -> str:
    return "WorldEd_" + re.sub(r"[^A-Za-z0-9_]", "_", mod_id)


def scripts(p: dict, mod_id: str) -> tuple[str, dict[str, dict[str, str]]]:
    """The script file of the models and the names of the things made for them: {EN|UA: {item: name}}."""
    from . import models
    looks, things = {}, {}
    for o in p.get("objects", []):
        if "look" not in o:
            continue
        if o["kind"] == "model" and o["use"] == "item":
            own = item_of(o["look"])
            if own.startswith("{own}."):
                things[own[6:]] = models.get(o["look"]["model"], o["look"].get("mod"))
            continue
        for q in (o["look"], opened(o)) if o["kind"] == "door" else (o["look"],):
            looks[pose(q)] = q
    if not looks and not things:
        return "", {}
    out = [f"/* World Editor: 3D models of this mod. Generated by the editor: change them there, not here. */\nmodule {_module(mod_id)}\n{{"]
    for name, q in sorted(looks.items()):
        out.append(f"    spriteModel {name}\n    {{\n        modelScript = {q['model']},\n"
                   f"        translate = {q['dx']:g} {q['dz'] * models.FLOOR:.4g} {q['dy']:g},\n        rotate = 0 {q['rot']} 0,\n"
                   f"        scale = {q['scale']:g},\n    }}")
    for name, q in sorted(things.items()):
        out.append(f"    item {name}\n    {{\n        ItemType = base:normal,\n        Weight = 1.0,\n        Icon = Parcel_Medium_Food,\n"
                   f"        WorldStaticModel = {q['id']},\n    }}")
    names = {code: {f"{_module(mod_id)}.{n}": q[lang] for n, q in sorted(things.items())} for code, lang in (("EN", "en"), ("UA", "uk"))}
    return "\n".join(out) + "\n}\n", names if things else {}


def lua(p: dict, mod_id: str) -> str:
    # keys last: the container of their square must be there already
    rows = sorted(p.get("objects", []), key=lambda o: o["kind"] == "key")
    text = "\n".join("    { " + ", ".join(f"{k} = {_lua(v)}" for k, v in _row(o).items()) + " }," for o in rows)
    return LUA_TEMPLATE.replace("%MOD%", extras._lstr(mod_id)).replace("%MODULE%", extras._lstr(_module(mod_id) + ".")) \
        .replace("%PACE%", "10" if any(o["kind"] == "door" and "look" in o for o in rows) else "60") \
        .replace("%OBJECTS%", text.replace("{own}", _module(mod_id)))


LUA_TEMPLATE = r'''-- World Editor: locked doors and their keys, containers, lights and obstacles of this mod.
-- Generated by the editor (Редактор світу): change them there, not here.
local MOD = %MOD%
local MODELS = %MODULE%
local OBJECTS = {
%OBJECTS%
}

local function square(o)
    local sq = getCell():getGridSquare(o.x, o.y, o.z)
    if sq and sq:getFloor() then return sq end
end

-- the door on the north or west edge of the square
local function findDoor(o, sq)
    local objs = sq:getObjects()
    for i = 0, objs:size() - 1 do
        local d = objs:get(i)
        if (instanceof(d, "IsoDoor") or (instanceof(d, "IsoThumpable") and d:isDoor())) and d:getNorth() == (o.dir == "N") then
            return d
        end
    end
end

-- all parts of a double or garage door
local function parts(door)
    local out = { door }
    if buildUtil then
        for _, f in ipairs({ buildUtil.getDoubleDoorObjects, buildUtil.getGarageDoorObjects }) do
            for _, d in ipairs(f and f(door) or {}) do
                if d ~= door then out[#out + 1] = d end
            end
        end
    end
    return out
end

local make = {}

function make.door(o, sq)
    local door = findDoor(o, sq)
    if (o.tile or o.model) and not door then
        local north = o.dir == "N"
        -- a model is drawn in place of the tile, but the game shows it only where a real door tile is
        door = IsoThumpable.new(getCell(), sq, o.tile or "fixtures_doors_01_" .. (north and 1 or 0),
            o.tile_open or "fixtures_doors_01_" .. (north and 3 or 2), north, {})
        if o.model then door:setSpriteModelName(MODELS .. o.model) end
        door:setName("Door")
        door:setIsDoor(true)
        door:setIsThumpable(true)
        door:setMaxHealth(o.hp or 500)
        door:setHealth(o.hp or 500)
        door:setBreakSound("BreakDoor")
        sq:AddSpecialObject(door)
        if isServer() then door:transmitCompleteItemToClients() end
    end
    if not door then return false end
    if door:IsOpen() ~= o.open then door:ToggleDoorSilent() end
    for _, d in ipairs(parts(door)) do
        d:setKeyId(o.key)
        d:setLockedByKey(o.locked)
        if isServer() then d:syncIsoObject(false, 0, nil, nil) end
    end
    return true
end

-- The game looks at a thing that cannot be broken only when somebody runs into it: a zombie would not know the way round.
-- An empty tile that is solid by itself is known to it.
local SOLID = "invisible_01_1"
Events.OnLoadedTileDefinitions.Add(function(manager)
    for _, o in ipairs(OBJECTS) do
        if o.model and o.solid then return manager:getSprite(SOLID):getProperties():set(IsoFlagType.solidtrans) end
    end
end)

local function block(o, sq)
    local b = IsoThumpable.new(getCell(), sq, SOLID, false, {})
    b:setName("World Editor block " .. o.id)
    b:setIsThumpable(false)
    b:setBlockAllTheSquare(true)
    b:setCanPassThrough(false)
    sq:AddSpecialObject(b)
    if isServer() then b:transmitCompleteItemToClients() end
end

-- a 3D model stands on the game's empty tile
local function put3d(o, sq)
    local obj = IsoThumpable.new(getCell(), sq, "invisible_01_0", false, {})
    obj:setName("World Editor model")
    obj:setSpriteModelName(MODELS .. o.model)
    obj:setMaxHealth(o.hp or 500)
    obj:setHealth(o.hp or 500)
    obj:setIsThumpable(o.hp ~= nil)
    obj:setBlockAllTheSquare(o.solid)
    obj:setCanPassThrough(not o.solid)
    if o.kind == "container" then
        obj:setIsContainer(true)
        obj:setContainer(ItemContainer.new("crate", sq, obj))
    end
    sq:AddSpecialObject(obj)
    if o.solid and not o.hp then block(o, sq) end
    for _, c in ipairs(o.cells or {}) do  -- the other squares it takes
        local s = getCell():getGridSquare(o.x + c[1], o.y + c[2], o.z)
        if s then block(o, s) end
    end
    return obj
end

local function put(o, sq)
    if o.model then return put3d(o, sq) end
    if not o.hp then return sq:addTileObject(o.tile) end
    local obj = IsoThumpable.new(getCell(), sq, o.tile, false, {})
    obj:setName("World Editor object")
    obj:setMaxHealth(o.hp)
    obj:setHealth(o.hp)
    obj:setIsThumpable(true)
    obj:setBlockAllTheSquare(o.solid)
    obj:setCanPassThrough(not o.solid)
    obj:createContainersFromSpriteProperties()
    sq:AddSpecialObject(obj)
    return obj
end

local function send(obj)
    if isServer() then obj:transmitCompleteItemToClients() end
    return true
end

function make.container(o, sq)
    local obj
    if o.tile or o.model then
        obj = put(o, sq)
    else
        local objs = sq:getObjects()
        for i = 0, objs:size() - 1 do
            if objs:get(i):getContainer() then obj = objs:get(i); break end
        end
    end
    local c = obj and obj:getContainer()
    if not c then return false end
    if o.capacity then c:setCapacity(math.min(o.capacity, 100)) end
    c:clear()
    c:setExplored(true)  -- the game must not add its own loot
    if o.list then
        local dist = ItemPickerJava.getItemContainer("all", o.list, o.loot, false)
        if not dist then
            print("WorldEd " .. MOD .. ": the game has no loot list " .. o.loot)
        else
            ItemPickerJava.rollItem(dist, c, true, nil, nil)
        end
    end
    for _, e in ipairs(o.items) do
        for _ = 1, e[2] do c:AddItem(e[1]) end
    end
    if not o.tile and not o.model and isServer() then
        sendItemsInContainer(obj, c)
        return true
    end
    return send(obj)
end

function make.obstacle(o, sq) return send(put(o, sq)) end

function make.light(o, sq)
    if o.tile then send(sq:addTileObject(o.tile)) elseif o.model then send(put3d(o, sq)) end
    return true  -- the light itself is made on the player's side, below
end

function make.model(o, sq)
    if not o.item then return send(put3d(o, sq)) end
    local item = instanceItem(o.item)
    if not item then return false end
    item:setWorldZRotation(o.rot)
    item:setWorldScale(o.scale)
    sq:AddWorldInventoryItem(item, o.dx, o.dy, o.dz)
    return true
end

-- a broken model leaves the other squares it took
local function clear(o, sq)
    local objs = sq:getObjects()
    for i = 0, objs:size() - 1 do
        if objs:get(i):getName() == "World Editor model" then return end
    end
    local left = false
    for _, c in ipairs(o.cells) do
        local s = getCell():getGridSquare(o.x + c[1], o.y + c[2], o.z)
        left = left or not s
        for i = s and s:getObjects():size() - 1 or -1, 0, -1 do
            local b = s:getObjects():get(i)
            if b:getName() == "World Editor block " .. o.id then s:transmitRemoveItemFromSquare(b) end
        end
    end
    return not left
end

function make.key(o, sq)
    local objs, c = sq:getObjects(), nil
    for i = 0, objs:size() - 1 do c = c or objs:get(i):getContainer() end
    local key = instanceItem("Base.Key1")
    key:setKeyId(o.key)
    if c then
        c:AddItem(key)
        if isServer() then sendAddItemToContainer(c, key) end
    else
        sq:AddWorldInventoryItem(key, 0.5, 0.5, 0)
    end
    return true
end

local function world()  -- single player and the server: each thing once per save
    local done = ModData.getOrCreate("WorldEdObjects_" .. MOD)
    for _, o in ipairs(OBJECTS) do
        local sq = done[o.id] ~= "gone" and square(o)
        if sq and done[o.id] then
            if o.cells and o.hp and clear(o, sq) then done[o.id] = "gone" end
        elseif sq then
            local ok, res = pcall(make[o.kind], o, sq)
            done[o.id] = true  -- even if it failed: no pile-up
            if not ok or not res then print("WorldEd " .. MOD .. ": could not make " .. o.id .. " " .. tostring(res)) end
        end
    end
end

local lamps, poses = {}, setmetatable({}, { __mode = "k" })
local function player()  -- single player and clients: lights, and door keys, which the server does not send
    for _, o in ipairs(OBJECTS) do
        if o.kind == "light" then
            local sq, lamp = square(o), lamps[o.id]
            if sq and not lamp then
                lamp = IsoLightSource.new(o.x, o.y, o.z, o.color[1], o.color[2], o.color[3], o.radius)
                getCell():addLamppost(lamp)
                lamps[o.id] = lamp
            elseif lamp and not sq then
                getCell():removeLamppost(lamp)
                lamps[o.id] = nil
            end
            if sq and lamp and o.power == "grid" then
                local on = sq:haveElectricity() or sq:hasGridPower()
                if lamp:isActive() ~= on then lamp:setActive(on) end
            end
        elseif o.kind == "door" and (o.model or isClient()) then
            local sq = square(o)
            local door = sq and findDoor(o, sq)
            if door and o.model then
                local name = MODELS .. (door:IsOpen() and o.model_open or o.model)
                if poses[door] ~= name then
                    poses[door] = name
                    door:setSpriteModelName(name)
                    door:invalidateRenderChunkLevel(64)
                end
            end
            if isClient() and door and door:getKeyId() ~= o.key then
                for _, d in ipairs(parts(door)) do d:setKeyId(o.key) end
            end
        end
    end
end

local ticks = 0
Events.OnTick.Add(function()
    ticks = ticks + 1
    if not getCell() then return end
    if ticks % 60 == 30 and not isClient() then world() end
    if ticks % %PACE% == 0 and not isServer() then player() end
end)
'''

LOOT_TEMPLATE = r'''-- World Editor: loot lists used by this mod's containers (see WorldEdObjects.lua).
require "Items/SuburbsDistributions"
require "Items/ProceduralDistributions"
SuburbsDistributions = SuburbsDistributions or {}
SuburbsDistributions.all = SuburbsDistributions.all or {}
for _, name in ipairs(%NAMES%) do
    SuburbsDistributions.all["WorldEd_" .. name] = { procedural = true, procList = { { name = name, min = 1, max = 1 } } }
end
'''


def write(root: Path, mod_id: str, p: dict) -> list[str]:
    """Write (or remove when there is nothing to write) the Lua files of the objects."""
    media = Path(root) / "42" / "media" / "lua"
    names = sorted({o["loot"] for o in p.get("objects", []) if o.get("loot")})
    models, words = scripts(p, mod_id)

    def names_of(code: str) -> str | None:
        """The names of our things among those a person has written into the same file by hand."""
        f, was = media / "shared" / "Translate" / code / "ItemName.json", {}
        if f.is_file():
            try:
                was = json.loads(f.read_text(encoding="utf-8-sig"))
            except ValueError:
                raise ValueError(f"У файлі {f} не JSON: виправте його або заберіть з мода") from None
        rest = {k: v for k, v in was.items() if not k.startswith(_module(mod_id) + ".")}
        all_ = {**rest, **(words[code] if words else {})}
        return json.dumps(all_, ensure_ascii=False, indent=4) + "\n" if all_ else None

    todo = ((media / "shared" / mod_id / LUA_NAME, lua(p, mod_id) if has_any(p) else None),
            (media.parent / "scripts" / f"{mod_id}_WorldEdModels.txt", models or None),
            *((media / "shared" / "Translate" / code / "ItemName.json", names_of(code)) for code in ("EN", "UA")),
            (media / "server" / "Items" / f"{mod_id}_WorldEdLoot.lua", LOOT_TEMPLATE.replace("%NAMES%", _lua(names)) if names else None))
    out = []
    for f, text in todo:
        if text is None:
            f.unlink(missing_ok=True)
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8", newline="\n")
            out.append(str(f))
    return out


def test_result(p: dict, vals: dict) -> dict:
    """What the probe saw of each object ("object <id>") -> {ok, lines}."""
    lines, ok = [], True
    for o, line in zip(p.get("objects", []), summary(p)):
        v = vals.get(f"object {_row(o)['id']}")
        if v in (None, "far"):
            lines.append(f"{line}: не перевірено, далеко від гравця.")
            continue
        good = str(v).startswith("ok")
        ok = ok and good
        lines.append(f"{line}: " + (f"є в грі ({str(v)[3:]})." if good and str(v)[3:] else "є в грі." if good else f"не видно ({v})."))
    return {"ok": ok, "lines": lines}
