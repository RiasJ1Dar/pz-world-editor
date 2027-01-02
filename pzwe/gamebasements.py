"""The game's own basements in the cells a mod's map takes over.

The game knows about 450 places under houses where a basement may appear: zones of the type "Basement" in the
objects.lua of its map. Each belongs to the map it was read from, and Basements.isCellFromThisMap drops it when the
cell comes from another map. So a mod that moves one house would also take the basements of every other house in that
cell. The mod therefore registers the places of its cells once more, under its own map, together with the sizes of
the basements and stairs that fit there (a map has only its own definitions).
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from . import basements
from .config import GAME_MAPS

FILE = "GameBasements.lua"
C = 256


@lru_cache(maxsize=4)
def places(map_folder: str = "Muldraugh, KY") -> tuple[dict, ...]:
    """The basement places of a game map: x, y, z, w, h, name, props {StairDirection, StairX, StairY, Access}."""
    f = GAME_MAPS / map_folder / "objects.lua"
    if not f.exists():
        return ()
    out = []
    for m in re.finditer(r'\{\s*name = "([^"]*)", type = "Basement", x = (-?\d+), y = (-?\d+), z = (-?\d+), '
                         r'width = (\d+), height = (\d+),\s*properties = \{(.*?)\}', f.read_text(encoding="utf-8"), re.S):
        props = {k: a if a is not None else int(b)
                 for k, a, b in ((q[1], q[2], q[3]) for q in re.finditer(r'(\w+) = (?:"([^"]*)"|(-?\d+))', m[7]))}
        out.append({"name": m[1], **dict(zip("xyzwh", map(int, m.groups()[1:6]))), "props": props})
    return tuple(out)


def _hit(q: dict, box) -> bool:
    x, y, w, h = box
    return q["x"] < x + w and x < q["x"] + q["w"] and q["y"] < y + h and y < q["y"] + q["h"]


def kept(p: dict, have: set[tuple[int, int]], map_folder: str = "Muldraugh, KY") -> list[dict]:
    """The game's places in the cells `have`, without those of demolished houses and those under a new house."""
    gone = [r.get("deep") or r["bbox"] for k in ("demolished", "moved") for r in p.get(k, []) if r.get("bbox")]
    from . import newmap
    have = have - newmap.own_cells(p)  # a map of its own has none of the game's houses
    return [q for q in places(map_folder) if (q["x"] // C, q["y"] // C) in have and not any(_hit(q, b) for b in gone)]


def _row(d: dict) -> str:
    return "{ " + ", ".join(f"{k}={basements._lua_str(v) if isinstance(v, str) else v}" for k, v in d.items()) + " }"


def _size(d: dict) -> dict:
    return {k: d[k] for k in ("width", "height", "stairx", "stairy", "stairDir")}


def lua(mod_id: str, map_id: str, rows: list[dict]) -> str:
    known = basements._parse_vanilla()
    fit = {n: _size(d) for n, d in known["basements"].items() if d["registered_by_game"] and any(
        (d["stairDir"] == "N") == (q["props"].get("StairDirection") == "N") and d["width"] <= q["w"] and d["height"] <= q["h"] for q in rows)}
    used = {q["props"].get("Access") for q in rows}
    stairs = {n: _size(d) for n, d in known["access"].items() if n in used}
    return "\n".join([
        f"-- {mod_id}: the game's own basements in the map cells of this mod (World Editor). Generated, do not edit.",
        "-- The game places a basement only in a cell of the map it was registered for.", "",
        f"local MAP = {basements._lua_str(map_id)}", "",
        "local definitions = {", *(f"    {n} = {_row(d)}," for n, d in sorted(fit.items())), "}", "",
        "local stairs = {", *(f"    {n} = {_row(d)}," for n, d in sorted(stairs.items())), "}", "",
        "local places = {",
        *(f"    {{ name={basements._lua_str(q['name'])}, x={q['x']}, y={q['y']}, z={q['z']}, w={q['w']}, h={q['h']}, "
          f"properties={_row(q['props'])} }}," for q in rows), "}", "",
        "Events.OnLoadMapZones.Add(function()",
        "    -- a world without this map: the game would look for basements it has not loaded and stop loading the world",
        "    if not getWorld():getMetaGrid():getLotDirectories():contains(MAP) then return end",
        "    local api = Basements.getAPIv1()",
        "    api:addBasementDefinitions(MAP, definitions)",
        "    api:addAccessDefinitions(MAP, stairs)",
        "    for _, v in ipairs(places) do",
        '        api:registerBasementSpawnLocation(MAP, v.name, "Basement", v.x, v.y, v.z, v.w, v.h, v.properties)',
        "    end", "end)", ""])


def update(mod_id: str, folder: Path, p: dict, map_folder: str = "Muldraugh, KY") -> int:
    """Write the file for the cells the mod's map folder has now; returns the number of places."""
    path = folder.parents[1] / "lua" / "shared" / mod_id / FILE
    have = {tuple(int(v) for v in f.stem.split("_")) for f in folder.glob("*.lotheader")}
    rows = kept(p, have, map_folder)
    if rows:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(lua(mod_id, folder.name, rows), encoding="utf-8", newline="\n")
    elif path.exists():
        path.unlink()  # generated in full, nothing to keep
    return len(rows)
