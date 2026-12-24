"""The building library from Steam Workshop: the ranked list of map mods, downloads and updates with SteamCMD.

- The list: the Workshop browse pages (Map tag, most subscribed, 30 a page) give the order; the keyless
  ISteamRemoteStorage/GetPublishedFileDetails call gives title, size, tags, last update and preview.
  Kept in temp\\worlded-imports\\workshop_top.json for a day.
- What is on the computer: items SteamCMD fetched (temp\\downloads\\workshop, its appworkshop_108600.acf keeps the
  version of each) and the player's own Steam subscriptions (Steam keeps those up to date; we only read them).
  An item that is here already cannot be downloaded again; it can be updated when the Workshop has a newer one.
- Download / update: one background job at a time, SteamCMD anonymous, ten items a call; every item that arrives
  is opened into the library (modimport.open_mod, refresh), so its buildings show up in the catalog.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import modimport
import os

from .config import ZOMBOID_ROOT

# SteamCMD (Valve's official command-line Steam client): PZWE_STEAMCMD, <work>\tools\steamcmd, or on PATH
STEAMCMD = Path(os.environ.get("PZWE_STEAMCMD") or (
    ZOMBOID_ROOT / "tools" / "steamcmd" / "steamcmd.exe" if (ZOMBOID_ROOT / "tools" / "steamcmd" / "steamcmd.exe").exists()
    else shutil.which("steamcmd") or ZOMBOID_ROOT / "tools" / "steamcmd" / "steamcmd.exe"))
DL_ROOT = ZOMBOID_ROOT / "temp" / "downloads" / "workshop"
DL_ACF = DL_ROOT / "steamapps" / "workshop" / "appworkshop_108600.acf"
STEAM_ACF = modimport.WORKSHOP.parent.parent / "appworkshop_108600.acf"
TOP_FILE = modimport.IMPORTS / "workshop_top.json"
PER_PAGE = 30
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "en-US,en"}
BROWSE = ("https://steamcommunity.com/workshop/browse/?appid=108600&browsesort=totaluniquesubscribers"
          "&section=readytouseitems&requiredtags%5B%5D=Map&actualsort=totaluniquesubscribers&days=-1&p={p}")
DETAILS = "https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/"


def _get(url: str, data: bytes | None = None) -> bytes:
    req = urllib.request.Request(url, data=data, headers=UA)
    return urllib.request.urlopen(req, timeout=60).read()


def _page(p: int, find: str = "") -> tuple[list[str], int]:
    """Ids of one browse page in order, and how many map items the Workshop has. find: any items with these words instead of maps."""
    url = BROWSE.format(p=p)
    if find:
        url = url.replace("&requiredtags%5B%5D=Map", "&searchtext=" + urllib.parse.quote(find))
    r = _get(url).decode("utf-8", "replace")
    ids = re.findall(r'publishedfileid\\?":\\?"(\d+)', r)
    seen, out = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    m = re.search(r'total_count\\?":(\d+)', r)
    return out[:PER_PAGE], int(m.group(1)) if m else 0


def details(ids: list[str]) -> dict[str, dict]:
    out = {}
    for k in range(0, len(ids), 100):
        part = ids[k:k + 100]
        body = {"itemcount": len(part)}
        for i, x in enumerate(part):
            body[f"publishedfileids[{i}]"] = x
        res = json.loads(_get(DETAILS, urllib.parse.urlencode(body).encode()))["response"]["publishedfiledetails"]
        for x in res:
            if x.get("result") != 1:
                out[x["publishedfileid"]] = {"id": x["publishedfileid"], "gone": True}
                continue
            tags = [t["tag"] for t in x.get("tags", [])]
            out[x["publishedfileid"]] = {
                "id": x["publishedfileid"], "title": x.get("title") or "", "size": int(x.get("file_size") or 0),
                "updated": int(x.get("time_updated") or 0), "subs": int(x.get("lifetime_subscriptions") or 0),
                "tags": tags, "builds": [t for t in tags if t.lower().startswith("build")],
                "preview": x.get("preview_url") or ""}
    return out


PAGE = "https://steamcommunity.com/sharedfiles/filedetails/?id={id}"


def _bbcode_text(s: str) -> str:
    s = re.sub(r"\[url=([^\]]+)\](.*?)\[/url\]", r"\2 (\1)", s, flags=re.S | re.I)
    s = re.sub(r"\[img\].*?\[/img\]", "", s, flags=re.S | re.I)
    s = re.sub(r"\[\*\]", "• ", s)
    s = re.sub(r"\[/?[a-zA-Z0-9]+(=[^\]]*)?\]", "", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def item_info(item_id: str) -> dict:
    """One Workshop item for the info card: title, description (plain text), all preview pictures (from its
    Workshop page), tags, size, dates, its Steam page, and what we have of it here (library: buildings)."""
    item_id = str(int(item_id))
    cache_f = modimport.IMPORTS / "workshop_info" / f"{item_id}.json"
    try:
        c = json.loads(cache_f.read_text(encoding="utf-8"))
        if c.get("time", 0) > time.time() - 86400:
            return _with_local(c)
    except (OSError, ValueError):
        pass
    body = urllib.parse.urlencode({"itemcount": 1, "publishedfileids[0]": item_id}).encode()
    x = json.loads(_get(DETAILS, body))["response"]["publishedfiledetails"][0]
    if x.get("result") != 1:
        raise LookupError(f"Предмета {item_id} у Workshop немає")
    pics = [x.get("preview_url")] if x.get("preview_url") else []
    try:
        h = _get(PAGE.format(id=item_id)).decode("utf-8", "replace")
        for u in re.findall(r'(https://images\.steamusercontent\.com/ugc/\d+/[0-9A-F]+/)', h):
            if u not in pics and not any(p.startswith(u) for p in pics):
                pics.append(u)
    except OSError:
        pass
    c = {"time": time.time(), "id": item_id, "title": x.get("title") or "", "url": PAGE.format(id=item_id),
         "description": _bbcode_text(x.get("description") or "")[:4000], "pictures": pics[:20],
         "tags": [t["tag"] for t in x.get("tags", [])], "size": int(x.get("file_size") or 0),
         "created": int(x.get("time_created") or 0), "updated": int(x.get("time_updated") or 0),
         "subs": int(x.get("lifetime_subscriptions") or 0)}
    cache_f.parent.mkdir(parents=True, exist_ok=True)
    cache_f.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    return _with_local(c)


def _with_local(c: dict) -> dict:
    c = dict(c)
    h = local().get(c["id"])
    c["here"] = None
    if h:
        lib = _library_sources().get(h["path"])
        c["here"] = {"where": h["where"], "path": h["path"], "version": h["version"],
                     "library": {"slug": lib["slug"], "counts": lib["counts"], "maps": lib["maps"]} if lib else None}
    return c


def _acf(path: Path) -> dict[str, dict]:
    """WorkshopItemsInstalled of an appworkshop acf: {id: {size, timeupdated}}."""
    try:
        t = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    i = t.find('"WorkshopItemsInstalled"')
    if i < 0:
        return {}
    j = t.find('"WorkshopItemDetails"', i)
    block = t[i:j if j > 0 else len(t)]
    out = {}
    for m in re.finditer(r'"(\d+)"\s*\{([^}]*)\}', block):
        vals = dict(re.findall(r'"(\w+)"\s*"([^"]*)"', m.group(2)))
        out[m.group(1)] = {"size": int(vals.get("size") or 0), "timeupdated": int(vals.get("timeupdated") or 0)}
    return out


def local() -> dict[str, dict]:
    """Items on this computer: {id: {where: downloaded|steam, path, version}}."""
    out = {}
    steam = _acf(STEAM_ACF)
    if modimport.WORKSHOP.exists():
        for d in modimport.WORKSHOP.iterdir():
            if d.is_dir() and d.name.isdigit():
                out[d.name] = {"where": "steam", "path": str(d), "version": steam.get(d.name, {}).get("timeupdated", 0)}
    mine = _acf(DL_ACF)
    if modimport.DOWNLOADED.exists():
        for d in modimport.DOWNLOADED.iterdir():
            if d.is_dir() and d.name.isdigit() and d.name not in out:
                out[d.name] = {"where": "downloaded", "path": str(d), "version": mine.get(d.name, {}).get("timeupdated", 0)}
    return out


def _library_sources() -> dict[str, dict]:
    return {str(Path(m["source"])): m for m in modimport.opened()}


def top(limit: int | None = 50, refresh: bool = False) -> dict:
    """The most subscribed map items (limit None: all of them), each with its state here:
    state "new" (can be downloaded), "have" (here and current), "update" (the Workshop has a newer one),
    "steam" (a Steam subscription: Steam updates it). in_library: opened into the building library."""
    cache = {}
    try:
        cache = json.loads(TOP_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    fresh = cache.get("time", 0) > time.time() - 86400 and not refresh
    order: list[str] = cache.get("order", []) if fresh else []
    total = cache.get("total", 0) if fresh else 0
    info: dict[str, dict] = cache.get("items", {}) if fresh else {}
    want = limit or total or 10 ** 6
    p = len(order) // PER_PAGE + 1
    while len(order) < want:
        ids, total = _page(p)
        if not ids:
            break
        order += [i for i in ids if i not in order]
        p += 1
        if limit is None:
            want = total
    missing = [i for i in order if i not in info]
    if missing:
        info.update(details(missing))
    modimport.IMPORTS.mkdir(parents=True, exist_ok=True)
    TOP_FILE.write_text(json.dumps({"time": time.time() if not fresh else cache["time"], "total": total,
                                    "order": order, "items": info}, ensure_ascii=False), encoding="utf-8")
    return _states(order[:limit or len(order)], info, total)


TILES_FILE = modimport.IMPORTS / "workshop_tiles.json"
TILES = ("tiles", "tile pack", "tilepack", "furniture")  # what the authors of such mods call them
TILES_NAME = re.compile(r"\btiles?\b|tile ?(pack|set)|tiles\b|furnitur|\bdecor\b", re.I)


def tiles(refresh: bool = False) -> dict:
    """The mods with furniture and tiles: those for this build of the game first, then by subscribers.
    The Workshop has no tag for them, so they are found by name."""
    cache = {}
    try:
        cache = json.loads(TILES_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if refresh or cache.get("time", 0) < time.time() - 86400:
        jobs = [(p, w) for w in TILES for p in (1, 2, 3)]
        with ThreadPoolExecutor(4) as pool:
            ids = list(dict.fromkeys(i for found, _ in pool.map(lambda q: _page(*q), jobs) for i in found))
        info = {i: d for i, d in details(ids).items() if TILES_NAME.search(d.get("title", "")) and "building menu" not in d["title"].lower()}
        cache = {"time": time.time(), "order": sorted(info, key=lambda i: ("Build 42" not in info[i].get("builds", []), -info[i]["subs"])), "items": info}
        modimport.IMPORTS.mkdir(parents=True, exist_ok=True)
        TILES_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return _states(cache["order"], cache["items"], len(cache["order"]))


def _states(order: list[str], info: dict, total: int) -> dict:
    here, lib = local(), _library_sources()
    items = []
    for rank, i in enumerate(order, 1):
        it = dict(info.get(i) or {"id": i, "gone": True})
        it["rank"] = rank
        h = here.get(i)
        if h:
            it["path"] = h["path"]
            it["in_library"] = h["path"] in lib
            if h["where"] == "steam":
                it["state"] = "steam"
            elif it.get("updated") and h["version"] and it["updated"] > h["version"]:
                it["state"] = "update"
            else:
                it["state"] = "have"
        else:
            it["state"] = "gone" if it.get("gone") else "new"
            it["in_library"] = False
        items.append(it)
    free = shutil.disk_usage(DL_ROOT if DL_ROOT.exists() else ZOMBOID_ROOT).free
    return {"total": total, "items": items, "free_bytes": free, "job": status(),
            "counts": {s: sum(1 for x in items if x["state"] == s) for s in ("new", "have", "update", "steam", "gone")}}


def check_updates() -> dict:
    """Items downloaded with SteamCMD that the Workshop has a newer version of (run when the editor starts)."""
    here = {k: v for k, v in local().items() if v["where"] == "downloaded"}
    if not here:
        return {"checked": 0, "updates": []}
    det = details(list(here))
    ups = [{"id": i, "title": d.get("title"), "size": d.get("size")} for i, d in det.items()
           if not d.get("gone") and d.get("updated", 0) > here[i]["version"] > 0]
    return {"checked": len(here), "updates": ups}


# ---------------------------------------------------------------- download job

_job: dict = {"state": "idle"}
_lock = threading.Lock()


def status() -> dict:
    return {k: v for k, v in _job.items() if k != "thread"}


def download(ids: list[str], update: bool = False) -> dict:
    """Download (or, update=True, also re-fetch items that have a newer version) in the background.
    Items already here and current are skipped: nothing is downloaded twice. Steam subscriptions are skipped
    (Steam keeps them). Poll status()."""
    with _lock:
        if _job.get("state") == "running":
            raise RuntimeError("Завантаження вже йде: дочекайтеся кінця")
        if not STEAMCMD.exists():
            raise FileNotFoundError(f"Немає SteamCMD: {STEAMCMD}")
        here = local()
        det = details([str(i) for i in ids])
        todo, skipped = [], []
        for i in dict.fromkeys(str(x) for x in ids):
            h, d = here.get(i), det.get(i, {})
            if d.get("gone"):
                skipped.append({"id": i, "why": "немає у Workshop"})
            elif h and h["where"] == "steam":
                skipped.append({"id": i, "why": "підписка в Steam"})
            elif h and not d.get("updated", 0) > h["version"]:
                skipped.append({"id": i, "why": "уже скачано, оновлень немає"})
            else:
                todo.append(i)
        _job.clear()
        _job.update({"state": "running", "total": len(todo), "done": 0, "ok": [], "failed": [], "skipped": skipped,
                     "bytes": sum(det.get(i, {}).get("size", 0) for i in todo), "current": None,
                     "titles": {i: det.get(i, {}).get("title", i) for i in todo}, "started": time.time(),
                     "library": []})
        t = threading.Thread(target=_run, args=(todo,), daemon=True)
        _job["thread"] = t
        t.start()
    return status()


def _things(item: str) -> int:
    """How many things and floors of its own a downloaded item has."""
    from . import objects, owntiles
    objects.forget_mods()
    n = 0
    for mod, m in owntiles.tile_mods().items():
        if m["root"].is_relative_to(modimport.DOWNLOADED / item):
            try:
                n += len(owntiles.pictured(mod))
            except (OSError, ValueError):
                pass
    return n


def _run(todo: list[str]) -> None:
    try:
        DL_ROOT.mkdir(parents=True, exist_ok=True)
        for k in range(0, len(todo), 10):
            batch = todo[k:k + 10]
            _job["current"] = [_job["titles"].get(i, i) for i in batch]
            cmd = [str(STEAMCMD), "+force_install_dir", str(DL_ROOT), "+login", "anonymous"]
            for i in batch:
                cmd += ["+workshop_download_item", "108600", i, "validate"]
            cmd += ["+quit"]
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=7200,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            got = set(re.findall(r"Success\. Downloaded item (\d+)", r.stdout))
            for i in batch:
                _job["done"] += 1
                if i in got:
                    _job["ok"].append(i)
                    try:  # into the building library right away
                        c = modimport.open_mod(str(modimport.DOWNLOADED / i), refresh=True)
                        _job["library"].append({"id": i, "name": c["name"], "buildings": c["counts"]["buildings"],
                                                "new": c["counts"]["new"]})
                    except Exception as ex:  # noqa: BLE001 - not a map, or a format we cannot read
                        _job["library"].append({"id": i, "name": _job["titles"].get(i, i), "error": str(ex)[:200]})
                    if n := _things(i):  # furniture and tiles: they are in the lists of the editor now
                        _job["library"][-1].pop("error", None)
                        _job["library"][-1]["things"] = n
                else:
                    err = re.findall(rf"ERROR!.*{i}.*|Download item {i} failed.*", r.stdout)
                    _job["failed"].append({"id": i, "why": (err[0] if err else "SteamCMD не скачав")[:200]})
        _job["state"] = "done"
    except Exception as ex:  # noqa: BLE001
        _job["state"] = "error"
        _job["error"] = str(ex)
    finally:
        _job["current"] = None
        _job["finished"] = time.time()
