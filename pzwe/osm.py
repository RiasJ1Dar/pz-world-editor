"""Geographic data of real places: OpenStreetMap over the internet and files the person has.

Everything is brought to one form, a list of
    {"id": "way/12", "tags": {...}, and one of "at": (lon, lat) | "line": [(lon, lat), ...] | "rings": [...], "holes": [...]}

The internet is used only when the person said yes (agree=True) and started it: one request at a time, at least two seconds
between requests to a map server, answers kept on this computer for seven days. Only the text of a search, the corners of an
area or the number of a picture of the map leave the computer. The data is © OpenStreetMap contributors, ODbL 1.0: CREDIT goes
into the project and into the mod.
"""
from __future__ import annotations

import hashlib
import http.client
import itertools
import json
import math
import queue
import re
import socket
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

from .config import RUNS_DIR

CREDIT = "© OpenStreetMap contributors, ODbL 1.0 (openstreetmap.org/copyright)"
CACHE = RUNS_DIR.parent / "worlded-osm"
OVERPASS = ("https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter")
SMALL = "https://api.openstreetmap.org/api/0.6/map"  # only for a small place and only when the servers above do not answer
SMALL_PIECES = 4
SEARCH = "https://nominatim.openstreetmap.org/search"
TILES = "https://tile.openstreetmap.org"
UA = {"User-Agent": "PZWorldEditor/1.0 (map editor for a game; manual use)"}
KEEP = 7 * 86400
ANSWER_MAX, FILE_MAX, ITEMS_MAX = 24_000_000, 64 * 1024 * 1024, 120_000
PIECE = (0.02, 0.01)  # degrees of longitude and latitude asked for at once
PIECES_MAX = 64
WAYS = ("highway", "building", "natural", "landuse", "waterway", "railway", "barrier", "leisure", "amenity")
USED = set(WAYS) | {"shop", "tourism", "office", "man_made", "healthcare", "craft", "historic", "emergency"}
_gate = threading.Lock()
_last = [0.0]
LATE = 7  # seconds a server may think before the next one is asked too
PAUSE = 6  # seconds


class NoAnswer(ValueError):
    pass


def _agreed(agree: bool) -> None:
    if not agree:
        raise ValueError("Для цього потрібен інтернет: дозвольте редактору звертатися до серверів OpenStreetMap")


def _connect(address, timeout=60, source_address=None, **_):
    """Where the newer addresses (IPv6) of a server do not work, Windows waits 21 seconds for each: the common ones go first,
    and none is waited for long while there is another."""
    some = sorted(socket.getaddrinfo(*address, type=socket.SOCK_STREAM), key=lambda a: a[0] != socket.AF_INET)
    for i, (family, kind, proto, _, at) in enumerate(some, 1):
        s = socket.socket(family, kind, proto)
        try:
            s.settimeout(timeout if i == len(some) else min(timeout or 60, 5))
            s.connect(at)
            s.settimeout(timeout)
            return s
        except OSError:
            s.close()
            if i == len(some):
                raise
    raise OSError("no address")


class _Https(http.client.HTTPSConnection):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._create_connection = _connect


class _Handler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_Https, req, context=self._context)


def _open(req, timeout):
    return urllib.request.build_opener(_Handler).open(req, timeout=timeout)


def _read(url: str, data: bytes | None = None, limit: int = ANSWER_MAX, timeout: int = 60) -> bytes:
    req = urllib.request.Request(url, data=data, headers=UA)
    with _open(req, timeout) as r:
        raw = r.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Забагато даних для цієї ділянки: зменште її")
    return raw


def _kept(name: str) -> bytes | None:
    f = CACHE / name
    try:
        return f.read_bytes() if time.time() - f.stat().st_mtime < KEEP else None
    except OSError:
        return None


def _keep(name: str, raw: bytes) -> None:
    f = CACHE / name
    f.parent.mkdir(parents=True, exist_ok=True)
    t = f.with_name(f.name + ".tmp")
    t.write_bytes(raw)
    t.replace(f)


def _wait() -> None:
    d = _last[0] + 2 - time.monotonic()
    if d > 0:
        time.sleep(d)
    _last[0] = time.monotonic()


