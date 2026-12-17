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

from . import lotsrc, placement
from .backup import backup_files, new_stamp
from .config import check_writable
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
    if not (p.min_level <= z <= p.max_level):
        return None
    return p.chunks[lotsrc.chunk_index(lx // 8, ly // 8)].get(lotsrc._pos(z, lx % 8, ly % 8, p.min_level))


def _set(p: lotsrc.Pack, lx: int, ly: int, z: int, v) -> None:
    ch = p.chunks[lotsrc.chunk_index(lx // 8, ly // 8)]
    k = lotsrc._pos(z, lx % 8, ly % 8, p.min_level)
    if v is None:
        ch.pop(k, None)
    else:
        ch[k] = v


def _source_building(source: dict) -> dict:
    """The building of an opened mod (modimport catalog record) in the shape building_at gives."""
    from . import modimport
    b, _ = modimport.find(source["import"], source["key"])
    return {**b, "rooms": dict(b["rooms"])}


def plan(src_x: int, src_y: int, dst_x: int, dst_y: int, margin: int = 2, clear: int = 3,
         map_folder: str = "Muldraugh, KY", mod_id: str | None = None, source: dict | None = None) -> dict:
    """Check a copy without writing: the source building, the new place and what is in the way.
    With mod_id the new place is read from the mod's own map cell (houses moved there before count).
    source {"import": slug, "key": building key}: the building comes from an opened mod (modimport), not the game."""
    problems, warnings = [], []
    if source:
        b = _source_building(source)
        bx, by, bw, bh = b["bbox"]
        if b["missing_tilesets"]:
            problems.append("Будинок зроблено з тайлів самого мода, яких у грі немає: " + ", ".join(b["missing_tilesets"][:6])
                            + ". Такі будинки поки не переношу")
        if bw > 120 or bh > 120:
            problems.append("Завелика будівля (понад 120 клітинок)")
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


def _apply(dhdr: lotsrc.Header, dpack: lotsrc.Pack, dcx: int, dcy: int, mv: dict, map_folder: str) -> dict:
    """Write one moved house (a project record) into the loaded destination cell, in memory."""
    if mv.get("source"):
        return _apply_source(dhdr, dpack, dcx, dcy, mv)
    src_x, src_y = mv["src"]
    dst_x, dst_y = mv["to"]
    margin, clear = mv.get("margin", 6), mv.get("clear", 3)
    b = placement.building_at(src_x, src_y, map_folder)
    if not b:
        raise ValueError(f"На {src_x},{src_y} немає будівлі")
    scx, scy = b["cell"]
    shdr, spack = placement._cell(scx, scy, map_folder)
    bx, by, bw, bh = b["bbox"]
    sx, sy = dst_x - bx, dst_y - by
    rx, ry, rw, rh = bx - margin, by - margin, bw + 2 * margin, bh + 2 * margin

    rmap = {}
    for ri in shdr.buildings[b["building"]]:
        r = shdr.rooms[ri]
        nr = lotsrc.Room(r.name, r.level,
                         [(a + scx * C + sx - dcx * C, c + scy * C + sy - dcy * C, w, h) for (a, c, w, h) in r.rects],
                         [(t, a + scx * C + sx - dcx * C, c + scy * C + sy - dcy * C) for (t, a, c) in r.objects])
        rmap[ri] = len(dhdr.rooms)
        dhdr.rooms.append(nr)
    dhdr.buildings.append([rmap[ri] for ri in shdr.buildings[b["building"]]])

    zs = [z for z in range(spack.min_level, spack.max_level + 1)
          if any(_get(spack, X - scx * C, Y - scy * C, z) for X in range(rx, rx + rw) for Y in range(ry, ry + rh))]
    mn, mx = min([dpack.min_level] + zs), max([dpack.max_level] + zs)
    _relevel(dpack, mn, mx)
    dhdr.min_level, dhdr.max_level = mn, mx

    own = set(shdr.buildings[b["building"]])
    tiles_known = set(dhdr.tiles)
    squares = 0
    for z in range(spack.min_level, spack.max_level + 1):
        for X in range(rx, rx + rw):
            for Y in range(ry, ry + rh):
                e = _get(spack, X - scx * C, Y - scy * C, z)
                lx, ly = X + sx - dcx * C, Y + sy - dcy * C
                if e and e[1]:
                    room = rmap.get(e[0], -1) if e[0] in own else -1
                    _set(dpack, lx, ly, z, (room, list(e[1])))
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
    return {"squares": squares, "trees_cut": cut, "rooms": len(rmap)}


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
    for z in range(lo, hi + 1):
        for X in range(rx, rx + rw):
            for Y in range(ry, ry + rh):
                e = ext["squares"].get((X, Y, z))
                lx, ly = X + ox, Y + oy
                if e:
                    tiles = []
                    for t in e[1]:  # B41 tiles the game no longer has: old jumbo trees -> tree markers, others out
                        nt = modimport.b42_tile(t)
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
        boxes.append((b["bbox"], rec.get("margin", 2)))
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
    for (bx, by, bw, bh), margin in boxes:
        x1, y1 = bx - dcx * C - margin, by - dcy * C - margin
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
    warnings.append("На карті гри (М) контур будинку лишиться: карту гри знос не змінює")
    return {"status": "block" if problems else "warn", "problems": problems, "warnings": warnings,
            "building": {k: b[k] for k in ("type", "levels", "floors", "rooms", "bbox", "cell", "building")},
            "area": [bx - margin, by - margin, bw + 2 * margin, bh + 2 * margin]}


def demolish_house(mod_id: str, x: int, y: int, margin: int = 2, map_folder: str = "Muldraugh, KY",
                   title: str | None = None) -> dict:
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


def _cell_files(out, dcx: int, dcy: int) -> list:
    """Every file of one cell in the mod's map folder: binaries, .source files and the tool's side files."""
    stems = (f"{dcx}_{dcy}.", f"world_{dcx}_{dcy}.", f"chunkdata_{dcx}_{dcy}.")  # .override.png too
    return [f for f in out.iterdir() if f.is_file() and f.name.startswith(stems)]


def rebuild_cell(mod_id: str, dcx: int, dcy: int, map_folder: str = "Muldraugh, KY", title: str | None = None) -> dict:
    """Build the mod's cell dcx,dcy again: the vanilla cell, minus the houses the project demolished there,
    minus the plants of its cleared areas, plus every house it moved into it.
    The old files are backed up first (backup.backup_dir: temp\\worlded-backups for a mod). No moves left: the cell
    files are only put away."""
    p = placement.open_project(mod_id)
    moves = [m for m in p.get("moved", []) if m["cell"] == [dcx, dcy]]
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
    if not moves and not gone and not areas:
        if not any(out.glob("*.lotheader")):
            info = out / "map.info"
            if info.exists():
                backup_files([info], stamp)
                info.unlink()
        write_demolish_lua(mod_id, map_folder)
        return {"cell": [dcx, dcy], "moves": 0, "demolished": 0, "copied": True, "backup": stamp}
    lotsrc.copy_game_cells([f"{dcx}_{dcy}"], out, map_folder)
    dhdr = lotsrc.load_header(out, dcx, dcy)
    dpack = lotsrc.load_pack(out, dcx, dcy)
    dem = _demolish(dhdr, dpack, dcx, dcy, gone, map_folder) if gone else {"squares": 0}
    cut = _clear(dpack, dcx, dcy, areas) if areas else {"removed": 0}
    done = [_apply(dhdr, dpack, dcx, dcy, m, map_folder) for m in moves]
    names = lotsrc.names(dcx, dcy)
    (out / (names["header"] + ".source")).write_text(lotsrc.header_text(dhdr), encoding="utf-8")
    (out / (names["pack"] + ".source")).write_text(lotsrc.pack_text(dpack), encoding="utf-8")
    imp = lotsrc.import_sources(out, rebuild_navigation=True)
    info = out / "map.info"
    if not info.exists():
        info.write_text(f"title={title or p.get('name') or mod_id}\nlots=Muldraugh, KY\n"
                        f"description=Houses moved by World Editor\nfixed2x=true\n", encoding="utf-8")
    lua = write_demolish_lua(mod_id, map_folder)
    return {"lua": lua,"cell": [dcx, dcy], "moves": len(moves), "demolished": len(gone), "copied": bool(imp.get("ok", False)),
            "backup": stamp, "squares": sum(d["squares"] for d in done), "trees_cut": sum(d["trees_cut"] for d in done),
            "squares_cleared": dem["squares"], "areas": len(areas), "plants_removed": cut["removed"],
            "import": imp}


# ------------------------------------------------------------------ clearing an area (trees, bushes)

CLEAR_KINDS = {
    # what each mode takes off the squares; the floor (grass, dirt, road) and grass overlays stay
    "trees": ("vegetation_trees", "e_"),
    "all": ("vegetation_trees", "e_", "vegetation_foliage", "f_bushes", "vegetation_groundcover", "d_plants"),
}
CLEAR_MAX = 200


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
    pl = plan(src_x, src_y, dst_x, dst_y, margin, clear, map_folder, mod_id, source)
    if pl["status"] == "block":
        return {**pl, "copied": False}
    p = placement.open_project(mod_id)
    b = pl["building"]
    if source:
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
    rec = moved.pop(index)
    p.pop("mtime", None)
    placement.save_draft(p)
    return {"removed": rec, **rebuild_cell(mod_id, *rec["cell"], map_folder=map_folder)}
