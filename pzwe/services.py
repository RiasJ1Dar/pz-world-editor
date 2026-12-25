"""Are the churches, schools, petrol stations and shops of the real town on its map? What the data names is compared with the rooms of
the finished map (the game decides by them what lies in a house), not with what the program meant to build.

project["new_map"]["real"]["places"] = [[need, x, y, w, h, name], ...], squares from the corner of the map; written when a town is made.
A big map keeps them in places.json beside its parts.
"""
from __future__ import annotations

from collections import defaultdict

from . import bigmap, houses, lotsrc, needs

C = lotsrc.CELL
FILE = "places.json"
AWAY = 6  # squares a building may stand beside its place
DOOR = 18  # and beside a point: it may be the sign at the street, and its shop got a room in the next house
SCHOOL = {"uk": "школа, садок чи університет", "en": "school, kindergarten or university", "rooms": ("classroom", "daycare", "elementary", "secondary", "school")}
_SCHOOLS = {"school", "kindergarten", "university", "college"}
KINDS = {**needs.NEEDS, "school": SCHOOL}
MAIN = needs.MAIN  # the shops of one kind are many and change every year


def kind_of(t: dict) -> str | None:
    return "school" if t.get("amenity") in _SCHOOLS or t.get("building") in _SCHOOLS else needs.of(t)


def places(items: list[dict], put, size: int, inside=lambda x, y: True) -> list[list]:
    """What the data names, each place once: a church is often there as a building and as a point. put(lon-lat) = squares of the map."""
    found: dict[str, list] = defaultdict(list)
    for v in items:
        t = v["tags"]
        need = kind_of(t)
        if not need:
            continue
        ring = [put(p) for p in v["rings"][0][:-1]] if v.get("rings") else [put(v["at"])] if v.get("at") else []
        if not ring:
            continue
        a, b, c, d = min(p[0] for p in ring), min(p[1] for p in ring), max(p[0] for p in ring), max(p[1] for p in ring)
        if a < 6 or b < 6 or c > size - 7 or d > size - 7 or not inside((a + c) / 2, (b + d) / 2):
            continue
        found[need].append([need, int(a), int(b), int(c - a) + 1, int(d - b) + 1, t.get("name:uk") or t.get("name") or ""])
    out = []
    for need, all_ in found.items():
        kept: list = []
        for q in sorted(all_, key=lambda q: -q[3] * q[4]):  # the grounds of a school hold its buildings
            if not any(_touch(q[1:5], k[1:5], 2) for k in kept):
                kept.append(q)
        out += kept
    return out


def _touch(a, b, far: int) -> bool:
    return a[0] <= b[0] + b[2] + far and b[0] <= a[0] + a[2] + far and a[1] <= b[1] + b[3] + far and b[1] <= a[1] + a[3] + far


def _rooms(d, cells: set) -> dict[tuple, list]:
    """The buildings of these cells: {cell: [(box, {names of rooms})]}, squares of the world."""
    out = {}
    for cx, cy in cells:
        f = d / f"{cx}_{cy}.lotheader"
        if not f.exists():
            continue
        rooms, buildings = houses.read_header(f.read_bytes())[:2]
        here = out[cx, cy] = []
        for b in buildings:
            rects = [r for i in b for r in rooms[i][2]]
            if rects:
                x, y = min(r[0] for r in rects), min(r[1] for r in rects)
                here.append(((cx * C + x, cy * C + y, max(r[0] + r[2] for r in rects) - x, max(r[1] + r[3] for r in rects) - y), {rooms[i][0] for i in b}))
    return out


def named(p: dict) -> list[list]:
    d = bigmap.folder(p)
    if d and (d / FILE).exists():
        return bigmap._load(d / FILE)
    return ((p.get("new_map") or {}).get("real") or {}).get("places") or []


def check(p: dict, folder) -> dict:
    """{"kinds": {need: [in the data, on the map]}, "lost": [{need, x, y, name, why}]} for the map whose .lotheader files are in folder.
    why: "none" = no building stands there, "other" = the building there has no such rooms."""
    m = p.get("new_map") or {}
    all_ = named(p)
    x0, y0 = (m["cells"][0] * C, m["cells"][1] * C) if all_ else (0, 0)
    boxes = [(q[0], (q[1] + x0, q[2] + y0, q[3], q[4]), q[5]) for q in all_]
    near = lambda b: {(x, y) for x in range((b[0] - DOOR) // C, (b[0] + b[2] + DOOR) // C + 1)  # noqa: E731
                      for y in range((b[1] - DOOR) // C, (b[1] + b[3] + DOOR) // C + 1)}
    there = _rooms(folder, {c for _, b, _ in boxes for c in near(b)})
    kinds: dict[str, list] = {}
    lost = []
    for need, box, name in boxes:
        n = kinds.setdefault(need, [0, 0])
        n[0] += 1
        away = AWAY if box[2] * box[3] > 1 else DOOR
        around = [names for c in near(box) for b, names in there.get(c, ()) if _touch(box, b, away)]
        if any(set(KINDS[need]["rooms"]) & names for names in around):
            n[1] += 1
        else:
            lost.append({"need": need, "x": box[0] + box[2] // 2, "y": box[1] + box[3] // 2, "name": name, "why": "other" if around else "none"})
    return {"kinds": kinds, "lost": sorted(lost, key=lambda v: (v["need"] not in MAIN, MAIN.index(v["need"]) if v["need"] in MAIN else 0, v["need"]))}


def notes(r: dict) -> list[str]:
    """The same in words."""
    if not r["kinds"]:
        return []
    main = [k for k in MAIN if k in r["kinds"]]
    rest = [v for k, v in r["kinds"].items() if k not in MAIN]
    said = [f"{KINDS[k]['uk']} {r['kinds'][k][1]}/{r['kinds'][k][0]}" for k in main]
    if rest:
        said.append(f"крамниці й інші заклади {sum(v[1] for v in rest)}/{sum(v[0] for v in rest)}")
    out = ["Заклади на карті й у даних: " + ", ".join(said)]
    if gone := [v for v in r["lost"] if v["need"] in MAIN]:
        out.append("Закладів, яких на карті немає (x, y): " + "; ".join(f"{v['name'] or KINDS[v['need']]['uk']} {v['x']}, {v['y']}" for v in gone[:8])
                   + (f" і ще {len(gone) - 8}" if len(gone) > 8 else ""))
    return out
