"""A map made from nothing: its cells, its first ground, streets, zombies and spawn point.

project["new_map"] = {cells: [x, y, w, h] in cells of 256, alone, base, look, ground, size, seed, forest, zombies}
alone = False: the cells are added to the game's world, in a free place beside its map (map.info with lots=Muldraugh, KY).
alone = True:  a world of its own, chosen in the menu or with Map=<mod> on a server.
What the generator draws goes into the usual layers of the project (ground, lines, spawn_points), so all of it can be
changed with the usual tools. The same numbers give the same map. Around the cells the game grows its own wilderness.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from . import basecell, ground
from .config import GAME_MAPS

C = 256
SIZE_MAX = 4096
BASES = {"wild": ("Дика місцевість", "Wilderness"), "town": ("Містечко з вулицями", "Town with streets"), "blank": ("Рівна галявина", "Plain meadow")}
# id: (names, ground everywhere, ground of clearings, street, side street)
LOOKS = {
    "mixed": (("Ліс і місто", "Forest and city"), "grass_dark", "grass", "asphalt", "asphalt_dark"),
    "rural": (("Село й поля", "Countryside"), "grass", "dirt_grass", "asphalt_old", "dirt"),
    "dry": (("Суха місцевість", "Dry land"), "grass_light", "dirt_grass", "asphalt_light", "gravel"),
}
MARK = "Made by World Editor (Редактор світу)"
NOTE = "worlded.txt"  # in common/media/maps/<map>: show_maps()
ROOM = 250  # cells: how far from the corner of the world a new map may lie


def catalog() -> dict:
    names = lambda d: [{"id": k, "uk": v[0], "en": v[1]} for k, v in d.items()]  # noqa: E731
    return {"bases": names(BASES), "looks": names({k: v[0] for k, v in LOOKS.items()}), "size_max": SIZE_MAX,
            "defaults": {"size": 256, "base": "wild", "look": "mixed", "seed": 42, "forest": 35, "zombies": 90, "river": False, "alone": False}}


def own_cells(p: dict) -> set[tuple[int, int]]:
    """The cells of the new map. A town taken by its border has a shape: rows of 0 and 1, one for each cell of its rectangle;
    road: cells of plain ground added for the lines that lead to it (link.py)."""
    if not p.get("new_map"):
        return set()
    x, y, w, h = p["new_map"]["cells"]
    rows = p["new_map"].get("shape")
    return {(i, j) for i in range(x, x + w) for j in range(y, y + h) if not rows or rows[j - y][i - x] == "1"} | {tuple(c) for c in p["new_map"].get("road", [])}


def cells(p: dict) -> dict[tuple[int, int], list]:
    """Cells to build whatever is drawn in them (house_copy.drawn)."""
    m = p.get("new_map")
    if not m:
        return {}
    first = min(own_cells(p))
    return {c: [["map", m["ground"], ["crowd", m.get("zombies", 90)], *([m["city"]] if m.get("city") else [])] + ([m["cells"], m["alone"]] if c == first else [])] for c in own_cells(p)}


def free(x: int, y: int, w: int, h: int, gap: int = 0) -> bool:
    """Is there no cell of the game's map in this place?"""
    if x < 0 or y < 0 or x + w > ROOM or y + h > ROOM:
        return False
    have = _game_cells()
    return not any((i, j) in have for i in range(x - gap, x + w + gap) for j in range(y - gap, y + h + gap))


def _game_cells(_cache: dict = {}) -> set[tuple[int, int]]:  # noqa: B006
    if not _cache:
        _cache["have"] = {tuple(int(v) for v in f.stem.split("_")) for f in (GAME_MAPS / basecell.MAP).glob("*.lotheader")}
    return _cache["have"]