def search(text: str, agree: bool = False) -> list[dict]:
    """Up to five places with this name: [{name, lat, lon, box: [west, south, east, north], border: [[lon, lat]] when the map has its limits}]"""
    text = " ".join(str(text).split())
    if not text or len(text) > 180:
        raise ValueError("Введіть назву місця, до 180 символів")
    _agreed(agree)
    name = "s2_" + hashlib.sha256(text.lower().encode()).hexdigest()[:32] + ".json"
    raw = _kept(name)
    if raw is None:
        with _gate:
            _wait()
            try:
                raw = _read(SEARCH + "?" + urllib.parse.urlencode({"q": text, "format": "jsonv2", "limit": 5, "polygon_geojson": 1, "polygon_threshold": .0003}), limit=12_000_000, timeout=30)
                rows = json.loads(raw)
            except (OSError, ValueError) as e:
                raise NoAnswer("Пошук місць не відповів. Спробуйте ще раз трохи пізніше") from e
        if not isinstance(rows, list):
            raise NoAnswer("Пошук місць не відповів. Спробуйте ще раз трохи пізніше")
        _keep(name, raw)
    out = []
    for q in json.loads(raw):
        try:
            s, n, w, e = (float(v) for v in q.get("boundingbox", []))
            out.append({"name": str(q["display_name"]), "lat": float(q["lat"]), "lon": float(q["lon"]), "box": [w, s, e, n], "border": _border(q)})
        except (KeyError, ValueError, TypeError):
            continue
    return out


