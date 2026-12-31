"""Houses of the game that stay in a changed cell are taken once, not twice.

The game reads the .lotheader of every map that has a cell. It leaves the houses of its own map out only in the old cells of
300 x 300 squares that are wholly the mod's (lotbin.old_cells_of); elsewhere both copies get into the room index. A square then finds
its room in the last copy and the building round it in the first one (IsoMetaChunk.getRoomAt, getAssociatedBuildingAt), and whoever
goes in sees the roof or nothing but black. Taking the old cells over would need up to 175 more cells in the big towns, each a
conflict with other map mods, so the first copies are taken out of the index instead."""
from __future__ import annotations

from pathlib import Path

from . import basecell, lotbin

FILE = "DoubledHouses.lua"
C = 256


def _houses(folder: Path, cx: int, cy: int) -> set[tuple]:
    h = lotbin.parse_header((folder / f"{cx}_{cy}.lotheader").read_bytes())
    out = set()
    for b in h.buildings:
        rects = [q for i in b for q in h.rooms[i].rects]
        if rects:
            out.add((cx * C + min(q[0] for q in rects), cy * C + min(q[1] for q in rects), len(b)))
    return out


def cells(out: Path, p: dict, map_folder: str = basecell.MAP) -> list[tuple[int, int]]:
    """The mod's cells where the game would take a house from the mod and from its own map."""
    if (p.get("new_map") or {}).get("alone"):
        return []  # a world of its own has no houses of the game; its folder can be thousands of files
    have = {tuple(int(v) for v in f.stem.split("_")) for f in Path(out).glob("*.lotheader")}
    own, world, game = lotbin.old_cells_of(have), basecell.world(p, map_folder), basecell.game_dir(map_folder)
    return [c for c in sorted(have) if basecell.in_game(world, *c)
            and any((x // lotbin.OLD, y // lotbin.OLD) not in own for x, y, _ in _houses(Path(out), *c) & _houses(game, *c))]


def lua(mod_id: str, cells_: list[tuple[int, int]]) -> str:
    # a house over the edge of its cell is written into the neighbour cell too, both copies (addRoomsToAdjacentCells)
    around = sorted({(x + i, y + j) for x, y in cells_ for i in (-1, 0, 1) for j in (-1, 0, 1)})
    return "\n".join([
        "-- Made by the world editor. The game takes the houses of some of these cells from this mod and from its own map.",
        "-- Two copies of a room confuse it (black rooms, roofs that stay): one is left.",
        "local CELLS = {" + ", ".join(f"{{{x}, {y}}}" for x, y in around) + "}", "",
        "Events.OnLoadMapZones.Add(function()",
        "    local grid, n = getWorld():getMetaGrid(), 0",
        "    for _, c in ipairs(CELLS) do",
        "        local cell = grid:getCellData(c[1], c[2])",
        "        for _ = 1, 16 do  -- a copy can be in the index several times, one call takes it out once",
        "            if not cell then break end",
        "            local all, gone, last = ArrayList.new(), ArrayList.new(), {}",
        "            cell:getRoomsIntersecting(c[1] * 256, c[2] * 256, 256, 256, true, all)",
        "            local keys = {}",
        "            for i = 0, all:size() - 1 do",
        "                local r = all:get(i)",
        "                keys[i] = string.format('%d,%d,%d,%d,%d', r:getX(), r:getY(), r:getZ(), r:getX2(), r:getY2())",
        "                last[keys[i]] = r:getBuilding()  -- the squares take their room from the last one",
        "            end",
        "            for i = 0, all:size() - 1 do",
        "                if all:get(i):getBuilding() ~= last[keys[i]] then gone:add(all:get(i)) end",
        "            end",
        "            if gone:size() == 0 then break end",
        "            cell:removeRooms(gone)",
        "            n = n + gone:size()",
        "        end",
        "    end",
        f"    print('[{mod_id}] second copies of rooms taken out: ' .. n)",
        "end)", ""])


def write(mod_id: str, out: Path, p: dict, map_folder: str = basecell.MAP) -> int:
    """Write the file for the cells the map folder has now; returns their number."""
    f, got = Path(out).parents[1] / "lua" / "shared" / mod_id / FILE, cells(out, p, map_folder)
    if got:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(lua(mod_id, got), encoding="utf-8", newline="\n")
    elif f.exists():
        f.unlink()  # generated in full
    return len(got)
