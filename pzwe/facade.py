"""What a drawn house of a real town looks like from outside: walls, windows, front doors and the roof.

The colour, the material and the roof of the data of OpenStreetMap come first. They are rare (in Ternopil one house in a hundred has
any of them), so the rest get a look that is likely for their kind, height and wealth, and blocks of flats of one quarter are alike.
The plan of the house stays as it is: h["look"] = {"outer", "window", "door_out", "roof": {"type", "sheet"}}.
"""
from __future__ import annotations

import re

E = "walls_exterior_"
# group -> {outer wall: its colour}
WALLS = {
    "plaster": {"location_shop_mall_01_0": (235, 233, 222), "walls_commercial_01_48": (212, 213, 193), "walls_commercial_03_16": (196, 188, 157),
                "walls_commercial_03_48": (141, 135, 123), "walls_commercial_03_32": (107, 99, 96), "walls_commercial_03_0": (122, 102, 84),
                E + "house_02_84": (188, 151, 109), E + "house_01_0": (142, 148, 166)},
    "brick": {E + "house_01_16": (124, 80, 38), E + "house_01_4": (145, 105, 97), E + "house_02_64": (109, 52, 23), E + "house_02_36": (154, 124, 76),
              E + "house_02_16": (121, 111, 105), E + "house_01_52": (89, 62, 43)},
    "stone": {E + "house_02_0": (162, 153, 135), E + "house_02_4": (182, 152, 116), E + "house_02_48": (187, 174, 152)},
    "siding": {E + "house_01_32": (209, 206, 202), E + "house_02_32": (197, 187, 156), E + "house_02_20": (137, 152, 163), E + "house_02_68": (172, 136, 127),
               E + "house_02_80": (147, 158, 141), E + "house_01_48": (126, 113, 98)},
    "wood": {E + "wooden_01_24": (103, 70, 36), E + "wooden_01_28": (93, 77, 60), E + "wooden_01_0": (101, 41, 21)},
    "metal": {"industry_01_0": (204, 196, 173)},
}
GROUP = {w: g for g, ws in WALLS.items() for w in ws}
COLOUR = {w: c for ws in WALLS.values() for w, c in ws.items()}
MATERIAL = {"brick": "brick", "bricks": "brick", "clinker": "brick", "stone": "stone", "limestone": "stone", "sandstone": "stone", "granite": "stone", "wood": "wood",
            "timber_framing": "wood", "log": "wood", "metal": "metal", "steel": "metal", "sheet_metal": "metal", "plaster": "plaster", "concrete": "plaster",
            "cement_block": "plaster", "panel": "plaster", "reinforced_concrete": "plaster", "plastic": "siding", "vinyl": "siding", "siding": "siding"}
SHEETS = {"roofs_30_01": (57, 65, 72), "roofs_30_02": (72, 60, 57), "roofs_30_03": (214, 212, 212), "roofs_30_05": (50, 62, 46), "roofs_30_06": (96, 94, 87),
          "roofs_30_07": (123, 96, 81), "roofs_30_08": (82, 94, 82), "roofs_30_09": (133, 85, 89), "roofs_30_10": (78, 45, 35)}
ROOF_OF = {"tin": "roofs_30_03", "slate": "roofs_30_06", "eternit": "roofs_30_06", "asbestos": "roofs_30_06", "concrete": "roofs_30_06", "wood": "roofs_30_10",
           "copper": "roofs_30_08", "roof_tiles": "roofs_30_02"}
SHAPES = {"gabled": "gable", "half-hipped": "hip", "hipped": "hip", "pyramidal": "hip", "side_hipped": "hip", "mansard": "hip", "gambrel": "gable", "saltbox": "gable",
          "skillion": "shed", "flat": "flat"}
# what stands beside what: windows and the front door of a group
REST = {"plaster": ("fixtures_windows_01_24", "fixtures_doors_01_44"), "brick": ("fixtures_windows_01_24", "fixtures_doors_01_44"),
        "stone": ("fixtures_windows_01_0", "fixtures_doors_02_4"), "siding": ("fixtures_windows_01_24", "fixtures_doors_01_44"),
        "wood": ("fixtures_windows_01_0", "fixtures_doors_01_4"), "metal": ("fixtures_windows_01_32", "fixtures_doors_01_52")}
CSS = {"white": (245, 245, 245), "silver": (192, 192, 192), "gray": (128, 128, 128), "grey": (128, 128, 128), "black": (20, 20, 20), "red": (170, 40, 35), "maroon": (110, 20, 20),
       "brown": (120, 72, 40), "yellow": (225, 200, 110), "orange": (215, 130, 60), "beige": (225, 210, 175), "cream": (235, 225, 190), "green": (70, 110, 70),
       "lightgreen": (160, 200, 160), "blue": (80, 105, 160), "lightblue": (165, 190, 215), "pink": (215, 165, 165), "olive": (110, 110, 50), "purple": (120, 80, 120)}
