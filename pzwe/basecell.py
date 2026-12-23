"""What lies under the project's edits: a cell of the game's map or, on a map made from nothing, bare grass.

A map is named by a string: "Muldraugh, KY", or with the cells of the project's own map after a line break:
"Muldraugh, KY\\n8,4,2,2,0,7,grass_dark" (cells x, y, w, h; alone; zombie density; ground). It goes wherever a map's folder
name goes, caches included; folder() says where a cell's files are. Bare cells are written once and only read after that,
so everything that reads a game cell reads them the same way.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from .config import GAME_MAPS, ZOMBOID_ROOT

MAP = "Muldraugh, KY"
BLANK_DIR = ZOMBOID_ROOT / "temp" / "worlded-blank-cells"
C = 256
FIELD = (64, 141, 64)  # biome map of a meadow: nothing is planted, the foraging of farmland


def world(p: dict | None, map_folder: str | None = None) -> str:
    """The name of the project's map."""
    name = map_folder or (p or {}).get("map") or MAP
    m = (p or {}).get("new_map")
    if not m or "\n" in name:
        return name
    return f"{name}\n" + ",".join(map(str, [*m["cells"], int(bool(m.get("alone"))), int(m.get("density", 0)), m.get("ground", "grass_dark"), "/".join(m.get("shape") or []),
                                       "/".join(f"{x}_{y}" for x, y in m.get("road", [])), _base(p)]))


def _base(p: dict) -> str:
    from . import bigmap
    return str(bigmap.folder(p) or "") if p.get("mod_id") else ""


@lru_cache(maxsize=64)
def parse(name: str) -> tuple[str, dict | None]:
    game, _, own = name.partition("\n")
    if not own:
        return game, None
    x, y, w, h, alone, density, floor, shape, road, base = (own + ",").split(",", 9)
    return game, {"x": int(x), "y": int(y), "w": int(w), "h": int(h), "alone": alone == "1", "density": int(density), "ground": floor, "shape": shape.split("/") if shape else None,
                  "road": frozenset(tuple(map(int, v.split("_"))) for v in road.split("/") if v), "base": base.rstrip(",")}


def game_dir(name: str) -> Path:
    return GAME_MAPS / parse(name)[0]


def is_own(name: str, cx: int, cy: int) -> bool:
    m = parse(name)[1]
    if m and (cx, cy) in m["road"]:
        return True
    return bool(m) and m["x"] <= cx < m["x"] + m["w"] and m["y"] <= cy < m["y"] + m["h"] and (not m["shape"] or m["shape"][cy - m["y"]][cx - m["x"]] == "1")


def in_game(name: str, cx: int, cy: int) -> bool:
    """A cell of the game that is in the world with this map."""
    game, m = parse(name)
    return not (m and m["alone"]) and (GAME_MAPS / game / f"{cx}_{cy}.lotheader").exists()


def has(name: str, cx: int, cy: int) -> bool:
    return is_own(name, cx, cy) or in_game(name, cx, cy)


def folder(name: str, cx: int, cy: int) -> Path | None:
    """The folder with the three files of the cell and maps/biomemap_X_Y.png."""
    if is_own(name, cx, cy):
        m = parse(name)[1]
        if m["base"] and (Path(m["base"]) / f"{cx}_{cy}.lotheader").exists():
            return Path(m["base"])
        return blank(cx, cy, m["density"], m["ground"])
    return game_dir(name) if in_game(name, cx, cy) else None


def blank_header(density: int = 0):
    from .lotsrc import Header, density_text
    return Header(version=1, tiles=[], min_level=0, max_level=0, rooms=[], buildings=[], density_text=density_text(bytes([density]) * 1024))


def blank(cx: int, cy: int, density: int = 0, floor: str = "grass_dark") -> Path:
    """A cell of plain ground, one level, without rooms."""
    from PIL import Image

    from . import ground, lotbin, lotsrc
    d = BLANK_DIR / f"{floor}-{density}"
    if (d / f"{cx}_{cy}.lotheader").exists():
        return d
    code, chunks = ground.KINDS[floor][0], []
    for i in range(lotbin.CHUNKS):
        x0, y0 = cx * C + i // 32 * 8, cy * C + i % 32 * 8
        chunks.append({x * 8 + y: (-1, ground.fresh({}, code, x0 + x, y0 + y)) for x in range(8) for y in range(8)})
    (d / "maps").mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (C, C), FIELD).save(d / "maps" / f"biomemap_{cx}_{cy}.png", optimize=True)
    pk = lotsrc.Pack(1, 0, 0, chunks)
    tmp = d / f"tmp-{cx}-{cy}"  # the header comes last: a cell with a header is whole
    lotbin.save(tmp, cx, cy, blank_header(density), pk)
    for f in sorted(tmp.iterdir(), key=lambda f: f.suffix == ".lotheader"):
        f.replace(d / f.name)
    tmp.rmdir()
    return d
