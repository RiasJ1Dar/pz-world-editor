"""One look at the whole project before it goes into the game: «Перевірити» in the window, editor_doctor for assistants.

Reads only. Each check says what it could not look at (status "part"), so a clean report never means more than was checked.
Report: {status: ok|warn|error, complete, checks: [{id, label, status: ok|warn|error|part|none, text}],
         findings: [{check, level: error|warn|info, text, x?, y?, z?}]}
"""
from __future__ import annotations

from pathlib import Path

from . import access, tileprops
from .config import GAME_MAPS

TITLES = {"things": "Місця всього, що додано", "keys": "Двері й ключі", "access": "Чи можна дійти",
          "tiles": "Плитки є в грі", "mods": "Інші моди на цьому комп'ютері"}
FINDINGS_MAX = 200


class _Report:
    def __init__(self):
        self.checks, self.findings = [], []

    def find(self, check: str, level: str, text: str, at=None) -> None:
        f = {"check": check, "level": level, "text": text}
        if at:
            f.update(x=int(at[0]), y=int(at[1]), z=int(at[2]) if len(at) > 2 else 0)
        if f not in self.findings:
            self.findings.append(f)

    def done(self, check: str, text: str, part: str = "", none: bool = False) -> None:
        mine = {f["level"] for f in self.findings if f["check"] == check}
        status = "error" if "error" in mine else "warn" if "warn" in mine else "part" if part else "none" if none else "ok"
        self.checks.append({"id": check, "label": TITLES[check], "status": status, "text": " ".join(s for s in (text, part) if s),
                            "complete": not part})

    def out(self) -> dict:
        levels = {f["level"] for f in self.findings}
        return {"status": "error" if "error" in levels else "warn" if "warn" in levels else "ok",
                "complete": all(c["complete"] for c in self.checks) and len(self.findings) <= FINDINGS_MAX,
                "checks": self.checks, "findings": self.findings[:FINDINGS_MAX], "total": len(self.findings)}


def _things(p: dict) -> list[tuple[str, tuple, dict]]:
    """Everything a player should be able to walk up to: (name, square, the thing)."""
    from . import objects
    out = [(f"Точка появи {i + 1}", (q["x"], q["y"], q["z"]), q) for i, q in enumerate(p.get("spawn_points", []))]
    out += [(f"{objects.KINDS[o['kind']]} {i + 1}", (o["x"], o["y"], o["z"]), o)
            for i, o in enumerate(p.get("objects", [])) if o["kind"] in ("door", "key", "container")]
    out += [(f"Схованка {i + 1}", (s["x"], s["y"], s.get("z", 0)), s) for i, s in enumerate(p.get("stashes", []))]
    out += [(f"Машина {i + 1}", (s["x"], s["y"], 0), s) for i, s in enumerate(p.get("vehicles", []))]
    if p.get("spawn"):
        out.append(("Старт гри", tuple(p["spawn"][k] for k in "xyz"), p["spawn"]))
    return out


def _check_things(r: _Report, p: dict) -> None:
    from . import models, objects, placement, spawns, zones
    n = 0

    def take(name: str, at, res: dict) -> None:
        nonlocal n
        n += 1
        for t in res["problems"]:
            r.find("things", "error", f"{name}: {t}", at)
        for t in res["warnings"]:
            r.find("things", "warn", f"{name}: {t}", at)

    for i, q in enumerate(p["placements"]):
        take(f"Бункер {i + 1}", (q["x"], q["y"]), placement.check(q["basement"], q["x"], q["y"], p))
    for i, q in enumerate(p.get("game_zones", [])):
        take(f"Зона {i + 1}", zones.inside(q), zones.check(q, p, i))
    for i, q in enumerate(p.get("spawn_points", [])):
        take(f"Точка появи {i + 1}", (q["x"], q["y"], q["z"]), spawns.check(q, p, i))
    for i, q in enumerate(p.get("objects", [])):
        take(f"{objects.KINDS[q['kind']]} {i + 1}", (q["x"], q["y"], q["z"]), objects.check(q, p, i))
        look = q.get("look")
        if look:
            try:
                models.get(look["model"], look.get("mod"))
            except ValueError:
                name = f"{objects.KINDS[q['kind']]} {i + 1}"
                r.find("things", "error", f"{name}: моделі {look['model']} більше немає, бо не знайдено мод «{look['mod']}»."
                       if look.get("mod") else f"{name}: моделі {look['model']} більше немає у грі.", (q["x"], q["y"], q["z"]))
    r.done("things", f"Перевірено: {n}." if n else "Перевіряти нічого.", none=not n)


