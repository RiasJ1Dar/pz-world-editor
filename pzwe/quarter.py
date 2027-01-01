"""What a town remembers of its houses, the corrections of a person, and one quarter made anew instead of the whole town.

A town keeps beside its base every house it has with the buildings of OpenStreetMap it stands for, and the outlines of those as they
should lie on the map. A correction belongs to the building of OpenStreetMap, not to a place on the map, so it holds when the town is
made anew: new_map["real"]["fix"] = {"way/12": {"gone": True} | {"kind", "floors", "front"}}.
"""
from __future__ import annotations

import gzip
import json
import math
import os
import shutil
import threading
from collections import Counter
from pathlib import Path

from . import bigmap, newmap, outline, placement

C = 256
FILE = "houses.json.gz"
MOST = 64  # cells: more than that is quicker made with the whole town
AROUND = 4  # squares round a house its own ground may take


# ---------------------------------------------------------------- what is kept

def record(m: dict, q: dict) -> dict:
    """The houses of a plan and what they stand for, squares from the corner of the map."""
    x0, y0 = m["cells"][0] * C, m["cells"][1] * C
    ids = {id(h): of for h, of in q.get("stand", ())}
    flat = lambda ring: [round(v, 1) for p in (ring[:-1] if len(ring) > 1 and ring[0] == ring[-1] else ring) for v in p]  # noqa: E731
    return {"at": [x0, y0], "fix": m["real"].get("fix") or {}, "houses": q["houses"], "of": [ids.get(id(h), []) for h in q["houses"]],
            "facts": q.get("facts", {}),
            "real": {k: [flat(r), *q["each"].get(k, (-1, 0))] for k, r in q.get("real", {}).items()}}


def save(d: Path, some: dict) -> None:
    f = d / FILE
    t = f.with_name(f.name + ".tmp")
    t.write_bytes(gzip.compress(json.dumps(some, ensure_ascii=False, separators=(",", ":")).encode(), 5))
    t.replace(f)


_lock, _have = threading.Lock(), {}


def load(p: dict) -> dict | None:
    """What the town of a project remembers, on the squares it lies on now; None: it was made by an older version or is no town."""
    m = p.get("new_map") or {}
    if not m.get("real"):
        return None
    d = bigmap.folder(p)
    if not d:
        return {**m["kept"], "at": [m["cells"][0] * C, m["cells"][1] * C]} if m.get("kept") else None
    f = d / FILE
    if not f.exists():
        return None
    with _lock:
        key = (str(f), f.stat().st_mtime_ns, *m["cells"][:2])
        if key not in _have:
            some = json.loads(gzip.decompress(f.read_bytes()))
            dx, dy = m["cells"][0] * C - some["at"][0], m["cells"][1] * C - some["at"][1]
            if dx or dy:  # the town has been moved
                some["at"] = [some["at"][0] + dx, some["at"][1] + dy]
                for h in some["houses"]:
                    h["bbox"] = [h["bbox"][0] + dx, h["bbox"][1] + dy, *h["bbox"][2:]]
            _have.clear()
            _have[key] = some
        return _have[key]


def _box(flat: list) -> tuple[float, float, float, float]:
    return min(flat[::2]), min(flat[1::2]), max(flat[::2]), max(flat[1::2])


# ---------------------------------------------------------------- what the window shows

def _state(far: float, like: float) -> str:
    from . import realmap
    return "lost" if far < 0 else "off" if far > 8 or like < .5 else "near" if far > realmap.NEAR or like < realmap.LIKE else "ok"


