"""Learn from the game's own map how its buildings are made: writes pzwe/data/buildings.json (run once for a game version).

For every room name: usual floors, walls and furniture (how many in a room, back to a wall or not, on what it stands);
for the whole map: outside walls with their gables, doors, windows, roofs. Only counts are kept, no part of the map.
Run: .venv/Scripts/python.exe -I -X utf8 tools/learn_buildings.py [cells=240]
"""
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pzwe import decor, house_copy, lotbin, tileprops  # noqa: E402

GAME = house_copy.GAME_MAPS / "Muldraugh, KY"
NOT = ("fixtures_windows", "fixtures_doors", "fencing", "trash", "papers", "street_", "Trash", "Leaves", "walls_", "roofs_", "d_", "f_")
STEP = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}
BACK = {"N": "S", "S": "N", "W": "E", "E": "W"}


def index(t):
    s, _, n = t.rpartition("_")
    return s, int(n) if n.isdigit() else 0


def walls():
    """{wall tile: (set, "W" | "N" | "NW", "wall" | "window" | "door")}; a set is named by its west wall."""
    g, out = tileprops.game(), {}
    for t, p in g.items():
        if "WallNW" in p and p.get("CornerWestWall") in g and p.get("CornerNorthWall") in g:
            w = p["CornerWestWall"]
            out[w], out[p["CornerNorthWall"]], out[t] = (w, "W", "wall"), (w, "N", "wall"), (w, "NW", "wall")
            s, n = index(w)
            for k, side, prop, kind in ((8, "W", "WindowW", "window"), (9, "N", "WindowN", "window"),
                                        (10, "W", "DoorWallW", "door"), (11, "N", "DoorWallN", "door")):
                if prop in g.get(f"{s}_{n + k}", {}):
                    out[f"{s}_{n + k}"] = (w, side, kind)
    return out


def sort_of(t):
    """A sort of thing: all counters are one, whatever they look like."""
    return tileprops.props(t).get("CustomName") or t


def variants():
    """{first tile of a variant: (name of the thing = first tile of its line, facing)}"""
    return {t: (q["tiles"][0], d) for q in decor._all() if q["cat"] in ("furniture", "street", "other")
            for t, d in zip(q["tiles"], q["dirs"])}


