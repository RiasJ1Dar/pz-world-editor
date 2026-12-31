"""Convert a B41 map mod to B42: every map folder of the mod gets B42 lots (256x256 cells of 8x8 chunks) built
from its B41 lots (300x300 cells of 10x10 chunks), and the map's other files are carried over.

World coordinates do not change between the builds, so a square keeps its x,y,z and its tiles; only the cutting
into cells and chunks changes:
  squares    -> the B42 cell that holds them
  rooms      -> cut along the new cell borders (a room across a border becomes one room in each cell)
  buildings  -> per cell, the rooms of the building that fall in it
  zombie density -> per 8x8 chunk, the value of the B41 10x10 chunk under its middle, in the numbers of B42: there it
    went up to 255, here a town has 1-4 (the same places of the game's own map in both builds: 48 -> 0.9, 112 -> 1.4, 208 -> 1.7)
  spawnpoints.lua -> B42 world positions (posX = worldX * 300 + posX)
  objects.lua, worldmap.xml, thumb.png -> copied (world coordinates already)
The text sources are written with lotsrc and compiled by the editor (navigation rebuilt from the game's tile
definitions plus the mod's own).

The result is a new mod folder mods\\<id> in the B42 layout (42\\mod.info, 42\\media\\maps\\..., common\\).
Tiles of the mod itself (.pack / .tiles) are copied too and listed in mod.info, so the map draws as before.
"""
from __future__ import annotations

import re
import shutil
import struct
from pathlib import Path

from . import lotbin, lotsrc, modimport, newmap, tileprops, tilesheets
from .config import check_readable, check_writable
from .placement import MODS_DIR

C = lotsrc.CELL
OLD = modimport.B41Cell.SIZE


