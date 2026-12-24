"""Houses OpenStreetMap does not have: outlines a program of Microsoft has found on pictures from the air (Global ML Building
Footprints, ODbL). In many villages people have drawn the streets and not one house. Where the houses have been drawn by hand, those are better (their shapes, floors and names; the program glues the
houses of old towns together), and only what nobody has drawn is added. The pictures of both may lie some metres apart, in one quarter
more than in the next, so the outlines are first moved to where the drawn houses say."""
from __future__ import annotations

import csv
import gzip
import io
import json
import math
import threading
import urllib.request
import zlib

from . import jobs, osm

LIST = "https://minedbuildings.z5.web.core.windows.net/global-buildings/dataset-links.csv"
CREDIT = "Microsoft Global ML Building Footprints (ODbL 1.0)"
LEVEL = 9  # the files are squares of this level of the web maps
FILE_MAX = 400_000_000
LEAST = 25  # square metres: smaller ones between drawn houses are left out
FAR = 15  # metres the outlines of a picture may be aside
PAIRS = 15  # so many houses near each other tell how far
NO_ROOF = {"landuse": {"basin", "reservoir", "brownfield", "railway", "cemetery"}, "natural": {"water"}, "man_made": {"wastewater_plant"},
           "leisure": {"swimming_pool", "pitch", "track", "park", "playground"}, "amenity": {"parking", "grave_yard"}}  # what the program of Microsoft
# takes for a roof; bushes and graves too. Whoever has drawn a park has drawn its houses
TILE = .0045, .003  # degrees of longitude and latitude: 300 m or so
STREETS = {"residential", "living_street", "unclassified", "tertiary", "secondary", "service", "track"}


def _tile(p) -> tuple[int, int]:
    return math.floor(p[0] / TILE[0]), math.floor(p[1] / TILE[1])


def _built(items: list[dict]) -> list[dict]:
    return [q for q in items if q.get("rings") and q["tags"].get("building", "no") != "no"]


def wanted(items: list[dict]) -> bool:
    """Are there streets with next to no houses along them?"""
    streets: dict = {}
    for q in items:
        if q["tags"].get("highway") in ("residential", "living_street") and q.get("line"):
            for a, b in zip(q["line"], q["line"][1:]):
                k = max(1, math.ceil(math.dist(a, b) / .0005))
                for i in range(k):
                    t = _tile((a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k))
                    streets[t] = streets.get(t, 0) + 1
    have: dict = {}
    for q in _built(items):
        t = _tile(q["rings"][0][0])
        have[t] = have.get(t, 0) + 1
    some = [t for t, n in streets.items() if n >= 4]
    return sum(have.get(t, 0) < 3 for t in some) > .1 * len(some)


def keys(box: list[float]) -> list[str]:
    """The names of the squares a box touches."""
    n = 2 ** LEVEL

    def at(lon, lat):
        return int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)
    (x0, y0), (x1, y1) = at(box[0], box[3]), at(box[2], box[1])
    return ["".join(str((x >> i & 1) + 2 * (y >> i & 1)) for i in range(LEVEL - 1, -1, -1)) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]


def _file(row: dict) -> bytes:
    """A square of the data set, kept on the disk."""
    f = osm.CACHE / "houses" / f"{row['QuadKey']}-{zlib.crc32(row["Url"].encode())}.gz"
    if f.is_file():
        return f.read_bytes()
    out, long = [], 0
    with osm._open(urllib.request.Request(row["Url"], headers=osm.UA), 60) as r:
        all_ = int(r.headers.get("Content-Length") or 0)
        while b := r.read(1 << 18):
            out.append(b)
            long += len(b)
            if long > FILE_MAX:
                raise ValueError("Забагато даних для цієї ділянки: зменште її")
            jobs.tell("download", long, all_)
    if all_ and long != all_:
        raise OSError("the answer broke off")
    f.parent.mkdir(parents=True, exist_ok=True)
    t = f.with_suffix(f".{threading.get_ident()}.tmp")
    t.write_bytes(b"".join(out))
    t.replace(f)
    return f.read_bytes()