def about(p: dict) -> dict:
    """Does the town know its houses, and the corrections: {"known", "fixes": [{id, x, y, fix, done}], "all", "lost", "off"}."""
    some = load(p)
    fix = ((p.get("new_map") or {}).get("real") or {}).get("fix") or {}
    if not some:
        return {"known": False, "fixes": [{"id": k, "fix": v, "done": False} for k, v in fix.items()], "counts": {}}
    x0, y0 = some["at"]
    rows = []
    for k in {**some["fix"], **fix}:
        if fix.get(k) == some["fix"].get(k) and k not in fix:
            continue
        b = spot(some, k)
        rows.append({"id": k, "fix": fix.get(k) or {}, "done": fix.get(k) == some["fix"].get(k), **({"x": round(b[0] + b[2] / 2), "y": round(b[1] + b[3] / 2)} if b else {})})
    return {"known": True, "small": not bigmap.folder(p), "fixes": rows, "counts": Counter(_state(*v[1:]) for v in some["real"].values()), "at": [x0, y0]}


def spot(some: dict, k: str) -> list | None:
    """[x, y, w, h] of the squares a building of the data should have and its houses have."""
    boxes = [(h["bbox"][0], h["bbox"][1], h["bbox"][0] + h["bbox"][2], h["bbox"][1] + h["bbox"][3]) for h, of in zip(some["houses"], some["of"]) if k in of]
    if k in some["real"]:
        a, b, c, d = _box(some["real"][k][0])
        boxes.append((math.floor(a + some["at"][0]), math.floor(b + some["at"][1]), math.ceil(c + some["at"][0]), math.ceil(d + some["at"][1])))
    elif k in some.get("gone", {}):
        boxes.append(tuple(some["gone"][k]))
    if not boxes:
        return None
    a, b, c, d = min(q[0] for q in boxes), min(q[1] for q in boxes), max(q[2] for q in boxes), max(q[3] for q in boxes)
    return [a, b, c - a, d - b]


def outlines(p: dict, area: list, most: int = 4000) -> dict:
    """The outlines of the real buildings in an area [x, y, w, h]: {"rings": [[id, state, [x, y, ...]], ...], "more": not all of them}."""
    some = load(p)
    if not some:
        return {"rings": [], "more": False, "known": False}
    x0, y0 = some["at"]
    a, b, c, d = area[0] - x0, area[1] - y0, area[0] + area[2] - x0, area[1] + area[3] - y0
    out = []
    for k, (ring, far, like) in some["real"].items():
        if ring and a <= ring[0] + 60 and ring[0] - 60 <= c and b <= ring[1] + 60 and ring[1] - 60 <= d:
            out.append([k, _state(far, like), [round(v + (y0 if i % 2 else x0), 1) for i, v in enumerate(ring)]])
            if len(out) >= most:
                return {"rings": out, "more": True, "known": True}
    return {"rings": out, "more": False, "known": True}


def doubtful(p: dict, offset: int = 0, count: int = 40, what: str = "") -> dict:
    """The buildings that differ most from the real ones, the worst first. what: "lost", "off" or "near" only."""
    some = load(p)
    if not some:
        return {"rows": [], "all": 0, "known": False}
    fix = p["new_map"]["real"].get("fix") or {}
    rows = []
    for k, (ring, far, like) in some["real"].items():
        s = _state(far, like)
        if s == "ok" or what and s != what or not ring:
            continue
        pts = list(zip(ring[::2], ring[1::2]))
        size = abs(sum(a * d - c * b for (a, b), (c, d) in zip(pts, pts[1:] + pts[:1]))) / 2
        rows.append((math.sqrt(size) * ((1.5 if far < 0 else min(1, far / 20)) + 1 - like), k, s, far, like, size))
    rows.sort(key=lambda r: (-r[0], r[1]))
    out = []
    for _, k, s, far, like, size in rows[offset:offset + count]:
        x, y, w, h = spot(some, k)
        out.append({"id": k, "state": s, "x": round(x + w / 2), "y": round(y + h / 2), "far": round(far), "like": round(100 * like), "size": round(size), "fix": fix.get(k)})
    return {"rows": out, "all": len(rows), "known": True}