def _mod_maps(_cache: dict = {}) -> list[dict]:  # noqa: B006
    """The map mods on this computer that lie beside the game's map or on it: [{name, cells}]."""
    if "have" not in _cache:
        from . import modcheck, modimport, placement
        have = []
        try:
            for m in modimport.available():
                d = Path(m["path"])
                for r in [d] if (d / "mod.info").exists() or (d / "42").is_dir() else sorted(d.glob("mods/*")):
                    if not (r / placement.PROJECT_FILE).exists() and (cells := set(modcheck._own_cells(r))):
                        have.append({"name": m.get("name") or r.name, "cells": cells})
        except OSError:
            pass
        _cache["have"] = have
    return _cache["have"]


def _own_maps(but: str = "") -> list[dict]:
    """The maps made in this editor for the game's world; one of its own world is in nobody's way."""
    from . import placement
    out = []
    for f in placement.MODS_DIR.glob(f"*/{placement.PROJECT_FILE}"):
        if f.parent.name == but:
            continue
        try:
            q = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        m = q.get("new_map")
        if m and not m.get("alone"):
            out.append({"name": q.get("name") or f.parent.name, "cells": own_cells(q)})
    return out


def _spots(n: int, taken: set) -> list[tuple[int, int]]:
    """Where n x n cells hold none of the taken ones."""
    row = [0] * (ROOM + 1)
    sums = [row]
    for x in range(ROOM):
        last, line = 0, [0]
        for y in range(ROOM):
            last += (x, y) in taken
            line.append(sums[-1][y + 1] + last)
        sums.append(line)
    return [(x, y) for x in range(ROOM - n + 1) for y in range(ROOM - n + 1) if not sums[x + n][y + n] - sums[x][y + n] - sums[x + n][y] + sums[x][y]]


def _wide(cells: set) -> set:
    return {(x + i, y + j) for x, y in cells for i in (-1, 0, 1) for j in (-1, 0, 1)}


def room(n: int, but: str = "") -> dict:
    """Is there room for n x n cells beside the game's map and the maps made here (all but the mod "but"): {at (None: no), clear: no map
    of another mod on this computer is touched, maps: those it would lie on, biggest: the side in cells of the biggest map there is
    still room for, own: names of the maps made here that take room}."""
    have, others, own = _game_cells(), _mod_maps(), _own_maps(but)
    mx, my = (sum(c[i] for c in have) / len(have) for i in (0, 1))
    full = _wide(have).union(*(q["cells"] for q in own))
    busy = full.union(*(q["cells"] for q in others))
    far = lambda q: (math.hypot(q[0] + n / 2 - mx, q[1] + n / 2 - my), q)  # noqa: E731
    clear = _spots(n, busy)
    spots = clear or _spots(n, full)
    at = min(spots, key=far) if spots else None
    lo, hi = 0, ROOM
    while lo < hi:  # the biggest side with a place
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if _spots(mid, full) else (lo, mid - 1)
    on = [q["name"] for q in others if at and not clear and any((x, y) in q["cells"] for x in range(at[0], at[0] + n) for y in range(at[1], at[1] + n))]
    return {"at": list(at) if at else None, "clear": bool(clear), "maps": on, "biggest": lo, "own": [q["name"] for q in own]}


