"""Copy a game house to a new place on the map: a map mod that overrides one vanilla cell.

copy_house(mod_id, src_x, src_y, dst_x, dst_y): the building that stands on square src_x,src_y (with a
yard of `margin` squares around it) is written into the lots of the cell that holds dst_x,dst_y
(the new north-west corner of the building) and the cell is compiled into
mods/<mod_id>/42/media/maps/<mod_id>/. Rooms keep their names, so the game fills them with loot and
furniture as usual; trees around the new place are cut. The original house stays where it was, unless
demolish_house takes it off the map (project key "demolished"; it also clears any game house).

The game puts a mod map in front of Muldraugh, KY (a new game: the map group it builds from the active
mods; a debug scenario: world "<mod_id>;Muldraugh, KY"), so the mod's cell replaces the vanilla one.
"""
from __future__ import annotations

import copy
import hashlib
import json
import marshal
import os
from functools import lru_cache

from . import atlas, basecell, bigmap, biome, cellrules, crowd, decor, district, doubles, gamebasements, ground, jobs, link, lotbin, lotsrc, newmap, placement, replaced, roads, tileprops
from .backup import backup_files, new_stamp
from .config import GAME_MAPS, check_writable, swap
from .placement import MODS_DIR

C = lotsrc.CELL
TREES = ("vegetation_trees", "e_", "vegetation_foliage")
WATER = ("blends_natural_02",)


def map_dir(mod_id: str):
    return MODS_DIR / mod_id / "42" / "media" / "maps" / mod_id


def _decode(pos: int, mn: int) -> tuple[int, int, int]:
    return mn + pos // 64, (pos // 8) % 8, pos % 8


def _relevel(p: lotsrc.Pack, mn: int, mx: int) -> None:
    if mn == p.min_level and mx == p.max_level:
        return
    old = p.min_level
    for i, ch in enumerate(p.chunks):
        new = {}
        for pos, v in ch.items():
            z, x, y = _decode(pos, old)
            new[lotsrc._pos(z, x, y, mn)] = v
        p.chunks[i] = new
    p.min_level, p.max_level = mn, mx


