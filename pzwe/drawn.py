"""In-game check of what a project draws on the map: ground, trees and things, roads, fences.

The game is asked for up to 60 squares round one place, and its tiles are compared with those in the mod's own cells.
"""
from __future__ import annotations

from . import decor, ground, house_copy, lotbin, placement, roads, tileprops

C, NEAR, SQUARES = 256, 28, 60
# the game puts its own plants and dirt over these while loading
NATURE = ("blends_grassoverlays", "blends_natural", "jumbo_tree", "f_", "vegetation_", "e_", "d_")


def _candidates(p: dict) -> list[tuple[int, int, int]]:
    out = []
    for q in p.get("lines", []):
        pl = roads.plan({**p, "lines": [q]})
        mid = q["points"][len(q["points"]) // 2]
        rows = [(x, y, 0) for x, y in pl["road"]] + list(pl["fence"]) + list(pl["deck"])
        out += sorted(set(rows), key=lambda s: abs(s[0] - mid[0]) + abs(s[1] - mid[1]))
    out += [s[:3] for q in p.get("decor", []) for s in decor.squares(q)]
    for (cx, cy), r in ground.rasters(p).items():
        out += [(cx * C + i % C, cy * C + i // C, 0) for i, v in enumerate(r) if v]
    return out


def has_any(p: dict) -> bool:
    return bool(p.get("lines") or p.get("decor") or p.get("ground") or p.get("new_map"))


def spots(p: dict, mod_dir) -> tuple[tuple[int, int, int], dict]:
    """Where the player stands and what the game should have: {(x, y, z): tiles}."""
    maps = [d for d in (mod_dir / "42" / "media" / "maps").glob("*") if d.is_dir()]
    loaded: dict = {}

    def tiles(x, y, z):
        c = (x // C, y // C)
        if c not in loaded:
            d = next((m for m in maps if (m / f"{c[0]}_{c[1]}.lotheader").exists()), None)
            loaded[c] = lotbin.load(d, *c)[1] if d else None
        v = house_copy._get(loaded[c], x % C, y % C, z) if loaded[c] else None
        return v[1] if v else []

    if p.get("new_map") and p.get("spawn_points"):  # a whole map: what lies round its spawn point
        ax, ay = p["spawn_points"][0]["x"], p["spawn_points"][0]["y"]
        todo = [(x, y, 0) for x in range(ax - NEAR, ax + NEAR + 1) for y in range(ay - NEAR, ay + NEAR + 1) if tiles(x, y, 0)]
    else:
        todo = _candidates(p)
        ax, ay, _ = todo[0]
    near = list(dict.fromkeys(s for s in todo if abs(s[0] - ax) <= NEAR and abs(s[1] - ay) <= NEAR))
    want = {s: tiles(*s) for s in near[::max(1, len(near) // SQUARES)][:SQUARES]}
    for r in range(NEAR):
        for x in range(ax - r, ax + r + 1):
            for y in range(ay - r, ay + r + 1):
                t = tiles(x, y, 0) if max(abs(x - ax), abs(y - ay)) == r else []
                if t and not any(tileprops.is_water(v) or tileprops.blocks(v) for v in t):
                    return (x, y, 0), want
    return (ax, ay, 0), want


def result(want: dict, vals: dict) -> dict:
    """-> {ok, squares, right}; squares the game had not loaded do not count."""
    n = right = 0
    for (x, y, z), ts in want.items():
        got = vals.get(f"sq {x},{y},{z}")
        if got in (None, "nil"):
            continue
        n += 1
        mine = [t for t in ts if not t.startswith(NATURE)]
        right += all(t in str(got).split(",") for t in mine)
    return {"ok": bool(n) and right >= 0.9 * n, "squares": n, "right": right}