def suggest(n: int, alone: bool = False, but: str = "") -> list[int]:
    """The free place for n x n cells nearest to the game's towns, one cell away from its map and, if there is one, off the
    maps of other mods here."""
    if alone:  # a world of its own: nothing to keep away from
        return [max(0, 40 - n // 2)] * 2
    at = room(n, but)["at"]
    if not at:
        raise ValueError("Для карти такого розміру поруч із картою гри немає вільного місця: виберіть окремий світ або місто гри, замість якого вона стане")
    return at


def options(size=256, base="wild", look="mixed", seed=42, forest=35, zombies=90, river=False, alone=False, at=None, most=SIZE_MAX, over=None) -> dict:
    size, seed, forest, zombies = int(size), int(seed), int(forest), int(zombies)
    if size % C or not C <= size <= most:
        raise ValueError(f"Розмір карти: від 256 до {most} з кроком 256")
    if base not in BASES or look not in LOOKS:
        raise ValueError("Невідомий вид нової карти")
    if not 0 <= forest <= 100:
        raise ValueError("Ліс: від 0 до 100")
    if not 0 <= zombies <= 255:
        raise ValueError("Зомбі: від 0 до 255")
    if abs(seed) > 2 ** 31:
        raise ValueError("Число для випадкової карти завелике")
    n = size // C
    if over:
        if alone:
            raise ValueError("Місто гри можна замінити лише у світі гри, а не в окремому світі")
        from . import replaced
        town = next((t for t in replaced.towns(n) if t["id"] == over), None)
        if not town:
            raise ValueError("Такого міста у грі немає")
        at = at or town["at"]
    x, y = (int(at[0]), int(at[1])) if at else suggest(n, bool(alone))
    if not (0 <= x <= ROOM - n and 0 <= y <= ROOM - n if alone or over else free(x, y, n, n)):
        raise ValueError("Тут уже є карта гри: виберіть вільне місце")
    return {"cells": [x, y, n, n], "alone": bool(alone), "base": base, "look": look, "ground": LOOKS[look][1],
            "size": size, "seed": seed, "forest": forest, "zombies": zombies,
            "river": bool(river), **({"over": over} if over else {})}


# ---------------------------------------------------------------- the generator

def terrain(m: dict, step: int = 1) -> list[bytearray]:
    """The codes of ground (ground.KINDS) of every square (every step-th one), row by row; 0 = the plain ground of the map."""
    n, seed = m["size"], m["seed"]
    if m["base"] == "blank":
        return [bytearray(n // step) for _ in range(n // step)]
    town = m["base"] == "town"
    wood, open_, water, sand = (ground.KINDS[k][0] for k in (ground.FOREST, LOOKS[m["look"]][2], ground.WATER, "sand"))
    a = [math.sin(x / 21 + seed % 83) for x in range(n)]
    b = [math.cos(y / 27 - seed % 71) for y in range(n)]
    c = [math.sin(s / 43) for s in range(2 * n)]
    edge = 1.9 - (m["forest"] / 3 if town else m["forest"]) / 35 if m["forest"] else 9.0
    out = []
    for y in range(0, n, step):
        by = b[y]
        row = bytearray(wood if (v := a[x] + by + c[x + y]) > edge else open_ if v < -1.7 else 0 for x in range(0, n, step))
        if m["river"]:
            axis = 0.79 * n + math.sin(y / 45 + seed % 11) * 0.025 * n
            for x in range(max(0, int(axis) - 9), min(n, int(axis) + 10)):
                d = abs(x - axis)
                if d < 8 and x % step == 0:
                    row[x // step] = water if d < 5 else sand
        out.append(row)
    return out


def streets(m: dict) -> list[dict]:
    """Streets of a town: main ones with pavements, side ones between them. A bridge where they meet the river."""
    if m["base"] != "town":
        return []
    from . import roads
    n, (cx, cy) = m["size"], m["cells"][:2]
    x0, y0 = cx * C, cy * C
    main, side = LOOKS[m["look"]][3:]
    step = 48 if n == C else 96
    look = {"kind": "road", "group": "map", "curb": True}
    out = []
    end = int(0.70 * n) if m["river"] else n - 16
    for i, v in enumerate(range(24, n - 16, step)):
        big = i % 2 == 0
        kind = {**look, "surface": main, "width": 8, "center": "yellow", "walk": 2, "drains": True} if big else {**look, "surface": side, "width": 6}
        out.append(roads.make({**kind, "points": [[x0 + 8, y0 + v], [x0 + n - 8, y0 + v]], "bridge": m["river"], "guard": m["river"]}))
        if v < end:
            out.append(roads.make({**kind, "points": [[x0 + v, y0 + 8], [x0 + v, y0 + n - 8]]}))
    return out


def start(m: dict, rows: list[bytearray], taken=frozenset(), near: tuple[int, int] | None = None) -> tuple[int, int]:
    """The square nearest to the middle (or to near, squares of the map) where a player can stand."""
    n = m["size"]
    mx, my = near or (n // 2, n // 2)
    bad = {ground.KINDS[ground.WATER][0], ground.KINDS[ground.FOREST][0]}
    for r in range(n if near else n // 2):
        for d in range(-r, r + 1):
            for x, y in ((d, -r), (d, r), (-r, d), (r, d)):
                X, Y = mx + x, my + y
                if 0 <= X < n and 0 <= Y < n and rows[Y][X] not in bad and (X, Y) not in taken:
                    return m["cells"][0] * C + X, m["cells"][1] * C + Y
    raise ValueError("На карті немає місця, де може з'явитися гравець: зменште ліс")


def make(p: dict, **opts) -> dict:
    """Give an empty project a new map."""
    if p.get("new_map"):
        raise ValueError("У цьому проєкті вже є нова карта")
    m = options(**opts)
    if m["alone"]:
        _only_own(p, m)
    rows, n = terrain(m), m["size"] // C
    g = p.setdefault("ground", {}).setdefault("cells", {})
    for i in range(n):
        for j in range(n):
            r = b"".join(bytes(row[i * C:(i + 1) * C]) for row in rows[j * C:(j + 1) * C])
            if any(r):
                g[f"{m['cells'][0] + i},{m['cells'][1] + j}"] = ground.pack(r)
    if not g:
        p.pop("ground")
    lines = streets(m)
    if lines:
        from . import roads
        p["lines"] = p.get("lines", []) + lines
        roads.clear_way(p, lines)
    p["new_map"] = m
    x, y = start(m, rows)
    p.setdefault("spawn_points", []).append({"x": x, "y": y, "z": 0, "room": ""})
    return {"cells": m["cells"], "squares": m["size"] ** 2, "streets": len(lines), "spawn": [x, y]}


def _only_own(p: dict, m: dict) -> None:
    from . import house_copy
    own = own_cells({"new_map": m})
    at = {c for k in ("moved", "demolished") for r in p.get(k, []) for c in house_copy.cells_of(r)} | {tuple(c) for a in p.get("cleared", []) for c in a["cells"]}
    at |= set(house_copy.drawn({k: v for k, v in p.items() if k != "new_map"}))
    at |= {(int(q["x"]) // C, int(q["y"]) // C) for k in ("placements", "objects", "spawn_points") for q in p.get(k, []) if "x" in q}
    if at - own:
        raise ValueError("У проєкті є зміни на карті гри: окремою може бути лише карта без них")


def change(p: dict, alone=None, zombies=None, where: str | None = None) -> dict:
    """Another way to play the map (alone, or where: worldroom.put) or another number of zombies."""
    m = p.get("new_map")
    if not m:
        raise ValueError("У цьому проєкті немає нової карти")
    if zombies is not None:
        if not 0 <= int(zombies) <= 255:
            raise ValueError("Зомбі: від 0 до 255")
        m["zombies"] = int(zombies)
    if alone is not None:
        where = "alone" if alone else "beside"
    if where:
        from . import worldroom
        worldroom.put(p, where)
    return {k: m[k] for k in ("alone", "zombies")}


# ---------------------------------------------------------------- the in-game map

def features(p: dict, cx: int, cy: int) -> tuple[list[tuple], list[tuple]]:
    """What the player's paper map shows of a cell: (water and roads, forest), in blocks of 2 and 4 squares."""
    from . import atlas, roads, zones
    r = ground.rasters(roads.merged(p)).get((cx, cy))
    if not r:
        return [], []
    tiles = p.get("ground", {}).get("tiles", [])

    def polys(codes: set, k: int, prop: tuple) -> list[tuple]:
        rows, side = {}, C // k
        for j in range(side):
            line = r[(j * k + k // 2) * C + k // 2:(j * k + k // 2) * C + C:k]
            spans, i = [], 0
            while i < side:
                if line[i] in codes:
                    s = i
                    while i < side and line[i] in codes:
                        i += 1
                    spans.append((s, i))
                i += 1
            if spans:
                rows[j] = spans
        return [("Polygon", [[(x * k, y * k), ((x + w) * k, y * k), ((x + w) * k, (y + h) * k), (x * k, (y + h) * k)]], [prop])
                for x, y, w, h in zones.rows_to_rects(rows)]
    used = set(r) - {0}
    street = {v for v in used if v < ground.OWN and ground.KINDS[ground.BY_CODE[v]][1][0] == ground.S
              or v >= ground.OWN and v - ground.OWN < len(tiles) and tiles[v - ground.OWN].startswith("blends_street")}
    out = polys({v for v in used if ground.BY_CODE.get(v) == ground.WATER}, 2, ("water", "river"))
    out += polys({v for v in street if ground.BY_CODE.get(v, "").startswith("asphalt")}, 2, ("highway", "secondary"))
    out += polys({v for v in street if not ground.BY_CODE.get(v, "").startswith("asphalt")}, 2, ("highway", "trail"))
    return atlas.light(out, atlas.CORNERS - 6000), polys({ground.KINDS[ground.FOREST][0]}, 4, ("natural", "forest"))


# ---------------------------------------------------------------- the files of the map folder

FILES = ("objects.lua", "spawnpoints.lua", "attribution.txt", "streets.xml", "thumb.png")


def _info(p: dict, title: str) -> str:
    m = p.get("new_map")
    rows = [f"title={title}"] + ([] if m and m["alone"] else [f"lots={basecell.MAP}"])
    if m:
        from . import realmap
        x, y, w, h = m["cells"]
        by = realmap.credit(p)
        return "\n".join(rows + [f"description={MARK}" + (f". Map data: {by}" if by else ""), "fixed2x=true", f"zoomX={x * C + w * C // 2}", f"zoomY={y * C + h * C // 2}", "zoomS=14.5", ""])
    return "\n".join(rows + ["description=Houses moved by World Editor", "fixed2x=true", ""])


def preview(**opts) -> dict:
    """A picture of the map these numbers would give, nothing is written: {cells, png}."""
    import base64
    import io

    from PIL import Image, ImageDraw
    m = options(**opts)
    k = m["size"] // C
    im = Image.frombytes("P", (C, C), b"".join(bytes(r) for r in terrain(m, k)))
    im.putpalette(_palette(m["ground"]))
    im, x0, y0 = im.convert("RGB"), m["cells"][0] * C, m["cells"][1] * C
    d = ImageDraw.Draw(im)
    for q in streets(m):
        d.line([((x - x0) / k, (y - y0) / k) for x, y in q["points"]], fill=ground.KINDS[q["surface"]][2], width=max(1, round(q["width"] / k)))
    out = io.BytesIO()
    im.save(out, "PNG")
    return {"cells": m["cells"], "png": base64.b64encode(out.getvalue()).decode("ascii")}


def _palette(base: str) -> bytes:
    pal = [ground.KINDS[base][2]] + [ground.KINDS[ground.BY_CODE[v]][2] if v in ground.BY_CODE else "#8d8578" for v in range(1, 256)]
    return b"".join(bytes.fromhex(c[1:]) for c in pal)


def picture(p: dict, size: int = 256):
    """The whole new map in the colours of its ground."""
    from PIL import Image, ImageOps

    from . import roads
    x, y, w, h = p["new_map"]["cells"]
    q = roads.merged(p)
    rs = ground.rasters(q)
    from . import bigmap
    d = bigmap.folder(p)
    if d and (d / "map.png").exists():
        Image.MAX_IMAGE_PIXELS = None  # our own picture; that of a big town is over Pillow's limit
        with Image.open(d / "map.png") as im:
            return ImageOps.pad(im.convert("RGB"), (size, size), Image.LANCZOS)
    im = Image.new("P", (w * C, h * C), 0)
    im.putpalette(_palette(p["new_map"]["ground"]))
    for (cx, cy), r in rs.items():
        if x <= cx < x + w and y <= cy < y + h:
            im.paste(Image.frombytes("P", (C, C), r), ((cx - x) * C, (cy - y) * C))
    return im.convert("RGB").resize((size, size), Image.LANCZOS)


def write(out: Path, p: dict) -> list[str]:
    """map.info and, for a new map, the other files a map folder needs. Without a new map takes them away again."""
    if not out.is_dir() or not any(out.glob("*.lotheader")):
        for n in FILES:
            if _ours(out / n):
                (out / n).unlink()
        return []
    info, m = out / "map.info", p.get("new_map")
    title = " ".join(str(p.get("name") or p["mod_id"]).split())
    if m or not info.exists() or MARK in info.read_text(encoding="utf-8", errors="replace"):
        info.write_text(_info(p, title), encoding="utf-8", newline="\n")
    done = [str(info)]
    want = {}
    if m:
        want["objects.lua"] = f"-- {MARK}\nobjects = {{\n}}\n"
        if m["alone"] and p.get("spawn_points"):
            from . import spawns
            want["spawnpoints.lua"] = f"-- {MARK}\n" + spawns.points_lua(p)
        from . import realmap
        if realmap.credit(p):
            want["attribution.txt"] = f"{MARK}\nMap data: {realmap.credit(p)}\n"
        from PIL import PngImagePlugin
        mark = PngImagePlugin.PngInfo()
        mark.add_text("Software", MARK)
        picture(p).save(out / "thumb.png", pnginfo=mark, optimize=True)
        done.append(str(out / "thumb.png"))
    from . import streetnames
    if (out / streetnames.FILE).exists() is False or _ours(out / streetnames.FILE):  # a converted map may have its own
        if names := streetnames.text(out, p, MARK):
            want[streetnames.FILE] = names
    for n in FILES[:4]:
        if n in want:
            (out / n).write_text(want[n], encoding="utf-8", newline="\n")
            done.append(str(out / n))
        elif _ours(out / n):
            (out / n).unlink()
    if not m and _ours(out / "thumb.png"):
        (out / "thumb.png").unlink()
    return done


def _ours(f: Path) -> bool:
    return f.exists() and MARK.encode() in f.read_bytes()[:600]


def show_maps(root: Path) -> list[str]:
    """The game lists the maps of 42/media/maps only when the mod has common/media/maps as well (MapGroups.createGroups); without it
    a single player's game never reads the map. An empty folder is lost in archives and in the Workshop, so each has a small file."""
    there, own = Path(root) / "common" / "media" / "maps", Path(root) / "42" / "media" / "maps"
    names = [d.name for d in sorted(own.glob("*")) if (d / "map.info").exists()]
    for n in names:
        if not (there / n).is_dir():
            (there / n).mkdir(parents=True)
            (there / n / NOTE).write_text(f"The map is in 42/media/maps/{n}. The game looks there only when this folder exists.\n", encoding="utf-8")
    for f in there.glob(f"*/{NOTE}"):  # a map the mod has no more
        if f.parent.name not in names and len(list(f.parent.iterdir())) == 1:
            f.unlink()
            f.parent.rmdir()
    return names


def world_of(mods) -> str | None:
    """The map to start when one of these mods brings a world of its own; None: the game's usual world."""
    own = [d.name for m in mods for d in sorted((Path(m) / "42" / "media" / "maps").glob("*")) if alone(d)]
    return own[0] if own else None


def start_world(mods) -> str | None:
    """What a test game must be started with, so that the map folders of these mods lie over the game's map."""
    maps = [d.name for m in mods for d in sorted((Path(m) / "42" / "media" / "maps").glob("*")) if (d / "map.info").exists()]
    return world_of(mods) or ";".join(maps + [basecell.MAP]) if maps else None


def alone(folder: Path) -> bool:
    """Is this map folder a world of its own (no lots= in map.info)?"""
    f = Path(folder) / "map.info"
    return f.exists() and not any(q.strip().lower().startswith("lots=") for q in f.read_text(encoding="utf-8", errors="replace").splitlines())


def summary(p: dict) -> list[str]:
    m = p.get("new_map")
    if not m:
        return []
    return [f"Нова карта: {m['cells'][2] * C}×{m['cells'][3] * C} квадратів, " + ("окремий світ" if m["alone"] else "поруч із картою гри")]