def _get(p: lotsrc.Pack, lx: int, ly: int, z: int):
    if not (p.min_level <= z <= p.max_level and 0 <= lx < C and 0 <= ly < C):
        return None
    return p.chunks[lotsrc.chunk_index(lx // 8, ly // 8)].get(lotsrc._pos(z, lx % 8, ly % 8, p.min_level))


def _set(p: lotsrc.Pack, lx: int, ly: int, z: int, v) -> None:
    if not (0 <= lx < C and 0 <= ly < C):  # the other half of a house over the edge: its own cell has it
        return
    ch = p.chunks[lotsrc.chunk_index(lx // 8, ly // 8)]
    k = lotsrc._pos(z, lx % 8, ly % 8, p.min_level)
    if v is None:
        ch.pop(k, None)
    else:
        ch[k] = v


def _source_building(source: dict, mod_id: str | None = None) -> dict:
    """The building of an opened mod (modimport catalog record) or a plan of the project in the shape building_at gives."""
    if source.get("plan"):
        from . import planstore, plans
        r = planstore.record(placement.open_project(mod_id), source["plan"])
        pl = planstore.load(mod_id, r["file"])
        chk = plans.check(pl)
        if chk["status"] == "block":
            raise ValueError(chk["problems"][0])
        return planstore.building(pl)
    from . import modimport
    b, _ = modimport.find(source["import"], source["key"])
    return {**b, "rooms": dict(b["rooms"])}


def _under(b: dict, x: int, y: int) -> list[int]:
    from . import planstore
    return planstore.under_of(b, x, y)


def plan(src_x: int, src_y: int, dst_x: int, dst_y: int, margin: int = 2, clear: int = 3,
         map_folder: str = "Muldraugh, KY", mod_id: str | None = None, source: dict | None = None) -> dict:
    """Check a copy without writing: the source building, the new place and what is in the way.
    With mod_id the new place is read from the mod's own map cell (houses moved there before count).
    source {"import": slug, "key": building key}: the building comes from an opened mod (modimport), not the game."""
    problems, warnings = [], []
    if source:
        b = _source_building(source, mod_id)
        bx, by, bw, bh = b["bbox"]
        if source.get("import"):
            from . import modimport
            whole = modimport.extract(source["import"], source["key"], margin)
            around = modimport.foreign(whole)
            found, nobody = modimport.homes(source["import"], around | set(b["missing_tilesets"]))
            lost = [s for s in nobody if s in b["missing_tilesets"]]
            if nobody and not lost:  # outside the rooms: the yard, but also the outer side of the east and south walls
                warnings.append(f"Біля будинку не буде частини речей і, можливо, стін: немає модів із плитками {', '.join(nobody[:6])}")
            if lost:
                names = ", ".join(lost[:6])
                problems.append(f"Гра не бачить плиток {names}: їх приносить сам мод із цією картою. Встановіть його в гру, а якщо він "
                                "для B41, спершу перенесіть на B42 і візьміть будинок звідти" if set(lost) <= modimport.brings(source["import"]) else
                                f"Будинок зроблено з плиток, яких немає ні в грі, ні в модах на цьому комп'ютері: {names}. "
                                "Встановіть мод із ними (під B42)")
            elif found:
                warnings.append(f"У будинку є плитки з інших модів: {', '.join(sorted(set(found.values())))}. Ваш мод не "
                                "працюватиме без них")
                if none := modimport.blank(whole, found):
                    warnings.append(f"Частина речей буде невидимою, бо в самому моді немає їхніх малюнків: {', '.join(none[:6])}"
                                    + (f" та ще {len(none) - 6}" if len(none) > 6 else ""))
        if bw > C - 6 or bh > C - 6:
            problems.append(f"Завелика будівля (понад {C - 6} клітинок)")
        if b.get("deep"):
            ux, uy, uw, uh = _under(b, dst_x, dst_y)
            if ux // C != dst_x // C or uy // C != dst_y // C or (ux + uw) // C != dst_x // C or (uy + uh) // C != dst_y // C:
                problems.append("Підземна частина заходить у сусідню клітинку карти: посуньте будівлю далі від краю")
            elif [ux, uy, uw, uh] != [dst_x, dst_y, bw, bh] and mod_id and any(
                    ux < o[0] + o[2] and o[0] < ux + uw and uy < o[1] + o[3] and o[1] < uy + uh
                    for m in placement.open_project(mod_id).get("moved", []) if m.get("deep") for o in [m["deep"]]):
                problems.append("Під землею тут уже є частина іншої будівлі")
    else:
        b = placement.building_at(src_x, src_y, map_folder)
        if not b:
            raise ValueError(f"На {src_x},{src_y} немає будівлі")
        bx, by, bw, bh = b["bbox"]
        scx, scy = b["cell"]
        if bx - scx * C < 1 or by - scy * C < 1 or bx + bw > (scx + 1) * C - 1 or by + bh > (scy + 1) * C - 1:
            problems.append("Будинок стоїть на межі двох клітинок карти (cell): такий поки не переношу")
    region = (bx - margin, by - margin, bw + 2 * margin, bh + 2 * margin)
    nx, ny = dst_x - margin, dst_y - margin
    dcx, dcy = (nx - clear) // C, (ny - clear) // C
    spill = (nx + region[2] + clear - 1) // C != dcx or (ny + region[3] + clear - 1) // C != dcy
    if spill:
        problems.append("Нове місце разом із двором заходить у сусідню клітинку карти: посуньте на кілька клітинок")
    d = None if spill else placement._cell(dcx, dcy, map_folder, mod_id)
    if spill:
        pass
    elif not d:
        problems.append("На новому місці немає карти гри")
    else:
        hdr, pack = d
        x1, y1 = nx - clear - dcx * C, ny - clear - dcy * C
        x2, y2 = x1 + region[2] + 2 * clear, y1 + region[3] + 2 * clear
        hit = {}
        for r in hdr.rooms:
            for (a, c, w, h) in r.rects:
                if a < x2 and a + w > x1 and c < y2 and c + h > y1 and r.name != "emptyoutside":
                    hit[r.name] = hit.get(r.name, 0) + 1
        if hit:
            problems.append("На новому місці вже є будівля (кімнати: " + ", ".join(sorted(hit)) + ")")
        water = 0
        for X in range(nx, nx + region[2]):
            for Y in range(ny, ny + region[3]):
                e = _get(pack, X - dcx * C, Y - dcy * C, 0)
                if e and any(t.startswith(WATER) for t in e[1]):
                    water += 1
        if water:
            problems.append(f"На новому місці вода: {water} клітинок")
        roads = 0
        for X in range(nx, nx + region[2]):
            for Y in range(ny, ny + region[3]):
                e = _get(pack, X - dcx * C, Y - dcy * C, 0)
                if e and any(t.startswith("blends_street") for t in e[1]):
                    roads += 1
        if roads:
            warnings.append(f"Двір накриє дорогу: {roads} клітинок")
        fences = 0
        for X in range(nx - clear, nx + region[2] + clear):
            for Y in range(ny - clear, ny + region[3] + clear):
                e = _get(pack, X - dcx * C, Y - dcy * C, 0)
                if e and any(t.startswith(("fencing_", "walls_exterior")) for t in e[1]):
                    fences += 1
        if fences:
            warnings.append(f"Тут є паркан чи стіна: {fences} клітинок; у дворі їх не стане, а поруч лишаться обрізані кінці")
    return {"status": "block" if problems else ("warn" if warnings else "ok"), "problems": problems,
            "warnings": warnings, "building": {k: b[k] for k in ("type", "levels", "floors", "rooms", "bbox", "cell")},
            "from": [bx, by], "to": [dst_x, dst_y], "shift": [dst_x - bx, dst_y - by],
            "region": list(region), "dest_cell": [dcx, dcy]}


@lru_cache(maxsize=600)
def _cut(src_x: int, src_y: int, margin: int, map_folder: str) -> dict:
    """A house of the game cut out of its cell with the squares round it: {bbox, rooms, zs, squares: {(z, x, y): (room, tiles)}}
    in world squares; room = number in rooms, -1 outside; of the rooms of another building only the wall between them. Kept on disk: reading a whole cell for
    one house is slow."""
    f = cut_file(src_x, src_y, margin, map_folder)
    if f and f.exists():
        try:
            return marshal.loads(f.read_bytes())
        except (OSError, ValueError, EOFError, TypeError):
            pass
    out = _cut_new(src_x, src_y, margin, map_folder)
    if f:
        f.parent.mkdir(parents=True, exist_ok=True)
        t = f.with_name(f"{f.name}.{os.getpid()}.tmp")
        t.write_bytes(marshal.dumps(out))
        try:
            swap(t, f)
        except OSError:  # another helper keeps the same house now
            t.unlink(missing_ok=True)
    return out


def cut_file(src_x: int, src_y: int, margin: int, map_folder: str) -> Path | None:
    from . import planstore
    g = basecell.game_dir(map_folder) / f"{src_x // C}_{src_y // C}.lotheader"
    if "\n" in map_folder or not g.exists():
        return None
    s = g.stat()
    key = hashlib.md5(f"3 {map_folder} {src_x} {src_y} {margin} {s.st_mtime_ns} {s.st_size}".encode()).hexdigest()[:20]
    return planstore.CACHE.parent / "worlded-cuts" / f"{key}.bin"


EDGES = {"N": ("WallN", "WallNTrans", "WindowN", "windowN", "DoorWallN", "doorN", "doorFrN"),
         "W": ("WallW", "WallWTrans", "WindowW", "windowW", "DoorWallW", "doorW", "doorFrW")}
CORNERS = ("WallNW", "WallNWTrans", "WallSE")


def _solid(tiles: list[str], north: bool, west: bool) -> list[str]:
    """A square whose wall is shared with the house beside it: no window or door looks into the rooms of the other. In the wall tiles of
    the game the wall without a hole comes 8 (window) or 10 and 11 (door) before the one with it."""
    out = []
    for t in tiles:
        p = tileprops.props(t)
        side = "N" if north and any(k in p for k in EDGES["N"]) else "W" if west and any(k in p for k in EDGES["W"]) else None
        if not side or f"Wall{side}" in p and f"Window{side}" not in p and f"DoorWall{side}" not in p:
            out.append(t)
            continue
        if f"Window{side}" not in p and f"DoorWall{side}" not in p:
            continue  # the window or the door itself
        sheet, k = t.rsplit("_", 1)
        for less in (8, 10, 11, 9):
            q = f"{sheet}_{int(k) - less}"
            if int(k) >= less and f"Wall{side}" in (w := tileprops.props(q)) and f"Window{side}" not in w and f"DoorWall{side}" not in w:
                out.append(q)
                break
        else:
            out.append(t)
    return out


def _walled(tiles: list[str], his: list[str], solid: bool = True) -> list[str]:
    """A square of one house with the outer wall of the house beside it, where it has none of its own on that side: a balcony or a flat roof
    against the rooms next door would be a hole in them. solid: without its windows and doors."""
    has = [tileprops.props(t) for t in tiles]
    if any(k in p for p in has for k in CORNERS[:2]):
        return tiles
    for side in "NW":
        if not any(k in p for p in has for k in EDGES[side]):
            tiles = tiles + [t for t in (_solid(his, side == "N", side == "W") if solid else his) if any(k in tileprops.props(t) for k in EDGES[side])]
    return tiles


def _shared(tiles: list[str], north: bool, west: bool) -> list[str]:
    """What of a square of a neighbour's room belongs to the house beside it too: the wall between them, not the floor and furniture."""
    if not north and not west:
        return []
    keys = CORNERS + (EDGES["N"] if north else ()) + (EDGES["W"] if west else ())
    return [t for t in tiles if any(k in tileprops.props(t) for k in keys)]


def _cut_new(src_x: int, src_y: int, margin: int, map_folder: str) -> dict:
    b = placement.building_at(src_x, src_y, map_folder)
    if not b:
        raise ValueError(f"На {src_x},{src_y} немає будівлі")
    scx, scy = b["cell"]
    shdr, spack = placement._cell(scx, scy, map_folder)
    bx, by, bw, bh = b["bbox"]
    ids = {ri: n for n, ri in enumerate(shdr.buildings[b["building"]])}
    rooms = [(r.name, r.level, [(a + scx * C, c + scy * C, w, h) for a, c, w, h in r.rects], [(t, a + scx * C, c + scy * C) for t, a, c in r.objects])
             for r in (shdr.rooms[ri] for ri in ids)]
    inside = {(level, x, y) for _, level, rects, _ in rooms for a, c, w, h in rects for x in range(a, a + w) for y in range(c, c + h)}
    squares, zs = {}, set()
    for z in range(spack.min_level, spack.max_level + 1):
        for X in range(bx - margin, bx + bw + margin):
            for Y in range(by - margin, by + bh + margin):
                e = _get(spack, X - scx * C, Y - scy * C, z)
                if e:
                    zs.add(z)
                    tiles = e[1] if e[0] < 0 or e[0] in ids else _shared(e[1], (z, X, Y - 1) in inside, (z, X - 1, Y) in inside)
                    if tiles:
                        squares[z, X, Y] = (ids.get(e[0], -1), tuple(tiles))
    return {"bbox": b["bbox"], "rooms": rooms, "zs": sorted(zs), "levels": (spack.min_level, spack.max_level), "squares": squares,
            "map": atlas.house_features(b, map_folder)}


def _laid(old: list[str], mine: list[str]) -> list[str]:
    """A square beside a house brought to a new place: its porch takes the place of the ground there; the strip along the wall of a trailer
    is called a floor too, but it only lies on the ground, and without ground under it there would be a hole."""
    if mine and tileprops.is_floor(mine[0]) and "FloorOverlay" not in tileprops.props(mine[0]):
        return _walled(mine, old, False)  # the wall of the house next door stands on this square too
    return [t for t in old if not t.startswith(TREES)] + mine


def cells_of(r: dict) -> list[tuple[int, int]]:
    """The cells a record of the project changes, its own first. A house of a town may stand over the edge of its cell, the way the
    game's own do: all its rooms are in the header of the cell of its upper left corner, the walls and floors in both."""
    own = tuple(r["cell"])
    if not r.get("lot") or "to" not in r:
        return [own]
    (x, y), (w, h), k = r["to"], r["bbox"][2:], 3
    return [own, *((i, j) for i in range((x - k) // C, (x + w + k - 1) // C + 1) for j in range((y - k) // C, (y + h + k - 1) // C + 1) if (i, j) != own)]


def _rooms(h: lotsrc.Header, rooms: list, home: bool) -> None:
    """The rooms of a house written into its own cell, only noted in the other one."""
    if home:
        h.buildings.append(list(range(len(h.rooms), len(h.rooms) + len(rooms))))
    (h.rooms if home else h.guests).extend(rooms)


def _others(dpack: lotsrc.Pack, lx: int, ly: int, z: int, room: bool) -> bool:
    """Does this square above or under the ground belong to the house next door? The houses of a town stand close, and the box of one that
    is no box itself covers a corner of the other: its floors and walls stay. room: the new house has a room of its own here."""
    e = _get(dpack, lx, ly, z)
    return bool(e) and not room and any(not t.startswith(TREES) for t in e[1])


def _apply(dhdr: lotsrc.Header, dpack: lotsrc.Pack, dcx: int, dcy: int, mv: dict, map_folder: str,
           mod_id: str | None = None) -> dict:
    """Write one moved house (a project record) into the loaded destination cell, in memory."""
    if (mv.get("source") or {}).get("plan"):
        return _apply_plan(dhdr, dpack, dcx, dcy, mv, mod_id)
    if mv.get("source"):
        return _apply_source(dhdr, dpack, dcx, dcy, mv)
    dst_x, dst_y = mv["to"]
    margin, clear = mv.get("margin", 6), mv.get("clear", 3)
    cut_ = _cut(*mv["src"], margin, map_folder)
    bx, by, bw, bh = cut_["bbox"]
    sx, sy = dst_x - bx, dst_y - by
    rx, ry, rw, rh = bx - margin, by - margin, bw + 2 * margin, bh + 2 * margin
    first, ox, oy, home = len(dhdr.rooms), sx - dcx * C, sy - dcy * C, tuple(mv.get("cell", (dcx, dcy))) == (dcx, dcy)
    _rooms(dhdr, [lotsrc.Room(name, level, [(a + ox, c + oy, w, h) for a, c, w, h in rects], [(t, a + ox, c + oy) for t, a, c in objects])
                  for name, level, rects, objects in cut_["rooms"]], home)

    mn, mx = min([dpack.min_level] + cut_["zs"]), max([dpack.max_level] + cut_["zs"])
    _relevel(dpack, mn, mx)
    dhdr.min_level, dhdr.max_level = mn, mx

    tiles_known = set(dhdr.tiles)
    squares = 0
    for z in range(cut_["levels"][0], cut_["levels"][1] + 1):
        for X in range(rx, rx + rw):
            for Y in range(ry, ry + rh):
                e = cut_["squares"].get((z, X, Y))
                lx, ly = X + ox, Y + oy
                if mv.get("lot") and z == 0 and not (e and e[0] >= 0 and cut_["rooms"][e[0]][0] != "emptyoutside"):
                    # a district: the ground of the new place stays, only what belongs to the house comes along
                    has = _get(dpack, lx, ly, 0)
                    e = (e[0] if e else -1, _laid(has[1] if has else [], district.made(e[1]) if e else []))
                if z and mv.get("lot") and _others(dpack, lx, ly, z, bool(e and e[1] and e[0] >= 0)):
                    continue
                if not (0 <= lx < C and 0 <= ly < C):
                    continue
                if e and e[1]:
                    _set(dpack, lx, ly, z, (first + e[0] if e[0] >= 0 and home else -1, list(e[1])))
                    for t in e[1]:
                        if t not in tiles_known:
                            dhdr.tiles.append(t)
                            tiles_known.add(t)
                    squares += 1
                elif z != 0:
                    _set(dpack, lx, ly, z, None)
    cut = 0
    for X in range(rx + sx - clear, rx + sx + rw + clear):
        for Y in range(ry + sy - clear, ry + sy + rh + clear):
            if rx + sx <= X < rx + sx + rw and ry + sy <= Y < ry + sy + rh:
                continue
            for z in range(max(0, mn), mx + 1):
                e = _get(dpack, X - dcx * C, Y - dcy * C, z)
                if e and any(t.startswith(TREES) for t in e[1]):
                    keep = [t for t in e[1] if not t.startswith(TREES)]
                    _set(dpack, X - dcx * C, Y - dcy * C, z, (e[0], keep) if keep or z == 0 else None)
                    cut += 1
    return {"squares": squares, "trees_cut": cut, "rooms": len(cut_["rooms"])}


def _apply_source(dhdr: lotsrc.Header, dpack: lotsrc.Pack, dcx: int, dcy: int, mv: dict) -> dict:
    """_apply for a building of an opened mod (modimport.extract): the same steps, squares from the mod's lots."""
    from . import modimport
    margin, clear = mv.get("margin", 6), mv.get("clear", 3)
    ext = modimport.extract(mv["source"]["import"], mv["source"]["key"], margin)
    bx, by = ext["building"]["bbox"][:2]
    dst_x, dst_y = mv["to"]
    sx, sy = dst_x - bx, dst_y - by
    rx, ry, rw, rh = ext["rect"]
    ox, oy = sx - dcx * C, sy - dcy * C
    first = len(dhdr.rooms)
    for (name, level, rects, objs) in ext["rooms"]:
        dhdr.rooms.append(lotsrc.Room(name, level, [(a + ox, c + oy, w, h) for (a, c, w, h) in rects],
                                      [(t, a + ox, c + oy) for (t, a, c) in objs]))
    dhdr.buildings.append(list(range(first, len(dhdr.rooms))))
    zs = sorted({z for (_, _, z) in ext["squares"]})
    mn, mx = min([dpack.min_level] + zs), max([dpack.max_level] + zs)
    _relevel(dpack, mn, mx)
    dhdr.min_level, dhdr.max_level = mn, mx
    tiles_known = set(dhdr.tiles)
    dropped: dict[str, int] = {}
    squares = 0
    lo, hi = ext["levels"]
    b41, theirs = ext["building"]["format"] == "b41", mv.get("tile_mods", {})
    for z in range(lo, hi + 1):
        for X in range(rx, rx + rw):
            for Y in range(ry, ry + rh):
                e = ext["squares"].get((X, Y, z))
                lx, ly = X + ox, Y + oy
                if e:
                    tiles = []
                    for t in e[1]:  # B41 tiles the game no longer has: old jumbo trees -> tree markers, others out
                        nt = t if modimport._tileset(t) in theirs else modimport.b42_tile(t, old=b41)
                        if nt:
                            tiles.append(nt)
                        else:
                            dropped[modimport._tileset(t)] = dropped.get(modimport._tileset(t), 0) + 1
                    e = (e[0], tiles)
                if e and e[1]:
                    _set(dpack, lx, ly, z, (first + e[0] if e[0] >= 0 else -1, list(e[1])))
                    for t in e[1]:
                        if t not in tiles_known:
                            dhdr.tiles.append(t)
                            tiles_known.add(t)
                    squares += 1
                elif z != 0:
                    _set(dpack, lx, ly, z, None)
    cut = 0
    for X in range(rx + sx - clear, rx + sx + rw + clear):
        for Y in range(ry + sy - clear, ry + sy + rh + clear):
            if rx + sx <= X < rx + sx + rw and ry + sy <= Y < ry + sy + rh:
                continue
            for z in range(max(0, mn), mx + 1):
                e = _get(dpack, X - dcx * C, Y - dcy * C, z)
                if e and any(t.startswith(TREES) for t in e[1]):
                    keep = [t for t in e[1] if not t.startswith(TREES)]
                    _set(dpack, X - dcx * C, Y - dcy * C, z, (e[0], keep) if keep or z == 0 else None)
                    cut += 1
    return {"squares": squares, "trees_cut": cut, "rooms": len(ext["rooms"]), "tiles_left_out": dropped}


def _apply_plan(dhdr: lotsrc.Header, dpack: lotsrc.Pack, dcx: int, dcy: int, mv: dict, mod_id: str) -> dict:
    """_apply for a building drawn in the editor: the ground around its walls, under its porches without a floor stays."""
    from . import plans, planstore
    pl = planstore.load(mod_id, mv["source"]["file"])
    if mv.get("look"):  # facade.py: the same plan with other walls, windows and roof
        pl = {**pl, "style": {**pl["style"], **{k: v for k, v in mv["look"].items() if k != "roof"}}, "roof": {**pl["roof"], **mv["look"].get("roof", {})}}
    b = plans.build(pl)
    x0, y0, w, h = planstore.bounds(pl)
    ox, oy = mv["to"][0] - x0 - dcx * C, mv["to"][1] - y0 - dcy * C
    first, home = len(dhdr.rooms), tuple(mv.get("cell", (dcx, dcy))) == (dcx, dcy)
    _rooms(dhdr, [lotsrc.Room(name, level, [(a + ox, c + oy, rw, rh) for a, c, rw, rh in rects], list(objs)) for name, level, rects, objs in b["rooms"]], home)
    lo, hi = b["levels"]
    mn, mx = min(dpack.min_level, lo), max(dpack.max_level, hi)
    _relevel(dpack, mn, mx)
    dhdr.min_level, dhdr.max_level = mn, mx
    known = set(dhdr.tiles)
    shafts = {k[:2] for k in plans.View(pl).shafts() if k[2] == 0}

    def add(tiles: list[str]) -> None:
        for t in tiles:
            if t not in known:
                dhdr.tiles.append(t)
                known.add(t)

    grass = _ground_tile(dpack, x0 + ox, y0 + oy, x0 + ox + w, y0 + oy + h)
    blind = [{(x0 + i, y0 + j) for i, j in side} for side in mv.get("blind", ((), ()))]
    squares = cut = 0
    k = mv.get("margin", 1) + mv.get("clear", 2)
    near = {(lx, ly) for lx in range(max(0, x0 + ox - k), min(C, x0 + ox + w + k)) for ly in range(max(0, y0 + oy - k), min(C, y0 + oy + h + k))}
    for x, y, z in b["squares"]:  # a bunker wider than its house: nothing above it changes
        if z < 0 and (x + ox, y + oy) not in near and 0 <= x + ox < C and 0 <= y + oy < C:
            room, tiles = b["squares"][x, y, z]
            squares += 1
            _set(dpack, x + ox, y + oy, z, (first + room if room >= 0 and home else -1, list(tiles)))
            for t in tiles:
                if t not in known:
                    dhdr.tiles.append(t)
                    known.add(t)
    for lx in range(max(0, x0 + ox - k), min(C, x0 + ox + w + k)):
        for ly in range(max(0, y0 + oy - k), min(C, y0 + oy + h + k)):
            q = (lx - ox, ly - oy)
            for z in range(mn, mx + 1):
                e = _get(dpack, lx, ly, z)
                new = b["squares"].get((*q, z))
                if not new and not (e and z >= 0):
                    continue
                if z and mv.get("lot") and _others(dpack, lx, ly, z, bool(new and new[0] >= 0)):
                    if new and z > 0 and (more := _walled(e[1], new[1], e[0] >= 0)) != e[1]:
                        add(more)
                        _set(dpack, lx, ly, z, (e[0], more))
                    continue
                room, tiles = (first + new[0] if new and new[0] >= 0 and home else -1), list(new[1]) if new else []
                if new and z >= 0 and (q in blind[0] or q in blind[1]):
                    tiles = _solid(tiles, q in blind[1], q in blind[0])
                if new and e and z >= 0 and mv.get("lot"):
                    tiles = _walled(tiles, e[1], new[0] >= 0)
                if z == 0 and new and new[0] < 0 and e and e[0] >= 0 and mv.get("lot"):
                    if (more := _walled(e[1], new[1])) != e[1]:
                        add(more)
                        _set(dpack, lx, ly, z, (e[0], more))
                    continue  # the floor of the house next door
                if z == 0:
                    if q in shafts:
                        under = []
                    elif new and tiles and plans.tileprops.is_floor(tiles[0]) and "FloorOverlay" not in plans.tileprops.props(tiles[0]):
                        under = []
                    else:
                        under = [t for t in e[1] if not t.startswith(TREES)] if e else [grass]
                        if new:
                            under = [t for t in under if t.startswith(NATURAL) and not t.startswith("vegetation_")] or [grass]
                        cut += bool(e) and len(under) < len(e[1])
                    tiles = under + tiles
                    if not new:
                        room = e[0] if e else -1
                elif z > 0 and not new:
                    if x0 <= q[0] <= x0 + w and y0 <= q[1] <= y0 + h:
                        _set(dpack, lx, ly, z, None)
                    elif any(t.startswith(TREES) for t in e[1]):
                        rest = [t for t in e[1] if not t.startswith(TREES)]
                        _set(dpack, lx, ly, z, (e[0], rest) if rest else None)
                    continue
                squares += bool(new)
                _set(dpack, lx, ly, z, (room, tiles) if tiles or z == 0 else None)
                add(tiles)
    return {"squares": squares, "trees_cut": cut, "rooms": len(b["rooms"])}


# tiles that belong to the ground, not to a house: a demolished house's yard keeps them
NATURAL = ("blends_natural", "blends_grassoverlays", "blends_street", "floors_exterior_street", "street_",
           "vegetation_", "e_")
GROUND_FALLBACK = "blends_natural_01_16"


def _ground_tile(pack: lotsrc.Pack, x1: int, y1: int, x2: int, y2: int) -> str:
    """The commonest grass floor on squares without a room in a ring of 5 around local box x1..x2, y1..y2."""
    seen: dict[str, int] = {}
    for X in range(max(0, x1 - 5), min(C, x2 + 5)):
        for Y in range(max(0, y1 - 5), min(C, y2 + 5)):
            if x1 <= X < x2 and y1 <= Y < y2:
                continue
            e = _get(pack, X, Y, 0)
            if e and e[0] < 0 and e[1] and e[1][0].startswith("blends_natural"):
                seen[e[1][0]] = seen.get(e[1][0], 0) + 1
    return max(seen, key=seen.get) if seen else GROUND_FALLBACK


def _demolish(dhdr: lotsrc.Header, dpack: lotsrc.Pack, dcx: int, dcy: int, recs: list[dict],
              map_folder: str) -> dict:
    """Take the game houses of `recs` (project "demolished" records) out of the loaded cell, in memory.
    Must run on the vanilla copy, before any moved house is added: buildings are found by their vanilla index.
    The house's rooms and building go from the header; its squares on every level go, ground level gets the
    yard's grass; within `margin` squares around it the yard loses all that is not ground or plants.
    Squares of other buildings (and one square around them) are not touched."""
    gone_rooms: set[int] = set()
    gone_buildings: set[int] = set()
    boxes = []
    for rec in recs:
        b = placement.building_at(*rec["at"], map_folder)
        if not b or b["cell"] != [dcx, dcy]:
            raise ValueError(f"На {rec['at'][0]},{rec['at'][1]} немає будинку гри")
        gone_buildings.add(b["building"])
        gone_rooms.update(dhdr.buildings[b["building"]])
        boxes.append((b["bbox"], rec.get("margin", 2), rec.get("near", False)))
    # squares of the buildings that stay, with one square around (their east and south walls stand there)
    keep_sq: set[tuple[int, int]] = set()
    for bi, rooms in enumerate(dhdr.buildings):
        if bi in gone_buildings:
            continue
        for ri in rooms:
            for (a, c, w, h) in dhdr.rooms[ri].rects:
                for X in range(a - 1, a + w + 1):
                    for Y in range(c - 1, c + h + 1):
                        keep_sq.add((X, Y))
    squares = 0
    kept_next_to = 0
    for (bx, by, bw, bh), margin, near in boxes:  # near: the yard north and west of the house stays as it is
        x1, y1 = bx - dcx * C - (0 if near else margin), by - dcy * C - (0 if near else margin)
        x2, y2 = bx - dcx * C + bw + margin, by - dcy * C + bh + margin
        ground = _ground_tile(dpack, x1, y1, x2, y2)
        for X in range(max(0, x1), min(C, x2)):
            for Y in range(max(0, y1), min(C, y2)):
                if (X, Y) in keep_sq:
                    kept_next_to += 1
                    continue
                for z in range(dpack.min_level, dpack.max_level + 1):
                    e = _get(dpack, X, Y, z)
                    if not e:
                        continue
                    room, tiles = e
                    ours = room in gone_rooms
                    if room >= 0 and not ours:
                        continue
                    if z != 0:
                        if ours or z > 0:
                            _set(dpack, X, Y, z, None)
                            squares += 1
                        continue
                    if ours:
                        _set(dpack, X, Y, 0, (-1, [ground]))
                        squares += 1
                        continue
                    keep = [t for t in tiles if t.startswith(NATURAL) and not t.startswith("vegetation_indoor")]
                    if len(keep) == len(tiles):
                        continue
                    if not keep or not keep[0].startswith(("blends_", "floors_exterior_street", "street_")):
                        keep = [ground] + keep
                    _set(dpack, X, Y, 0, (-1, keep))
                    squares += 1
    # rooms and buildings out of the header; the squares' room numbers follow
    remap = {}
    rooms = []
    for i, r in enumerate(dhdr.rooms):
        if i not in gone_rooms:
            remap[i] = len(rooms)
            rooms.append(r)
    dhdr.rooms = rooms
    dhdr.buildings = [[remap[i] for i in rs if i in remap] for bi, rs in enumerate(dhdr.buildings)
                      if bi not in gone_buildings]
    for ch in dpack.chunks:
        for pos, (room, tiles) in list(ch.items()):
            if room >= 0:
                ch[pos] = (remap.get(room, -1), tiles)
    return {"squares": squares, "rooms": len(gone_rooms), "kept_next_to_other_buildings": kept_next_to}


def write_demolish_lua(mod_id: str, map_folder: str = "Muldraugh, KY") -> str | None:
    """The game reads the .lotheader of every map that has a cell and puts all their rooms into its room index
    (IsoMetaGrid: loadCell per MapFiles, consolidateBuildings), so a demolished house's vanilla rooms would still
    make its empty lot count as rooms. This Lua takes them out of the index at OnLoadMapZones (after the index
    is built, before squares load and ask getRoomAt). Written into the mod; removed when nothing is demolished."""
    p = placement.open_project(mod_id)
    path = MODS_DIR / mod_id / "42" / "media" / "lua" / "shared" / mod_id / "DemolishedHouses.lua"
    gone = p.get("demolished", [])
    if not gone:
        if path.exists():
            backup_files([path])
            path.unlink()
        return None
    rows = []
    for d in gone:
        b = placement.building_at(*d["at"], map_folder)
        if not b:
            continue
        cx, cy = b["cell"]
        hdr, _ = placement._cell(cx, cy, map_folder)
        probes = []
        rects = []
        for ri in hdr.buildings[b["building"]]:
            r = hdr.rooms[ri]
            if r.rects and r.name != "emptyoutside":
                a, c, w, h = r.rects[0]
                probes.append(f"{{{cx * C + a},{cy * C + c},{r.level}}}")
                rects += [(cx * C + a, cy * C + c, w, h) for (a, c, w, h) in r.rects]
        if not rects:
            continue
        # BuildingDef.CalculateBounds: the rooms' rects (emptyoutside not counted); the whole bbox is accepted too
        x1, y1 = min(r[0] for r in rects), min(r[1] for r in rects)
        x2, y2 = max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects)
        bx, by, bw, bh = b["bbox"]
        rows.append(f"    {{ cell={{{cx},{cy}}}, box={{{x1},{y1},{x2 - x1},{y2 - y1}}}, box2={{{bx},{by},{bw},{bh}}}, "
                    f"probes={{{','.join(probes)}}} }},")
    lua = "\n".join([
        f"-- {mod_id}: game houses this mod demolished (World Editor). Generated, do not edit.",
        "-- The game merges the rooms of every map's .lotheader for a cell, so the vanilla rooms of a demolished",
        "-- house would still cover its empty lot. They are taken out of the room index before squares load.",
        "",
        "local DEMOLISHED = {",
        *rows,
        "}",
        "",
        "local function removeDemolished()",
        "    local mg = getWorld():getMetaGrid()",
        "    for _, d in ipairs(DEMOLISHED) do",
        "        local cell = mg:getCellData(d.cell[1], d.cell[2])",
        "        local n = 0",
        "        for _, p in ipairs(d.probes) do",
        "            -- each map layer that has the cell adds every building's rooms once more (consolidateBuildings),",
        "            -- and removeRooms takes one copy: repeat until the point has no room of that building",
        "            for _ = 1, 16 do",
        "                local r = cell and mg:getRoomAt(p[1], p[2], p[3])",
        "                local b = r and r:getBuilding()",
        "                if not b then break end",
        "                local function is(x) return b:getX() == x[1] and b:getY() == x[2] and b:getW() == x[3] and b:getH() == x[4] end",
        "                if is(d.box) or is(d.box2) then",
        "                    cell:removeRooms(b:getRooms())",
        "                    cell:removeRooms(b:getEmptyOutside())",
        "                    n = n + 1",
        "                else",
        "                    print('[" + mod_id + "] room at ' .. p[1] .. ',' .. p[2] .. ' belongs to another building ('",
        "                        .. b:getX() .. ',' .. b:getY() .. ' ' .. b:getW() .. 'x' .. b:getH() .. '), kept')",
        "                    break",
        "                end",
        "            end",
        "        end",
        "        print('[" + mod_id + "] demolished house at ' .. d.box[1] .. ',' .. d.box[2] .. ': room copies taken out ' .. n)",
        "    end",
        "end",
        "",
        "Events.OnLoadMapZones.Add(removeDemolished)",
        "",
    ])
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup_files([path])
    path.write_text(lua, encoding="utf-8")
    return str(path)


def demolish_plan(x: int, y: int, margin: int = 2, map_folder: str = "Muldraugh, KY",
                  mod_id: str | None = None) -> dict:
    """Check taking the game house on square x,y off the map, without writing."""
    problems, warnings = [], []
    p = placement.open_project(mod_id) if mod_id and (MODS_DIR / mod_id / placement.PROJECT_FILE).exists() else {}
    for i, m in enumerate(p.get("moved", [])):
        mx, my, mw, mh = m["bbox"]
        if mx <= x < mx + mw and my <= y < my + mh:
            raise ValueError(f"Це перенесений будинок №{i + 1}: приберіть перенесення, а не зносьте")
    b = placement.building_at(x, y, map_folder)
    if not b:
        raise ValueError(f"На {x},{y} немає будинку гри")
    bx, by, bw, bh = b["bbox"]
    cx, cy = b["cell"]
    for d in p.get("demolished", []):
        if d["building"] == b["building"] and d["cell"] == b["cell"]:
            problems.append("Цей будинок уже знесено в проєкті")
    if bx - margin < cx * C or by - margin < cy * C or bx + bw + margin > (cx + 1) * C or by + bh + margin > (cy + 1) * C:
        problems.append("Будинок разом із двором стоїть на межі двох клітинок карти (cell): такий поки не зношу")
    hdr, _ = placement._cell(cx, cy, map_folder)
    near = set()
    for bi, rooms in enumerate(hdr.buildings):
        if bi == b["building"]:
            continue
        for ri in rooms:
            r = hdr.rooms[ri]
            for (a, c, w, h) in r.rects:
                if (cx * C + a < bx + bw + margin + 1 and cx * C + a + w > bx - margin - 1
                        and cy * C + c < by + bh + margin + 1 and cy * C + c + h > by - margin - 1):
                    near.add(bi)
    if near:
        warnings.append(f"Поруч інша будівля ({len(near)}): її та клітинку навколо неї не чіпаю, "
                        f"тож між ними може лишитись шматок двору")
    for q in p.get("placements", []):
        if bx - margin <= q["x"] < bx + bw + margin and by - margin <= q["y"] < by + bh + margin:
            warnings.append(f"Тут стоять сходи підвалу проєкту ({q['basement']}): вони опиняться на порожній ділянці")
    if b.get("basement"):
        warnings.append("У будинку є підвал: його теж не стане")
    warnings.append("На карті гри (М) контур будинку зникне зблизька; на дрібному масштабі лишиться стара картинка гри")
    return {"status": "block" if problems else "warn", "problems": problems, "warnings": warnings,
            "building": {k: b[k] for k in ("type", "levels", "floors", "rooms", "bbox", "cell", "building")},
            "area": [bx - margin, by - margin, bw + 2 * margin, bh + 2 * margin]}


def demolish_house(mod_id: str, x: int, y: int, margin: int = 2, map_folder: str = "Muldraugh, KY",
                   title: str | None = None, near: bool = False) -> dict:
    """Take the game house on x,y off the map: recorded in the project ("demolished") and its cell built
    again. Combined with copy_house this is a real move: copy first, then demolish the old one."""
    pl = demolish_plan(x, y, margin, map_folder, mod_id)
    if pl["status"] == "block":
        return {**pl, "copied": False}
    p = placement.open_project(mod_id)
    b = pl["building"]
    rec = {"at": [x, y], "margin": margin, "bbox": b["bbox"], "cell": b["cell"], "building": b["building"],
           "type": b["type"], "floors": b["floors"],
           "rooms": sum(v for k, v in b["rooms"].items() if k != "emptyoutside")}
    if near:
        rec["near"] = True
    p.setdefault("demolished", []).append(rec)
    p.pop("mtime", None)
    placement.save_draft(p)
    try:
        r = rebuild_cell(mod_id, *b["cell"], map_folder=map_folder, title=title)
    except Exception:
        p["demolished"].remove(rec)
        placement.save_draft(p)
        rebuild_cell(mod_id, *b["cell"], map_folder=map_folder)
        raise
    if not r["copied"]:
        p["demolished"].remove(rec)
        placement.save_draft(p)
    return {**pl, **r, "rooms": rec["rooms"], "index": len(p["demolished"]) - 1, "map_dir": str(map_dir(mod_id)),
            "world": f"{mod_id};Muldraugh, KY"}


def restore_house(mod_id: str, index: int, map_folder: str = "Muldraugh, KY") -> dict:
    """Bring a demolished house back: drop the record and build its cell again."""
    p = placement.open_project(mod_id)
    gone = p.get("demolished", [])
    if not 0 <= index < len(gone):
        raise ValueError(f"У проєкті немає знесеного будинку №{index + 1}")
    rec = gone.pop(index)
    p.pop("mtime", None)
    placement.save_draft(p)
    return {"restored": rec, **rebuild_cell(mod_id, *rec["cell"], map_folder=map_folder)}


def drawn(p: dict) -> dict[tuple[int, int], list]:
    """Cells with density, room names, painted ground, lines or objects of the project, and what is there."""
    return {c: list(v) for c, v in _drawn(_drawing(p))[0].items()}


def _drawing(p: dict) -> str:
    return json.dumps({k: p[k] for k in ("map", "new_map", "density", "room_names", "ground", "lines", "decor", "own_tiles") if p.get(k)}, sort_keys=True)


@lru_cache(maxsize=4)
def _drawn(text: str) -> tuple[dict, set, set]:
    """(cells and what is in them, those with painted ground, those with anything on their squares)"""
    p = json.loads(text)
    land, laid = ground.cells(roads.merged(p)), {}
    for part in (land, roads.cells(p), decor.cells(p)):
        for c, rs in part.items():
            laid.setdefault(c, []).extend(rs)
    out: dict = {}
    for part in (newmap.cells(p), cellrules.cells(p), laid):
        for c, rs in part.items():
            out.setdefault(c, []).extend(rs)
    return out, set(land), set(laid)


def change_rules(mod_id: str, change, map_folder: str = "Muldraugh, KY") -> dict:
    """Let `change(project)` edit the project's density, room names, ground or objects and build the cells it touched again.
    A failure puts the project back."""
    p = placement.open_project(mod_id)
    p.pop("mtime", None)
    before, was = copy.deepcopy(p), _content(p)
    out = change(p)
    cellrules._tidy(p)
    ground.tidy(p)
    roads.tidy(p)
    decor.tidy(p)
    if p.get("districts"):
        district.tidy(p)
    link.tidy(p)
    now = _content(p)
    cells = {c for c in set(was) | set(now) if was.get(c) != now.get(c)}
    placement.save_draft(p)
    base = bigmap.folder(p)
    same = (before.get("new_map") or {}).get("city") == (p.get("new_map") or {}).get("city")
    whole = bool(base and (bigmap.waits(base) or same and bigmap.lost(base)))
    try:
        if whole:  # new, or stopped on the way: all of it goes into the mod
            bigmap.finish(base, jobs.tell)
            cells |= set(newmap.own_cells(p))
        built = rebuild_cells(mod_id, sorted(cells), map_folder)
        if base:
            bigmap.joined(base)
    except Exception:
        if whole:
            raise  # the parts that are ready stay: editor_api.place_continue goes on, "undo" brings the old map back
        placement.save_draft(before)
        with jobs.quiet():  # "stop" must not stop the way back
            rebuild_cells(mod_id, sorted(cells), map_folder)
        raise
    return {"changed": out, "cells": [b["cell"] for b in built], "rooms_renamed": sum(b.get("rooms_renamed", 0) for b in built)}


def _content(p: dict) -> dict:
    """drawn() with the houses put into each cell."""
    out = drawn(p)
    for m in p.get("moved", []):
        for c in cells_of(m):
            out.setdefault(c, []).append(m)
    return out


def _cell_files(out, dcx: int, dcy: int) -> list:
    """Every file of one cell in the mod's map folder: binaries, .source files and the tool's side files."""
    stems = (f"{dcx}_{dcy}.", f"world_{dcx}_{dcy}.", f"chunkdata_{dcx}_{dcy}.")  # .override.png too
    return [f for f in out.iterdir() if f.is_file() and f.name.startswith(stems)]


def _shells(out: Path, p: dict, map_folder: str) -> None:
    """Give the map folder the neighbour cells without which the game would not take its rooms and density, or would
    lose rooms of its own map (lotbin.OLD). They are the game's cells without squares; those not needed go."""
    own = {c for k in ("moved", "demolished") for r in p.get(k, []) for c in cells_of(r)}
    own |= {tuple(c) for a in p.get("cleared", []) for c in a["cells"]} | set(drawn(p))
    world, mine = basecell.world(p, map_folder), newmap.own_cells(p)
    game = GAME_MAPS / map_folder
    # a new map is the folder's to its last square: without this the zombies of its east and south edge would not count
    edge = {(x * lotbin.CELL + i) // lotbin.OLD * 1000 + (y * lotbin.CELL + j) // lotbin.OLD for x, y in mine for i in (0, 255) for j in (0, 255)}
    need = {c for c in lotbin.complete(own, cellrules.old_cells(p, world) | {divmod(v, 1000) for v in edge}) - own
            if mine or basecell.in_game(world, *c)}
    for f in out.glob("*.lotheader"):
        c = tuple(int(v) for v in f.stem.split("_"))
        if c not in own and c not in need and lotbin.is_shell(out, *c):
            for g in _cell_files(out, *c):
                g.unlink()
    for c in need:
        if not (out / f"{c[0]}_{c[1]}.lotheader").exists():
            lotbin.save_shell(out, *c, lotbin.parse_header((game / f"{c[0]}_{c[1]}.lotheader").read_bytes())
                              if basecell.in_game(world, *c) else basecell.blank_header())


def _side_files(mod_id: str, out: Path, p: dict, map_folder: str) -> str | None:
    """What goes with the cells: the room index fix, the in-game map, the biome maps, the game's basements."""
    lua = write_demolish_lua(mod_id, map_folder)
    if p.get("new_map"):
        crowd.write(p, out)
    atlas.update(out, p, map_folder)
    newmap.write(out, p)
    biome.update(out, p, map_folder)
    gamebasements.update(mod_id, out, p, map_folder)
    replaced.write(mod_id, out, p, map_folder)
    doubles.write(mod_id, out, p, map_folder)
    return lua


def rebuild_cells(mod_id: str, cells: list, map_folder: str = "Muldraugh, KY") -> list[dict]:
    """Several cells; what goes with all of them is written once, at the end."""
    todo = {tuple(c) for c in cells}
    lots = {(*m["src"], m.get("margin", 6)) for m in placement.open_project(mod_id).get("moved", []) if m.get("lot") and not m.get("source") and tuple(m["cell"]) in todo}
    for x, y, margin in sorted(lots, key=lambda q: (q[0] // C, q[1] // C)):  # the houses of one cell of the game together: it is read once
        _cut(x, y, margin, map_folder)
    p = placement.open_project(mod_id)
    if (p.get("new_map") or {}).get("city"):  # cells of a big map nobody changed: files of its base
        own, rules = newmap.own_cells(p), set(cellrules.cells(p)) | _drawn(_drawing(p))[2]
        rules |= {c for k in ("moved", "demolished") for r in p.get(k, []) for c in cells_of(r)} | {tuple(c) for a in p.get("cleared", []) for c in a["cells"]}
        base = bigmap.folder(p)
        plain = [tuple(c) for c in cells if tuple(c) in own and tuple(c) not in rules and (base / f"{c[0]}_{c[1]}.lotheader").exists()]
        off = {tuple(c) for c in cells if tuple(c) not in own and tuple(c) not in rules}
        if len(off) > 16:  # the map went to another place: its old files are copies of the old base
            cells, out = [c for c in cells if tuple(c) not in off], check_writable(map_dir(mod_id))
            for x, y in off:
                for f in (f"{x}_{y}.lotheader", f"world_{x}_{y}.lotpack", f"chunkdata_{x}_{y}.bin"):
                    (out / f).unlink(missing_ok=True)
        if plain:
            out = check_writable(map_dir(mod_id))
            out.mkdir(parents=True, exist_ok=True)
            old = [f for c in plain for f in _cell_files(out, *c)] if len(plain) < 64 else []
            backup_files(old, new_stamp()) if old else None
            for f in old:
                f.unlink()
            bigmap.copy_cells(p, out, plain, jobs.tell)
            rest = [c for c in cells if tuple(c) not in set(plain)]
            done = [{"cell": list(c), "moves": 0, "demolished": 0, "copied": True, "backup": ""} for c in plain]
            if not rest:
                jobs.tell("side")
                _shells(out, p, map_folder)
                _side_files(mod_id, out, p, map_folder)
                return done
            return done + [rebuild_cell(mod_id, *c, map_folder=map_folder, last=i == len(rest) - 1) for i, c in enumerate(rest)]
    return [rebuild_cell(mod_id, *c, map_folder=map_folder, last=i == len(cells) - 1) for i, c in enumerate(cells)]


def compose(p: dict, dcx: int, dcy: int, map_folder: str = "Muldraugh, KY", whole: dict | None = None) -> tuple:
    """A cell with all the project puts into it, in memory: (header, squares, what was done).
    whole = the project the lines and the ground are taken from, when p has only the houses of this cell."""
    whole = whole or p
    here = [dcx, dcy]
    gone, areas = [d for d in p.get("demolished", []) if d["cell"] == here], [a for a in p.get("cleared", []) if here in a["cells"]]
    world = basecell.world(whole, map_folder)
    dhdr, dpack = lotbin.load(basecell.folder(world, dcx, dcy), dcx, dcy)
    if whole.get("new_map"):  # a town of many cells, each saved over this one
        lotbin.note_flags(basecell.folder(world, dcx, dcy), dcx, dcy, dhdr, dpack)
    if (whole.get("new_map") or {}).get("city") and (dcx, dcy) in newmap.own_cells(whole):
        dhdr.density_text = lotsrc.density_text(bytes(1024))  # crowd.write counts the zombies at the end
    did = {"dem": _demolish(dhdr, dpack, dcx, dcy, gone, map_folder) if gone else {"squares": 0}, "cut": _clear(dpack, dcx, dcy, areas) if areas else {"removed": 0},
           "done": [_apply(dhdr, dpack, dcx, dcy, m, map_folder, p.get("mod_id")) for m in p.get("moved", []) if (dcx, dcy) in cells_of(m)]}
    link.fill(dpack, whole, dcx, dcy, world)
    did["land"] = ground.apply(dhdr, dpack, roads.merged(whole), dcx, dcy, world) if (dcx, dcy) in _drawn(_drawing(whole))[1] else {"squares": 0}
    roads.apply(dhdr, dpack, whole, dcx, dcy, world)
    did["things"] = decor.apply(dpack, whole, dcx, dcy)
    dhdr.min_level, dhdr.max_level = min(dhdr.min_level, dpack.min_level), max(dhdr.max_level, dpack.max_level)
    did["named"] = cellrules.apply(dhdr, whole, dcx, dcy, world)
    return dhdr, dpack, did


def rebuild_cell(mod_id: str, dcx: int, dcy: int, map_folder: str = "Muldraugh, KY", title: str | None = None, last: bool = True) -> dict:
    """Build the mod's cell dcx,dcy again: the vanilla cell, minus the houses the project demolished there,
    minus the plants of its cleared areas, plus every house it moved into it.
    The old files are backed up first (backup.backup_dir: temp\\worlded-backups for a mod). No moves left: the cell
    files are only put away."""
    p = placement.open_project(mod_id)
    from . import owntiles
    owntiles.use(p)  # the walls and floors of other mods count for the paths of zombies too
    moves = [m for m in p.get("moved", []) if (dcx, dcy) in cells_of(m)]
    gone = [d for d in p.get("demolished", []) if d["cell"] == [dcx, dcy]]
    areas = [a for a in p.get("cleared", []) if [dcx, dcy] in a["cells"]]
    out = check_writable(map_dir(mod_id))
    out.mkdir(parents=True, exist_ok=True)
    stamp = new_stamp()
    old = _cell_files(out, dcx, dcy)
    if old:
        backup_files(old, stamp)
        for f in old:
            f.unlink()
    found, painted, drawn_on = _drawn(_drawing(p))
    rules, laid = (dcx, dcy) in found, (dcx, dcy) in drawn_on
    if not moves and not gone and not areas and not rules:
        if not last:
            return {"cell": [dcx, dcy], "moves": 0, "demolished": 0, "copied": True, "backup": stamp}
        _shells(out, p, map_folder)
        if not any(out.glob("*.lotheader")):
            info = out / "map.info"
            if info.exists():
                backup_files([info], stamp)
                info.unlink()
        _side_files(mod_id, out, p, map_folder)
        return {"cell": [dcx, dcy], "moves": 0, "demolished": 0, "copied": True, "backup": stamp}
    world = basecell.world(p, map_folder)
    game, new = basecell.folder(world, dcx, dcy), (dcx, dcy) in newmap.own_cells(p)
    if game is None:
        raise ValueError(f"Клітинки карти {dcx},{dcy} немає в грі")
    dhdr, dpack, did = compose(p, dcx, dcy, map_folder)
    dem, cut, done, land, things, named = (did[k] for k in ("dem", "cut", "done", "land", "things", "named"))
    if new or moves or gone or areas or laid:
        imp = lotbin.save(out, dcx, dcy, dhdr, dpack, base=game)
    else:
        imp = lotbin.save_shell(out, dcx, dcy, dhdr)
    info = out / "map.info"
    if last:
        _shells(out, p, map_folder)
    if not info.exists():
        info.write_text(f"title={title or p.get('name') or mod_id}\nlots=Muldraugh, KY\n"
                        f"description=Houses moved by World Editor\nfixed2x=true\n", encoding="utf-8")
    lua = _side_files(mod_id, out, p, map_folder) if last else None
    return {"lua": lua, "cell": [dcx, dcy], "moves": len(moves), "demolished": len(gone), "copied": bool(imp.get("ok", False)),
            "backup": stamp, "squares": sum(d["squares"] for d in done), "trees_cut": sum(d["trees_cut"] for d in done),
            "squares_cleared": dem["squares"], "areas": len(areas), "plants_removed": cut["removed"], "painted": land["squares"], "things": things, **named,
            "import": imp}


# ------------------------------------------------------------------ clearing an area (trees, bushes)

CLEAR_KINDS = {
    # what each mode takes off the squares; the floor (grass, dirt, road) and grass overlays stay
    "trees": ("vegetation_trees", "e_"),
    "all": ("vegetation_trees", "e_", "vegetation_foliage", "f_bushes", "vegetation_groundcover", "d_plants"),
}
CLEAR_MAX = 512


def _clear(pack: lotsrc.Pack, cx: int, cy: int, areas: list[dict]) -> dict:
    """Take trees (and in mode "all" bushes and undergrowth) off ground-level squares without a room inside the
    areas, in memory. Squares of buildings (a room) are not touched."""
    removed = 0
    for a in areas:
        kinds = CLEAR_KINDS[a.get("what", "all")]
        x, y, w, h = a["rect"]
        for X in range(max(x, cx * C), min(x + w, (cx + 1) * C)):
            for Y in range(max(y, cy * C), min(y + h, (cy + 1) * C)):
                lx, ly = X - cx * C, Y - cy * C
                e = _get(pack, lx, ly, 0)
                if not e or e[0] >= 0:
                    continue
                keep = [t for t in e[1] if not t.startswith(kinds)]
                if len(keep) != len(e[1]):
                    removed += len(e[1]) - len(keep)
                    _set(pack, lx, ly, 0, (e[0], keep))
    return {"removed": removed}


def _rect_cells(x: int, y: int, w: int, h: int) -> list[list[int]]:
    return [[cx, cy] for cx in range(x // C, (x + w - 1) // C + 1) for cy in range(y // C, (y + h - 1) // C + 1)]


def clear_plan(x: int, y: int, w: int, h: int, what: str = "all", map_folder: str = "Muldraugh, KY",
               mod_id: str | None = None) -> dict:
    """What clearing the area x,y,w,h would take off (counts per kind), without writing."""
    if what not in CLEAR_KINDS:
        raise ValueError(f"what: {' | '.join(CLEAR_KINDS)}")
    x, y, w, h = int(x), int(y), int(w), int(h)
    if w < 1 or h < 1:
        raise ValueError("Порожня ділянка")
    problems, warnings = [], []
    if w > CLEAR_MAX or h > CLEAR_MAX:
        problems.append(f"Завелика ділянка: найбільше {CLEAR_MAX}×{CLEAR_MAX} клітинок")
    cells = _rect_cells(x, y, w, h)
    counts = {"trees": 0, "bushes": 0, "undergrowth": 0}
    rooms = 0
    if not problems:
        for cx, cy in cells:
            d = placement._cell(cx, cy, map_folder, mod_id)
            if not d:
                problems.append(f"Клітинки карти {cx},{cy} немає в грі")
                continue
            _, pack = d
            for X in range(max(x, cx * C), min(x + w, (cx + 1) * C)):
                for Y in range(max(y, cy * C), min(y + h, (cy + 1) * C)):
                    e = _get(pack, X - cx * C, Y - cy * C, 0)
                    if not e:
                        continue
                    if e[0] >= 0:
                        rooms += 1
                        continue
                    for t in e[1]:
                        if t.startswith(("vegetation_trees", "e_")):
                            counts["trees"] += 1
                        elif t.startswith(("vegetation_foliage", "f_bushes")):
                            counts["bushes"] += 1
                        elif t.startswith(("vegetation_groundcover", "d_plants")):
                            counts["undergrowth"] += 1
    if len(cells) > 1:
        warnings.append(f"Ділянка зачіпає {len(cells)} клітинки карти: мод замінить кожну своєю копією (більший мод)")
    if rooms:
        warnings.append(f"У ділянці є будівлі ({rooms} клітинок з кімнатами): їх не чіпаю")
    gone = counts["trees"] + (counts["bushes"] + counts["undergrowth"] if what == "all" else 0)
    if not problems and not gone:
        problems.append("Тут нема чого вирубувати")
    warnings.append("Гра може згодом вирощувати траву й кущі на вільній землі (ерозія), як і всюди")
    return {"status": "block" if problems else "ok", "problems": problems, "warnings": warnings,
            "rect": [x, y, w, h], "cells": cells, "what": what, "counts": counts, "to_remove": gone}


def clear_area(mod_id: str, x: int, y: int, w: int, h: int, what: str = "all", map_folder: str = "Muldraugh, KY",
               title: str | None = None) -> dict:
    """Clear the area of trees (what="trees") or of trees, bushes and undergrowth (what="all"): recorded in the
    project ("cleared") and every map cell it touches built again."""
    pl = clear_plan(x, y, w, h, what, map_folder, mod_id)
    if pl["status"] == "block":
        return {**pl, "copied": False}
    p = placement.open_project(mod_id)
    rec = {"rect": pl["rect"], "what": what, "cells": pl["cells"], "counts": pl["counts"]}
    p.setdefault("cleared", []).append(rec)
    p.pop("mtime", None)
    placement.save_draft(p)
    built = []
    try:
        for c in rec["cells"]:
            built.append(rebuild_cell(mod_id, *c, map_folder=map_folder, title=title))
    except Exception:
        p["cleared"].remove(rec)
        placement.save_draft(p)
        for c in rec["cells"]:
            rebuild_cell(mod_id, *c, map_folder=map_folder)
        raise
    ok = all(b["copied"] for b in built)
    if not ok:
        p["cleared"].remove(rec)
        placement.save_draft(p)
        for c in rec["cells"]:
            rebuild_cell(mod_id, *c, map_folder=map_folder)
    return {**pl, "copied": ok, "removed": pl["to_remove"], "cell_plants_removed": sum(b.get("plants_removed", 0) for b in built),
            "index": len(p.get("cleared", [])) - 1, "map_dir": str(map_dir(mod_id)), "world": f"{mod_id};Muldraugh, KY"}


def unclear_area(mod_id: str, index: int, map_folder: str = "Muldraugh, KY") -> dict:
    """Give a cleared area its plants back: drop the record and build its cells again."""
    p = placement.open_project(mod_id)
    areas = p.get("cleared", [])
    if not 0 <= index < len(areas):
        raise ValueError(f"У проєкті немає вирубаної ділянки №{index + 1}")
    rec = areas.pop(index)
    p.pop("mtime", None)
    placement.save_draft(p)
    built = [rebuild_cell(mod_id, *c, map_folder=map_folder) for c in rec["cells"]]
    return {"restored": rec, "cells": [b["cell"] for b in built], "copied": all(b["copied"] for b in built)}


def copy_house(mod_id: str, src_x: int, src_y: int, dst_x: int, dst_y: int, margin: int = 6, clear: int = 3,
               map_folder: str = "Muldraugh, KY", title: str | None = None, source: dict | None = None) -> dict:
    """Move (copy) the game house on src_x,src_y so its north-west corner lands on dst_x,dst_y. The move is
    recorded in the project (worlded-project.json, "moved") and the cell is built again from all its moves.
    source {"import": slug, "key": key}: put a building of an opened mod instead (src_x, src_y are ignored)."""
    if source and source.get("plan"):
        margin, clear = 1, 2
    pl = plan(src_x, src_y, dst_x, dst_y, margin, clear, map_folder, mod_id, source)
    if pl["status"] == "block":
        return {**pl, "copied": False}
    p = placement.open_project(mod_id)
    b = pl["building"]
    if source and source.get("plan"):
        from . import planstore
        src_x, src_y = dst_x, dst_y
        source = planstore.source(planstore.record(p, source["plan"]))
    elif source:
        from . import modimport
        c = modimport.catalog(source["import"])
        src_x, src_y = b["bbox"][0], b["bbox"][1]
        source = {"import": source["import"], "key": source["key"], "mod": c["name"], "mod_id": c.get("id"),
                  "from": c["source"]}
    rec = {"src": [src_x, src_y], "to": [dst_x, dst_y], "margin": margin, "clear": clear,
           "bbox": [dst_x, dst_y, b["bbox"][2], b["bbox"][3]], "cell": pl["dest_cell"],
           "type": b["type"], "floors": b["floors"],
           "rooms": sum(v for k, v in b["rooms"].items() if k != "emptyoutside")}
    if source:
        rec["source"] = source
        if "import" in source:
            found, _ = modimport.homes(source["import"], modimport.foreign(modimport.extract(source["import"], source["key"], margin)))
            if found:  # the yard may have some as well; what nobody here has is left out
                rec["tile_mods"] = found
                p["tile_mods"] = {**p.get("tile_mods", {}), **found}
    if b.get("deep") and _under(b, dst_x, dst_y) != rec["bbox"]:
        rec["deep"] = _under(b, dst_x, dst_y)
    p.setdefault("moved", []).append(rec)
    p.pop("mtime", None)
    placement.save_draft(p)
    try:
        r = rebuild_cell(mod_id, *pl["dest_cell"], map_folder=map_folder, title=title)
    except Exception:
        p["moved"].remove(rec)
        placement.save_draft(p)
        rebuild_cell(mod_id, *pl["dest_cell"], map_folder=map_folder)
        raise
    if not r["copied"]:
        p["moved"].remove(rec)
        placement.save_draft(p)
    return {**pl, **r, "rooms": rec["rooms"], "index": len(p["moved"]) - 1, "map_dir": str(map_dir(mod_id)),
            "world": f"{mod_id};Muldraugh, KY"}


def remove_move(mod_id: str, index: int, map_folder: str = "Muldraugh, KY") -> dict:
    """Take a moved house out of the project and build its cell again without it."""
    p = placement.open_project(mod_id)
    moved = p.get("moved", [])
    if not 0 <= index < len(moved):
        raise ValueError(f"У проєкті немає перенесеного будинку №{index + 1}")
    if moved[index].get("lot"):
        return {"removed": moved[index], **change_rules(mod_id, lambda q: district.drop(q, index), map_folder)}
    rec = moved.pop(index)
    p.pop("mtime", None)
    placement.save_draft(p)
    return {"removed": rec, **rebuild_cell(mod_id, *rec["cell"], map_folder=map_folder)}
