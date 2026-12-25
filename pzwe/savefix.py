"""Bring a mod's map changes into a world that already exists (a server's save).

The game picks the place of every basement once, when it creates the world, and keeps the list in the save's
map_basements.bin; later it only reads that file (Basements.beforeLoadMetaGrid). A map chunk (8x8 squares) the
players have seen is kept in the save as map/<wx>/<wy>.bin and never read from the map again. So a basement or a
moved house added later appears nowhere in an old world.

What brings it in (checked in the game on a copy of a save, 18.12.2026):
  1. append the mod's basements to map_basements.bin, written the way the game writes it (placement and its
     building: rooms and rects in world squares), leaving every placement already there as it is: removing the
     file would make the game place all basements again, and the vanilla ones would change;
  2. delete the saved chunks those basements and moved, demolished or cleared houses touch, so the game loads
     them from the map again (with the basement: Basements.onNewChunkLoaded).
What players built or dropped in those chunks is lost, so the list is kept as small as the changes.

The mod carries the plan in 42/worlded-reset.json (written with the mod, see `plan`). PZ Server Studio applies it
to a stopped server's save after a backup; `apply` here is the same thing in Python (for tests on copies).
"""
from __future__ import annotations

import hashlib
import io
import json
import struct
from pathlib import Path

from . import basements
from .config import GAME_DIR, check_writable, swap

RESET_FILE = "worlded-reset.json"  # 42/<this> in a built mod
MAGIC = b"BSMT"
CHUNK = 8


# ------------------------------------------------------------------ what a mod changes

def _definition(name: str) -> dict | None:
    v = basements._parse_vanilla()
    return v["basements"].get(name) or v.get("access", {}).get(name)


def _header(name: str, d: dict) -> dict | None:
    return basements.pzby_header(d.get("pzby") or GAME_DIR / "media" / "binmap" / f"{name}.pzby")


def _size(h: dict) -> tuple[int, int]:
    """width and height the game gives a definition: the bounds of its one building (rooms and emptyoutside),
    not the numbers in the Lua table (Basements.loadBasementDefinitionHeaders)."""
    rs = [rect for r in h["rooms"] for rect in r["rects"]]
    return max(a + w for a, _, w, _ in rs) - min(a for a, _, _, _ in rs), \
        max(b + hh for _, b, _, hh in rs) - min(b for _, b, _, _ in rs)


def placement(name: str, x: int, y: int, z: int = 0) -> dict | None:
    """The record the game would keep for a basement whose stairs top is at x, y, z (a spawn location of size 1):
    {name, x, y, z, w, h, rooms: [{name, level, rects: [[x, y, w, h]]}]}, as Basements.calculateBasementPlacements
    and createBasementBuildingDefs make it (z is the bottom level; "emptyoutside" rooms are not kept)."""
    d = _definition(name)
    h = _header(name, d) if d else None
    if not h:
        return None
    px, py, pz = x - d["stairx"], y - d["stairy"], z - h["levels"]
    rooms = [{"name": r["name"], "level": pz + r["level"],
              "rects": [[px + a, py + b, w, hh] for (a, b, w, hh) in r["rects"]]}
             for r in h["rooms"] if r["name"] != "emptyoutside"]
    w, hh = _size(h)
    return {"name": name, "x": px, "y": py, "z": pz, "w": w, "h": hh, "rooms": rooms}


def access_placement(base: dict, access: str, z: int = 0) -> dict | None:
    """The second placement of a spawn location with `access` (the stairs building above the basement)."""
    d0 = _definition(base["name"])
    d = _definition(access)
    h = _header(access, d) if d else None
    if not (d0 and h):
        return None
    px, py = base["x"] + d0["stairx"] - d["stairx"], base["y"] + d0["stairy"] - d["stairy"]
    rooms = [{"name": r["name"], "level": z + r["level"],
              "rects": [[px + a, py + b, w, hh] for (a, b, w, hh) in r["rects"]]}
             for r in h["rooms"] if r["name"] != "emptyoutside"]
    w, hh = _size(h)
    return {"name": access, "x": px, "y": py, "z": z, "w": w, "h": hh, "rooms": rooms}