def _b42_cells_of(cx: int, cy: int) -> set[tuple[int, int]]:
    x0, y0 = cx * OLD, cy * OLD
    return {(tx, ty) for tx in range(x0 // C, (x0 + OLD - 1) // C + 1) for ty in range(y0 // C, (y0 + OLD - 1) // C + 1)}


def _old_cells_of(tx: int, ty: int, have: set) -> list[tuple[int, int]]:
    x0, y0 = tx * C, ty * C
    return [(cx, cy) for cx in range(x0 // OLD, (x0 + C - 1) // OLD + 1) for cy in range(y0 // OLD, (y0 + C - 1) // OLD + 1)
            if (cx, cy) in have]


def _clip(rect, tx, ty):
    a, b, w, h = rect
    x1, y1 = max(a, tx * C), max(b, ty * C)
    x2, y2 = min(a + w, (tx + 1) * C), min(b + h, (ty + 1) * C)
    if x2 <= x1 or y2 <= y1:
        return None
    return (x1 - tx * C, y1 - ty * C, x2 - x1, y2 - y1)


def _density(old: dict, tx: int, ty: int) -> str:
    vals = []
    for wx in range(32):
        for wy in range(32):
            X, Y = tx * C + wx * 8 + 4, ty * C + wy * 8 + 4
            c = old.get((X // OLD, Y // OLD))
            v = 0
            if c is not None and c.density:
                lx, ly = (X - c.cx * OLD) // 10, (Y - c.cy * OLD) // 10
                v = min(4, (c.density[lx * 30 + ly] + 32) // 64)
            vals.append(v)
    rows = ["".join(f"{v:4d}" for v in vals[i:i + 32]) + " " for i in range(0, 1024, 32)]
    return "zombieDensity = 1024\n{\n" + "\n".join(rows) + "\n}\n"


def convert_cell(old: dict, tx: int, ty: int, own_sets: set[str] | None = None,
                 own_pictures: frozenset[str] | set[str] = frozenset(), renames: bool = False) -> tuple[lotsrc.Header, lotsrc.Pack, dict]:
    """One B42 cell from the B41 cells around it (old: {(cx, cy): B41Cell}). own_sets: tilesets the mod brings
    itself (kept as they are); other tiles B42 lacks are renamed (modimport.b42_tile) or left out."""
    own_sets = own_sets or set()
    renamed: dict[str, str | None] = {}
    dropped: dict[str, int] = {}
    tiles: list[str] = []
    tix: dict[str, int] = {}
    rooms: list[lotsrc.Room] = []
    rmap: dict[tuple, int] = {}
    buildings: list[list[int]] = []
    levels = 1
    for (cx, cy), c in old.items():
        levels = max(levels, c.levels)
        for bi, ridx in enumerate(c.buildings):
            mine = []
            for ri in ridx:
                name, level, rects, objs = c.rooms[ri]
                cut = [r for r in (_clip(rc, tx, ty) for rc in rects) if r]
                if not cut:
                    continue
                o = [(t, x - tx * C, y - ty * C) for (t, x, y) in objs if 0 <= x - tx * C < C and 0 <= y - ty * C < C]
                rmap[(cx, cy, ri)] = len(rooms)
                mine.append(len(rooms))
                rooms.append(lotsrc.Room(name, level, cut, o))
            if mine:
                buildings.append(mine)
        # rooms outside any building (rare) still need a number for their squares
        for ri, (name, level, rects, objs) in enumerate(c.rooms):
            if (cx, cy, ri) in rmap:
                continue
            cut = [r for r in (_clip(rc, tx, ty) for rc in rects) if r]
            if cut:
                rmap[(cx, cy, ri)] = len(rooms)
                rooms.append(lotsrc.Room(name, level, cut, []))
    pack = lotsrc.Pack(1, 0, levels - 1, [dict() for _ in range(1024)])
    squares = 0
    for (cx, cy), c in old.items():
        X0, Y0 = max(cx * OLD, tx * C), max(cy * OLD, ty * C)
        X1, Y1 = min((cx + 1) * OLD, (tx + 1) * C), min((cy + 1) * OLD, (ty + 1) * C)
        if X1 <= X0 or Y1 <= Y0:
            continue
        for wx in range((X0 - cx * OLD) // 10, (X1 - 1 - cx * OLD) // 10 + 1):
            for wy in range((Y0 - cy * OLD) // 10, (Y1 - 1 - cy * OLD) // 10 + 1):
                for (X, Y, z), (room, ts) in c.chunk(wx, wy).items():
                    if not (X0 <= X < X1 and Y0 <= Y < Y1):
                        continue
                    lx, ly = X - tx * C, Y - ty * C
                    r = rmap.get((cx, cy, room), -1) if room >= 0 else -1
                    new = []
                    for t in ts:
                        if t not in renamed:
                            keep = t in own_pictures or modimport._tileset(t) in own_sets
                            renamed[t] = t if keep else modimport.b42_tile(t, True, renames)
                        if renamed[t]:
                            new.append(renamed[t])
                        else:
                            dropped[modimport._tileset(t)] = dropped.get(modimport._tileset(t), 0) + 1
                    ts = new
                    if not ts and r < 0:
                        continue
                    pack.chunks[lotsrc.chunk_index(lx // 8, ly // 8)][lotsrc._pos(z, lx % 8, ly % 8, 0)] = (r, ts)
                    for t in ts:
                        if t not in tix:
                            tix[t] = len(tiles)
                            tiles.append(t)
                    squares += 1
    hdr = lotsrc.Header(1, 0, levels - 1, tiles, rooms, buildings, _density(old, tx, ty))
    return hdr, pack, {"squares": squares, "rooms": len(rooms), "buildings": len(buildings), "dropped": dropped,
                       "renamed": sum(1 for a, b in renamed.items() if b and b != a)}


def _spawnpoints(text: str) -> str:
    """B41 spawn points (cell worldX/worldY of 300 + posX/posY) to B42 world positions."""
    def fix(m):
        wx, wy, px, py = (int(m.group(i)) for i in (1, 2, 3, 4))
        return f"posX = {wx * OLD + px}, posY = {wy * OLD + py}"
    return re.sub(r"worldX\s*=\s*(-?\d+)\s*,\s*worldY\s*=\s*(-?\d+)\s*,\s*posX\s*=\s*(-?\d+)\s*,\s*posY\s*=\s*(-?\d+)",
                  fix, text)


def _mod_tiles(mod_root: Path) -> tuple[list[Path], list[tuple[Path, str]], dict]:
    """The mod's own texture packs and tile definitions (with the numbers its mod.info gives them)."""
    info = modimport._mod_info(mod_root)
    nums = {}
    for f in mod_root.rglob("mod.info"):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().lower().startswith("tiledef="):
                parts = line.split("=", 1)[1].split()
                if len(parts) == 2:
                    nums[parts[0]] = parts[1]
    packs = sorted(mod_root.rglob("*.pack"))
    defs = [(f, nums.get(f.stem, "")) for f in sorted(mod_root.rglob("*.tiles"))]
    return packs, defs, info


def _fixed2x(sdir: Path) -> bool:
    """The map's own word that its tiles have their present names already."""
    f = sdir / "map.info"
    return f.exists() and any(l.strip().lower() == "fixed2x=true" for l in
                              f.read_text(encoding="utf-8", errors="replace").splitlines())


def _map_files(sdir: Path, ddir: Path) -> None:
    """The files of a map folder besides the lots: spawn points to B42 positions, map.info with the
    fixed2x line it had (without one the game changes old tile names itself, as B41 did), the rest (objects.lua, worldmap.xml, pictures, anything else) as they are."""
    ddir.mkdir(parents=True, exist_ok=True)
    for f in sdir.iterdir():
        if f.is_dir():
            shutil.copytree(f, ddir / f.name, dirs_exist_ok=True)
        elif f.name.endswith((".lotheader", ".lotpack", ".bin")) and re.match(r"(world_|chunkdata_)?-?\d+_-?\d+\.", f.name):
            continue  # B41 lots: replaced by the converted ones
        elif f.name == "spawnpoints.lua":
            (ddir / f.name).write_text(_spawnpoints(f.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
        elif f.name == "map.info":
            lines = [l for l in f.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
            (ddir / f.name).write_text("\n".join(lines) + "\n", encoding="utf-8")
        else:
            shutil.copy2(f, ddir / f.name)


def _pictures(packs: list[Path]) -> set[str]:
    """The tiles the mod draws itself, also under the game's own names."""
    out: set[str] = set()
    for f in packs:
        try:
            out.update(f"{s[0]}_{s[1]}" for page in tilesheets.index_pack(f) for s in page.sprites)
        except (ValueError, IndexError, struct.error, OSError):
            continue  # not a texture pack the editor can read: the game will say so itself
    return out


def _tiledef_sets(files: list[Path]) -> set[str]:
    """Tileset names defined in .tiles files (binary "tdef": they hold the tileset image names as text)."""
    out = set()
    for f in files:
        try:
            b = f.read_bytes()
        except OSError:
            continue
        for m in re.finditer(rb"([A-Za-z0-9_\-]{3,64})\.png", b):
            out.add(m.group(1).decode("ascii", "replace"))
    return out


_job: dict = {"state": "idle"}


def start(path: str, mod_id: str | None = None, overwrite: bool = False) -> dict:
    """convert_map_mod in the background (a big map takes minutes); poll job()."""
    import threading
    import time
    if _job.get("state") == "running":
        raise RuntimeError("Конвертація вже йде: дочекайтеся кінця")
    _job.clear()
    _job.update({"state": "running", "path": path, "started": time.time()})

    def run():
        try:
            _job["result"] = convert_map_mod(path, mod_id, overwrite=overwrite)
            _job["state"] = "done"
        except Exception as ex:  # noqa: BLE001
            _job["state"], _job["error"], _job["exists"] = "error", str(ex), isinstance(ex, FileExistsError)  # the window offers to replace it
        _job["finished"] = time.time()
    threading.Thread(target=run, daemon=True).start()
    return dict(_job)


def job() -> dict:
    return dict(_job)


def _in_use(d: Path) -> Path | None:
    """A file under d that another program holds open. Windows refuses to rename such a file, or any folder above
    it, even to its own name, which moves nothing. A folder that is only watched or somebody's current one has no
    such file: _swap goes round it."""
    try:
        d.rename(d)
        return None
    except OSError:
        if not d.is_dir():
            return d
    return next((f for q in d.iterdir() if (f := _in_use(q))), None)


def _busy(out: Path, f: Path) -> PermissionError:
    return PermissionError(f"Мод {out.name} не замінено: інша програма тримає відкритим його файл {f.relative_to(out)}. "
                           "Закрийте гру або програму, де він відкритий, і спробуйте ще раз")


def _swap(new: Path, out: Path, old: Path) -> None:
    """Put new in the place of out, and out aside as old. A folder that cannot be moved stays, and what is in it is
    swapped instead. When that fails too, everything goes back where it was."""
    done: list[tuple[Path, Path]] = []
    made: list[Path] = []

    def move(a: Path, b: Path) -> None:
        a.rename(b)
        done.append((a, b))

    def put(n: Path, o: Path, gone: Path) -> None:
        if o.exists():
            try:
                move(o, gone)
            except OSError:
                if not o.is_dir() or n.exists() and not n.is_dir():
                    raise
                gone.mkdir()
                made.append(gone)
                names = {q.name for q in o.iterdir()} | ({q.name for q in n.iterdir()} if n.exists() else set())
                for name in sorted(names):
                    put(n / name, o / name, gone / name)
                return
        if n.exists():
            move(n, o)

    try:
        put(new, out, old)
    except OSError:
        for a, b in reversed(done):
            b.rename(a)
        for d in reversed(made):
            d.rmdir()
        raise


def convert_map_mod(path: str, mod_id: str | None = None, name: str | None = None, overwrite: bool = False) -> dict:
    """Convert the B41 map mod at `path` (a folder, or a .zip opened with modimport) into a B42 mod
    mods\\<mod_id> (default: the old id + "_B42"). Every B41 map folder of the mod is converted."""
    src = check_readable(path)
    c = modimport.open_mod(str(src))
    root = Path(c["root"])
    b41 = [m for m in c["maps"] if m["format"] == "b41"]
    if not b41:
        raise ValueError("У цьому моді немає карт B41 (лоти 10×10): конвертувати нічого")
    mod_id = mod_id or re.sub(r"[^A-Za-z0-9_.-]+", "_", (c.get("id") or c["slug"])) + "_B42"
    out = check_writable(MODS_DIR / mod_id)
    old, new = (out.with_name(out.name + q) for q in (".old", ".new"))  # the old mod stays in its place until the new one is ready
    if old.exists() and not out.exists():
        old.rename(out)  # the program was closed between the two renames
    if out.exists() and not overwrite:
        raise FileExistsError(f"Мод {out} уже є (overwrite=True, щоб замінити)")
    if out.exists() and (held := _in_use(out)):  # said before the minutes of work, not after them
        raise _busy(out, held)
    if new.exists():
        shutil.rmtree(new)
    try:
        report = _convert(root, c, b41, new, mod_id, name)
        if old.exists():
            shutil.rmtree(old)
        try:
            _swap(new, out, old)
        except OSError as e:
            held = out.exists() and _in_use(out)
            if not held:
                raise
            raise _busy(out, held) from e
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise
    shutil.rmtree(new, ignore_errors=True)  # the empty folders left when the old ones could not be moved
    if old.exists():
        shutil.rmtree(old, ignore_errors=True)
    return {**report, "mod": str(out)}


def _convert(root: Path, c: dict, b41: list, out: Path, mod_id: str, name: str | None) -> dict:
    v42 = out / "42"
    (out / "common").mkdir(parents=True, exist_ok=True)
    report = {"mod": str(out), "mod_id": mod_id, "maps": [], "warnings": []}
    packs, defs, info = _mod_tiles(root)
    own_sets = _tiledef_sets([f for f, _ in defs])
    own_pictures = _pictures(packs)
    for f, _ in defs:  # what the mod's own tiles do: the navigation data needs it
        try:
            tileprops.register_file(f)
        except ValueError as ex:
            report["warnings"].append(str(ex))
    seen_maps = set()
    for m in b41:
        if m["name"] in seen_maps:  # the same map shipped twice (variants of one mod): the first one wins
            report["warnings"].append(f"Карта «{m['name']}» є в моді двічі: узято перший варіант")
            continue
        seen_maps.add(m["name"])
        sdir = Path(m["dir"])
        ddir = v42 / "media" / "maps" / m["name"]
        ddir.mkdir(parents=True, exist_ok=True)
        have = {tuple(x) for x in m["cells"]}
        targets = sorted({t for cc in have for t in _b42_cells_of(*cc)})
        cache: dict[tuple[int, int], modimport.B41Cell] = {}
        renames = not _fixed2x(sdir)
        stats = {"cells_b41": len(have), "cells_b42": 0, "squares": 0, "rooms": 0, "buildings": 0, "tiles_renamed": 0,
                 "tiles_left_out": {}}
        for (tx, ty) in targets:
            need = _old_cells_of(tx, ty, have)
            for k in list(cache):
                if k not in need:
                    del cache[k]
            for k in need:
                if k not in cache:
                    cache[k] = modimport.B41Cell(sdir, *k)
            hdr, pack, st = convert_cell({k: cache[k] for k in need}, tx, ty, own_sets, own_pictures, renames)
            if not st["squares"]:
                continue
            lotbin.save(ddir, tx, ty, hdr, pack)
            stats["cells_b42"] += 1
            for k in ("squares", "rooms", "buildings"):
                stats[k] += st[k]
            stats["tiles_renamed"] += st["renamed"]
            for k, v in st["dropped"].items():
                stats["tiles_left_out"][k] = stats["tiles_left_out"].get(k, 0) + v
        _map_files(sdir, ddir)
        report["maps"].append({"name": m["name"], **stats})
    # everything else of the mod: map folders without lots of their own (spawn variants that use the lots of
    # another map), Lua, scripts, textures, the paper maps of the world map, sounds, models
    for media in sorted({Path(m["dir"]).parent.parent for m in b41}):
        for d in sorted(media.iterdir()):
            if d.name == "maps" and d.is_dir():
                for md in sorted(d.iterdir()):
                    if md.is_dir() and md.name not in seen_maps and not any(md.glob("*.lotheader")):
                        _map_files(md, v42 / "media" / "maps" / md.name)
                        report.setdefault("map_folders_without_lots", []).append(md.name)
            elif d.is_dir():
                shutil.copytree(d, v42 / "media" / d.name, dirs_exist_ok=True)
                report.setdefault("copied", []).append(d.name)
            elif d.is_file():
                (v42 / "media").mkdir(parents=True, exist_ok=True)
                shutil.copy2(d, v42 / "media" / d.name)
    if any(n in report.get("copied", []) for n in ("lua", "scripts")):
        report["warnings"].append("Lua і скрипти мода скопійовано як є: під B42 їх, можливо, доведеться правити "
                                  "(перевірте мод у грі)")
    # the mod's own tiles
    tiles_dir = v42 / "media"
    tile_lines = []
    for p in packs:
        (tiles_dir / "texturepacks").mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, tiles_dir / "texturepacks" / p.name)
        tile_lines.append(f"pack={p.stem}")
    for f, num in defs:
        shutil.copy2(f, tiles_dir / f.name)
        if num:
            tile_lines.append(f"tiledef={f.stem} {num}")
        else:
            report["warnings"].append(f"Для {f.name} у mod.info немає номера tiledef: допишіть його вручну")
    req = info.get("require")
    if req:
        report["warnings"].append(f"Старий мод вимагав: {req}. Ці моди теж мають бути під B42: без них гра не ввімкне мапу")
    lines = [f"name={name or (info.get('name') or mod_id) + ' (B42)'}", f"id={mod_id}",
             f"description=Converted from the B41 map mod {info.get('id') or c['name']} by World Editor",
             "versionMin=42.0.0"]
    if info.get("poster") and (root.rglob(info["poster"])):
        poster = next(root.rglob(info["poster"]), None)
        if poster:
            shutil.copy2(poster, v42 / "poster.png")
            lines.append("poster=poster.png")
    if req:
        lines.append(f"require={req}")
    (v42 / "mod.info").write_text("\n".join(lines + tile_lines) + "\n", encoding="utf-8")
    newmap.show_maps(out)
    for m in report["maps"]:
        m["compiled"] = any((v42 / "media" / "maps" / m["name"]).glob("*.lotheader"))
    report["ok"] = all(m["compiled"] for m in report["maps"])
    report["tiles"] = tile_lines
    return report
