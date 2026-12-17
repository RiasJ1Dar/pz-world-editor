"""House + bunker kits: a game house that stands apart, with a bunker under it and the stairs down inside.

A kit is a real house of the map (it stays where the game has it) plus a basement from the catalog whose
stairs go on bare floor inside that house. kits(name) lists such houses for one basement: homes with a
garage, far from neighbours, the stairs put in the best room (garage, hall, storage first; never on
walls, doors or furniture), checked like editor_check. Placing a kit = placing the basement at its
stair square (editor_place), the game cuts the floor and puts the stairs in.
"""
from __future__ import annotations

import json
import re
import time

from . import houses, placement
from .config import RUNS_DIR

CACHE = RUNS_DIR / "_worlded_cache"
ROOM_PREF = placement.ROOM_PREF
OK_WARNINGS = placement.STAIR_OK_WARNINGS


def _isolation(places: list, i: int, grid: dict) -> int:
    x, y, d = places[i]
    best = 999
    for gx in range(x // 64 - 2, x // 64 + 3):
        for gy in range(y // 64 - 2, y // 64 + 3):
            for j in grid.get((gx, gy), []):
                if j == i:
                    continue
                x2, y2, d2 = places[j]
                dx = max(0, x2 - (x + d["w"]), x - (x2 + d2["w"]))
                dy = max(0, y2 - (y + d["h"]), y - (y2 + d2["h"]))
                best = min(best, max(dx, dy))
    return best


def candidates(min_gap: int = 25) -> list[dict]:
    """Homes with a garage (no basement of their own, 70-320 squares) with no other building within min_gap."""
    data = houses.scan()
    places = [(x, y, d) for d in data["items"] for (x, y) in d["places"]]
    grid: dict = {}
    for i, (x, y, _) in enumerate(places):
        grid.setdefault((x // 64, y // 64), []).append(i)
    out = []
    for i, (x, y, d) in enumerate(places):
        if d["type"] != "home" or d["garage"] < 12 or d["basement"] or not (70 <= d["area"] <= 320):
            continue
        gap = _isolation(places, i, grid)
        if gap >= min_gap:
            out.append({"x": x, "y": y, "w": d["w"], "h": d["h"], "gap": gap, "design": d["id"],
                        "title": d.get("title"), "title_en": d.get("title_en"), "cars": houses._cars(d["garage"]),
                        "floors": d["floors"]})
    out.sort(key=lambda c: -c["gap"])
    return out


def _ground_square(c: dict) -> tuple[int, int] | None:
    for (px, py) in ((c["x"] + c["w"] // 2, c["y"] + c["h"] // 2), (c["x"] + 1, c["y"] + 1)):
        b = placement.building_at(px, py)
        if b and b.get("ground"):
            g = b["ground"][0]
            return g[0], g[1]
    return None


def best_spot(name: str, c: dict) -> dict | None:
    sq = _ground_square(c)
    if not sq:
        return None
    r = placement.house_stair_spots(name, sq[0], sq[1])
    good = []
    for s in r["spots"]:
        if s["status"] == "block" or not all(w.startswith(OK_WARNINGS) for w in s.get("warnings", [])):
            continue
        m = next((re.search(r"кімната: ([^)]+)\)", w) for w in s.get("warnings", []) if "кімната: " in w), None)
        rooms = [r.strip() for r in m.group(1).split(",")] if m else []
        if len(set(rooms)) > 1:
            continue  # stairs across two rooms: they would cut through a wall line
        room = rooms[0] if rooms else ""
        rank = ROOM_PREF.index(room) if room in ROOM_PREF else len(ROOM_PREF)
        good.append((rank, s["x"], s["y"], room, s))
    if not good:
        return None
    good.sort(key=lambda g: g[:3])
    rank, x, y, room, s = good[0]
    return {"x": x, "y": y, "room": room, "spots": len(good), "warnings": s.get("warnings", [])}


def _room_uk(room: str) -> str:
    v = houses.ROOMS_UK.get(room)
    return v[0] if isinstance(v, (tuple, list)) else (v or room)


def kits(name: str, limit: int = 20, min_gap: int = 25) -> dict:
    """Ready house + bunker kits for basement `name`, the most secluded houses first (cached)."""
    key = f"kits_{name}_{min_gap}_v3.json"  # v3: houses carry title_en
    cache = CACHE / key
    if cache.exists():
        items = json.loads(cache.read_text(encoding="utf-8"))
    else:
        t = time.time()
        items = []
        towns = None
        try:
            from . import editor_api
            towns = editor_api.towns()
        except Exception:  # noqa: BLE001
            towns = None
        seen = set()
        for c in candidates(min_gap):
            if (c["x"], c["y"]) in seen:
                continue
            seen.add((c["x"], c["y"]))
            try:
                spot = best_spot(name, c)
            except Exception:  # noqa: BLE001
                spot = None
            if not spot:
                continue
            town = placement._town(c["x"], c["y"]) if towns is not None else None
            town_en = placement._town(c["x"], c["y"], en=True) if towns is not None else None
            items.append({**c, "basement": name, "stairs": {"x": spot["x"], "y": spot["y"]}, "room": spot["room"],
                          "stair_spots": spot["spots"], "town": town, "town_en": town_en})
        CACHE.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    bunker = placement._titles().get(name, {}) if hasattr(placement, "_titles") else {}
    for k in items:
        k["room_uk"] = _room_uk(k["room"])
        k["kit_title"] = f"{k.get('title')} + {bunker.get('title', name)}"
        k["kit_title_en"] = f"{k.get('title_en') or k.get('title')} + {bunker.get('title_en', name)}"
        k["info"] = [f"Будинок стоїть окремо: найближча інша будівля за {k['gap']} клітинок"
                     + (f", найближче місто — {k['town']}" if k.get("town") else ""),
                     f"Гараж на {k['cars']} маш.; поверхів: {k['floors']}",
                     f"Сходи вниз — у кімнаті «{_room_uk(k['room'])}» "
                     f"({k['stairs']['x']}, {k['stairs']['y']}); можливих місць для сходів: {k['stair_spots']}"]
        k["info_en"] = [f"The house stands apart: the nearest other building is {k['gap']} squares away"
                        + (f", nearest town: {k['town_en']}" if k.get("town_en") else ""),
                        f"Garage for {k['cars']} car{'s' if k['cars'] != 1 else ''}; floors: {k['floors']}",
                        f"Stairs down in the {k['room']} ({k['stairs']['x']}, {k['stairs']['y']}); "
                        f"possible stair spots: {k['stair_spots']}"]
    return {"basement": name, "total": len(items), "items": items[:limit]}


def place(mod_id: str, name: str, house_x: int, house_y: int) -> dict:
    """Put the kit for the house at house_x,house_y (its corner as kits() gives it) into a project."""
    from . import editor_api
    k = next((k for k in kits(name, limit=10_000)["items"] if k["x"] == house_x and k["y"] == house_y), None)
    if not k:
        raise ValueError("Немає такого комплекту: спершу editor_kits")
    return editor_api.project_add(mod_id, name, k["stairs"]["x"], k["stairs"]["y"], False)
