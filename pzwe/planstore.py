"""Buildings of a project drawn in the building editor (plans.py): kept in files, put on the map.

A plan lives in mods/<mod>/worlded-plans/<hash>.json and never changes there; project["plans"] says which file is the
present one, so undo only has to put the project file back. On the map a plan is
  - a "moved" record with source {"plan": id, "file": hash} (house_copy writes its squares into the map cell), or
  - when it is all under the ground with stairs up, a basement of the Basements API ("placements"), named we_<mod>_<id>.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

from . import basements, lotsrc, owntiles, placement, plans, tileprops
from .config import ZOMBOID_ROOT, check_writable

DIR = "worlded-plans"
GIVEN: dict[str, dict] = {}  # plans at hand that are not files of a mod (bigmap.build_part)
CACHE = ZOMBOID_ROOT / "temp" / "worlded-plans"
C = lotsrc.CELL
MAP_MAX = plans.MAX  # a building of one map cell


def _dir(mod_id: str) -> Path:
    return placement.MODS_DIR / mod_id / DIR


@lru_cache(maxsize=16)
def _read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def load(mod_id: str, file: str) -> dict:
    if file in GIVEN:
        return GIVEN[file]
    if not file.isalnum():
        raise ValueError(f"bad plan file {file!r}")
    f = _dir(mod_id) / f"{file}.json"
    if not f.exists():
        raise ValueError("Креслення цієї будівлі зникло з теки мода (worlded-plans)")
    plan = json.loads(_read(str(f)))
    if any(not tileprops.exists(t["tile"]) for t in plan.get("things", ())):  # furniture of a mod: without its tiles only one square of a big thing is known
        try:
            owntiles.use(json.loads((placement.MODS_DIR / mod_id / placement.PROJECT_FILE).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return plan


def _write(mod_id: str, plan: dict) -> str:
    text = json.dumps(plan, ensure_ascii=False, separators=(",", ":"))
    h = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    f = check_writable(_dir(mod_id) / f"{h}.json")
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return h


def record(p: dict, pid: str) -> dict:
    r = next((r for r in p.get("plans", []) if r["id"] == pid), None)
    if not r:
        raise ValueError("Такої будівлі в проєкті немає")
    return r


def bounds(plan: dict) -> tuple[int, int, int, int]:
    """x, y, w, h of what is drawn, without the empty edges of the sheet: of the house itself, or of a basement when there is no house."""
    return _box([g for z, g in plan["levels"].items() if int(z) >= 0]) or _box(plan["levels"].values()) or (0, 0, 1, 1)


def deep(plan: dict) -> tuple[int, int, int, int]:
    """The same with all that is under the ground."""
    return _box(plan["levels"].values()) or (0, 0, 1, 1)


def _box(grids) -> tuple[int, int, int, int] | None:
    q = [(x, y) for g in grids for y, row in enumerate(g) for x, v in enumerate(row) if v]
    if not q:
        return None
    x, y = min(a for a, _ in q), min(b for _, b in q)
    return x, y, max(a for a, _ in q) - x + 1, max(b for _, b in q) - y + 1


def building(plan: dict) -> dict:
    """The plan in the shape placement.building_at gives."""
    names = Counter(plan["rooms"][r]["name"] for r, _, _ in plans.View(plan).parts())
    zs = [int(z) for z, g in plan["levels"].items() if any(map(any, g))] or [0]
    x, y, w, h = bounds(plan)
    return {"type": placement.building_type(list(names)), "levels": zs, "floors": max(1, max(zs) + 1), "rooms": dict(names),
            "bbox": [x, y, w, h], "deep": list(deep(plan)), "cell": [0, 0], "missing_tilesets": []}


def name_of(mod_id: str, pid: str) -> str:
    return f"we_{mod_id}_{pid}".replace("-", "_")


def _definition(mod_id: str, r: dict) -> dict:
    f, meta = CACHE / f"{r['file']}.pzby", CACHE / f"{r['file']}.def.json"
    if not f.exists() or not meta.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        meta.write_text(json.dumps(plans.write_basement(load(mod_id, r["file"]), f)), encoding="utf-8")
    return {**json.loads(_read(str(meta))), "title": r["name"], "registered_by_game": False, "mod": mod_id, "plan": r["id"]}


def use(p: dict) -> None:
    """Make the project's own basements known to the catalog, the checks and the mod writer."""
    mod_id = p.get("mod_id", "")
    now = {name_of(mod_id, r["id"]): r for r in p.get("plans", []) if r["kind"] == "basement" and not r.get("draft")}
    for n in [n for n, d in basements.OWN.items() if d["mod"] == mod_id and n not in now]:
        del basements.OWN[n]
    for n, r in now.items():
        if basements.OWN.get(n, {}).get("pzby") != str(CACHE / f"{r['file']}.pzby") or basements.OWN[n]["title"] != r["name"]:
            basements.OWN[n] = _definition(mod_id, r)


