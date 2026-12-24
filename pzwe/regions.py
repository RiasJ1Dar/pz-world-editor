"""Ready files of OpenStreetMap data for a whole region: what a city needs that is too big for the servers that answer questions.

The list of regions and the files come from Geofabrik (the whole Earth, big countries by their parts) and from OpenStreetMap France
(the provinces of some countries, the regions of Ukraine among them). Only the name of a file leaves the computer. A download goes
on from where it stopped, is checked against the sum the server gives, and is kept for sixty days."""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.request

from . import osm

INDEX = "https://download.geofabrik.de/index-v1.json"
FINE = "https://download.openstreetmap.fr"
KEEP = 60 * 86400
FILE_MAX = 450_000_000  # bytes: more than this takes too long to read
_lock = threading.Lock()


class Stopped(ValueError):
    pass


def _folder():
    return osm.CACHE / "regions"


def _page(url: str, name: str, limit: int = 12_000_000) -> bytes:
    f = _folder() / name
    try:
        if time.time() - f.stat().st_mtime < KEEP:
            return f.read_bytes()
    except OSError:
        pass
    try:
        raw = osm._read(url, limit=limit, timeout=40)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        raw = b""  # there is no such page, and there will be none tomorrow
    except OSError:
        if f.is_file():  # no answer: last month's list is better than none
            return f.read_bytes()
        raise
    time.sleep(.2)
    osm._keep(f"regions/{name}", raw)
    return raw


def _inside(p, rings: list) -> bool:
    """rings: outer ones and holes together, by the even-odd rule."""
    x, y = p
    odd = False
    for r in rings:
        for (ax, ay), (bx, by) in zip(r, r[1:] + r[:1]):
            if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                odd = not odd
    return odd


def _poly(raw: bytes) -> list:
    rings, now = [], None
    for line in raw.decode("utf-8", "replace").splitlines()[1:]:
        q = line.split()
        if len(q) == 2 and now is not None:
            now.append((float(q[0]), float(q[1])))
        elif q == ["END"]:
            if now:
                rings.append(now)
            now = None
        elif q:
            now = []
    return rings


def _grid(box: list[float]) -> list:
    w, s, e, n = box
    return [(w + (e - w) * i / 6, s + (n - s) * j / 6) for i in range(7) for j in range(7)]


def _size(url: str) -> int:
    req = urllib.request.Request(url, headers=osm.UA, method="HEAD")
    with urllib.request.urlopen(req, timeout=30) as r:
        return int(r.headers.get("Content-Length") or 0)


def _name(key: str) -> str:
    return re.sub(r"[_-]+", " ", key.rsplit("/", 1)[-1]).strip().title()


def find(box: list[float], agree: bool = False) -> list[dict]:
    """The files that hold the whole box together, the smallest there are: [{key, name, url, size, have}]"""
    osm._agreed(agree)
    pts = _grid(box)
    try:
        rows = json.loads(_page(INDEX, "index.json"))["features"]
        big = []
        for q in rows:
            g, url = q.get("geometry") or {}, q["properties"].get("urls", {}).get("pbf")
            rings = [r for part in ([g["coordinates"]] if g.get("type") == "Polygon" else g.get("coordinates", [])) for r in part]
            if url and rings and any(_inside(p, rings) for p in pts):
                big.append((rings, url, q["properties"]["name"]))
        out = []
        whole = [q for q in big if all(_inside(p, q[0]) for p in pts)]
        for _, url, _ in sorted(big, key=lambda q: q[1].count("/")):  # provinces of a country
            path = url.split("geofabrik.de/")[-1].removesuffix("-latest.osm.pbf").replace("-", "_")
            path = re.sub(r"/([^/]+)/\1$", r"/\1", path)  # europe/ukraine/ukraine
            if path.count("/") != 1:
                continue
            tag = path.replace("/", "~")
            for n in re.findall(r'href="([\w-]+)\.poly"', _page(f"{FINE}/polygons/{path}/", f"{tag}.html").decode("utf-8", "replace")):
                rings = _poly(_page(f"{FINE}/polygons/{path}/{n}.poly", f"{tag}~{n}.poly"))
                hit = {i for i, p in enumerate(pts) if _inside(p, rings)}
                if hit:
                    out.append((hit, f"{path}/{n}", f"{FINE}/extracts/{path}/{n}-latest.osm.pbf", _name(n)))
        fine, left = [], set(range(len(pts)))
        for hit, key, url, name in sorted(out, key=lambda q: -len(q[0])):
            if hit & left:
                fine.append({"key": key, "name": name, "url": url})
                left -= hit
        ways = [fine] if fine and not left else []
        ways += [[{"key": url.split("geofabrik.de/")[-1].removesuffix("-latest.osm.pbf"), "name": name, "url": url}] for _, url, name in whole]
        best = None
        for way in ways:
            for q in way:
                got = file(q["key"])
                q["have"], q["size"] = bool(got), got.stat().st_size if got else 0
            if all(q["have"] for q in way):  # it is all here: nobody has to be asked
                return way
        for way in ways:
            for q in way:
                q["size"] = q["size"] or _size(q["url"])
            size = sum(q["size"] for q in way)
            if best is None or size < best[0]:
                best = (size, way)
    except (OSError, ValueError, KeyError) as e:
        raise osm.NoAnswer("Список областей OpenStreetMap не завантажився. Спробуйте трохи пізніше") from e
    if best is None:
        raise ValueError("Для цього місця немає готового файлу з даними")
    return best[1]


