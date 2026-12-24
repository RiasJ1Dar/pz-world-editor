"""Do the world mods of one server get in each other's way? (PZ Server Studio asks before it installs a mod.)

For each mod folder: its basements (rectangles of squares and levels), the areas its map edits change, and the map
cells it brings as its own map (42/media/maps/<folder>/<cx>_<cy>.lotheader, also the B41 layout media/maps).
  - a World Editor mod: 42/worlded-reset.json (basements as the game records them, map edits);
    an older one: its worlded-project.json when the folder has it;
  - any other mod: its Lua read for the Basements API (definitions and spawn locations), approximately.
Conflicts between two mods:
  basements     their basements overlap (the game places only the first, the other is dropped);
  edit          a map edit of one (moved, demolished or cleared house) is where the other's basement goes;
  cell          both bring the same map cell (only one of them is used: Map= decides);
  foreign_cell  a basement registered for the vanilla map in a cell another mod replaces: the game places a
                basement only in a cell of its own map (Basements.canPlaceAt), so it does not appear.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import basements, savefix

CELL = 256
_SPAWN_RE = re.compile(r"\{\s*x\s*=\s*(\d+)\s*,\s*y\s*=\s*(\d+)\s*,(?:\s*z\s*=\s*(-?\d+)\s*,)?(.*?)\}", re.S)
_CHOICES_RE = re.compile(r"choices\s*=\s*\{([^}]*)")
_NAME_RE = re.compile(r'"([^"]+)"')


def _mod_info(root: Path) -> dict:
    for f in (root / "42" / "mod.info", root / "mod.info"):
        if f.exists():
            info = {}
            for line in f.read_text(encoding="utf-8-sig", errors="replace").splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    info.setdefault(k.strip().lower(), v.strip())
            return info
    return {}


def _own_cells(root: Path) -> dict[tuple[int, int], str]:
    """Map cells a mod brings: {(cx, cy): map folder}."""
    out = {}
    for maps in (root / "42" / "media" / "maps", root / "media" / "maps"):
        if not maps.is_dir():
            continue
        for d in maps.iterdir():
            for f in d.glob("*.lotheader") if d.is_dir() else ():
                m = re.match(r"^(-?\d+)_(-?\d+)\.lotheader$", f.name)
                if m:
                    out.setdefault((int(m.group(1)), int(m.group(2))), d.name)
    return out


def _lua_entries(root: Path) -> tuple[dict, list[tuple[list[str], int, int, int]]]:
    """Definitions (vanilla, overridden by the mod's own) and spawn locations [(choices, x, y, z)] in a mod's Lua."""
    defs = dict(basements._parse_vanilla()["basements"])
    texts = []
    for lua in list((root / "42").rglob("*.lua")) + list((root / "media").rglob("*.lua")):
        t = lua.read_text(encoding="utf-8", errors="replace")
        if "addSpawnLocations" in t or "addBasementDefinitions" in t:
            texts.append(t)
    for t in texts:
        for m in basements._DEF_RE.finditer(t):
            if m.group(1):
                continue
            name = m.group(2)
            pz = next((p for p in (root / "42" / "media" / "binmap" / f"{name}.pzby",
                                   root / "media" / "binmap" / f"{name}.pzby") if p.exists()), None)
            defs[name] = {"width": int(m.group(3)), "height": int(m.group(4)), "stairx": int(m.group(5)),
                          "stairy": int(m.group(6)), "stairDir": m.group(7), **({"pzby": str(pz)} if pz else {})}
    entries = []
    for t in texts:
        for m in _SPAWN_RE.finditer(t):
            rest = m.group(4)
            if "stairDir" not in rest and "choices" not in rest:
                continue
            c = _CHOICES_RE.search(rest)
            entries.append((_NAME_RE.findall(c.group(1)) if c else [], int(m.group(1)), int(m.group(2)),
                            int(m.group(3) or 0)))
    return defs, entries


def _from_lua(root: Path) -> list[dict]:
    """Basements of a mod that is not the editor's: definitions and spawn locations found in its Lua."""
    defs, entries = _lua_entries(root)
    out = []
    for names, x, y, z in entries:
        r = _placement(defs, names[0], x, y, z) if names else None
        out.append(r or {"name": names[0] if names else "?", "x": x - 1, "y": y - 1, "z": z - 1, "w": 3, "h": 3,
                         "approx": True})
    return out


def _placement(defs: dict, name: str, x: int, y: int, z: int) -> dict | None:
    d = defs.get(name)
    h = savefix._header(name, d) if d else None
    if not h:
        return None
    w, hh = savefix._size(h)
    return {"name": name, "x": x - d["stairx"], "y": y - d["stairy"], "z": z - h["levels"], "w": w, "h": hh}


def _alone(root: Path) -> bool:
    """Is the map of the mod a world of its own: its map.info names no map of the game under it."""
    from . import newmap
    maps = [f.parent for f in (root / "42" / "media" / "maps").glob("*/map.info")]
    return bool(maps) and all(map(newmap.alone, maps))


def footprint(path: str | Path) -> dict:
    """What a mod puts on the map: {dir, id, name, basements, edits, cells, source, alone}."""
    root = Path(path)
    info = _mod_info(root)
    out = {"dir": str(root), "id": info.get("id", root.name), "name": info.get("name", root.name),
           "basements": [], "edits": [], "cells": {}, "source": "none"}
    reset = root / "42" / savefix.RESET_FILE
    project = root / "worlded-project.json"
    if reset.exists():
        pl = json.loads(reset.read_text(encoding="utf-8"))
        out["source"] = "worlded"
    elif project.exists():
        pl = savefix.plan(json.loads(project.read_text(encoding="utf-8")))
        out["source"] = "worlded-project"
    else:
        pl = None
    if pl is not None:
        out["basements"] = [{k: b[k] for k in ("name", "x", "y", "z", "w", "h")} for b in pl.get("basements", [])]
        out["edits"] = pl.get("edits", [])
    else:
        out["basements"] = _from_lua(root)
        if out["basements"]:
            out["source"] = "lua"
    out["cells"] = _own_cells(root)
    out["alone"] = pl is not None and bool(out["cells"]) and _alone(root)
    return out


def _hit(a: list, b: list) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _rect(b: dict) -> list:
    return [b["x"], b["y"], b["w"], b["h"]]


def pair(a: dict, b: dict) -> list[dict]:
    """Conflicts between two mods (footprints)."""
    return _conflicts([a, b])


def check(dirs: list[str]) -> dict:
    """Conflicts between the mods (in the server's Mods= order). {mods: [...], conflicts: [{kind, mods, at, text}]}"""
    mods = [footprint(d) for d in dirs]
    return {"mods": [{"id": m["id"], "name": m["name"], "dir": m["dir"], "source": m["source"],
                      "basements": len(m["basements"]), "edits": len(m["edits"]),
                      "cells": [list(c) for c in sorted(m["cells"])]} for m in mods],
            "conflicts": _conflicts(mods)}


def _conflicts(mods: list[dict]) -> list[dict]:
    conflicts = []

    seen = set()

    def add(kind, a, b, at, text):
        key = (kind, a["id"], b["id"], tuple(at))
        if key not in seen:
            seen.add(key)
            conflicts.append({"kind": kind, "mods": [a["id"], b["id"]], "at": at, "text": text})

    for i, a in enumerate(mods):
        for b in mods[i + 1:]:
            for ba in a["basements"]:
                for bb in b["basements"]:
                    if _hit(_rect(ba), _rect(bb)):
                        add("basements", a, b, [bb["x"], bb["y"]],
                            f"Підвали модів {a['id']} і {b['id']} накладаються на {bb['x']},{bb['y']}. Світ працюватиме, "
                            f"але гра поставить лише один із них. Щоб були обидва, перенесіть один")
            for x, y in ((a, b), (b, a)):
                for e in x["edits"]:
                    for bb in y["basements"]:
                        if _hit(e["rect"], _rect(bb)):
                            add("edit", x, y, [bb["x"], bb["y"]],
                                f"Мод {x['id']} змінює карту там, де мод {y['id']} ставить підвал "
                                f"({bb['x']},{bb['y']}). Вхід може опинитися під стіною чи меблями: подивіться це місце в грі або перенесіть підвал")
            both = sorted(set(a["cells"]) & set(b["cells"]))
            if a["cells"] and b["cells"] and (a["alone"] or b["alone"]):
                x, y = (a, b) if a["alone"] else (b, a)
                add("worlds", x, y, [c * CELL for c in min(y["cells"])],
                    f"Мод {x['id']} — окремий світ, тому карти мода {y['id']} у ньому не буде. Залиште ввімкненим лише той із них, у який хочете грати")
                both = []  # said already: they are never together
            if len(both) > 3:  # a map of a town: one line says it, not hundreds
                add("cell", a, b, [both[0][0] * CELL, both[0][1] * CELL],
                    f"Карти модів {a['id']} і {b['id']} лежать одна на одній, спільних клітинок: {len(both)}. "
                    f"Світ працюватиме, але в цих клітинках буде лише та карта, що вище в Map=. Поставте вище потрібну або залиште одну")
                both = []
            for cell in both:
                add("cell", a, b, [cell[0] * CELL, cell[1] * CELL],
                    f"Моди {a['id']} і {b['id']} обидва змінюють клітинку карти {cell[0]},{cell[1]}. "
                    f"Світ працюватиме, але в ній буде видно лише мод, що вище в Map=. Поставте вище потрібний")
            for x, y in ((a, b), (b, a)):
                for bb in x["basements"]:
                    c = (bb["x"] // CELL, bb["y"] // CELL)
                    if c in y["cells"] and c not in x["cells"]:
                        add("foreign_cell", x, y, [bb["x"], bb["y"]],
                            f"Підвал мода {x['id']} на {bb['x']},{bb['y']} стоїть у клітинці, яку змінює мод {y['id']}. "
                            f"Поки карта цього мода є в Map=, гра підвалу не поставить. Перенесіть підвал в іншу клітинку")
    return conflicts


def mod_spawns(dir: str) -> dict:  # noqa: A002
    """Where players can appear in the basements of a mod folder, for a server's spawn points.
    The mod's 42/worlded-spawns.json when it has one (source "file"); else worked out from its Lua (source "lua":
    an editor mod built before 0.5.1 or another author's mod). Same rows as that file, plus `missing`: basements
    with no point ({basement, entry, reason}). A row with free=false: no source to check the square, the middle of
    the room is given."""
    from . import extras
    root = Path(dir)
    f = root / "42" / extras.SPAWNS_FILE
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
        return {"api": 1, "source": "file", "spawns": d.get("spawns", []), "missing": []}
    defs, entries = _lua_entries(root)
    rows, missing = [], []
    for i, (names, x, y, z) in enumerate(entries):
        entry = {"x": x, "y": y, "z": z}
        if not names:
            missing.append({"basement": None, "entry": entry, "reason": "no_choice"})
            continue
        name = names[0]
        sp = extras.spawn_point(name, x, y, z, d=defs.get(name))
        if not sp:
            missing.append({"basement": name, "entry": entry, "reason": "unknown_basement"})
            continue
        rows.append({"kind": "basement", "index": i, "basement": name, "entry": entry,
                     **{k: sp[k] for k in ("x", "y", "z", "room", "free")}})
    return {"api": 1, "source": "lua" if entries else "none", "spawns": rows, "missing": missing}