def chunks_of(x: int, y: int, w: int, h: int) -> set[tuple[int, int]]:
    """The 8x8 chunks a rectangle of squares touches."""
    return {(cx, cy) for cx in range(x // CHUNK, (x + w - 1) // CHUNK + 1)
            for cy in range(y // CHUNK, (y + h - 1) // CHUNK + 1)}


def plan(p: dict) -> dict:
    """What a project changes in an existing world: {api, basements: [placement records],
    edits: [{kind: moved|demolished|cleared, rect: [x, y, w, h]}], chunks: [[wx, wy]]}; with a new map also
    cells: [[cx, cy]] (whole cells of 256 squares to forget); new_world: why only a new world shows all of it (WHY);
    marks: {"wx,wy": print of what the project puts there}: a later refresh leaves alone what has not changed (worlds)."""
    from . import planstore
    recs, marks = [], {}
    plans = {planstore.name_of(p["mod_id"], r["id"]): r for r in p.get("plans") or []} if p.get("mod_id") else {}

    def touch(what, *rect) -> None:
        i = _id(what)
        for c in chunks_of(*rect):
            marks.setdefault(c, []).append(i)
    for q in p.get("placements", []):
        r = placement(q["basement"], q["x"], q["y"], q.get("z", 0))
        if not r:
            continue
        recs.append(r)
        touch([r, plans.get(q["basement"])], r["x"], r["y"], r["w"] + 1, r["h"] + 1)  # the game's own test (Basements.chunkOverlaps)
        if q.get("access"):
            a = access_placement(r, q["access"], q.get("z", 0))
            if a:
                recs.append(a)
                touch([a, plans.get(q["access"])], a["x"], a["y"], a["w"] + 1, a["h"] + 1)
    edits = []
    for m in p.get("moved", []):
        x, y, w, h = m.get("deep") or m["bbox"]  # where it stands now, with the ground cleared round it
        r = max(m.get("margin") or 0, m.get("clear") or 0)
        edits.append({"kind": "moved", "rect": [x - r, y - r, w + 2 * r, h + 2 * r]})
        touch(m, *edits[-1]["rect"])
    for d in p.get("demolished", []):
        edits.append({"kind": "demolished", "rect": list(d["bbox"])})
        touch(d, *d["bbox"])
    for c in p.get("cleared", []):
        edits.append({"kind": "cleared", "rect": list(c["rect"])})
        touch(c, *c["rect"])
    new = p.get("new_map") or {}
    cells = sorted(_own(p)) if new else []
    for c, i in _painted(p).items():
        marks.setdefault(c, []).extend(i)
    chunks = set(marks)
    own = set(map(tuple, cells))
    inside = {c for c in chunks if (c[0] // 32, c[1] // 32) in own}  # what is changed on the new map itself
    chunks -= inside
    why = [k for k, on in (("alone", new.get("alone")), ("town", new.get("over")), ("zones", p.get("game_zones") or new.get("city"))) if on]
    return {"api": 1, "basements": recs, "edits": edits, "chunks": sorted([list(c) for c in chunks]),
            **({"cells": [list(c) for c in cells]} if cells else {}), **({"new_world": why} if why else {}),
            **({"inside": sorted([list(c) for c in inside])} if inside else {}),
            **({"marks": {f"{x},{y}": _id(sorted(v))[:8] for (x, y), v in sorted(marks.items())}} if marks else {}),
            "ids": {"map": _id([new.get("base"), new.get("alone"), new.get("over"), new.get("cells"), *([new["city"]] if new.get("city") else [])]) if new else "",
                    "zones": _id([p.get("game_zones"), new.get("city")]) if "zones" in why else ""}}


def _id(v) -> str:
    return hashlib.sha1(json.dumps(v, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


def later(pl: dict, seen: dict, made: float) -> dict:
    """The same plan for a world that was made (time) when the mod was already in the game: the map and the zones the game had
    then are in it. seen: {map: {id, at}, zones: {id, at}} of the mod in the game (worlds.stamp)."""
    had = {k for k, i in pl.get("ids", {}).items() if i and (seen.get(k) or {}).get("id") == i and made > seen[k]["at"]}
    out = dict(pl)
    if "map" in had:
        out["chunks"] = sorted(pl.get("chunks", []) + pl.get("inside", []))
        out["cells"] = []
    out["new_world"] = [k for k in pl.get("new_world", []) if ("zones" if k == "zones" else "map") not in had]
    return out


WHY = {"alone": "Це окремий світ: зі старого світу в нього не потрапити.",
       "town": "Місто гри замінено іншим: у старому світі лишилися б сліди старих будинків.",
       "zones": "Зони (худоба, стежки тварин, паркінги, багатший і бідніший лут) гра читає лише під час створення світу."}


def _own(p: dict) -> set:
    from . import newmap
    return newmap.own_cells(p)


def _painted(p: dict) -> dict[tuple[int, int], set]:
    """The chunks with ground, lines or objects of the project: {chunk: prints of them}."""
    from . import ground, roads
    rows: dict = {}
    out: dict = {}
    for (cx, cy), r in ground.rasters(roads.merged(p)).items():
        for y in range(256):
            row = r[y * 256:y * 256 + 256]
            if row.count(0) != 256:
                for i in range(32):
                    if (b := row[i * CHUNK:i * CHUNK + CHUNK]).count(0) != CHUNK:
                        rows.setdefault((cx * 32 + i, cy * 32 + y // CHUNK), []).append([y % CHUNK, bytes(b).hex()])
    for c, v in rows.items():
        out[c] = {_id(v)}
    for q in p.get("lines", []):  # what stands along them lies off the painted squares
        me = _id({k: v for k, v in q.items() if k != "id"})
        r = int(q.get("width") or 1) // 2 + int(q.get("walk") or 0) + 2
        for (ax, ay), (bx, by) in zip(q["points"], q["points"][1:] or q["points"]):
            n = max(1, int(max(abs(bx - ax), abs(by - ay)) // 4) + 1)
            for i in range(n + 1):
                for c in chunks_of(int(ax + (bx - ax) * i / n) - r, int(ay + (by - ay) * i / n) - r, 2 * r + 1, 2 * r + 1):
                    out.setdefault(c, set()).add(me)
    for q in p.get("decor", []):
        me = _id({k: v for k, v in q.items() if k != "id"})
        for v in q.get("parts") or [[0, 0]]:
            for c in chunks_of(int(q["x"] + v[0]), int(q["y"] + v[1]), 1, 1):
                out.setdefault(c, set()).add(me)
    return out


def visited(save: Path, pl: dict) -> list[Path]:
    """The kept chunks of a world that the changes lie on: files map/<wx>/<wy>.bin."""
    d = Path(save) / "map"
    out = [f for wx, wy in pl.get("chunks", []) if (f := d / str(wx) / f"{wy}.bin").exists()]
    rows: dict = {}
    for cx, cy in pl.get("cells", []):
        rows.setdefault(cx, set()).add(cy)
    for cx, ys in rows.items():
        for wx in range(cx * 32, cx * 32 + 32):
            if (d / str(wx)).is_dir():
                out += [f for f in (d / str(wx)).glob("*.bin") if f.stem.lstrip("-").isdigit() and int(f.stem) // 32 in ys]
    return sorted(set(out))


def check(save: Path, pl: dict) -> dict:
    """What the changes mean for a world that already exists: level free (nobody was there: they just appear), old (the kept
    chunks must be forgotten first) or new (only a new world shows all of it); visited chunks, basements to add, why."""
    save = Path(save)
    there = visited(save, pl)
    mb, add = save / "map_basements.bin", {"added": [], "present": [], "refused": []}
    if pl["basements"] and mb.exists():
        add = merge(mb.read_bytes(), pl["basements"])[1]
    why = pl.get("new_world", [])
    level = "new" if why else "old" if there or add["added"] or add["refused"] else "free"
    return {"level": level, "visited": len(there), "basements": add, "why": [{"id": k, "text": WHY[k]} for k in why if k in WHY]}


def write_plan(root: Path, p: dict) -> str | None:
    """42/worlded-reset.json in the built mod (removed when the mod changes nothing on the map)."""
    f = Path(root) / "42" / RESET_FILE
    pl = plan(p)
    if not any(pl.get(k) for k in ("basements", "chunks", "cells", "new_world")):
        f.unlink(missing_ok=True)
        return None
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(pl, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return str(f)


# ------------------------------------------------------------------ map_basements.bin (big-endian, Java DataOutput)

def _utf(b: bytes, o: int) -> tuple[str, int]:
    n = struct.unpack_from(">H", b, o)[0]
    return b[o + 2:o + 2 + n].decode("utf-8", "replace"), o + 2 + n


def read_basements(data: bytes) -> dict:
    """map_basements.bin -> {head: [int, int], placements: [...], buildings: [[{name, level, rects}]]}."""
    if data[:4] != MAGIC:
        raise ValueError("not a map_basements.bin")
    o = 4
    v1, v2, n = struct.unpack_from(">iii", data, o)
    o += 12
    placements = []
    for _ in range(n):
        x, y, z, w, h = struct.unpack_from(">iiihh", data, o)
        o += 16
        name, o = _utf(data, o)
        placements.append({"name": name, "x": x, "y": y, "z": z, "w": w, "h": h})
    buildings = []
    (nb,) = struct.unpack_from(">i", data, o)
    o += 4
    for _ in range(nb):
        (nr,) = struct.unpack_from(">h", data, o)
        o += 2
        rooms = []
        for _ in range(nr):
            name, o = _utf(data, o)
            level, nrect = struct.unpack_from(">bh", data, o)
            o += 3
            rects = [list(struct.unpack_from(">hhhh", data, o + 8 * i)) for i in range(nrect)]
            o += 8 * nrect
            rooms.append({"name": name, "level": level, "rects": rects})
        buildings.append(rooms)
    return {"head": [v1, v2], "placements": placements, "buildings": buildings}


def write_basements(d: dict) -> bytes:
    out = io.BytesIO()
    out.write(MAGIC)
    out.write(struct.pack(">iii", d["head"][0], d["head"][1], len(d["placements"])))
    for p in d["placements"]:
        nm = p["name"].encode("utf-8")
        out.write(struct.pack(">iiihhH", p["x"], p["y"], p["z"], p["w"], p["h"], len(nm)) + nm)
    out.write(struct.pack(">i", len(d["buildings"])))
    for rooms in d["buildings"]:
        out.write(struct.pack(">h", len(rooms)))
        for r in rooms:
            nm = r["name"].encode("utf-8")
            out.write(struct.pack(">H", len(nm)) + nm + struct.pack(">bh", r["level"], len(r["rects"])))
            for rect in r["rects"]:
                out.write(struct.pack(">hhhh", *rect))
    return out.getvalue()


def _overlap(a: dict, b: dict) -> bool:
    return a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]


def merge(data: bytes, recs: list[dict]) -> tuple[bytes, dict]:
    """Add the plan's basements to a map_basements.bin. One already there (same name and place) is skipped, one
    whose area overlaps a placement of the save is refused. Returns (new bytes, {added, present, refused})."""
    d = read_basements(data)
    have = {(p["name"], p["x"], p["y"], p["z"]) for p in d["placements"]}
    added, present, refused = [], [], []
    for r in recs:
        key = (r["name"], r["x"], r["y"], r["z"])
        if key in have:
            present.append(r["name"])
            continue
        hit = next((p for p in d["placements"] if _overlap(p, r)), None)
        if hit:
            refused.append({"name": r["name"], "x": r["x"], "y": r["y"], "overlaps": hit["name"],
                            "at": [hit["x"], hit["y"]]})
            continue
        d["placements"].append({k: r[k] for k in ("name", "x", "y", "z", "w", "h")})
        if r["rooms"]:
            d["buildings"].append(r["rooms"])
        have.add(key)
        added.append(r["name"])
    return write_basements(d), {"added": added, "present": present, "refused": refused}


def unmerge(data: bytes, recs: list[dict]) -> bytes:
    """A map_basements.bin without these basements of a plan: the way back from merge()."""
    d, flat = read_basements(data), lambda q: json.dumps(q, sort_keys=True)
    gone = {(r["name"], r["x"], r["y"], r["z"]) for r in recs}
    d["placements"] = [p for p in d["placements"] if (p["name"], p["x"], p["y"], p["z"]) not in gone]
    rooms = [flat(r["rooms"]) for r in recs if r["rooms"]]
    for i in range(len(d["buildings"]) - 1, -1, -1):  # ours were put at the end
        if (q := flat(d["buildings"][i])) in rooms:
            rooms.remove(q)
            del d["buildings"][i]
    return write_basements(d)


def apply(save: Path, pl: dict, dry_run: bool = True) -> dict:
    """Apply a plan to a save folder (only a copy in the work folder: check_writable; a player's world is
    changed by worlds.refresh, with a copy of the old files). The reference for PZ Server Studio, which does the same on a stopped server's save after a backup."""
    save, own = Path(save), check_writable
    mb = save / "map_basements.bin"
    out = {"basements": {"added": [], "present": [], "refused": []}, "chunks_deleted": []}
    if pl["basements"] and mb.exists():
        new, out["basements"] = merge(mb.read_bytes(), pl["basements"])
        if not dry_run and out["basements"]["added"]:
            t = own(mb).with_name(mb.name + ".new")
            t.write_bytes(new)  # never half a file in its place
            swap(t, mb)
    for f in visited(save, pl):
        out["chunks_deleted"].append(f.relative_to(save).as_posix())
        if not dry_run:
            own(f).unlink()
    return out