def uses(p: dict, pid: str) -> tuple[list[dict], list[dict]]:
    """Where a plan stands: (moved records, placements)."""
    n = name_of(p["mod_id"], pid)
    return [m for m in p.get("moved", []) if (m.get("source") or {}).get("plan") == pid], [q for q in p.get("placements", []) if q["basement"] == n]


def _stand(p: dict, m: dict, r: dict, old: dict, new: dict) -> None:
    """Bring a house on the map to the new plan; raises when it no longer fits there."""
    a, b = building(old), building(new)
    o, n = old.get("off") or [0, 0], new.get("off") or [0, 0]
    x, y = (m["to"][i] + b["bbox"][i] - n[i] - a["bbox"][i] + o[i] for i in (0, 1))
    w, h, k = b["bbox"][2], b["bbox"][3], m["margin"] + m["clear"]
    cx, cy = m["cell"]
    under = under_of(b, x, y)
    ux, uy, uw, uh = under
    if ux < cx * C or uy < cy * C or ux + uw + 1 > (cx + 1) * C or uy + uh + 1 > (cy + 1) * C or w > MAP_MAX or h > MAP_MAX or x - k < cx * C or y - k < cy * C or x + w + k > (cx + 1) * C or y + h + k > (cy + 1) * C:
        raise ValueError(f"Будівля вже стоїть на карті ({m['to'][0]},{m['to'][1]}) і після змін виходить за край клітинки карти. Приберіть її з карти або зменште")
    hit = lambda q: q[0] < x + w + 1 and q[0] + q[2] + 1 > x and q[1] < y + h + 1 and q[1] + q[3] + 1 > y  # noqa: E731
    gone = [d["bbox"] for d in p.get("demolished", []) if d.get("bbox")]
    data = placement._cell(cx, cy, p.get("map", "Muldraugh, KY"))
    rects = [(cx * C + a_, cy * C + c, rw, rh) for q in data[0].rooms if q.name != plans.PORCH for a_, c, rw, rh in q.rects] if data else []
    rects = [q for q in rects if not any(g[0] <= q[0] < g[0] + g[2] and g[1] <= q[1] < g[1] + g[3] for g in gone)]
    if any(hit(q) for q in rects) or any(hit(o["bbox"]) for o in p.get("moved", []) if o is not m):
        raise ValueError(f"Будівля вже стоїть на карті ({m['to'][0]},{m['to'][1]}) і після змін зачепить сусідню. Приберіть її з карти або зменште")
    m.pop("deep", None)
    if under != [x, y, w, h]:
        m["deep"] = under
    m.update(to=[x, y], src=[x, y], bbox=[x, y, w, h], type=b["type"], floors=b["floors"],
             rooms=sum(v for q, v in b["rooms"].items() if q != plans.PORCH), source=source(r))


def under_of(b: dict, x: int, y: int) -> list[int]:
    """The place of the whole building, with its bunker, when its house stands on x, y."""
    d, s = b["deep"], b["bbox"]
    return [x + d[0] - s[0], y + d[1] - s[1], d[2], d[3]]


def absorb(p: dict, plan: dict) -> None:
    """The basements of the project that became a part of this building go from the list."""
    for u in (plan.get("from") or {}).get("under", []):
        p["placements"] = [q for q in p.get("placements", []) if [q["basement"], q["x"], q["y"]] != u]


def lifts(p: dict) -> list[dict]:
    """Stops of the bunker lift in the houses with deep basements."""
    out = []
    for m in p.get("moved", []):
        src = m.get("source") or {}
        if not src.get("plan"):
            continue
        plan = load(p["mod_id"], src["file"])
        n = -min(map(int, plan["levels"]))
        if n < 2 or not any(s["z"] == -1 for s in plan["stairs"]):
            continue
        x, y, d = plans.top(plan)
        b, s = plans.build(plan, roof=False), bounds(plan)
        head = {"levels": n, "rooms": [{"name": q[0], "level": q[1] + n, "rects": q[2]} for q in b["rooms"] if q[1] < 0]}
        q = basements.lift_data({"choices": [name_of(p["mod_id"], src["plan"])], "x": m["to"][0] - s[0] + x, "y": m["to"][1] - s[1] + y, "z": 0},
                                {"header": head, "stairx": x, "stairy": y, "stairDir": d, "width": plan["w"], "height": plan["h"]})
        if q:
            out.append(q)
    return out