def cell(c):
    W, V, g = walls(), variants(), tileprops.game()
    h, pk = lotbin.load(GAME, *c)
    sq = {}
    for i, ch in enumerate(pk.chunks):
        for pos, (room, tiles) in ch.items():
            z, x, y = house_copy._decode(pos, pk.min_level)
            sq[(i // 32 * 8 + x, i % 32 * 8 + y, z)] = (room, tiles)
    name = lambda r: h.rooms[r].name if r >= 0 else ""  # noqa: E731
    inside = lambda s: s in sq and sq[s][0] >= 0 and name(sq[s][0]) != "emptyoutside"  # noqa: E731
    n = Counter()
    home = set()
    for b in h.buildings:
        if {"bedroom", "kitchen"} <= {h.rooms[i].name for i in b} and len(b) <= 24:
            home |= set(b)
    rooms = {}
    wall_at = {}
    for (x, y, z), (r, ts) in sq.items():
        for t in ts:
            if t in W:
                _, side, kind = W[t]
                for s in side:
                    wall_at[(x, y, z, s)] = (W[t][0], kind)
    has = lambda x, y, z, d: ((x, y, z, d) if d in "NW" else (x, y + 1, z, "N") if d == "S" else (x + 1, y, z, "W")) in wall_at  # noqa: E731
    for (x, y, z), (r, ts) in sq.items():
        here = inside((x, y, z))
        for side, o in (("N", (x, y - 1, z)), ("W", (x - 1, y, z))):
            there = inside(o)
            if o in sq and (here or there):
                kind = "same" if here and there and sq[o][0] == r else "between" if here and there else "in" if here else "out"
                n["edge", kind, wall_at.get((x, y, z, side), ("", "none"))[1]] += 1
                if (x, y, z, side) in wall_at and kind != "same":
                    n["wall" if kind != "out" else "outer", wall_at[(x, y, z, side)][0]] += 1
        post = next((t for t in ts if "WallSE" in g.get(t, {})), None)
        need = ((x, y - 1, z, "W") in wall_at and (x - 1, y, z, "N") in wall_at
                and (x, y, z, "W") not in wall_at and (x, y, z, "N") not in wall_at)
        if post or need:
            n["post", bool(post), need] += 1
        for t in ts:
            p = g.get(t, {})
            s, i = index(t)
            for side in "NW":
                if "door" + side in p:
                    out = here != inside((x, y - 1, z) if side == "N" else (x - 1, y, z))
                    n["door", f"{s}_{i // 4 * 4}", out] += 1
                if "window" + side in p:
                    n["window", f"{s}_{i // 8 * 8 if i % 8 < 4 else i // 8 * 8 + 4}"] += 1
            if s.startswith("roofs_30_") and i < 30:
                n["roof", s] += 1
            if s.startswith("walls_exterior_roofs_30_") and "burnt" not in s and i % 8 < 6:
                side = "N" if i % 48 in range(16, 30) or i % 48 >= 40 else "W"
                below = wall_at.get((x, y, z - 1, side))
                if below:
                    n["gable", below[0], f"{s}_{i // 48 * 48}"] += 1
            if "solidfloor" in p and inside((x, y, z - 1)) and r < 0 and not any(v.startswith("roofs_") for v in ts):
                n["flat", t] += 1
        if here:
            q = rooms.setdefault(r, {"n": 0, "floor": Counter(), "wall": Counter(), "things": []})
            q["n"] += 1
            q["floor"].update(t for t in ts if "solidfloor" in g.get(t, {}))
            q["wall"].update(wall_at[(x, y, z, s)][0] for s in "NW" if (x, y, z, s) in wall_at)
            for k, t in enumerate(ts):
                if t not in V:
                    continue
                key, d = V[t]
                parts = decor.parts_of(t)
                if any(pt not in sq.get((x + a, y + b, z + e), (0, ()))[1] for a, b, e, pt in parts):
                    continue
                back = 0
                if d in BACK:
                    back = int(all(has(x + a, y + b, z, BACK[d]) for a, b, e, _ in parts
                                   if e == 0 and not any(v[:2] == [a + STEP[BACK[d]][0], b + STEP[BACK[d]][1]] for v in parts)))
                under = next((sort_of(V[v][0]) for v in ts[:k] if v in V and V[v][0] != key), "")
                front = ""
                if d in STEP and len(parts) == 1:
                    e = sq.get((x + STEP[d][0], y + STEP[d][1], z))
                    front = next((k2 for v in (e[1] if e else ()) for k2 in [_owner(v, V)] if k2), "")
                q["things"].append((key, bool(d in STEP), back, under, front))
    out = [(("home:" if r in home else "") + name(r), q["n"], q["floor"].most_common(1), q["wall"].most_common(1), q["things"]) for r, q in rooms.items()]
    return n, out


def _owner(t, V):
    a = decor.parts_of(t)[0][3]
    return sort_of(V[a][0]) if a in V else ""


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 240
    big = sorted(GAME.glob("*.lotheader"), key=lambda f: -f.stat().st_size)[:count]
    cells = [tuple(int(v) for v in f.stem.split("_")) for f in big]
    n, rooms = Counter(), defaultdict(list)
    with ProcessPoolExecutor(5) as ex:
        for c, rs in ex.map(cell, cells, chunksize=4):
            n.update(c)
            for r in rs:
                rooms[r[0]].append(r[1:])
    for k in ("edge", "post"):
        print(k, sorted((q[1:], v) for q, v in n.items() if q[0] == k))

    def top(kind, m, pick=lambda q: q[1]):
        c = Counter()
        for q, v in n.items():
            if q[0] == kind:
                c[pick(q)] += v
        return dict(c.most_common(m))
    gables = defaultdict(Counter)
    for q, v in n.items():
        if q[0] == "gable":
            gables[q[1]][q[2]] += v
    data = {"walls": top("wall", 400), "outer": top("outer", 400), "gables": {k: c.most_common(1)[0][0] for k, c in gables.items() if c.most_common(1)[0][1] > 5},
            "doors_out": top("door", 40, lambda q: q[1] if q[2] else ""), "doors_in": top("door", 40, lambda q: "" if q[2] else q[1]),
            "windows": top("window", 40), "roofs": top("roof", 12), "flat": top("flat", 30), "rooms": {}}
    for k in ("doors_out", "doors_in"):
        data[k].pop("", None)
    for name in {q[5:] for q in rooms if q.startswith("home:")}:  # the plain name = everywhere
        rooms[name] = rooms.get(name, []) + (rooms["home:" + name] if len(rooms.get(name, [])) < 6 else [])
    for name, rs in sorted(rooms.items()):
        if len(rs) < 6:
            continue
        fl, wl, things, seen = Counter(), Counter(), defaultdict(list), Counter()
        for size, f, w, ts in rs:
            fl.update(t for t, _ in f)
            wl.update(t for t, _ in w)
            for t in ts:
                things[sort_of(t[0])].append(t)
            seen.update({sort_of(t[0]) for t in ts})
        items = []
        for t, k in seen.most_common(30):
            q = things[t]
            if k < max(2, len(rs) * .04):
                break
            if t.startswith(NOT) or "lightswitch" in tileprops.props(q[0][0]):
                continue
            under, front = Counter(v[3] for v in q).most_common(1)[0], Counter(v[4] for v in q).most_common(1)[0]
            if len(q[0][0].split("_")) > 1 and t == q[0][0] and not any(v[1] for v in q):
                continue  # posts, beams and other nameless parts of the building
            each = sorted(sum(1 for v in ts if sort_of(v[0]) == t) for _, _, _, ts in rs)
            each = [v for v in each if v]
            row = {"name": t, "tiles": Counter(v[0] for v in q).most_common(6), "share": round(k / len(rs), 3), "each": each[len(each) // 2]}
            if any(v[1] for v in q):
                row["back"] = round(sum(v[2] for v in q) / len(q), 2)
            if under[0] and under[1] > len(q) * .5:
                row["on"] = under[0]
            if front[0] and front[1] > len(q) * .4:
                row["front"] = front[0]
            items.append(row)
        sizes = sorted(r[0] for r in rs)
        data["rooms"][name] = {"count": len(rs), "size": sizes[len(sizes) // 2], "floors": [t for t, _ in fl.most_common(6)],
                               "walls": [t for t, _ in wl.most_common(6)], "things": items}
    f = ROOT / "pzwe" / "data" / "buildings.json"
    f.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f, f.stat().st_size, "rooms", len(data["rooms"]))


if __name__ == "__main__":
    main()
