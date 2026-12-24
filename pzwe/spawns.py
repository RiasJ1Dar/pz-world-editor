"""Spawn points: where a new player can appear, in a house or outdoors, for everybody or for some professions only.

In the project: spawn_points [{x, y, z, room, professions?}] (room "" = outdoors).

How the game uses them (42.23, media/lua/shared/SpawnRegions.lua and zombie.iso.SpawnPoints): a region is
{name, points = {profession = {{posX, posY, posZ}, …}}}. After the regions are collected the game triggers
OnSpawnRegionsLoaded(regions) in the new-game menu and on a server (not on a client: a server sends its list), so the
mod adds its own region there: 42/media/lua/shared/<mod id>/WorldEdSpawns.lua. No map folder is needed, and a server's
own <name>_spawnregions.lua stays as it is.
  - A profession without a list gets the list of "unemployed", so that one must exist.
  - Profession keys are lower case: the game asks for CharacterProfession.getName(), a lower-cased id.
  - A server picks Rand.Next(1, count) and never gets to the last point of a list; the Lua repeats the last one there.
"""
from __future__ import annotations

import html
from pathlib import Path

from . import zones

LUA_NAME = "WorldEdSpawns.lua"
MAX_POINTS = 1000
SNAP = 6  # how far (squares) a point may be moved from an occupied square to a free one

PROFESSIONS = [  # (the game's key, Ukrainian as in the game, English)
    ("unemployed", "Власна професія", "Custom occupation"), ("burgerflipper", "Працівник фастфуду", "Burger flipper"),
    ("burglar", "Зломщик", "Burglar"), ("carpenter", "Тесляр", "Carpenter"), ("chef", "Кухар", "Chef"),
    ("constructionworker", "Будівельник", "Construction worker"), ("doctor", "Лікар", "Doctor"),
    ("electrician", "Електрик", "Electrician"), ("engineer", "Інженер", "Engineer"), ("farmer", "Фермер", "Farmer"),
    ("fireofficer", "Пожежник", "Fire officer"), ("fisherman", "Рибалка", "Angler"),
    ("fitnessinstructor", "Фітнес-інструктор", "Fitness instructor"), ("lumberjack", "Дроворуб", "Lumberjack"),
    ("mechanics", "Механік", "Mechanic"), ("metalworker", "Зварювальник", "Metalworker"),
    ("nurse", "Медпрацівник", "Nurse"), ("parkranger", "Рейнджер", "Park ranger"),
    ("policeofficer", "Офіцер поліції", "Police officer"), ("rancher", "Скотар", "Rancher"),
    ("repairman", "Майстер-самоук", "Repairman"), ("securityguard", "Охоронець", "Security guard"),
    ("smither", "Коваль", "Blacksmith"), ("tailor", "Кравець", "Tailor"), ("veteran", "Ветеран", "Veteran"),
]
_KEYS = {k for k, _, _ in PROFESSIONS}


def catalog() -> dict:
    return {"professions": [{"id": k, "uk": uk, "en": en} for k, uk, en in PROFESSIONS], "max": MAX_POINTS}


def has_any(p: dict) -> bool:
    return bool(p.get("spawn_points"))


def region_name(p: dict) -> str:
    return " ".join(str(p.get("name") or p.get("mod_id") or "World Editor").split())


def make(x, y, z=0, professions=None) -> dict:
    x, y, z = int(x), int(y), int(z)
    if not (0 <= x < zones.EDGE and 0 <= y < zones.EDGE):
        raise ValueError(f"координати поза картою: {x},{y},{z}")
    if not 0 <= z <= 31:
        raise ValueError("Точка появи може бути на землі або на поверсі будинку. Для бункера є «Почати гру тут».")
    if isinstance(professions, str):
        professions = [professions]
    chosen = {str(k).lower() for k in professions or ()}
    if chosen - _KEYS:
        raise ValueError(f"Невідома професія: {', '.join(sorted(chosen - _KEYS))}")
    out = {"x": x, "y": y, "z": z}
    if chosen and chosen != _KEYS:
        out["professions"] = [k for k, _, _ in PROFESSIONS if k in chosen]
    return out


# ------------------------------------------------------------------ is the square good

