"""Tiles that are not in the game: the project's own pictures, and the tiles of other mods on this computer.

Own tiles live in the project ("own_tiles"): {set, number, count, things: [{name, kind, copy, at, files}]}. A thing is
one to eight pictures (its turned variants; a door has four: west, north, west open, north open) that behave like a
tile of the game (`copy`: its walls, container, light, material…). A picture is a 128×256 frame, the way the game
draws one square; the frames are kept in own-tiles\\<hash>.png of the mod folder, so undo always finds them.
A tile is called <set>_<number>; numbers are never given twice, so saves and placed things keep the right picture.

Saving the mod writes 42\\media\\<set>.tiles ("tdef" 1), 42\\media\\texturepacks\\<set>.pack ("PZPK" 1) and the lines
pack= and tiledef=<set> <number 100-8189> of mod.info; for doors also common\\media\\depthmaps\\DEPTH_<set>.png (how near
each pixel is: without it the game cuts an open door down to a line) and tileGeometry.txt, which makes the game read it. Tiles of other mods are not copied: the mod requires theirs.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import struct
import zlib
from functools import lru_cache
from pathlib import Path

from PIL import Image

from . import tileprops
from .config import GAME_DIR

KINDS = {"container": "Контейнер", "obstacle": "Перешкода", "lamp": "Світло", "door": "Двері"}
FRAME = (128, 256)
FLOOR_Y = 246          # where the bottom of a thing in the middle of its square is drawn
TILES_MAX, PICTURES_MAX = 512, 8
NUMBER = (100, 8189)   # tiledef= numbers the game leaves to mods
ATLAS_W, ATLAS_H = 2048, 8192
SOURCES = "own-tiles"  # the folder with the frames in the mod
_SET = re.compile(r"[A-Za-z0-9_]{0,63}[A-Za-z0-9]$")
# properties of the copied tile that belong to its own picture or item, not to how it behaves
_NOT_COPIED = re.compile(r"CustomItem|GroupName|SnowTile|BurntTile|Facing|[NSEW]offset|SpriteGridPos|PaintingType|IsPaintable$")


# ------------------------------------------------------------------ pictures

def open_picture(data: bytes) -> Image.Image:
    try:
        im = Image.open(io.BytesIO(data))
        if im.width > 4096 or im.height > 4096:
            raise ValueError("Картинка завелика: щонайбільше 4096×4096.")
        return im.convert("RGBA")
    except (OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("Це не картинка (потрібен PNG, JPG або WebP).") from None


def fit(data: bytes, size: int = 100, up: int = 0) -> Image.Image:
    """A picture as a frame of one square: a ready 128×256 frame stays as it is; any other picture is cut to what is
    drawn on it, scaled (size: its width in % of the square's) and stood in the middle of the square, `up` pixels up."""
    im = open_picture(data)
    size, up = max(10, min(int(size), 100)), max(-20, min(int(up), 200))
    if im.size == FRAME and size == 100 and up == 0:
        return im
    box = im.getchannel("A").getbbox()
    if not box:
        raise ValueError("Картинка порожня: на ній усе прозоре.")
    im = im.crop(box)
    k = min(FRAME[0] * size / 100 / im.width, (FRAME[1] - 8) / im.height)
    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    out = Image.new("RGBA", FRAME, (0, 0, 0, 0))
    out.paste(im, ((FRAME[0] - im.width) // 2, max(0, min(FLOOR_Y - up, FRAME[1]) - im.height)))
    return out


def png(im: Image.Image) -> bytes:
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def _store(root: Path, frame: bytes) -> str:
    im = open_picture(frame)
    if im.size != FRAME:
        raise ValueError("Кадр плитки має бути 128×256 пікселів.")
    if not im.getchannel("A").getbbox():
        raise ValueError("Картинка порожня: на ній усе прозоре.")
    data = png(im)
    name = hashlib.sha256(im.tobytes()).hexdigest()[:16] + ".png"
    f = root / SOURCES / name
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    return name


# ------------------------------------------------------------------ the two files of the game

def pack_bytes(name: str, frames: list[tuple[str, Image.Image]]) -> bytes:
    """A .pack of one page: every frame cut to what is drawn, laid on shelves of a 2048 wide sheet."""
    cut = []
    for tile, im in frames:
        box = im.getchannel("A").getbbox() or (0, 0, 1, 1)
        if box[2] - box[0] > ATLAS_W:
            raise ValueError(f"Картинка {tile} ширша за {ATLAS_W} пікселів")
        cut.append((tile, im.crop(box), box[0], box[1], *im.size))
    at, x, y, row = {}, 0, 0, 0
    for i in sorted(range(len(cut)), key=lambda i: -cut[i][1].height):
        w, h = cut[i][1].size
        if x + w > ATLAS_W:
            x, y, row = 0, y + row + 1, 0
        at[i] = (x, y)
        x, row = x + w + 1, max(row, h)
    height = max(1, y + row)
    if height > ATLAS_H:
        raise ValueError("Забагато картинок для одного набору: поділіть його на кілька.")
    sheet = Image.new("RGBA", (ATLAS_W, height), (0, 0, 0, 0))
    num = struct.Struct("<i").pack
    text = lambda s: num(len(s.encode("ascii"))) + s.encode("ascii")  # noqa: E731
    out = b"PZPK" + num(1) + num(1) + text(name + "0") + num(len(cut)) + num(1)
    for i, (tile, im, ox, oy, fw, fh) in enumerate(cut):
        sheet.paste(im, at[i])
        out += text(tile) + struct.pack("<8i", *at[i], *im.size, ox, oy, fw, fh)
    data = png(sheet)
    return out + num(len(data)) + data


def tiles_bytes(name: str, props: list[dict[str, str]]) -> bytes:
    """A .tiles file of one tileset, eight tiles in a row."""
    if not 1 <= len(props) <= TILES_MAX:
        raise ValueError(f"У наборі має бути від 1 до {TILES_MAX} плиток.")
    num = struct.Struct("<i").pack
    out = b"tdef" + num(1) + num(1) + f"{name}\n{name}.png\n".encode("ascii")
    out += num(8) + num((len(props) + 7) // 8) + num(1) + num(len(props))
    for p in props:
        if len(p) > 256:
            raise ValueError("Забагато властивостей у плитки (щонайбільше 256).")
        out += num(len(p))
        for k, v in sorted(p.items()):
            if not 1 <= len(k) <= 100 or len(v) > 1000 or not (k + v).isascii() or re.search(r"[\r\n]", k + v):
                raise ValueError(f"Властивість плитки з недозволеними символами: {k!r}")
            out += f"{k}\n{v}\n".encode("ascii")
    return out


# ------------------------------------------------------------------ other mods on this computer

@lru_cache(maxsize=1)
def _depth_like() -> dict[str, str]:
    """Tiles of the game that share the depth map of another tile."""
    try:
        text = (GAME_DIR / "media" / "tileDepthTextureAssignments.txt").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    return dict(re.findall(r"^\s*(\w+) = (\w+),?\s*$", text, re.M))


def depth_of(tile: str) -> Image.Image | None:
    """How near each pixel of a tile of the game is (1 far … 255 near, 0 nothing there), or None."""
    for t in (tile, _depth_like().get(tile, "")):
        sheet, _, n = t.rpartition("_")
        f = GAME_DIR / "media" / "depthmaps" / f"DEPTH_{sheet}.png"
        if n.isdigit() and f.is_file():
            x, y = int(n) % 8 * FRAME[0], int(n) // 8 * FRAME[1]
            with Image.open(f) as im:
                if y + FRAME[1] > im.height:
                    continue
                im = im.convert("RGBA").crop((x, y, x + FRAME[0], y + FRAME[1]))
            out = Image.composite(im.getchannel("R"), Image.new("L", FRAME, 0), im.getchannel("A").point(lambda a: 255 * (a > 0)))
            if out.getbbox():
                return out
    return None


def cover_depth(depth: Image.Image, picture: Image.Image) -> Image.Image:
    """The depth map stretched over the whole picture: the game does not draw pixels without depth. A door stands
    upright, so a column of it is equally near: what is missing comes from the nearest pixel of its column or, where
    there is none, from the nearest column."""
    w, h = picture.size
    d, a = depth.load(), picture.getchannel("A").load()
    known = {}
    for x in range(w):
        ys = [y for y in range(h) if d[x, y]]
        if ys:
            known[x] = (ys[0], ys[-1])
    out = Image.new("L", (w, h), 0)
    o = out.load()
    for x in range(w):
        c = min(known, key=lambda k: abs(k - x))
        top, bottom = known[c]
        for y in range(h):
            if a[x, y]:
                near = min(max(y, top), bottom)
                while not d[c, near]:  # a hole in the map: its bottom end always has a value
                    near += 1
                o[x, y] = d[c, near]
    return out


def _write_depth(root: Path, p: dict) -> list[str]:
    o, media = p["own_tiles"], root / "common" / "media"
    png_, geometry = media / "depthmaps" / f"DEPTH_{o['set']}.png", media / "tileGeometry.txt"
    cells = {}
    for t in o["things"]:
        for i, f in enumerate(t["files"] if t["kind"] == "door" else ()):
            d = depth_of(copied(t, i))
            if d:
                with Image.open(root / SOURCES / f) as im:
                    cells[t["at"] + i] = cover_depth(d, im.convert("RGBA"))
    if not cells:
        for f in (png_, geometry):
            f.unlink(missing_ok=True)
        return []
    sheet = Image.new("RGBA", (8 * FRAME[0], (max(cells) // 8 + 1) * FRAME[1]), (0, 0, 0, 0))
    for n, d in cells.items():
        sheet.paste(Image.merge("RGBA", (d, d, d, d.point(lambda v: 255 * (v > 0)))), (n % 8 * FRAME[0], n // 8 * FRAME[1]))
    png_.parent.mkdir(parents=True, exist_ok=True)
    png_.write_bytes(png(sheet))
    geometry.write_text("tileGeometry\n{\n    VERSION = 2,\n}\n", encoding="utf-8")
    return [str(png_), str(geometry)]


def _dirs(root: Path) -> list[Path]:
    """The folders of a mod the game reads: its newest 42* and common."""
    v = sorted((d for d in root.glob("42*") if d.is_dir()),
               key=lambda d: [int(n) for n in re.findall(r"\d+", d.name)], reverse=True)
    return [d for d in (*v[:1], root / "common") if d.is_dir()]


def _info(root: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    f = next((d / "mod.info" for d in (*_dirs(root), root) if (d / "mod.info").is_file()), None)
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines() if f else ():
        k, eq, v = line.partition("=")
        if eq:
            out.setdefault(k.strip().lower(), []).append(v.strip())
    return out


@lru_cache(maxsize=1)
def tile_mods() -> dict[str, dict]:
    """Mods here that bring tiles of their own: {mod id: {id, name, root, numbers: {tiledef name: number}, packs}}."""
    from . import objects
    out = {}
    for root in objects._mod_roots():
        i = _info(root)
        defs = {p[0]: int(p[1]) for p in (d.split() for d in i.get("tiledef", [])) if len(p) == 2 and p[1].isdigit()}
        if defs and _dirs(root) and i.get("id"):
            m = i["id"][0].lstrip("\\")
            out.setdefault(m, {"id": m, "name": i.get("name", [m])[0], "root": root, "numbers": defs,
                               "packs": [p.split()[0] for p in i.get("pack", []) if p.split()]})
    return out


@lru_cache(maxsize=1)
def sheet_homes() -> dict[str, tuple[str, ...]]:
    """Which mods here bring a sheet of tiles: {sheet: mod ids}."""
    out: dict[str, tuple[str, ...]] = {}
    for m in tile_mods().values():
        for n in m["numbers"]:
            f = _find(m["root"], n + ".tiles")
            for s in tileprops.sheets(f) if f else ():
                if m["id"] not in out.get(s, ()):
                    out[s] = (*out.get(s, ()), m["id"])
    return out


def needed_by(mod: str) -> list[str]:
    """The mod and those its mod.info requires, and theirs."""
    from . import objects
    out, todo = [], [mod]
    while todo:
        m = todo.pop(0)
        root = objects.mods_here().get(m)
        if m in out:
            continue
        out.append(m)
        if root:
            todo += [r.strip().lstrip("\\") for r in ",".join(_info(root).get("require", [])).split(",") if r.strip()]
    return out


def _find(root: Path, rel: str) -> Path | None:
    return next((d / "media" / rel for d in _dirs(root) if (d / "media" / rel).is_file()), None)


@lru_cache(maxsize=32)
def mod_tiles(mod: str) -> dict:
    """Things of another mod that fit on one square: {id, name, tiles: {kind: groups}}; its tiles become known here."""
    from . import objects
    m = tile_mods().get(mod)
    if not m:
        raise ValueError(f"Мода «{mod}» з плитками на цьому комп'ютері немає.")
    known: dict[str, dict[str, str]] = {}
    for n in m["numbers"]:
        f = _find(m["root"], n + ".tiles")
        for name, s in tileprops.sheets(f).items() if f else ():
            if name not in tileprops._sizes() and tileprops.EXTRA.get(name, {"mod": mod})["mod"] == mod:  # not the project's own set or another mod's
                tileprops.register(name, {f"{name}_{i}": p for i, p in enumerate(s["tiles"])}, mod=mod)
                known.update({f"{name}_{i}": p for i, p in enumerate(s["tiles"])})
    return {"id": mod, "name": m["name"], "tiles": objects.group(known)}


@lru_cache(maxsize=32)
def _mod_sprites(mod: str) -> dict:
    from . import tilesheets
    m, out = tile_mods()[mod], {}
    for n in m["packs"]:
        for v in (n, n + ".floor"):
            f = _find(m["root"], f"texturepacks/{v}.pack")
            for page in tilesheets.index_pack(f) if f else ():
                for ts, i, *box in page.sprites:
                    out.setdefault(f"{ts}_{i}", (page.pack, page.png_offset, page.png_length, tuple(box)))
    return out


@lru_cache(maxsize=3)
def _sheet(path: Path, offset: int, length: int) -> Image.Image:
    with open(path, "rb") as f:
        f.seek(offset)
        return Image.open(io.BytesIO(f.read(length))).convert("RGBA")


def picture(tile: str) -> Image.Image | None:
    """The 1:1 picture of a tile that is not the game's own."""
    q = tileprops.EXTRA.get(tile.rpartition("_")[0])
    if not q:
        return None
    if q["mod"] is None:
        f = q["files"].get(tile)
        return Image.open(f).convert("RGBA") if f and f.is_file() else None
    try:
        hit = _mod_sprites(q["mod"]).get(tile)
    except (OSError, ValueError, struct.error):
        return None
    if not hit:
        return None
    path, offset, length, (x, y, w, h, dx, dy, fw, fh) = hit  # packs keep a picture without its empty edges
    out = Image.new("RGBA", (max(fw, dx + w), max(fh, dy + h)), (0, 0, 0, 0))
    out.paste(_sheet(path, offset, length).crop((x, y, x + w, y + h)), (dx, dy))
    return out


def pictured(mod: str) -> dict:
    """The tiles a mod has pictures of."""
    return _mod_sprites(mod) if mod in tile_mods() else {}


def mod_of(tile: str) -> str | None:
    """The other mod a tile comes from."""
    q = tileprops.EXTRA.get(tile.rpartition("_")[0])
    return q["mod"] if q else None


# ------------------------------------------------------------------ the project's own tiles

def _root(p: dict) -> Path:
    from .placement import MODS_DIR
    return MODS_DIR / p["mod_id"]


def _props(o: dict, thing: dict, i: int) -> dict[str, str]:
    """How picture i of a thing behaves: like the copied tile, under its own name."""
    p = {k: v for k, v in tileprops.props(copied(thing, i)).items() if not _NOT_COPIED.match(k)}
    p["CustomName"] = f"{o['set']} {thing['at']}"  # the name people see is in the translation files
    return p


def copied(thing: dict, i: int) -> str:
    """The game's tile picture i behaves like: the same turn of the copied thing."""
    sheet, _, n = thing["copy"].rpartition("_")
    if thing["kind"] == "door":
        return f"{sheet}_{int(n) + i}"
    from . import objects
    turns = next((g["tiles"] for g in objects.tiles()[thing["kind"]] if thing["copy"] in g["tiles"]), [thing["copy"]])
    return turns[(turns.index(thing["copy"]) + i) % len(turns)]


def groups(p: dict) -> dict[str, list[dict]]:
    """The own things the way objects.tiles() lists the game's."""
    out: dict[str, list[dict]] = {k: [] for k in KINDS}
    o = p.get("own_tiles") or {}
    for t in o.get("things", []):
        names = [f"{o['set']}_{t['at'] + i}" for i in range(1 if t["kind"] == "door" else len(t["files"]))]
        out[t["kind"]].append({"tiles": names, "uk": t["name"], "en": t["name"], "type": "own"})
    return out


_USED: dict[str, str] = {}


def use(p: dict) -> None:
    """Make the tiles a project uses known to tileprops: its own and those of the mods it takes tiles from."""
    o = p.get("own_tiles")
    key = json.dumps(o, sort_keys=True)
    if o and _USED.get(o["set"]) != key:
        tiles, files = {}, {}
        for t in o["things"]:
            for i, f in enumerate(t["files"]):
                n = f"{o['set']}_{t['at'] + i}"
                tiles[n], files[n] = _props(o, t, i), _root(p) / SOURCES / f
        tileprops.register(o["set"], tiles, files=files)
        _USED[o["set"]] = key
    for s, m in sorted(p.get("tile_mods", {}).items()):
        if m in tile_mods() and tileprops.EXTRA.get(s, {"mod": m})["mod"] not in (m, None):  # another mod has a sheet of this name
            del tileprops.EXTRA[s]
            mod_tiles.cache_clear()
    for m in sorted({*_of_objects(p), *p.get("tile_mods", {}).values()}):
        if m in tile_mods():
            mod_tiles(m)


def _of_objects(p: dict) -> set[str]:
    return {q["tile_mod"] for q in p.get("objects", []) if q.get("tile_mod")}


def _sheets_in(text: str) -> set[str]:
    return set(re.findall(r'"([^"\\]+)_\d+"', text))


def note(p: dict, text: str | None = None) -> None:
    """Remember in the project which sheets of other mods it has things of (text: a plan, or else the project itself)."""
    known = {s: q["mod"] for s, q in tileprops.EXTRA.items() if q["mod"]}
    if known:
        have = _sheets_in(text or json.dumps({k: v for k, v in p.items() if k != "tile_mods"}, ensure_ascii=False)) & known.keys()
        if have:
            p["tile_mods"] = {**p.get("tile_mods", {}), **{s: known[s] for s in sorted(have)}}


def requires(p: dict) -> list[str]:
    """Mods whose tiles the project uses: in its objects, on the ground, in its buildings."""
    out, noted = _of_objects(p), p.get("tile_mods", {})
    if noted:
        from . import planstore
        have = _sheets_in(json.dumps({k: v for k, v in p.items() if k != "tile_mods"}, ensure_ascii=False))
        for r in p.get("plans", []):
            if not any(planstore.uses(p, r["id"])):
                continue  # drawn and not put on the map: it is not in the mod
            try:
                have |= _sheets_in(json.dumps(planstore.load(p["mod_id"], r["file"]), ensure_ascii=False))
            except (ValueError, OSError):
                pass  # the plan is gone, and its things with it
        out |= {m for s, m in noted.items() if s in have}
    for r in p.get("moved", []):  # houses of other people's maps, with their tiles
        out |= set(r.get("tile_mods", {}).values())
    return sorted(out)


def has_any(p: dict) -> bool:
    return bool((p.get("own_tiles") or {}).get("things"))


def _new_set(p: dict) -> dict:
    name = re.sub(r"[^a-z0-9]+", "_", p["mod_id"].lower()).strip("_")[:48] + "_tiles_01"
    lo, hi = NUMBER
    used = {n for m in tile_mods().values() for n in m["numbers"].values()}
    n = lo + zlib.crc32(p["mod_id"].encode()) % (hi - lo + 1)
    while n in used:
        n = n + 1 if n < hi else lo
    return {"set": name, "number": n, "count": 0, "things": []}


def _name(name: str) -> str:
    name = " ".join(str(name or "").split())
    if not 1 <= len(name) <= 60:
        raise ValueError("Назва плитки: від 1 до 60 символів.")
    return name


def _copy(kind: str, copy: str) -> str:
    from . import objects
    if not any(copy in g["tiles"] for g in objects.tiles()[kind]):
        raise ValueError(f"Тайл {copy} сюди не підходить.")
    return copy


def add(p: dict, name: str, kind: str, copy: str, frames: list[bytes]) -> dict:
    if kind not in KINDS:
        raise ValueError(f"невідомий вид: {kind}")
    if kind == "door" and len(frames) != 4:
        raise ValueError("Для дверей потрібні 4 картинки: на захід, на північ, відчинені на захід, відчинені на північ.")
    if not 1 <= len(frames) <= PICTURES_MAX:
        raise ValueError(f"Картинок має бути від 1 до {PICTURES_MAX}.")
    o = p.get("own_tiles") or _new_set(p)
    at = -(-o["count"] // 4) * 4 if kind == "door" else o["count"]  # the game counts a door's four tiles from its first
    if at + len(frames) > TILES_MAX:
        raise ValueError(f"У моді вже {o['count']} своїх плиток, гра приймає щонайбільше {TILES_MAX}.")
    t = {"name": _name(name), "kind": kind, "copy": _copy(kind, copy), "at": at,
         "files": [_store(_root(p), f) for f in frames]}
    o["things"].append(t)
    o["count"] = at + len(frames)
    p["own_tiles"] = o
    use(p)
    return t


def _thing(p: dict, index: int) -> dict:
    things = (p.get("own_tiles") or {}).get("things", [])
    if not 0 <= int(index) < len(things):
        raise ValueError(f"немає плитки №{index}")
    return things[int(index)]


def edit(p: dict, index: int, name: str | None = None, copy: str | None = None, frames: list[bytes] | None = None) -> dict:
    """A new name, behaviour or pictures (as many as before: their numbers are already in use)."""
    t = _thing(p, index)
    if name is not None:
        t["name"] = _name(name)
    if copy:
        t["copy"] = _copy(t["kind"], copy)
    if frames:
        if len(frames) != len(t["files"]):
            raise ValueError(f"Картинок має бути стільки ж, як було: {len(t['files'])}.")
        t["files"] = [_store(_root(p), f) for f in frames]
    use(p)
    return t


def users(p: dict, t: dict) -> list[int]:
    """Numbers of the project's objects drawn with this thing."""
    mine = {f"{p['own_tiles']['set']}_{t['at'] + i}" for i in range(len(t["files"]))}
    return [i for i, q in enumerate(p.get("objects", [])) if q.get("tile") in mine]


def remove(p: dict, index: int) -> None:
    t = _thing(p, index)
    n = users(p, t)
    if n:
        raise ValueError("Ця плитка стоїть на карті, предмети: " + ", ".join(str(i + 1) for i in n) + ". Спершу приберіть їх.")
    p["own_tiles"]["things"].remove(t)
    use(p)


def frame_file(p: dict, index: int, i: int = 0) -> Path:
    return _root(p) / SOURCES / _thing(p, index)["files"][int(i)]


def info_lines(p: dict) -> str:
    """The lines of mod.info for tiles and for the mods this one cannot work without."""
    from . import objects
    need, o = objects.requires(p), p.get("own_tiles")
    return (f"require={','.join(chr(92) + m for m in need)}\n" if need else "") \
        + (f"pack={o['set']}\ntiledef={o['set']} {o['number']}\n" if has_any(p) else "")


def write(root: Path, p: dict) -> list[str]:
    """The .pack, the .tiles and the names; the files of an own set that has no tiles any more go away."""
    o = p.get("own_tiles")
    if not o:
        return []
    media = root / "42" / "media"
    pack, tiles = media / "texturepacks" / f"{o['set']}.pack", media / f"{o['set']}.tiles"
    names = [media / "lua" / "shared" / "Translate" / lang / "Moveables.json" for lang in ("EN", "UA")]
    if not has_any(p):
        for f in (pack, tiles, *names):
            f.unlink(missing_ok=True)
        _write_depth(root, p)
        return []
    props: list[dict] = [{} for _ in range(o["count"])]
    frames = []
    for t in o["things"]:
        for i, f in enumerate(t["files"]):
            src = root / SOURCES / f
            if not src.is_file():
                raise ValueError(f"Немає картинки плитки «{t['name']}»: {src}")
            props[t["at"] + i] = _props(o, t, i)
            frames.append((f"{o['set']}_{t['at'] + i}", Image.open(src).convert("RGBA")))
    for f, data in ((pack, pack_bytes(o["set"], frames)), (tiles, tiles_bytes(o["set"], props))):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    text = json.dumps({f"{o['set']}_{t['at']}": t["name"] for t in o["things"]}, ensure_ascii=False, indent=4)
    for f in names:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    return [*(str(f) for f in (pack, tiles, *names)), *_write_depth(root, p)]


# ------------------------------------------------------------------ for the window and assistants

def catalog(p: dict | None = None) -> dict:
    """What can be made and taken: kinds, own things, other mods with tiles."""
    from . import objects
    own = (p or {}).get("own_tiles")
    return {"kinds": [{"id": k, "uk": v} for k, v in KINDS.items()], "own": own, "own_groups": groups(p) if p else None,
            "default": {k: objects.tiles()[k][0]["tiles"][0] for k in KINDS} | {"container": "carpentry_01_16",
                                                                               "obstacle": "industry_01_22"},
            "mods": sorted(({"id": m["id"], "name": m["name"]} for m in tile_mods().values() if m["id"] != (p or {}).get("mod_id")), key=lambda m: m["name"].lower()),
            "pictures_max": PICTURES_MAX, "tiles_max": TILES_MAX}


def decode(s: str) -> bytes:
    """Bytes from base64, with or without data:image/png;base64, before it."""
    try:
        return base64.b64decode(s.partition(",")[2] if s.startswith("data:") else s, validate=True)
    except ValueError:
        raise ValueError("Це не картинка (потрібен PNG, JPG або WebP).") from None


def build_mod(spec_file: str, out_dir: str | None = None) -> dict:
    """A mod with nothing but tiles from a list of pictures (tileset.json, the SimplePZTileset format):
    {modId, name, tileset, fileNumber: 100-8189, tiles: [{png, copyFrom?, properties?}]}; png is relative to the file."""
    from .placement import MODS_DIR, check_writable
    src = Path(spec_file)
    s = json.loads(src.read_text(encoding="utf-8-sig"))
    if s.get("format", "SimplePZTileset") != "SimplePZTileset" or s.get("version", 1) != 1:
        raise ValueError("Непідтримуваний формат опису набору плиток.")
    mod, name, n, tiles = str(s.get("modId", "")), str(s.get("tileset", "")), s.get("fileNumber"), s.get("tiles") or []
    if not re.fullmatch(r"[A-Za-z0-9_\-]{1,64}", mod):
        raise ValueError("Назва мода: лише латинські літери, цифри, _ і -")
    if not _SET.fullmatch(name):
        raise ValueError("Назва набору: до 64 латинських літер, цифр і _, не закінчується на _.")
    if not isinstance(n, int) or not NUMBER[0] <= n <= NUMBER[1]:
        raise ValueError(f"fileNumber: ціле число від {NUMBER[0]} до {NUMBER[1]}")
    props, frames = [], []
    for i, t in enumerate(tiles):
        if t.get("copyFrom") and not tileprops.exists(t["copyFrom"]):
            raise ValueError(f"Плитки {t['copyFrom']} у грі немає.")
        props.append({**(tileprops.props(t["copyFrom"]) if t.get("copyFrom") else {}),
                      **{str(k): str(v) for k, v in (t.get("properties") or {}).items()}})
        if i < TILES_MAX:
            frames.append((f"{name}_{i}", open_picture((src.parent / t["png"]).read_bytes())))
    data = tiles_bytes(name, props), pack_bytes(name, frames)  # both are made before anything is written
    root = check_writable(Path(out_dir) if out_dir else MODS_DIR) / mod
    if root.exists():
        raise ValueError(f"Мод {mod} уже є: виберіть іншу назву.")
    media = root / "42" / "media"
    (media / "texturepacks").mkdir(parents=True)
    (root / "common").mkdir()
    (media / f"{name}.tiles").write_bytes(data[0])
    (media / "texturepacks" / f"{name}.pack").write_bytes(data[1])
    title = " ".join(str(s.get("name") or mod).split())[:80]
    (root / "42" / "mod.info").write_text(f"name={title}\nid={mod}\nversionMin=42.0\ndescription=Tiles {name}_0..{len(props) - 1}\n"
                                          f"pack={name}\ntiledef={name} {n}\n", encoding="utf-8")
    return {"mod": str(root), "tiles": [f"{name}_{i}" for i in range(len(props))], "number": n}