def source(r: dict) -> dict:
    return {"plan": r["id"], "file": r["file"], "name": r["name"]}


def save(mod_id: str, plan: dict, pid: str | None = None) -> dict:
    """Keep a plan in the project (a new one without pid); what stands on the map follows it."""
    plan = plans.clean(plan)
    chk = plans.check(plan)
    p = placement.open_project(mod_id)
    p.pop("mtime", None)
    kind = "basement" if plans.is_basement(plan) else "house"
    b = building(plan)
    if pid:
        r = record(p, pid)
        old, was = load(mod_id, r["file"]), dict(r)
    else:
        n = 1 + max([int(q["id"][1:]) for q in p.get("plans", [])], default=0)
        r, old, was = {"id": f"b{n}"}, plan, None
        p.setdefault("plans", []).append(r)
    moved, placed = uses(p, r["id"])
    if (moved or placed) and (chk["status"] == "block" or was and was["kind"] != kind):
        raise ValueError("Ця будівля стоїть на карті. " + (chk["problems"][0] if chk["problems"] else "Після змін її треба ставити інакше")
                         + ". Приберіть її з карти або виправте")
    r.update(name=plan["name"], file=_write(mod_id, plan), kind=kind, w=b["bbox"][2], h=b["bbox"][3], levels=[min(b["levels"]), max(b["levels"])],
             rooms=sum(v for q, v in b["rooms"].items() if q != plans.PORCH), type=b["type"])
    owntiles.note(p, json.dumps(plan, ensure_ascii=False))
    r.pop("draft", None)
    if chk["status"] == "block":
        r["draft"] = True
    for m in moved:
        _stand(p, m, r, old, plan)
    if moved:
        absorb(p, plan)
    if kind == "basement" and not r.get("draft"):
        d = _definition(mod_id, r)
        for q in placed:
            q["stairDir"] = d["stairDir"]
    from . import house_copy
    return _finish(mod_id, p, {c for m in moved for c in house_copy.cells_of(m)}, {"plan": r, "check": chk})


def add(p: dict, plan: dict) -> tuple[dict, dict]:
    """A new building of a project that is open in memory: (its record, what it is like). The caller saves the project."""
    plan = plans.clean(plan)
    b = building(plan)
    n = 1 + max([int(q["id"][1:]) for q in p.get("plans", [])], default=0)
    r = {"id": f"b{n}", "name": plan["name"], "file": _write(p["mod_id"], plan), "kind": "basement" if plans.is_basement(plan) else "house",
         "w": b["bbox"][2], "h": b["bbox"][3], "levels": [min(b["levels"]), max(b["levels"])], "rooms": sum(v for q, v in b["rooms"].items() if q != plans.PORCH),
         "type": b["type"], **({"draft": True} if plans.check(plan)["status"] == "block" else {})}
    p.setdefault("plans", []).append(r)
    owntiles.note(p, json.dumps(plan, ensure_ascii=False))
    return r, b


def _finish(mod_id: str, p: dict, cells: set, out: dict) -> dict:
    from . import house_copy
    before = placement._project_text(mod_id)
    placement.save_draft(p)
    use(p)
    try:
        for c in sorted(cells):
            house_copy.rebuild_cell(mod_id, *c)
    except Exception:
        placement._project_restore(mod_id, before)
        for c in sorted(cells):
            house_copy.rebuild_cell(mod_id, *c)
        raise
    return out


def remove(mod_id: str, pid: str) -> dict:
    p = placement.open_project(mod_id)
    p.pop("mtime", None)
    r = record(p, pid)
    moved, placed = uses(p, pid)
    if moved or placed:
        raise ValueError(f"Будівля «{r['name']}» стоїть на карті. Спершу приберіть її звідти")
    p["plans"].remove(r)
    if not p["plans"]:
        del p["plans"]
    return _finish(mod_id, p, set(), {"removed": r})




def tidy_mod(root: Path, p: dict) -> None:
    """Take the files of own basements that are no longer on the map out of the mod."""
    used = {q["basement"] for q in p.get("placements", [])}
    for f in (root / "42" / "media" / "binmap").glob(name_of(p["mod_id"], "b") + "*.pzby"):
        if f.stem not in used:
            check_writable(f).unlink()