def at(p: dict, x: int, y: int) -> dict | None:
    """The real building at a square, or the one whose house stands there."""
    some = load(p)
    if not some:
        return None
    x0, y0 = some["at"]
    found = None
    for k, (ring, _, _) in some["real"].items():
        if ring and abs(ring[0] + x0 - x) < 300 and abs(ring[1] + y0 - y) < 300:
            pts = list(zip(ring[::2], ring[1::2]))
            if outline.inside((x + .5 - x0, y + .5 - y0), [*pts, pts[0]]):
                found = k
                break
    if not found:
        for h, of in zip(some["houses"], some["of"]):
            a, b, w, d = h["bbox"]
            if of and a <= x < a + w and b <= y < b + d:
                found = of[0]
                break
    return one(p, found) if found else None


def one(p: dict, k: str) -> dict:
    """All that is known of a building: its houses, how near they are to the real one, its correction."""
    some = load(p)
    if not some or not (b := spot(some, k)):
        raise ValueError("Про цей будинок нічого не записано: зробіть місто заново")
    _, far, like = some["real"].get(k, ([], -1, 0))
    houses = [h for h, of in zip(some["houses"], some["of"]) if k in of]
    big = max(houses, key=lambda h: h["bbox"][2] * h["bbox"][3], default={})
    return {"id": k, "box": b, "x": round(b[0] + b[2] / 2), "y": round(b[1] + b[3] / 2), "state": _state(far, like), "far": round(far), "like": round(100 * like),
            "houses": len(houses), "floors": big.get("floors"), "front": big.get("side"), "type": big.get("type"), "own": bool(big.get("own")), "fix": (p["new_map"]["real"].get("fix") or {}).get(k)}


def correct(p: dict, k: str, fix: dict | None) -> dict:
    """Write a correction down, or take it away (fix None or empty)."""
    from . import realmap
    some, real = load(p), (p.get("new_map") or {}).get("real")
    if not real or not some:
        raise ValueError("Виправляти будинки можна в місті, яке зробила ця версія програми: натисніть «Зробити заново»")
    if not bigmap.folder(p):
        raise ValueError("У малому місті кожен будинок і так окремий: перенесіть, замініть чи приберіть його звичайними кнопками")
    if k not in some["real"] and k not in some.get("gone", {}) and not any(k in of for of in some["of"]):
        raise ValueError("Такого будинку в місті немає")
    new = realmap.fixed(fix or {})
    all_ = {q: v for q, v in (real.get("fix") or {}).items() if q != k} | ({k: new} if new else {})
    real.pop("fix", None)
    if all_:
        real["fix"] = all_
    return about(p)


# ---------------------------------------------------------------- a quarter made anew

def waiting(p: dict) -> list[str]:
    """The buildings whose correction is not on the map yet."""
    some = load(p)
    if not some:
        return []
    now = p["new_map"]["real"].get("fix") or {}
    return sorted(k for k in {*now, *some["fix"]} if now.get(k) != some["fix"].get(k))