def _check_keys(r: _Report, p: dict) -> None:
    objs = p.get("objects", [])
    doors = [(i, o) for i, o in enumerate(objs) if o["kind"] == "door" and o.get("locked")]
    keys = {o["key"] for o in objs if o["kind"] == "key"}
    for i, o in doors:
        if o["key"] not in keys:
            r.find("keys", "warn", f"Двері {i + 1} замкнені, а ключа до них ніде немає.", (o["x"], o["y"], o["z"]))
    r.done("keys", f"Замкнених дверей: {len(doors)}, ключів: {len(keys)}." if doors or keys else "Замкнених дверей немає.",
           none=not (doors or keys))


def _groups(points: list[tuple]) -> list[list[tuple]]:
    """Squares near each other share one area to look at."""
    out: list[list[tuple]] = []
    for q in sorted(points):
        for g in out:
            xs, ys = [a[0] for a in g] + [q[0]], [a[1] for a in g] + [q[1]]
            if max(xs) - min(xs) <= 120 and max(ys) - min(ys) <= 120:
                g.append(q)
                break
        else:
            out.append([q])
    return out


def _check_access(r: _Report, p: dict) -> None:
    things = _things(p)
    deep = [t for t in things if t[1][2] < 0]
    top = [t for t in things if t[1][2] >= 0]
    houses = [m["bbox"] for m in p.get("moved", [])]
    pts = [t[1] for t in top] + [(x + w // 2, y + h // 2, 0) for x, y, w, h in houses]
    rooms = 0
    for g in _groups(pts):
        area = access.Area(*access.box(g + [(x, y, 0) for x, y, w, h in houses if (x + w // 2, y + h // 2, 0) in g]
                                       + [(x + w, y + h, 0) for x, y, w, h in houses if (x + w // 2, y + h // 2, 0) in g]), p)
        if not any(area.cells.values()):
            continue
        before = area.walk()
        for name, at, o in top:
            if at not in g:
                continue
            ok = area.near(at, before)
            if o.get("kind") == "door":  # one side is enough
                other = (at[0], at[1] - 1, at[2]) if o["dir"] == "N" else (at[0] - 1, at[1], at[2])
                ok = at in before or other in before
            if not ok and name.startswith("Точка появи"):
                r.find("access", "warn", f"{name}: звідси не вийти надвір без вікон і зламаних дверей.", at)
            elif not ok:
                r.find("access", "warn", f"{name}: сюди не дійти.", at)
        now = access.closed_rooms(area, before)
        rooms += sum(q["whole"] for q in area.rooms)
        if now:
            plain = access.Area(area.x, area.y, area.w, area.h)
            was = {(q["name"], tuple(q["at"])) for q in access.closed_rooms(plain, plain.walk())}
            for q in now:
                if q["name"] != "empty" and (q["name"], tuple(q["at"])) not in was:
                    r.find("access", "warn", f"У кімнату «{q['name']}» не можна зайти ({q['squares']} клітинок).", q["at"])
    part = f"Під землею не перевірено: {len(deep)}." if deep else ""
    if not pts:
        return r.done("access", "Перевіряти нічого." if not deep else "", part, none=not deep)
    r.done("access", f"Місць: {len(pts)}, кімнат поруч: {rooms}.", part)


CODE_TILES = {"jumbo_tree_01_0"}  # the game makes it in its code (IsoWorld), no file has it


def _drawn(tile: str) -> bool:
    from . import render
    f = render._tiles().frame(tile, 1.0)
    return f is not None and f.getbbox() is not None


def _check_tiles(r: _Report, p: dict, root: Path) -> None:
    from . import lotsrc
    used: dict[str, str] = {}
    own: set[str] = set()  # what the game's own cell has is the game's business
    for d in (root / "42" / "media" / "maps").glob("*"):
        for x, y in lotsrc.cells_in(d) if d.is_dir() else ():
            game = GAME_MAPS / p.get("map", "Muldraugh, KY")
            own |= set(lotsrc.load_header(game, x, y).tiles) if (game / f"{x}_{y}.lotheader").is_file() else set()
            for t in lotsrc.load_header(d, x, y).tiles:
                used.setdefault(t, f"{x},{y}")
    for o in p.get("objects", []):
        if o.get("tile"):
            used.setdefault(o["tile"], f"{o['x']},{o['y']}")
    o = p.get("own_tiles")
    if o and o["things"]:
        from . import owntiles
        for m in owntiles.tile_mods().values():
            if o["number"] in m["numbers"].values() and m["id"] != p["mod_id"]:
                r.find("tiles", "warn", f"Номер набору плиток {o['number']} уже зайняв мод «{m['name']}»: разом вони не працюватимуть.")
        for t in o["things"]:
            if any(not (root / owntiles.SOURCES / f).is_file() for f in t["files"]):
                r.find("tiles", "error", f"Немає картинки плитки «{t['name']}».")
    ours = [t for t in used if t not in own and t not in CODE_TILES]
    bad = sorted(t for t in ours if not tileprops.exists(t))
    seen = (t for t in ours if t.rpartition("_")[0] in tileprops._sizes() and tileprops.exists(t)
            and not t.startswith("vegetation_"))  # the game grows real plants there
    for t in sorted(t for t in seen if not _drawn(t))[:20]:
        r.find("tiles", "warn", f"Плитка {t} не має картинки в грі (клітинка {used[t]}): на її місці буде порожньо.")
    for t in bad[:40]:
        r.find("tiles", "error", f"Плитки {t} у грі немає (клітинка {used[t]}).")
    if len(bad) > 40:
        r.find("tiles", "error", f"І ще {len(bad) - 40} плиток.")
    r.done("tiles", f"Перевірено назв: {len(used)}." if used else "Своїх плиток на карті немає.", none=not used)


def _check_mods(r: _Report, p: dict, root: Path) -> None:
    from . import modcheck, modimport, objects
    mine = modcheck.footprint(root)
    here = [Path(m["path"]) for m in modimport.available()]
    dirs = []
    for d in here:
        dirs += [d] if (d / "mod.info").exists() or (d / "42").is_dir() else sorted(d.glob("mods/*"))
    n = 0
    for d in dirs:
        if not d.is_dir() or d.resolve() == root.resolve():
            continue
        other = modcheck.footprint(d)
        if other["id"] == mine["id"]:
            continue
        n += 1
        for c in modcheck.pair(mine, other):
            r.find("mods", "info", c["text"], c["at"])
    have = objects.mods_here()
    for m in objects.requires(p):
        if m not in have:
            r.find("mods", "error", f"Потрібного мода «{m}» на цьому комп'ютері немає: з нього взято лут або плитки.")
        elif n := objects.only_here(m):
            r.find("mods", "warning", f"Мод «{m}» скачала програма, а гра його ще не бачить. Підпишіться на нього у Steam Workshop: номер {n}.")
    r.done("mods", f"Порівняно з модами-картами: {n}.")


def run(p: dict, root: Path) -> dict:
    r = _Report()
    for name, f in (("things", lambda: _check_things(r, p)), ("keys", lambda: _check_keys(r, p)),
                    ("access", lambda: _check_access(r, p)), ("tiles", lambda: _check_tiles(r, p, root)),
                    ("mods", lambda: _check_mods(r, p, root))):
        try:
            f()
        except (ValueError, OSError, KeyError, IndexError) as e:  # one check that cannot run does not hide the others
            r.find(name, "error", f"Перевірка не вдалася: {e}")
            r.done(name, "", "Не завершено.")
    return r.out()


# ------------------------------------------------------------------ two versions of tile definitions

def tiles_compare(before: str, after: str) -> dict:
    """What changed between two .tiles files (a game or a mod before and after an update): can old maps break?"""
    a, b = tileprops.sheets(Path(before)), tileprops.sheets(Path(after))
    out = []

    def add(kind, sheet, tile=None, field=None, was=None, now=None):
        out.append({"kind": kind, "tileset": sheet, "tile": tile, "field": field, "before": was, "after": now})

    for name in sorted(a.keys() | b.keys()):
        if name not in b or name not in a:
            add("tileset-removed" if name not in b else "tileset-added", name)
            continue
        x, y = a[name], b[name]
        for k in ("number", "image", "columns", "rows", "count"):
            if x[k] != y[k]:
                add("structure", name, None, k, x[k], y[k])
        for i in range(max(len(x["tiles"]), len(y["tiles"]))):
            u = x["tiles"][i] if i < len(x["tiles"]) else {}
            v = y["tiles"][i] if i < len(y["tiles"]) else {}
            for k in sorted(u.keys() | v.keys()):
                if u.get(k) != v.get(k):
                    add("property", name, i, k, u.get(k), v.get(k))
    own = {f"{s}_{i}" for s, q in b.items() for i in range(len(q["tiles"]))}
    lost = [{"tile": f"{s}_{i}", "field": k, "missing": t[k]} for s, q in sorted(b.items()) for i, t in enumerate(q["tiles"])
            for k in ("SnowTile", "BurntTile") if t.get(k) and t[k] not in own and not tileprops.exists(t[k])]
    return {"status": "warn" if out or lost else "ok", "differences": out[:2000], "total": len(out), "missing": lost[:500],
            "tilesets": [len(a), len(b)], "tiles": [sum(len(q["tiles"]) for q in s.values()) for s in (a, b)]}