def _room_at(cells: dict, x: int, y: int, z: int):
    from . import lotsrc
    C = lotsrc.CELL
    data = cells.get((x // C, y // C))
    lx, ly = x % C, y % C
    for room in data[0].rooms if data else ():
        if room.level == z and room.name != "emptyoutside" \
                and any(a <= lx < a + w and b <= ly < b + h for a, b, w, h in room.rects):
            return room
    return None


def _free(tiles: list[str]) -> bool:
    """A floor or ground to stand on and nothing that blocks (furniture, trees, water); walls stand on the edges."""
    from . import tileprops as T
    return any(T.is_floor(t) for t in tiles) and not any(T.blocks(t) or T.is_water(t) for t in tiles)


def check(point: dict, project: dict | None = None, skip: int | None = None, map_folder: str = "Muldraugh, KY") -> dict:
    """Can a player appear there? -> {status, problems, warnings, point, levels}. An occupied square (furniture, a wall,
    a tree) is replaced by the nearest free one: of the same room indoors, within SNAP squares outdoors.
    levels: the floors of the building at x, y (to choose from)."""
    from . import lotsrc, placement, tileprops
    C, p = lotsrc.CELL, dict(point)
    problems, warnings = [], []
    x, y, z = p["x"], p["y"], p["z"]
    mod_id = (project or {}).get("mod_id")
    need = {((x + dx) // C, (y + dy) // C) for dx in (-SNAP, SNAP) for dy in (-SNAP, SNAP)}
    cells = {c: placement._cell(*c, map_folder, mod_id) for c in need if min(c) >= 0}
    if not cells.get((x // C, y // C)):
        return {"status": "block", "problems": ["Точка лежить поза картою гри."], "warnings": [], "point": p, "levels": []}
    levels = [lv for lv in range(0, 32) if any(tileprops.is_floor(t) for t in placement._square_tiles(cells, x, y, lv))]
    room = _room_at(cells, x, y, z)
    if z and z not in levels:
        problems.append(f"На рівні {z} тут немає підлоги.")
    p["room"] = room.name if room else ""
    if not problems:
        near = sorted(((dx * dx + dy * dy, dy, dx) for dx in range(-SNAP, SNAP + 1) for dy in range(-SNAP, SNAP + 1)))
        for _, dy, dx in near:
            X, Y = x + dx, y + dy
            if _room_at(cells, X, Y, z) is room and _free(placement._square_tiles(cells, X, Y, z)):
                if dx or dy:
                    p["x"], p["y"] = X, Y
                    warnings.append(f"Клітинка {x},{y} зайнята, точку пересунуто на {X},{Y}.")
                break
        else:
            problems.append("Поруч немає вільної клітинки: тут вода, меблі або дерева.")
    for i, o in enumerate((project or {}).get("spawn_points", [])):
        if i != skip and (o["x"], o["y"], o["z"]) == (p["x"], p["y"], p["z"]):
            problems.append(f"Тут уже є точка появи {i + 1}.")
    return {"status": "block" if problems else "warn" if warnings else "ok", "problems": problems,
            "warnings": warnings, "point": p, "levels": levels}


# ------------------------------------------------------------------ the project

def _put(p: dict, point: dict, index: int | None) -> dict:
    r = check(point, p, skip=index)
    if r["problems"]:
        raise ValueError(" ".join(r["problems"]))
    if index is None:
        if len(p.get("spawn_points", [])) >= MAX_POINTS:
            raise ValueError(f"У проєкті вже {MAX_POINTS} точок появи, більше не можна")
        p.setdefault("spawn_points", []).append(r["point"])
    else:
        p["spawn_points"][index] = r["point"]
    return r


def _index(p: dict, index: int) -> int:
    i = int(index)
    if not 0 <= i < len(p.get("spawn_points", [])):
        raise ValueError(f"Немає точки появи {i + 1}")
    return i


def add(p: dict, x: int, y: int, z: int = 0, professions: list[str] | None = None) -> dict:
    return _put(p, make(x, y, z, professions), None)


def edit(p: dict, index: int, **fields) -> dict:
    """Change some fields of point #index; professions=[] makes it a point for everybody."""
    i = _index(p, index)
    old = {k: v for k, v in p["spawn_points"][i].items() if k != "room"}
    return _put(p, make(**{**old, **{k: v for k, v in fields.items() if v is not None}}), i)


def remove(p: dict, index: int) -> dict:
    p["spawn_points"].pop(_index(p, index))
    if not p["spawn_points"]:
        p.pop("spawn_points")
    return p


def by_profession(p: dict) -> dict[str, list[tuple[int, int, int]]]:
    """The game's table. A profession named on some points gets those and the common ones. "unemployed" is what the rest
    falls back to: the common points, or every point when each one is for somebody."""
    pts = p.get("spawn_points", [])
    at = lambda q: (q["x"], q["y"], q["z"])  # noqa: E731
    common = [at(q) for q in pts if not q.get("professions")]
    out = {"unemployed": common or [at(q) for q in pts]}
    for k, _, _ in PROFESSIONS:
        own = [at(q) for q in pts if k in q.get("professions", ())]
        if own:
            out[k] = own + common
    return out


def summary(p: dict) -> list[str]:
    names = {k: uk for k, uk, _ in PROFESSIONS}
    out = []
    for q in p.get("spawn_points", []):
        who = ", ".join(names[k] for k in q.get("professions", ())) or "для всіх"
        out.append(f"{q['x']},{q['y']}" + (f" (рівень {q['z']})" if q["z"] else "") + f" — {who}")
    return out


def rows(p: dict) -> list[dict]:
    """Rows of 42/worlded-spawns.json (docs/INTEGRATION.md): kind house | point."""
    return [{"kind": "house" if q.get("room") else "point", "index": i, "x": q["x"], "y": q["y"], "z": q["z"],
             **({"room": q["room"]} if q.get("room") else {}),
             **({"professions": q["professions"]} if q.get("professions") else {})}
            for i, q in enumerate(p.get("spawn_points", []))]


def test_result(p: dict, values: dict) -> dict:
    """What the running game says about the mod's region (the probe's spawn_regions: "name=points|name=points")."""
    want = len({(q["x"], q["y"], q["z"]) for q in p.get("spawn_points", [])})
    said = html.unescape(str(values.get("spawn_regions", "")))
    got = dict(r.rsplit("=", 1) for r in said.split("|") if "=" in r)
    name = region_name(p)
    ok = got.get(name) == str(want)
    return {"ok": ok, "lines": [f"Регіон появи «{name}» є в грі, точок: {want}." if ok else
                                f"Регіону появи «{name}» у грі не видно."]}


# ------------------------------------------------------------------ the mod's Lua

LUA_TEMPLATE = """-- World Editor: the spawn points of this mod, a region of their own in the list of places to start.
-- Generated by the editor (Редактор світу): change them there, not here.
local NAME = %NAME%
local MAP = %MAP%  -- a map that is a world of its own brings the same points in its spawnpoints.lua
local POINTS = {
%POINTS%
}

local function region()
    local points = {}
    for profession, list in pairs(POINTS) do
        local out = {}
        for i, q in ipairs(list) do
            out[i] = { posX = q[1], posY = q[2], posZ = q[3] }
        end
        -- a server never picks the last point of a list: put it there twice
        if isServer() and #list > 1 then
            local q = list[#list]
            out[#out + 1] = { posX = q[1], posY = q[2], posZ = q[3] }
        end
        points[profession] = out
    end
    return { name = NAME, points = points }
end

%ALONE%Events.OnSpawnRegionsLoaded.Add(function(regions)
%DROP%    for _, r in ipairs(regions) do
        if r.name == NAME or r.name == MAP then return end
    end
    table.insert(regions, region())
end)
"""


# a new server always gets the list of the towns of Kentucky, and in a world of its own there is nothing at those places
ALONE = """local AREA = { %AREA% }  -- the squares of this world: from x, y to x, y

local function here(region)
    for _, list in pairs(region.points) do
        for _, q in ipairs(list) do
            local x, y = (q.worldX or 0) * 300 + q.posX, (q.worldY or 0) * 300 + q.posY
            if x >= AREA[1] and y >= AREA[2] and x < AREA[3] and y < AREA[4] then return true end
        end
    end
    return false
end

"""
DROP = """    if getWorld():getMap() == MAP then
        for i = #regions, 1, -1 do
            if not here(regions[i]) then table.remove(regions, i) end
        end
    end
"""


def _rows(p: dict) -> str:
    return "\n".join(f"    {k} = {{ " + ", ".join(f"{{ {x}, {y}, {z} }}" for x, y, z in v) + " }," for k, v in by_profession(p).items())


def points_lua(p: dict) -> str:
    """spawnpoints.lua of a map folder (a new map that is a world of its own)."""
    rows = "\n".join(f"        {k} = {{ " + ", ".join(f"{{ posX = {x}, posY = {y}, posZ = {z} }}" for x, y, z in v) + " },"
                     for k, v in by_profession(p).items())
    return f"function SpawnPoints()\n    return {{\n{rows}\n    }}\nend\n"


def lua(p: dict) -> str:
    from .extras import _lstr
    m = p.get("new_map") or {}
    area = ""
    if m.get("alone"):
        x, y, w, h = (v * 256 for v in m["cells"])
        area = ALONE.replace("%AREA%", f"{x}, {y}, {x + w}, {y + h}")
    return LUA_TEMPLATE.replace("%ALONE%", area).replace("%DROP%", DROP if area else "").replace("%NAME%", _lstr(region_name(p))).replace("%MAP%", _lstr(str(p.get("mod_id") or ""))).replace("%POINTS%", _rows(p))


def write(root: Path, mod_id: str, p: dict) -> str | None:
    """Write (or remove when the project has none) the spawn region Lua of a mod folder."""
    f = Path(root) / "42" / "media" / "lua" / "shared" / mod_id / LUA_NAME
    if not has_any(p):
        f.unlink(missing_ok=True)
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(lua(p), encoding="utf-8", newline="\n")
    return str(f)
