"""The tiles of mods for B41 that buildings of other people's maps are made of.

The game (B42) does not see a mod without the folder 42 or common, though its tiles are good: the files .pack and .tiles are the same.
Out of such a mod a small one is made with its tiles alone (mods\\<id>_Tiles), and houses made of them can be placed.
What is not here at all is looked up among the "required items" on the Workshop page of the map."""
from __future__ import annotations

import json
import re
import shutil
import time
from collections import Counter
from functools import lru_cache
from pathlib import Path

from . import tileprops

MARK = "worlded-tiles.json"  # lies in the mods made here


def made() -> list[Path]:
    """The mods with tiles this program has made."""
    from .placement import MODS_DIR
    return sorted(f.parent for f in MODS_DIR.glob("*/" + MARK))


def is_made(mod: str) -> Path | None:
    from . import objects
    root = objects.mods_here().get(mod)
    return root if root and (root / MARK).is_file() else None


def item_of(path) -> str:
    """The Workshop number of a mod by the folder it lies in, or ""."""
    m = re.search(r"[\\/]108600[\\/](\d+)(?:[\\/]|$)", str(path))
    return m[1] if m else ""


@lru_cache(maxsize=1)
def old_mods() -> tuple[dict, ...]:
    """Mods here with tiles of their own that the game does not see: [{id, name, root, item, map: it has a map, sheets}]."""
    from . import objects, owntiles
    out = []
    for root in objects._mod_roots():
        if owntiles._dirs(root):
            continue
        i = owntiles._info(root)
        if not i.get("id"):
            continue
        sheets: set[str] = set()
        for _, _, f in _defs(root, i):
            try:
                sheets |= set(tileprops.sheets(f))
            except (OSError, ValueError):
                pass  # not a file of tiles: the game would not read it either
        if sheets:
            out.append({"id": i["id"][0].lstrip("\\"), "name": i.get("name", i["id"])[0], "root": root, "item": item_of(root),
                        "map": (root / "media" / "maps").is_dir(), "sheets": frozenset(sheets)})
    return tuple(out)


def _defs(root: Path, info: dict) -> list[tuple[str, int, Path]]:
    out = []
    for line in info.get("tiledef", []):
        p = line.split()
        f = root / "media" / (p[0] + ".tiles") if len(p) == 2 and p[1].isdigit() else None
        if f and f.is_file():
            out.append((p[0], int(p[1]), f))
    return out


def _lost(slug: str) -> tuple[Counter, int, dict]:
    """({sheet nobody here has: buildings with it}, how many buildings wait for them, the catalog)."""
    from . import modimport
    c = modimport.whose_tiles(slug)
    bs = [b["no_tiles"] for b in c["buildings"] if b.get("no_tiles")]
    return Counter(s for b in bs for s in b), len(bs), c


def _pick(lost: Counter, first: list[str]) -> list[dict]:
    """The fewest old mods that have the lost sheets: the ones the map requires, then mods of tiles alone, then maps with a copy of them."""
    out, left = [], set(lost)
    mods = sorted(old_mods(), key=lambda m: (m["item"] not in first, m["map"], -len(m["sheets"] & left)))
    for m in mods:
        if m["sheets"] & left:
            out.append({**m, "sheets": sorted(m["sheets"] & left)})
            left -= m["sheets"]
    return out


def required(item: str) -> list[str]:
    """The numbers of the items the Workshop page of this one names as required. Kept for a week: Steam refuses who asks often."""
    from . import modimport, workshop
    kept = modimport.IMPORTS / "workshop_required" / f"{int(item)}.json"
    try:
        if kept.stat().st_mtime > time.time() - 7 * 86400:
            return json.loads(kept.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    h = workshop._get(workshop.PAGE.format(id=int(item))).decode("utf-8", "replace")
    m = re.search(r'id="RequiredItems"(.*?)(?:class="panel"|<script|$)', h, re.S)
    out = [i for i in dict.fromkeys(re.findall(r"filedetails/\?id=(\d+)", m[1] if m else "")) if i != item]
    if m or "workshopItemTitle" in h:  # a real page, not a notice of Steam's
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps(out), encoding="utf-8")
    return out