W = lambda **q: [(w, k) for name, k in q.items() for w in [next(v for v in COLOUR if v.endswith(name))]]  # noqa: E731
HOMES = {"rich": W(mall_01_0=5, house_02_84=4, commercial_03_16=4, house_02_48=3, house_02_4=2, house_02_36=2, house_01_0=1),
         "poor": W(house_02_36=4, house_02_0=3, commercial_03_48=3, house_01_16=3, house_02_16=2, house_02_32=2, house_01_48=1, house_02_20=1, house_02_80=1, wooden_01_28=1),
         "": W(mall_01_0=3, commercial_03_16=4, house_02_36=4, house_02_64=3, house_02_0=3, house_02_84=2, house_01_4=2, house_02_32=2, house_01_32=1, house_02_68=1, house_02_80=1,
               house_02_20=1, commercial_01_48=1)}
FLATS = {"new": W(mall_01_0=4, commercial_03_16=3, house_02_84=3, commercial_01_48=2, house_01_0=1), "panel": W(commercial_03_48=5, commercial_03_16=2, commercial_01_48=2, mall_01_0=1),
         "brick": W(house_02_36=4, house_02_0=3, house_02_64=3, commercial_03_48=2)}
WORK = W(mall_01_0=3, commercial_03_16=4, commercial_01_48=2, house_02_36=2, house_02_64=2, commercial_03_48=2, house_01_0=1)
WORKS = W(industry_01_0=5, commercial_03_48=3, house_02_16=1, house_02_64=1)
ROOFS = {"rich": [("roofs_30_02", 3), ("roofs_30_10", 3), ("roofs_30_09", 2), ("roofs_30_01", 2)], "poor": [("roofs_30_06", 8), ("roofs_30_02", 1), ("roofs_30_08", 1)],
         "": [("roofs_30_06", 5), ("roofs_30_02", 2), ("roofs_30_09", 2), ("roofs_30_10", 2), ("roofs_30_08", 2), ("roofs_30_01", 1)]}
QUARTER = 160  # squares: blocks of flats that were built together


def colour(text: str | None) -> tuple[int, int, int] | None:
    """A colour of the data: a name or #rrggbb."""
    s = re.sub(r"[\s_-]", "", (text or "").split(";")[0].casefold())
    if m := re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", s):
        v = m[1] if len(m[1]) == 6 else "".join(c * 2 for c in m[1])
        return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
    return CSS.get(s) or CSS.get(s.replace("light", "").replace("dark", ""))


def nearest(rgb: tuple, among: dict) -> str:
    """The name of the nearest colour; the eye sees green best and blue worst."""
    return min(among, key=lambda k: (sum(w * (a - b) ** 2 for w, a, b in zip((3, 5, 1), rgb, among[k])), k))


def _pick(pool: list, luck) -> str:
    return luck.choices([w for w, _ in pool], [k for _, k in pool])[0]


def likely(kind: str, floors: int, rich: str, x: int, y: int, luck) -> str:
    """An outer wall for a house nobody has described."""
    if kind == "flats":
        pool = FLATS["new" if rich == "rich" else "panel" if floors >= 7 else "brick"]
        first = _pick(pool, luck.at(x // QUARTER, y // QUARTER, floors >= 7, len(rich)))
        return first if luck.at(x, y).random() < .7 else _pick(pool, luck)
    luck.at(x, y)
    return _pick(HOMES.get(rich, HOMES[""]) if kind[:5] == "house" or kind == "shed" else WORKS if kind in ("industrial", "warehouse") else WORK, luck)


def told(tags: dict) -> tuple[str | None, dict]:
    """(outer wall, roof) as far as the data tells."""
    group = MATERIAL.get((tags.get("building:material") or "").split(";")[0].strip().casefold())
    rgb = colour(tags.get("building:colour") or tags.get("building:color"))
    among = WALLS[group] if group else {w: c for w, c in COLOUR.items() if GROUP[w] in ("plaster", "brick", "siding")}
    wall = nearest(rgb, among) if rgb else next(iter(among)) if group else None
    roof, over = {}, colour(tags.get("roof:colour") or tags.get("roof:color"))
    if over:
        roof["sheet"] = nearest(over, SHEETS)
    elif s := ROOF_OF.get(tags.get("roof:material", "")):
        roof["sheet"] = s
    if s := SHAPES.get(tags.get("roof:shape", "")):
        roof["type"] = s
    return wall, roof


def dress(mine: list[dict], tags: dict, rich: str, luck) -> None:
    """Give the pieces of one building one look. A church and a row of garages keep their own."""
    mine = [h for h in mine if h.get("own")]
    if not mine:
        return
    big = max(mine, key=lambda h: (h["bbox"][2] * h["bbox"][3] * h["floors"], h["bbox"]))
    kind, *serve = big["own"][0].split("+")
    if kind == "boxes" or "church" in serve:
        return
    wall, roof = told(tags)
    x, y = big["bbox"][:2]
    wall = wall or likely(kind, big["floors"], rich or "", x, y, luck)
    window, door = REST[GROUP[wall]]
    if "sheet" not in roof:
        roof["sheet"] = _pick(ROOFS.get(rich or "", ROOFS[""]) if kind[:5] == "house" or kind == "shed" else ROOFS["poor"], luck.at(x, y, 1))
    for h in mine:
        k, *also = h["own"][0].split("+")
        if k == "boxes" or "church" in also:
            continue
        over = dict(roof)
        if k == "flats" or h["floors"] > 3 or len(mine) > 1 and over.get("type") != "flat":  # flat roofs people walk on; slopes of pieces would not meet
            over.pop("type", None)
        h["look"] = {"outer": wall, "window": window, "door_out": door, "roof": over}