def any_here() -> bool:
    return any(_folder().glob("*.osm.pbf"))


def file(key: str):
    """The file of a region that is on this computer and not old, or None."""
    f = _folder() / (key.replace("/", "~") + ".osm.pbf")
    try:
        return f if time.time() - f.stat().st_mtime < KEEP else None
    except OSError:
        return None


def download(region: dict, agree: bool = False, progress=None):
    """Get the file of a region; progress(bytes so far, bytes in all) may raise Stopped. What came is kept for the next try."""
    osm._agreed(agree)
    if got := file(region["key"]):
        return got
    if region["size"] > FILE_MAX:
        raise ValueError(f"Файл області завеликий: {region['size'] / 1e6:.0f} МБ, найбільше {FILE_MAX / 1e6:.0f}")
    f = _folder() / (region["key"].replace("/", "~") + ".osm.pbf")
    f.parent.mkdir(parents=True, exist_ok=True)
    part, mark = f.with_name(f.name + ".part"), f.with_name(f.name + ".etag")
    with _lock:
        for attempt in range(4):
            have = part.stat().st_size if part.exists() else 0
            was = mark.read_text(encoding="utf-8") if mark.exists() else ""
            head = {**osm.UA, **({"Range": f"bytes={have}-", "If-Range": was} if have and was else {})}
            try:
                with urllib.request.urlopen(urllib.request.Request(region["url"], headers=head), timeout=60) as r:
                    more = r.status == 206
                    tag = r.headers.get("ETag") or r.headers.get("Last-Modified") or ""
                    mark.write_text("" if tag.startswith("W/") else tag, encoding="utf-8")
                    have = have if more else 0
                    total = have + int(r.headers.get("Content-Length") or 0)
                    with open(part, "ab" if more else "wb") as o:
                        while chunk := r.read(1 << 18):
                            o.write(chunk)
                            have += len(chunk)
                            if have > FILE_MAX:
                                raise ValueError("Файл області завеликий")
                            if progress:
                                progress(have, total)
                if have == total:
                    break
            except OSError as e:
                if getattr(e, "code", None) == 416 and have:  # all of it is here already: the check below tells
                    break
                if attempt == 3:
                    raise osm.NoAnswer("Завантаження обірвалося. Натисніть ще раз: воно продовжиться з того самого місця") from None
                time.sleep(3 * (attempt + 1))
        else:
            raise osm.NoAnswer("Завантаження обірвалося. Натисніть ще раз: воно продовжиться з того самого місця")
        want = ""
        try:
            want = (re.search(rb"\b[0-9a-f]{32}\b", osm._read(region["url"] + ".md5", limit=1000, timeout=30)) or [b""])[0].decode()
        except OSError:
            pass  # no sum: the size is right, and a broken file will not open
        if want:
            h = hashlib.md5()
            with open(part, "rb") as r:
                while chunk := r.read(1 << 20):
                    h.update(chunk)
            if h.hexdigest() != want:
                part.unlink()
                raise ValueError("Файл області завантажився з помилкою. Спробуйте ще раз")
        part.replace(f)
        mark.unlink(missing_ok=True)
    return f
