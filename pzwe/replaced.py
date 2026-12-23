"""A map of one's own in the place of a town of the game (new_map with "over").

The game itself takes the cells of the mod's map and drops the zones of its own map there (metazoneHandler.lua). What it keeps is
taken out here: the rooms of the old houses, which would lie over the new streets (every .lotheader of a cell goes into the room
index), and the places where a new player appears in the old town. The basements of those cells are left out by gamebasements.py."""
from __future__ import annotations

from pathlib import Path

from . import basecell, newmap

FILE = "ReplacedTown.lua"
C = 256


def cells(p: dict) -> list[tuple[int, int]]:
    """The cells of the game's map that the new map covers."""
    m = p.get("new_map")
    return sorted(newmap.own_cells(p) & newmap._game_cells()) if m and not m.get("alone") else []


def _rooms(cx: int, cy: int, map_folder: str) -> str:
    from . import lotbin
    h = lotbin.parse_header((basecell.game_dir(map_folder) / f"{cx}_{cy}.lotheader").read_bytes())
    out = set()
    for r in h.rooms:
        if r.rects:
            x, y = min(q[0] for q in r.rects), min(q[1] for q in r.rects)
            out.add(f"{x},{y},{r.level},{max(q[0] + q[2] for q in r.rects)},{max(q[1] + q[3] for q in r.rects)}")
    return " ".join(sorted(out))


def lua(p: dict, map_folder: str = basecell.MAP) -> str:
    x, y, w, h = (v * C for v in p["new_map"]["cells"])
    rows = [f'    {{ {cx}, {cy}, "{t}" }},' for cx, cy in cells(p) if (t := _rooms(cx, cy, map_folder))]
    return "\n".join([
        f"-- {p['mod_id']}: the map of this mod stands in the place of a part of the game's map (World Editor). Generated, do not edit.",
        "-- Rooms of the game's houses in these cells: x, y, level, x2, y2 inside the cell.",
        "local CELLS = {", *rows, "}", f"local X1, Y1, X2, Y2 = {x}, {y}, {x + w}, {y + h}", "",
        "Events.OnLoadMapZones.Add(function()",
        "    local grid, n = getWorld():getMetaGrid(), 0",
        "    for _, c in ipairs(CELLS) do",
        "        local cell, old = grid:getCellData(c[1], c[2]), {}",
        "        for q in string.gmatch(c[3], '%S+') do old[q] = true end",
        "        local x, y = c[1] * 256, c[2] * 256",
        "        for _ = 1, 16 do  -- every map layer adds its copy of a room, one call takes one copy",
        "            if not cell then break end",
        "            local all, gone = ArrayList.new(), ArrayList.new()",
        "            cell:getRoomsIntersecting(x, y, 256, 256, true, all)",
        "            for i = 0, all:size() - 1 do",
        "                local r = all:get(i)",
        "                if old[string.format('%d,%d,%d,%d,%d', r:getX() - x, r:getY() - y, r:getZ(), r:getX2() - x, r:getY2() - y)] then gone:add(r) end",
        "            end",
        "            if gone:size() == 0 then break end",
        "            cell:removeRooms(gone)",
        "            n = n + gone:size()",
        "        end",
        "    end",
        f"    print('[{p['mod_id']}] rooms of the replaced town taken out: ' .. n)",
        "end)", "",
        "Events.OnSpawnRegionsLoaded.Add(function(regions)",
        "    for i = #regions, 1, -1 do",
        "        local left, cut = 0, false",
        "        for job, list in pairs(regions[i].points or {}) do",
        "            for k = #list, 1, -1 do",
        "                local q = list[k]",
        "                local x, y = (q.worldX or 0) * 300 + q.posX, (q.worldY or 0) * 300 + q.posY",
        f"                if x >= X1 and x < X2 and y >= Y1 and y < Y2 and regions[i].name ~= {_name(p)} then",
        "                    table.remove(list, k)",
        "                    cut = true",
        "                end",
        "            end",
        "            left = left + #list",
        "            if #list == 0 and job ~= 'unemployed' then regions[i].points[job] = nil end",
        "        end",
        "        if cut and left == 0 then table.remove(regions, i) end",
        "    end",
        "end)", ""])


def _name(p: dict) -> str:
    from . import spawns
    from .extras import _lstr
    return _lstr(spawns.region_name(p))


def write(mod_id: str, folder: Path, p: dict, map_folder: str = basecell.MAP) -> None:
    f = Path(folder).parents[1] / "lua" / "shared" / mod_id / FILE
    if cells(p):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(lua(p, map_folder), encoding="utf-8", newline="\n")
    elif f.exists():
        f.unlink()  # generated in full


def towns(n: int = 1) -> list[dict]:
    """The towns of the game a map of n x n cells can take the place of: where it would lie, what would go with it."""
    from . import editor_api, worldvec
    all_, v, out = editor_api.towns(), worldvec.vec(), []
    for t in all_:
        x, y, w, h = _area(t["x"] // C, t["y"] // C)
        at = [max(0, min(newmap.ROOM - n, round(a + s / 2 - n / 2))) for a, s in ((x, w), (y, h))]
        box = [at[0] * C, at[1] * C, (at[0] + n) * C - 1, (at[1] + n) * C - 1]
        out.append({**t, "area": [x, y, w, h], "at": at, "whole": at[0] <= x and at[1] <= y and at[0] + n >= x + w and at[1] + n >= y + h,
                    "houses": len(v.in_box(*box, limit=100000)),
                    "others": [q["name"] for q in all_ if q["id"] != t["id"] and box[0] <= q["x"] <= box[2] and box[1] <= q["y"] <= box[3]]})
    return out


def _area(cx: int, cy: int, _cache: dict = {}) -> tuple[int, int, int, int]:  # noqa: B006
    """The cells of a town: those round its middle that are full of houses."""
    if (cx, cy) in _cache:
        return _cache[cx, cy]
    from . import worldvec
    v, seen, todo = worldvec.vec(), {(cx, cy)}, [(cx, cy)]
    while todo:
        a, b = todo.pop()
        for q in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
            if q not in seen and max(abs(q[0] - cx), abs(q[1] - cy)) < 8 \
                    and len(v.in_box(q[0] * C, q[1] * C, q[0] * C + C - 1, q[1] * C + C - 1)) >= 12:
                seen.add(q)
                todo.append(q)
    xs, ys = [q[0] for q in seen], [q[1] for q in seen]
    _cache[cx, cy] = min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    return _cache[cx, cy]