def _border(q: dict) -> list | None:
    """The outer line of a town, village or district (its biggest part), up to 1500 points; None for a street, a house, a point."""
    g = q.get("geojson") or {}
    if q.get("category") not in ("boundary", "place") or g.get("type") not in ("Polygon", "MultiPolygon"):
        return None
    area = lambda r: abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:])))  # noqa: E731
    ring = max((part[0] for part in ([g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"])), key=area)
    return [[round(float(v[0]), 6), round(float(v[1]), 6)] for v in ring[::len(ring) // 1500 + 1]]


def tile(z: int, x: int, y: int, agree: bool = False) -> bytes:
    """One picture of the map for choosing a place (never for making a map of them)."""
    if not (0 <= z <= 18 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        raise ValueError("Немає такого аркуша мапи")
    _agreed(agree)
    name = f"tiles/{z}_{x}_{y}.png"
    raw = _kept(name)
    if raw is None:
        try:
            raw = _read(f"{TILES}/{z}/{x}/{y}.png", limit=2_000_000, timeout=20)
        except OSError as e:
            raise NoAnswer("Сервер мапи не відповів") from e
        if raw[:4] != b"\x89PNG":
            raise NoAnswer("Сервер мапи не відповів")
        _keep(name, raw)
    return raw


# ---------------------------------------------------------------- an area over the internet

def pieces(box: list[float]) -> list[list[float]]:
    w, s, e, n = box
    if not (-179 <= w < e <= 179 and -84 <= s < n <= 84):
        raise ValueError("Ділянка має лежати між 179° заходу й сходу та 84° півдня й півночі")
    i, j = max(1, math.ceil((e - w) / PIECE[0] - 1e-9)), max(1, math.ceil((n - s) / PIECE[1] - 1e-9))
    if i * j > PIECES_MAX:
        raise ValueError("Завелика ділянка для одного разу: зменште розмір карти або масштаб")
    return [[w + (e - w) * a / i, s + (n - s) * b / j, w + (e - w) * (a + 1) / i, s + (n - s) * (b + 1) / j] for b in range(j) for a in range(i)]


def _query(box: list[float]) -> str:
    w, s, e, n = box
    at = f"({s:.6f},{w:.6f},{n:.6f},{e:.6f})"
    parts = [f'way["{k}"]{at};' for k in WAYS] + [f'relation["type"="multipolygon"]["{k}"]{at};' for k in ("building", "natural", "landuse", "leisure", "amenity")]
    parts += [f'node["{k}"]{at};' for k in ("shop", "amenity", "craft", "healthcare")] + [f'node["natural"="tree"]{at};', f'node["barrier"~"gate"]{at};',
                                                                                              f'node["highway"~"^(traffic_signals|bus_stop|street_lamp)$"]{at};', f'node["leisure"="playground"]{at};',
                                                                                              f'node["historic"~"^(monument|memorial)$"]{at};', f'node["tourism"="artwork"]{at};', f'node["emergency"="fire_hydrant"]{at};']
    return f"[out:json][timeout:50];({''.join(parts)});out geom;"


def fetch(box: list[float], agree: bool = False, progress=None, patience: float | None = None) -> dict:
    """Everything of the area from OpenStreetMap: {items, date, requests, credit}. All of it or an error.
    patience: seconds after which NoAnswer is raised (what came is kept), for a caller that has another way."""
    until = time.monotonic() + patience if patience else None
    todo = pieces(box)
    _agreed(agree)
    have: dict[str, dict] = {}
    dates, asked = set(), 0
    for i, b in enumerate(todo):
        if progress:
            progress(i, len(todo))
        name = "a_" + hashlib.sha256(("v2 " + " ".join(f"{v:.6f}" for v in b)).encode()).hexdigest()[:32] + ".json"
        raw = _kept(name)
        if raw is None:
            raw, n = _ask(_query(b), b if len(todo) <= SMALL_PIECES else None, until)
            asked += n
            _keep(name, raw)
        if raw.lstrip()[:1] == b"<":
            got = osm_xml(raw)
        else:
            d = json.loads(raw)
            dates.add(str(d.get("osm3s", {}).get("timestamp_osm_base", ""))[:10])
            got = overpass(d)
        for q in got:
            if q["id"] not in have or _points(q) > _points(have[q["id"]]):
                have[q["id"]] = q
        if len(have) > ITEMS_MAX:
            raise ValueError("Забагато даних для цієї ділянки: зменште її")
    return {"items": list(have.values()), "date": max(dates) if dates else "", "requests": asked, "credit": CREDIT}


BUSY = "Сервери OpenStreetMap не відповіли або перевантажені. Спробуйте пізніше, зменште ділянку або відкрийте файл із даними"


def _points(q: dict) -> int:
    return len(q.get("line", ())) + sum(map(len, q.get("rings", ()))) + sum(map(len, q.get("holes", ())))


def _whole(url: str, data: bytes, timeout: int) -> bytes | None:
    try:
        if url.startswith(SMALL):
            raw = _read(url, timeout=timeout)
            return raw if osm_xml(raw) else None
        raw = _read(url, data, timeout=timeout)
        d = json.loads(raw)
    except (OSError, ET.ParseError, http.client.HTTPException, json.JSONDecodeError):
        return None
    return raw if isinstance(d.get("elements"), list) and not d.get("remark") else None  # a remark: the answer is not whole


def _race(data: bytes, timeout: int, urls: tuple) -> tuple[bytes | None, int]:
    """Ask the first server; when it fails or thinks for too long, the next one too. The first whole answer counts."""
    done: queue.Queue = queue.Queue()

    def ask(url):
        try:
            done.put((_whole(url, data, timeout), None))
        except ValueError as e:  # too much data: the others would say the same
            done.put((None, e))
    n = back = 0
    for n, url in enumerate(urls, 1):
        _wait()
        threading.Thread(target=ask, args=(url,), daemon=True).start()
        end = time.monotonic() + (LATE if n < len(urls) else timeout + LATE)
        while back < n:
            try:
                raw, wrong = done.get(timeout=max(.01, end - time.monotonic()))
            except queue.Empty:
                break
            back += 1
            if wrong:
                raise wrong
            if raw:
                return raw, n
    return None, n


def _ask(query: str, small: list[float] | None = None, until: float | None = None) -> tuple[bytes, int]:
    data = urllib.parse.urlencode({"data": query}).encode()
    n = 0
    urls = (*OVERPASS, SMALL + "?bbox=" + ",".join(f"{v:.6f}" for v in small)) if small else OVERPASS
    with _gate:
        for again in (False, True):
            if until and time.monotonic() > until:
                raise NoAnswer(BUSY)
            if again:  # they ask to come again a little later when all their places are taken
                time.sleep(PAUSE)
            raw, asked = _race(data, max(5, min(60, until - time.monotonic())) if until else 60, urls)
            n += asked
            if raw:
                return raw, n
    raise NoAnswer(BUSY)


# ---------------------------------------------------------------- forms of data

def _join(parts: list[list]) -> tuple[list[list], int]:
    """Closed rings out of pieces of outlines; the number of pieces that did not close."""
    left = [list(p) for p in parts if len(p) > 1]
    out, broken = [], 0
    while left:
        r = left.pop()
        while r[0] != r[-1]:
            k = next((i for i, p in enumerate(left) if r[-1] in (p[0], p[-1])), None)
            if k is None:
                break
            p = left.pop(k)
            r += (p if p[0] == r[-1] else p[::-1])[1:]
        if r[0] == r[-1] and len(r) > 3:
            out.append(r)
        else:
            broken += 1
    return out, broken


def _shape(id_: str, tags: dict, pts: list) -> dict | None:
    if len(pts) < 2:
        return None
    area = pts[0] == pts[-1] and len(pts) > 3 and ("highway" not in tags or tags.get("area") == "yes") and "barrier" not in tags and "railway" not in tags
    if area and "waterway" in tags and tags["waterway"] != "riverbank":
        area = False
    return {"id": id_, "tags": tags, **({"rings": [pts], "holes": []} if area else {"line": pts})}


def _relation(id_: str, tags: dict, members: list[tuple[str, list]]) -> dict | None:
    rings, _ = _join([p for role, p in members if role != "inner"])
    holes, _ = _join([p for role, p in members if role == "inner"])
    return {"id": id_, "tags": tags, "rings": rings, "holes": holes} if rings else None


def overpass(d: dict) -> list[dict]:
    """An answer of Overpass with the geometry inside (out geom)."""
    out = []
    for q in d.get("elements", []):
        tags, id_ = {str(k): str(v) for k, v in (q.get("tags") or {}).items()}, f"{q.get('type')}/{q.get('id')}"
        if not USED & set(tags):
            continue
        r = None
        if q.get("type") == "node" and "lat" in q:
            r = {"id": id_, "tags": tags, "at": (float(q["lon"]), float(q["lat"]))}
        elif q.get("type") == "way":
            r = _shape(id_, tags, [(float(p["lon"]), float(p["lat"])) for p in q.get("geometry") or [] if p])
        elif q.get("type") == "relation":
            r = _relation(id_, tags, [(m.get("role", ""), [(float(p["lon"]), float(p["lat"])) for p in m["geometry"] if p])
                                      for m in q.get("members", []) if m.get("type") == "way" and m.get("geometry")])
        if r:
            out.append(r)
    return out


def _assemble(nodes: dict, ways: dict, relations: list, named: list) -> list[dict]:
    """nodes {id: (lon, lat)}, ways {id: (tags, refs)}, relations [(id, tags, [(role, way)])], named nodes [(id, tags)]"""
    out = [{"id": f"node/{i}", "tags": t, "at": nodes[i]} for i, t in named if i in nodes and USED & set(t)]
    lines = {}
    for i, (tags, refs) in ways.items():
        pts = [nodes[r] for r in refs if r in nodes]
        whole = len(pts) == len(refs)
        lines[i] = pts
        if USED & set(tags) and (whole or "highway" in tags or "waterway" in tags or "railway" in tags) and (r := _shape(f"way/{i}", tags, pts)):
            out.append(r)
    for i, tags, members in relations:
        if USED & set(tags) and tags.get("type") == "multipolygon" and (r := _relation(f"relation/{i}", tags, [(role, lines[w]) for role, w in members if w in lines])):
            out.append(r)
    return out


def osm_xml(raw: bytes) -> list[dict]:
    if b"<!DOCTYPE" in raw[:4096] or b"<!ENTITY" in raw[:4096]:
        raise ValueError("Це не файл OpenStreetMap")
    nodes, ways, rels, named = {}, {}, [], []
    tags = lambda e: {t.get("k", ""): t.get("v", "") for t in e.findall("tag")}  # noqa: E731
    root = ET.fromstring(raw)
    if root.tag != "osm":
        raise ValueError("Це не файл OpenStreetMap")
    for e in root:
        if e.tag == "node" and e.get("lat"):
            nodes[int(e.get("id"))] = (float(e.get("lon")), float(e.get("lat")))
            if len(e):
                named.append((int(e.get("id")), tags(e)))
        elif e.tag == "way":
            ways[int(e.get("id"))] = (tags(e), [int(n.get("ref")) for n in e.findall("nd")])
        elif e.tag == "relation":
            rels.append((int(e.get("id")), tags(e), [(m.get("role", ""), int(m.get("ref"))) for m in e.findall("member") if m.get("type") == "way"]))
    return _assemble(nodes, ways, rels, named)


def geojson(d: dict) -> list[dict]:
    out = []
    for n, f in enumerate(d.get("features", [])):
        g, props = f.get("geometry") or {}, f.get("properties") or {}
        props = props.get("tags") if isinstance(props.get("tags"), dict) else props
        tags = {str(k): str(v) for k, v in props.items() if v is not None and not isinstance(v, (dict, list))}
        if not USED & set(tags):
            continue
        id_, c, kind = str(f.get("id") or f"feature/{n}"), g.get("coordinates") or [], g.get("type")
        p = lambda r: [(float(q[0]), float(q[1])) for q in r]  # noqa: E731
        if kind == "Point":
            out.append({"id": id_, "tags": tags, "at": (float(c[0]), float(c[1]))})
        elif kind in ("LineString", "MultiLineString"):
            out += [{"id": f"{id_}#{i}" if i else id_, "tags": tags, "line": p(r)} for i, r in enumerate([c] if kind == "LineString" else c) if len(r) > 1]
        elif kind in ("Polygon", "MultiPolygon"):
            polys = [q for q in ([c] if kind == "Polygon" else c) if q]
            out.append({"id": id_, "tags": tags, "rings": [p(q[0]) for q in polys], "holes": [p(r) for q in polys for r in q[1:]]})
    return out


# ---- .osm.pbf: blocks of protocol buffers, packed with zlib

def _fields(b: bytes):
    i, n = 0, len(b)
    while i < n:
        key, i = _var(b, i)
        k, t = key >> 3, key & 7
        if t == 0:
            v, i = _var(b, i)
        elif t == 2:
            size, i = _var(b, i)
            v, i = b[i:i + size], i + size
        elif t == 5:
            v, i = b[i:i + 4], i + 4
        elif t == 1:
            v, i = b[i:i + 8], i + 8
        else:
            raise ValueError("Пошкоджений файл .osm.pbf")
        if i > n:
            raise ValueError("Пошкоджений файл .osm.pbf")
        yield k, v


def _var(b: bytes, i: int) -> tuple[int, int]:
    v = s = 0
    while True:
        try:
            c = b[i]
        except IndexError as e:
            raise ValueError("Пошкоджений файл .osm.pbf") from e
        i += 1
        v |= (c & 127) << s
        if c < 128:
            return v, i
        s += 7


def _ints(b: bytes) -> list[int]:
    out, v, s = [], 0, 0
    for c in b:
        v |= (c & 127) << s
        if c < 128:
            out.append(v)
            v = s = 0
        else:
            s += 7
    return out


def _sums(b: bytes) -> list[int]:
    out, now = [], 0
    for v in _ints(b):
        now += (v >> 1) ^ -(v & 1)
        out.append(now)
    return out


def pbf(raw: bytes, box: list[float] | None = None) -> list[dict]:
    """Nodes far from box are left out: a file of a whole region gives only what lies there."""
    got = {}, {}, [], []
    _read_pbf(raw, box, *got)
    return _assemble(*got)


def _around(box) -> tuple:
    return (box[0] - .02, box[1] - .02, box[2] + .02, box[3] + .02) if box else (-181, -91, 181, 91)


def read_blobs(path: str, at: int, size: int, box: list[float]) -> list:
    """The points of a piece of a big file that lie in the box: [[[id, lon, lat], ...], [[id, tags], ...]] (a job of workers.py)"""
    with open(path, "rb") as f:
        f.seek(at)
        raw = f.read(size)
    nodes, named = {}, []
    _read_pbf(raw, box, nodes, {}, [], named)
    return [[[i, *p] for i, p in nodes.items()], named]


def pbf_file(path, box: list[float], progress=None) -> list[dict]:
    """What lies in the box, from the file of a region; what was read once is kept beside it. progress(done, all)"""
    from . import workers
    path = Path(path)
    key = hashlib.sha256(json.dumps(["v2", path.name, path.stat().st_mtime, [round(v, 6) for v in box]]).encode()).hexdigest()[:32]
    kept = _kept(f"r_{key}.json")
    if kept:
        return json.loads(kept)
    raw, i, spans, rest = path.read_bytes(), 0, [], []
    while i + 4 <= len(raw):  # points come first in these files, then lines, then areas
        size, = struct.unpack(">I", raw[i:i + 4])
        head = dict(_fields(raw[i + 4:i + 4 + size]))
        end = i + 4 + size + head[3]
        if head.get(1) == b"OSMData":
            kinds = _groups(raw[i + 4 + size:end])
            if kinds & {1, 2}:
                if spans and spans[-1][1] == i and end - spans[-1][0] < 1_500_000:
                    spans[-1][1] = end
                else:
                    spans.append([i, end])
            if kinds & {3, 4}:
                rest.append((i, end))
        i = end
    nodes, ways, rels, named = {}, {}, [], []
    todo = len(spans) + max(1, len(rest) // 4)
    for ps, ts in workers.run("nodes", [[str(path), a, b - a, box] for a, b in spans], progress and (lambda q, _: progress(q, todo))):
        nodes.update((p[0], (p[1], p[2])) for p in ps)
        named += ts
    for q, (a, b) in enumerate(rest):
        _read_pbf(raw[a:b], box, nodes, ways, rels, [], points=False)
        if progress:
            progress(len(spans) + q // 4, todo)
    items = _assemble(nodes, ways, rels, named)
    _keep(f"r_{key}.json", json.dumps(items, ensure_ascii=False, separators=(",", ":")).encode())
    return items


def _groups(blob: bytes) -> set[int]:
    """What a block of a .pbf holds: 1, 2 points, 3 lines, 4 areas."""
    data = dict(_fields(blob))
    if 1 not in data and 3 not in data:
        raise ValueError("Файл .osm.pbf стиснуто способом, якого редактор не знає")
    return {k for q, v in _fields(data[1] if 1 in data else zlib.decompress(data[3])) if q == 2 for k, _ in itertools.islice(_fields(v), 1)}


def _read_pbf(raw: bytes, box, nodes: dict, ways: dict, rels: list, named: list, points: bool = True) -> None:
    w, s, e, n = _around(box)
    i = 0
    while i + 4 <= len(raw):
        size, = struct.unpack(">I", raw[i:i + 4])
        head = dict(_fields(raw[i + 4:i + 4 + size]))
        i += 4 + size
        data = dict(_fields(raw[i:i + head[3]]))
        i += head[3]
        if head.get(1) != b"OSMData":
            continue
        if 1 not in data and 3 not in data:
            raise ValueError("Файл .osm.pbf стиснуто способом, якого редактор не знає")
        block = data[1] if 1 in data else zlib.decompress(data[3])
        groups, words, grain, olat, olon = [], [], 100, 0, 0
        for k, v in _fields(block):
            if k == 1:
                words = [q.decode("utf-8", "replace") for kk, q in _fields(v) if kk == 1]
            elif k == 2:
                groups.append(v)
            elif k == 17:
                grain = v
            elif k in (19, 20):
                v = v - (1 << 64) if v >> 63 else v
                olat, olon = (v, olon) if k == 19 else (olat, v)
        deg = lambda q, o: (o + grain * q) * 1e-9  # noqa: E731
        for g in groups:
            for k, v in _fields(g):
                q = dict(_fields(v)) if k in ((1, 2, 3, 4) if points else (3, 4)) else {}
                if not q:
                    continue
                if k == 2:  # many nodes together
                    ids = _sums(q.get(1, b""))
                    kv, at = _ints(q.get(10, b"")), 0
                    for id_, la, lo in zip(ids, _sums(q.get(8, b"")), _sums(q.get(9, b""))):
                        p = (deg(lo, olon), deg(la, olat))
                        t = {}
                        if kv:
                            while at < len(kv) and kv[at]:
                                t[words[kv[at]]] = words[kv[at + 1]]
                                at += 2
                            at += 1
                        if w <= p[0] <= e and s <= p[1] <= n:
                            nodes[id_] = p
                            if t:
                                named.append((id_, t))
                elif k == 1:
                    z = lambda x: (x >> 1) ^ -(x & 1)  # noqa: E731
                    p = (deg(z(q.get(9, 0)), olon), deg(z(q.get(8, 0)), olat))
                    if w <= p[0] <= e and s <= p[1] <= n:
                        nodes[z(q.get(1, 0))] = p
                elif k in (3, 4):
                    t = {words[a]: words[b] for a, b in zip(_ints(q.get(2, b"")), _ints(q.get(3, b"")))}
                    if k == 3:
                        refs = _sums(q.get(8, b""))
                        if any(r in nodes for r in refs):
                            ways[q[1]] = (t, refs)
                    elif t.get("type") == "multipolygon":
                        rels.append((q[1], t, [(words[r], m) for r, m, kind in zip(_ints(q.get(8, b"")), _sums(q.get(9, b"")), _ints(q.get(10, b""))) if kind == 1]))


# ---------------------------------------------------------------- the person's files

def _files() -> Path:
    return CACHE / "files"


def bounds(items: list[dict]) -> list[float]:
    pts = [p for q in items for r in ([q["line"]] if "line" in q else q.get("rings", [[q["at"]]] if "at" in q else [])) for p in r]
    if not pts:
        raise ValueError("У файлі немає доріг, будинків чи ділянок землі")
    return [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]


def parse(raw: bytes, box: list[float] | None = None) -> tuple[list[dict], bool]:
    """(items, is it OpenStreetMap's own form)"""
    if len(raw) > FILE_MAX:
        raise ValueError("Завеликий файл: найбільше 64 МБ")
    try:
        if raw[4:20].find(b"OSMHeader") >= 0:
            return pbf(raw, box), True
        if raw.lstrip()[:1] == b"<":
            return osm_xml(raw), True
        d = json.loads(raw)
        if isinstance(d, dict) and d.get("type") == "FeatureCollection":
            return geojson(d), False
        if isinstance(d, dict) and isinstance(d.get("elements"), list):
            return overpass(d), True
    except (ET.ParseError, UnicodeDecodeError, json.JSONDecodeError, KeyError, IndexError, TypeError, zlib.error, struct.error) as e:
        raise ValueError("Не вдалося прочитати файл: потрібен .osm, .osm.pbf, GeoJSON або відповідь Overpass") from e
    raise ValueError("Не вдалося прочитати файл: потрібен .osm, .osm.pbf, GeoJSON або відповідь Overpass")


def save_file(raw: bytes, name: str = "") -> dict:
    """Keep a file of the person for making maps of it: {id, name, box, items}"""
    items, ours = parse(raw)
    id_ = hashlib.sha256(raw).hexdigest()[:32]
    box = bounds(items)
    _keep(f"files/{id_}.data", raw)
    info = {"id": id_, "name": re.sub(r"[\x00-\x1f<>]", "", Path(name).name)[:80], "box": box, "items": len(items), "osm": ours}
    _keep(f"files/{id_}.json", json.dumps(info, ensure_ascii=False).encode())
    return info


def from_file(id_: str, box: list[float]) -> dict:
    if not re.fullmatch(r"[0-9a-f]{32}", str(id_)):
        raise ValueError("Немає такого файлу з даними")
    try:
        info = json.loads((_files() / f"{id_}.json").read_text(encoding="utf-8"))
        raw = (_files() / f"{id_}.data").read_bytes()
    except OSError as e:
        raise ValueError("Немає такого файлу з даними") from e
    items, ours = parse(raw, box)
    return {"items": items, "date": "", "requests": 0, "credit": CREDIT if ours else f"Data: {info['name'] or 'GeoJSON'}, rights belong to its provider"}