def needed(slug: str) -> dict:
    """What the buildings of an opened mod that cannot be placed wait for: {buildings, sheets, here: mods of B41 on this computer that
    have the tiles, download: required items of its Workshop page that are not here, page,
    offline: something is still missing and the page did not answer}."""
    from . import workshop
    lost, n, c = _lost(slug)
    item = item_of(c.get("source") or "") or item_of(c["root"])
    out = {"buildings": n, "sheets": sorted(lost), "here": [], "download": [], "page": workshop.PAGE.format(id=item) if item else "", "offline": False}
    if not lost:
        return out
    try:
        want = required(item) if item else []
        got = _pick(lost, want)
        if set(lost) - {s for m in got for s in m["sheets"]}:
            here = workshop.local()
            ids = [i for i in want if i not in here]
            det = workshop.details(ids) if ids else {}
            out["download"] = [{"id": i, "title": d["title"], "size": d["size"], "b42": any("42" in b for b in d["builds"])}
                               for i in ids if (d := det.get(i)) and not d.get("gone")]
    except (OSError, ValueError, KeyError):
        got = _pick(lost, [])
        out["offline"] = bool(set(lost) - {s for m in got for s in m["sheets"]})
    out["here"] = [{"id": m["id"], "name": m["name"], "item": m["item"], "sheets": m["sheets"]} for m in got]
    return out


def adapt(root: Path) -> Path:
    """The tiles of an old mod as a mod for B42. Its Lua, items and maps stay behind: written for B41, they could break the game."""
    from . import owntiles
    from .placement import MODS_DIR, check_writable
    i = owntiles._info(root)
    old = i["id"][0].lstrip("\\")
    mod = re.sub(r"[^A-Za-z0-9_-]+", "_", old).strip("_") + "_Tiles"
    out = check_writable(MODS_DIR / mod)
    if out.exists() and not (out / MARK).is_file():
        raise ValueError(f"Мод {mod} уже є: виберіть іншу назву.")
    defs = _defs(root, i)
    packs = [f for line in i.get("pack", []) if line.split() for f in sorted((root / "media" / "texturepacks").glob("*.pack"))
             if f.stem.lower() in (line.split()[0].lower(), line.split()[0].lower() + "2x")]
    if not defs or not packs:
        raise ValueError(f"У моді «{old}» немає малюнків плиток або їхніх властивостей.")
    # two mods with one number of tiles would mix them up in the game; the numbers are for good: worlds keep them
    taken = {k for m in owntiles.tile_mods().values() if m["id"] != mod for k in m["numbers"].values()}
    free = (k for k in range(owntiles.NUMBER[1], owntiles.NUMBER[0], -1) if k not in taken and k not in {d[1] for d in defs})
    defs = [(n, k if owntiles.NUMBER[0] <= k <= owntiles.NUMBER[1] and k not in taken else next(free), f) for n, k, f in defs]
    new = check_writable(out.with_name(out.name + ".new"))
    shutil.rmtree(new, ignore_errors=True)
    try:
        media = new / "42" / "media"
        (media / "texturepacks").mkdir(parents=True)
        (new / "common").mkdir()
        for f in packs:
            shutil.copy2(f, media / "texturepacks" / f.name)
        for _, _, f in defs:
            shutil.copy2(f, media / f.name)
        title = " ".join((i.get("name") or [old])[0].split())
        item = item_of(root)
        (new / "42" / "mod.info").write_text("\n".join(
            [f"name={title} (tiles for B42)", f"id={mod}", "versionMin=42.0",
             f"description=The tiles of the mod {old}" + (f" (Workshop {item})" if item else "") + " by its authors, for your own game: do not publish it.",
             *(f"pack={line.split()[0]}" for line in i.get("pack", []) if line.split()), *(f"tiledef={n} {k}" for n, k, _ in defs)]) + "\n", encoding="utf-8")
        (new / MARK).write_text(json.dumps({"mod": old, "name": title, "item": item}, ensure_ascii=False), encoding="utf-8")
        if out.exists():
            shutil.rmtree(out)
        new.rename(out)
    finally:
        shutil.rmtree(new, ignore_errors=True)
    return out


def ready(slug: str) -> dict:
    """Make the tiles of old mods here fit for the game, as many as the buildings of an opened mod need:
    {made: names, buildings: how many can be placed now that could not, left: how many still cannot, sheets: what is still missing}."""
    from . import objects, owntiles
    objects.forget_mods()
    lost, before, c = _lost(slug)
    try:
        want = required(i) if lost and (i := item_of(c.get("source") or "") or item_of(c["root"])) else []
    except OSError:
        want = []
    names = []
    for m in _pick(lost, want):
        adapt(m["root"])
        owntiles.tile_mods.cache_clear()  # the next one must not take the same number
        names.append(m["name"])
    objects.forget_mods()
    lost, left, _ = _lost(slug)
    return {"made": names, "buildings": before - left, "left": left, "sheets": sorted(lost)}