def _blocks(boxes: list, x0: int, y0: int, parts: set[str], more: int) -> set[str]:
    side = bigmap.STEP * C
    return {k for x, y, w, h in boxes for i in range((x - x0 - more) // side, (x - x0 + w + more - 1) // side + 1)
            for j in range((y - y0 - more) // side, (y - y0 + h + more - 1) // side + 1) if (k := f"{i * bigmap.STEP}-{j * bigmap.STEP}") in parts}


def renew(p: dict, area: list | None = None, agree: bool = False) -> dict:
    """Make the parts of a big town anew that an area [x, y, w, h] touches and those with corrections that wait; the rest is taken as it is."""
    from . import history, realmap
    m = json.loads(json.dumps(p.get("new_map") or {}))
    old = bigmap.folder(p)
    some = load(p)
    if not old or not some:
        raise ValueError("Перебудувати частину можна в місті, яке зробила ця версія програми: один раз натисніть «Зробити заново»")
    if bigmap.waits(old):
        raise ValueError("Карту міста ще не доробили: спершу натисніть «Продовжити»")
    about_ = bigmap._load(old / "base.json")
    x0, y0 = some["at"]
    hot = set(waiting(p))
    boxes = [area] if area else []
    boxes += [b for k in hot if (b := spot(some, k))]
    blocks = _blocks(boxes, x0, y0, set(about_["parts"]), AROUND)
    if not blocks:
        raise ValueError("Тут немає міста" if area else "Усі правки вже на карті")
    if len(blocks) * bigmap.STEP ** 2 > MOST:
        raise ValueError("Завеликий шматок: зробіть місто заново цілком")
    side = bigmap.STEP * C
    town = bigmap._load(old / "town.json") if (old / "town.json").exists() else None
    if town:
        m["real"]["town"] = town
    d = realmap.data(m, agree)
    if not d["items"]:
        raise ValueError("Тут немає даних OpenStreetMap: виберіть інше місце")
    if town:
        d = realmap._town_only(d, m)
    at_ = [tuple(int(v) * C for v in k.split("-")) for k in blocks]
    near = (min(a for a, _ in at_) - C, min(b for _, b in at_) - C, max(a for a, _ in at_) + side + C, max(b for _, b in at_) + side + C)
    plan = json.loads(json.dumps(m))
    # a place named by hand is where it was found, not somewhere in this part
    plan["real"]["extra"] = [{**v, "addr": f"{v['at'][0]}, {v['at'][1]}"} for v in m["real"].get("extra") or [] if v.get("at") and _within(realmap.frame_of(m).put(v["at"][::-1]), near)]
    q = realmap._all_of(plan, d, agree, near, some.get("facts") or {})
    m["real"].pop("town", None)
    fresh = record(m, q)
    boxes += [h["bbox"] for h, of in zip(fresh["houses"], fresh["of"]) if hot & set(of)]  # one may have grown over the edge
    blocks |= _blocks(boxes, x0, y0, set(about_["parts"]), AROUND)
    here, new = _mix(some, fresh, blocks, hot, x0, y0)
    q["houses"] = here["houses"]
    name = bigmap.split(p, m, q, old, blocks)
    out = old.parent / name
    save(out, here)
    for f in ("town.json", "places.json", "names.json"):
        if (old / f).exists():
            shutil.copy2(old / f, out / f)
    _pictures(old, out, realmap._bare(realmap._picture(m, q), m), blocks)
    m["city"] = name
    p["new_map"] = m
    history.clean_bases(p["mod_id"], old, name)
    return {"cells": m["cells"], "parts": len(blocks), "houses": new, "notes": []}


def _within(p, box: tuple) -> bool:
    return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


def _mix(some: dict, fresh: dict, blocks: set[str], hot: set[str], x0: int, y0: int) -> tuple[dict, int]:
    """The houses of the old plan outside the blocks and of the new one in them. A house over the edge of the blocks stays as it was, for
    its other half is in cells nobody touches; a corrected one never does."""
    from . import realmap
    side = bigmap.STEP * C
    block = lambda x, y: f"{(x - x0) // side * bigmap.STEP}-{(y - y0) // side * bigmap.STEP}"  # noqa: E731

    def where(h: dict) -> tuple[bool, bool]:
        x, y, w, k = h["bbox"]
        corners = {block(a, b) in blocks for a in (x - AROUND, x + w + AROUND - 1) for b in (y - AROUND, y + k + AROUND - 1)}
        return block(x + w // 2, y + k // 2) in blocks, len(corners) > 1
    old = [(h, of, *where(h)) for h, of in zip(some["houses"], some["of"])]
    stay, more = set(), {v for _, of, inner, over in old if over or not inner for v in of}  # all the pieces of a building stay, or none
    while more - stay:
        stay |= more
        more = {v for _, of, *_ in old if stay & set(of) for v in of}
    kept = [(h, of) for h, of, inner, over in old if (over or not inner or stay & set(of)) and not hot & set(of)]
    there = {v for _, of in kept for v in of}
    squares = {(x, y) for h, _ in kept if any(where(h)) for y, a, b in realmap._spans(h, 0, 0) for x in range(a, b)}
    new = []
    for h, of in zip(fresh["houses"], fresh["of"]):
        inner, over = where(h)
        if not hot & set(of) and (not inner or over or there & set(of)):
            continue
        if any((x, y) in squares for y, a, b in realmap._spans(h, 0, 0) for x in range(a, b)):
            continue
        new.append((h, of))
    rows = kept + new
    stand = {v for _, of in rows for v in of}
    real = {k: v for k, v in some["real"].items() if k not in hot}
    for k, v in fresh["real"].items():
        if k in hot or k in {q for _, of in new for q in of} or k not in real:
            real[k] = v if k in stand else [v[0], -1, 0]
    gone = {k: v for k, v in some.get("gone", {}).items() if k not in hot}
    for k in hot:
        if fresh["fix"].get(k, {}).get("gone") and (b := spot(some, k)):
            gone[k] = [b[0], b[1], b[0] + b[2], b[1] + b[3]]
    return {"at": [x0, y0], "fix": fresh["fix"], "facts": some.get("facts") or {}, "houses": [h for h, _ in rows], "of": [of for _, of in rows], "real": real, **({"gone": gone} if gone else {})}, len(new)


def link(a: Path, b: Path) -> None:
    try:
        os.link(a, b)
    except OSError:  # another disk or a file system without links
        shutil.copy2(a, b)


def _pictures(old: Path, out: Path, im, blocks: set[str]) -> None:
    """The pictures of the map for the window: those of the blocks drawn anew, the coarse ones put together from the fine ones."""
    from PIL import Image
    (out / "pic").mkdir(exist_ok=True)
    fresh = {(int(a) + i, int(b) + j) for k in blocks for a, b in [k.split("-")] for i in range(bigmap.STEP) for j in range(bigmap.STEP)}
    for f in (old / "pic").glob("*.png"):
        level, i, j = map(int, f.stem.split("-"))
        if not any((a >> level, b >> level) == (i, j) for a, b in fresh):
            link(f, out / "pic" / f.name)
    for i, j in fresh:
        if (old / "pic" / f"0-{i}-{j}.png").exists():
            im.crop((i * C, j * C, min(i * C + C, im.width), min(j * C + C, im.height))).quantize(64).save(out / "pic" / f"0-{i}-{j}.png")
    for level in range(1, bigmap.LEVELS):
        for i, j in {(a >> level, b >> level) for a, b in fresh}:
            if not (old / "pic" / f"{level}-{i}-{j}.png").exists():
                continue
            with Image.open(old / "pic" / f"{level}-{i}-{j}.png") as was:
                one = was.convert("RGBA")
            for a, b in ((u, v) for u in (0, 1) for v in (0, 1)):
                f = out / "pic" / f"{level - 1}-{2 * i + a}-{2 * j + b}.png"
                if f.exists():
                    with Image.open(f) as q:
                        q = q.convert("RGBA")
                        one.paste(q.resize((max(1, q.width // 2), max(1, q.height // 2)), Image.BOX), (a * C // 2, b * C // 2))
            one.quantize(64, method=Image.Quantize.FASTOCTREE).save(out / "pic" / f"{level}-{i}-{j}.png")
    if (old / "map.png").exists():
        Image.MAX_IMAGE_PIXELS = None
        with Image.open(old / "map.png") as was:
            whole = was.convert(im.mode)
        k, side = whole.width / im.width, bigmap.STEP * C
        for a, b in (tuple(int(v) * C for v in q.split("-")) for q in blocks):
            box = (a, b, min(a + side, im.width), min(b + side, im.height))
            to = [round(v * k) for v in box]
            if to[2] > to[0] and to[3] > to[1]:
                whole.paste(im.crop(box).resize((to[2] - to[0], to[3] - to[1]), Image.BOX), to[:2])
        whole.save(out / "map.png")