def read(raw: bytes, box: list[float]) -> list[list]:
    """The outlines of one file that lie in a box."""
    out = []
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8") as f:
        for line in f:
            i = line.find("[[[")  # most lines are far away: look at their first corner only
            if i < 0:
                continue
            lon, lat = line[i + 3:line.index("]", i)].split(",")[:2]
            if box[0] <= float(lon) <= box[2] and box[1] <= float(lat) <= box[3]:
                out.append([tuple(p[:2]) for p in json.loads(line)["geometry"]["coordinates"][0]])
    return out


def fetch(box: list[float]) -> list[list]:
    raw = osm._kept("houses.csv")
    if raw is None:
        raw = osm._read(LIST, timeout=40)
        osm._keep("houses.csv", raw)
    names = {k.lstrip("0") for k in keys(box)}
    rows = [r for r in csv.DictReader(io.StringIO(raw.decode("utf-8"))) if r["QuadKey"].lstrip("0") in names]
    return [ring for r in rows for ring in read(_file(r), box)]


def _box(r: list) -> tuple:
    return min(p[0] for p in r), min(p[1] for p in r), max(p[0] for p in r), max(p[1] for p in r)


def _under(b: tuple) -> list[tuple[int, int]]:
    (i0, j0), (i1, j1) = _tile(b[:2]), _tile(b[2:])
    return [(i, j) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1)]


def _area(r: list) -> float:
    k = math.cos(math.radians(r[0][1])) * 111320 * 111320
    return abs(sum((a[0] - r[0][0]) * (b[1] - r[0][1]) - (b[0] - r[0][0]) * (a[1] - r[0][1]) for a, b in zip(r, r[1:] + r[:1]))) / 2 * k


def _in(p, ring: list) -> bool:
    odd = False
    for a, b in zip(ring, ring[1:] + ring[:1]):
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]:
            odd = not odd
    return odd


def _mid(r: list) -> tuple[float, float]:
    r = r[:-1] if len(r) > 1 and tuple(r[0]) == tuple(r[-1]) else r
    return sum(p[0] for p in r) / len(r), sum(p[1] for p in r) / len(r)


def _peak(some: list[tuple[float, float]]) -> tuple[float, float] | None:
    """The offset most of the pairs agree on, in metres; None when they do not."""
    if len(some) < PAIRS:
        return None
    grid: dict = {}
    for x, y in some:
        for i in range(math.floor(x) - 1, math.floor(x) + 3):
            for j in range(math.floor(y) - 1, math.floor(y) + 3):
                grid[i, j] = grid.get((i, j), 0) + 1
    (i, j), n = max(grid.items(), key=lambda q: (q[1], -math.hypot(*q[0]), q[0]))
    if n < max(PAIRS * .6, .3 * len(some)):
        return None
    close = [(x, y) for x, y in some if abs(x - i) <= 3 and abs(y - j) <= 3]
    return sum(p[0] for p in close) / len(close), sum(p[1] for p in close) / len(close)


