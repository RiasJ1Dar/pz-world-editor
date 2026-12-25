"""Churches: a nave with rows of pews and, where the building is big enough, a bell tower with stairs to the top, a pointed roof and a
cross. A small one gets a turret and a spire on its ridge. The front of the drawing is the south."""
from __future__ import annotations

import math

from . import plangen, plans

T = "location_community_church_small_01_"
LOOKS = {
    "plaster": {"outer": T + "4", "sheet": "roofs_30_01", "door_out": T + "64", "door_in": T + "64", "window": "fixtures_windows_01_24"},
    "white": {"outer": T + "0", "sheet": "roofs_30_02", "door_out": T + "64", "door_in": T + "64", "window": "fixtures_windows_01_24"},
    "stone": {**plangen.STYLES["stone"], "door_out": T + "64", "door_in": T + "64"},
    "brick": {**plangen.STYLES["brick"], "door_out": T + "64", "door_in": T + "64"},
}
WIDE, DEEP = 3, 5  # the tower: two flights of stairs side by side with a passage between them
MIN = (9, 13)      # a smaller building has no room for it
CROSS = {"S": T + "37", "E": T + "36"}
TURRET = (T + "35", T + "34")


def _spot(inside: set, w: int) -> tuple[int, int] | None:
    """Where the tower stands: at the front, as near to the middle as the outline lets it."""
    best = None
    for x in range(w - WIDE + 1):
        low = {max((q[1] for q in inside if q[0] == i), default=-1) for i in range(x, x + WIDE)}
        y = min(low) - DEEP + 1
        if len(low) == 1 and all((i, j) in inside for i in range(x, x + WIDE) for j in range(y, y + DEEP)):
            cost = (abs(x + WIDE / 2 - w / 2) - y, x)
            if best is None or cost < best[0]:
                best = (cost, (x, y))
    return best and best[1]


def design(w: int, h: int, seed: int = 1, cells: set | None = None, name: str = "") -> dict:
    """A church w x h (cells: its outline), without furniture."""
    inside = set(cells) if cells else {(x, y) for x in range(w) for y in range(h)}
    whole = len(inside) == w * h
    s = plangen.Sheet(w, h)
    look = ("plaster", "white", "stone", "plaster", "brick")[seed % 5]
    spot = _spot(inside, w) if w >= MIN[0] and h >= MIN[1] else None
    g: dict = {q: "church" for q in inside}
    if spot:
        x, y = spot
        top = max(2, math.ceil(1 + (min(w, h) + 1) // 2 / 6))  # higher than the ridge of the nave
        for z in range(top + 1):
            s.room(z, f"hall#{z}", x, y, WIDE, DEEP)
            if z < top:
                s.stair(z, x if z % 2 == 0 else x + WIDE - 1, y)
        g = {q: k for q, k in g.items() if q not in s.at[0]}
        if whole:  # beside the tower: the priest's room and a store
            for q in g:
                if q[1] >= y:
                    g[q] = "officechurch" if q[0] < x else "storage"
        s.at[0].update(g)
        s.door(0, "hall#0", "church")
        s.gate(0, "hall#0", "S")
    else:
        back = 3 if whole and h >= 10 else 0
        for q in g:
            if q[1] < back:
                g[q] = "officechurch" if q[0] < w - 2 or w < 7 else "storage"
        s.at[0] = g
        s.gate(0, "church", "S")
    if {"church", "officechurch"} <= set(g.values()):
        s.door(0, "church", "officechurch")
    if {"church", "storage"} <= set(g.values()):
        s.door(0, "church", "storage")
    deep = h - DEEP if spot else h
    p = s.plan(name or f"Церква {w}×{h}", "brick", "gable" if whole else "hip", high="hip", ridge=("NS" if deep >= w * .8 else "EW") if whole else "")
    p["style"] |= {k: v for k, v in LOOKS[look].items() if k != "sheet"}
    p["roof"]["sheet"] = LOOKS[look]["sheet"]
    return plans.clean(p)


def crown(p: dict) -> dict:
    """The cross of a finished church, whichever way it looks: on the roof and the wall of its tower, or a turret with a spire."""
    top = max(int(z) for z in p["levels"])
    here = [(x, y) for y, row in enumerate(p["levels"][str(top)]) for x, v in enumerate(row) if v]
    x0, y0, x1, y1 = min(q[0] for q in here), min(q[1] for q in here), max(q[0] for q in here), max(q[1] for q in here)
    x, y = (x0 + x1) // 2, (y0 + y1) // 2
    w, h = x1 - x0 + 1, y1 - y0 + 1
    more = []
    if top:
        more += [[x, y, top + 1, TURRET[0]], [x, y, top + 2, TURRET[1]]]
        ground = p["levels"]["0"]
        out = lambda i, j: not (0 <= i < p["w"] and 0 <= j < p["h"] and ground[j][i])  # noqa: E731
        if h > w and out(x, y1 + 1):
            more.append([x, y1 + 1, 1, CROSS["S"]])
        elif w > h and out(x1 + 1, y):
            more.append([x1 + 1, y, 1, CROSS["E"]])
    elif min(w, h) >= 5:
        high = 1 + max(1, math.ceil(min(w, h) // 2 / 6))
        more += [[x, y, high, TURRET[0]], [x, y, high + 1, TURRET[1]]]
    return plans.clean({**p, "extra": [*(q for q in p.get("extra", []) if q[3] not in (*TURRET, *CROSS.values())), *more]})
