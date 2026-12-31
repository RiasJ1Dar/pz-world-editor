"""Biome maps of the cells a project changes: media/maps/<map>/maps/biomemap_X_Y.png.

When a chunk is made for the first time, the game's world generator plants trees, bushes and grass on natural ground
by the red channel of this picture (one pixel is one square; green is the foraging zone). It takes the picture from
the first map that has it (BiomeMap.getRaster), and a mod's map goes first. So big trees grew again on cleared areas.
Here the game's picture is copied and the squares the project works on get a value without a biome: the generator
leaves them alone, and what the map file has there stays. (Value 254, bare dirt, would delete the author's own trees.)
"""
from __future__ import annotations

import shutil
from pathlib import Path

from PIL import Image, ImageChops, PngImagePlugin

from . import basecell, bigmap, decor, ground, newmap, roads

WOOD, TOWN = 230, 115  # a mixed forest; a town, for the foraging of painted grass where water was
BARE = 64  # biome_map_config: a foraging zone without a biome
# a big tree is a group of 5x5 squares laid out from its north-west corner, with the trunk in the middle (features/tree):
# one that starts two squares outside would still stand on the area
REACH = 2
C = 256
MARK = "PZ World Editor"


def bare_rects(p: dict) -> list[list[int]]:
    """World rectangles the generator must leave alone: cleared areas, lots of demolished houses, new houses."""
    out = [list(a["rect"]) for a in p.get("cleared", [])]
    out += [list(d["bbox"]) for d in p.get("demolished", []) if d.get("bbox")]
    out += [[x, y, w + 1, h + 1] for x, y, w, h in (m["bbox"] for m in p.get("moved", []) if m.get("bbox"))]
    out += [[x, y, 1, 1] for q in p.get("decor", []) for x, y, z, _ in decor.squares(q) if z == 0]
    return [[x - REACH, y - REACH, w + REACH, h + REACH] for x, y, w, h in out]


def _painted(p: dict, all_: dict, cx: int, cy: int) -> dict[str, Image.Image] | None:
    """Masks of a cell: painted forest, water, roads, all other ground, and what must stay bare next to it."""
    near = {(i, j): all_[cx + i, cy + j] for i in (0, 1) for j in (0, 1) if (cx + i, cy + j) in all_}
    if not near:
        return None
    wood = {ground.KINDS[ground.FOREST][0]}
    water = {v for v in range(1, 256) if v < ground.OWN and v == ground.KINDS[ground.WATER][0]
             or 0 <= v - ground.OWN < len(p["ground"].get("tiles", [])) and ground.is_water(p, v)}
    road = {v for v in range(1, 256) if v >= ground.OWN or (v in ground.BY_CODE and ground.KINDS[ground.BY_CODE[v]][1][0] == ground.S)} - water
    big = Image.new("L", (C + REACH, C + REACH))  # with the first squares of the cells to the south and east
    for (i, j), r in near.items():
        big.paste(Image.frombytes("L", (C, C), r), (i * C, j * C))

    def mask(test) -> Image.Image:
        return big.point([255 if test(v) else 0 for v in range(256)])
    other = mask(lambda v: v and v not in wood)
    bare = other
    for i in range(REACH + 1):
        for j in range(REACH + 1):
            shift = Image.new("L", big.size)
            shift.paste(other, (-i, -j))
            bare = ImageChops.lighter(bare, shift)
    out = {"wood": mask(lambda v: v in wood), "water": mask(lambda v: v in water), "road": mask(lambda v: v in road),
           "any": mask(bool), "bare": bare}
    return {k: v.crop((0, 0, C, C)) for k, v in out.items()}


def _ours(f: Path) -> bool:
    with Image.open(f) as im:
        return im.info.get("Software") == MARK


def update(folder: Path, p: dict, map_folder: str = "Muldraugh, KY", only: set | None = None) -> int:
    """Write the pictures of the cells the project works on and take away those not needed. Returns their number."""
    d, world = folder / "maps", basecell.world(p, map_folder)
    rects = bare_rects(p)
    todo = {(cx, cy) for x, y, w, h in rects for cx in range(x // C, (x + w - 1) // C + 1)
            for cy in range(y // C, (y + h - 1) // C + 1)}
    p = roads.merged(p)
    painted = ground.rasters(p)
    todo |= {(cx - i, cy - j) for cx, cy in painted for i in (0, 1) for j in (0, 1)} | newmap.own_cells(p)
    if only is not None:
        todo &= only
    names = {f"biomemap_{cx}_{cy}.png": (cx, cy) for cx, cy in todo}
    for f in d.glob("biomemap_*.png") if d.is_dir() and only is None else ():
        if f.name not in names and _ours(f):
            f.unlink()
    n = 0
    for name, (cx, cy) in names.items():
        game = basecell.folder(world, cx, cy)
        if not game or not (game / "maps" / name).exists():
            continue
        same = (d / name).exists() and (d / name).stat().st_mtime_ns == (game / "maps" / name).stat().st_mtime_ns
        if not same and (d / name).exists() and not _ours(d / name):
            continue
        if game.parent.name == bigmap.DIR and not any((cx + i, cy + j) in painted for i in (0, 1) for j in (0, 1)) \
                and not any(x < cx * C + C and x + w > cx * C and y < cy * C + C and y + h > cy * C for x, y, w, h in rects):
            a, b = game / "maps" / name, d / name  # nobody changed anything here
            if not same:
                d.mkdir(parents=True, exist_ok=True)
                shutil.copy2(a, b)
            n += 1
            continue
        with Image.open(game / "maps" / name) as im:
            red, green, blue = im.convert("RGB").split()
        m = _painted(p, painted, cx, cy)
        if m:
            was_wet = ImageChops.multiply(green.point(lambda v: 255 if v == 0 else 0), m["any"])
            dry = red.point(lambda v: v if v == 0 else BARE)
            red.paste(dry, mask=m["bare"])
            red.paste(BARE, mask=m["any"])
            red.paste(WOOD, mask=ImageChops.subtract(m["wood"], m["bare"]))
            green.paste(TOWN, mask=was_wet)
            for part, v in (("wood", WOOD), ("road", BARE), ("water", 0)):
                green.paste(v, mask=m[part])
            red.paste(0, mask=m["water"])
        for x, y, w, h in rects:
            box = [max(0, x - cx * C), max(0, y - cy * C), min(C, x + w - cx * C), min(C, y + h - cy * C)]
            if box[0] < box[2] and box[1] < box[3]:
                # water keeps its value: the generator needs to know it
                part = red.crop(box)
                red.paste(part.point(lambda v: v if v == 0 else BARE), box[:2])
        info = PngImagePlugin.PngInfo()
        info.add_text("Software", MARK)
        d.mkdir(parents=True, exist_ok=True)
        Image.merge("RGB", (red, green, blue)).save(d / name, pnginfo=info, optimize=True)
        n += 1
    if d.is_dir() and not any(d.iterdir()):
        d.rmdir()
    return n