def straight(items: list[dict], rings: list[list]) -> list[list]:
    """The outlines moved to where the drawn houses stand: each quarter by its own pairs of like houses, or by those of the whole place."""
    if not rings:
        return rings
    lon0, lat0 = rings[0][0][:2]
    ky = 111320.0
    kx = ky * math.cos(math.radians(lat0))
    flat = lambda p: ((p[0] - lon0) * kx, (p[1] - lat0) * ky)  # noqa: E731
    near: dict = {}
    for q in _built(items):
        for r in q["rings"]:
            if len(r) > 3 and (a := _area(r)) >= 40:
                x, y = flat(_mid(r))
                near.setdefault((int(x // FAR), int(y // FAR)), []).append((x, y, a))
    if not near:
        return rings
    cells: dict = {}
    mids = [flat(_mid(r)) for r in rings]
    for (x, y), r in zip(mids, rings):
        a = _area(r)
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for u, v, b in near.get((int(x // FAR) + i, int(y // FAR) + j), ()):
                    if .4 < a / b < 2.5 and math.hypot(u - x, v - y) <= FAR:
                        cells.setdefault((int(x // 250), int(y // 250)), []).append((u - x, v - y))
    whole = _peak([p for v in cells.values() for p in v])
    known: dict = {}

    def by(cell) -> tuple[float, float]:
        if cell not in known:
            got = _peak(cells.get(cell, [])) or _peak([p for i in (-1, 0, 1) for j in (-1, 0, 1) for p in cells.get((cell[0] + i, cell[1] + j), ())])
            known[cell] = got or whole or (0.0, 0.0)
        return known[cell]
    out = []
    for (x, y), r in zip(mids, rings):
        dx, dy = by((int(x // 250), int(y // 250)))
        out.append([(p[0] + dx / kx, p[1] + dy / ky) for p in r])
    return out


def add(items: list[dict], rings: list[list]) -> list[dict]:
    """The outlines nobody has drawn. Where OpenStreetMap has less than a third of them, all but those that are there already;
    elsewhere only those that touch nothing."""
    rings = straight(items, rings)
    have: dict = {}
    boxes: dict = {}
    for q in _built(items):
        r = q["rings"][0]
        t = _tile(r[0])
        have[t] = have.get(t, 0) + 1
        for r in q["rings"]:
            b = _box(r)
            for v in _under(b):
                boxes.setdefault(v, []).append(b)
    bare: dict = {}
    for q in items:
        if q.get("rings") and any(q["tags"].get(k) in v for k, v in NO_ROOF.items()):
            for r in q["rings"]:
                for v in _under(_box(r)):
                    bare.setdefault(v, []).append(r)
    ways: dict = {}  # points of the streets and the rails, every five metres or so: cars and wagons look like roofs from above
    for q in items:
        if q.get("line") and not q["tags"].get("tunnel") and (q["tags"].get("highway", "footway") not in ("footway", "path", "steps", "service", "track") or "railway" in q["tags"]):
            for a, b in zip(q["line"], q["line"][1:]):
                n = max(1, math.ceil(math.dist(a, b) / .00005))
                for i in range(n):
                    p = a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n
                    ways.setdefault(_tile(p), []).append(p)
    new: dict = {}
    for r in rings:
        new.setdefault(_tile(r[0]), []).append(r)
    out = []
    for t, some in new.items():
        drawn = have.get(t, 0) * 3 > len(some)
        for r in some:
            x, y = (sum(p[i] for p in r[:-1]) / (len(r) - 1) for i in (0, 1))
            if any(_in((x, y), g) for g in bare.get(_tile((x, y)), ())):
                continue
            if drawn:
                b = _box(r)
                if _area(r) < LEAST or any(q[0] < b[2] and q[2] > b[0] and q[1] < b[3] and q[3] > b[1] for v in _under(b) for q in boxes.get(v, ())) \
                        or any(b[0] < p[0] < b[2] and b[1] < p[1] < b[3] and _in(p, r) for v in _under(b) for p in ways.get(v, ())):
                    continue
            b = _box(r)
            if not any(q[0] <= x <= q[2] and q[1] <= y <= q[3] or b[0] <= (q[0] + q[2]) / 2 <= b[2] and b[1] <= (q[1] + q[3]) / 2 <= b[3]
                       for v in _under(b) for q in boxes.get(v, ())):
                out.append({"id": f"seen/{r[0][0]:.6f},{r[0][1]:.6f}", "tags": {"building": "yes"}, "rings": [r], "holes": []})
    return out


def fill(d: dict, box: list[float], agree: bool) -> dict:
    """The data of a place with the missing houses; as it was when nothing is missing or the server does not answer."""
    if not agree or not any(q["tags"].get("highway") for q in d["items"]) and not _built(d["items"]):
        return d
    try:
        more = add(d["items"], fetch(box))
    except (OSError, EOFError, KeyError, osm.NoAnswer):
        return {**d, "bare": True} if wanted(d["items"]) else d
    return {**d, "items": [*d["items"], *more], "credit": f"{d['credit']}; {CREDIT}", "seen": len(more)} if more else d
