"""Shops, chemists and doctors OpenStreetMap does not have: the places of the Overture Maps Foundation (from Meta, Microsoft and the chains
themselves). They lie in one big file of map tiles (PMTiles with vector tiles in it), and only the tiles of the place are read. Only those are
taken that Overture is sure of, that give a player something, and that OpenStreetMap does not have near by."""
from __future__ import annotations

import gzip
import json
import math
import re
import struct
from concurrent.futures import ThreadPoolExecutor

from . import needs, osm, satellite

SHOP = "https://overturemaps-extras-us-west-2.s3.amazonaws.com/"
CREDIT = "Overture Maps Foundation, places (CDLA Permissive 2.0)"
ZOOM = 14
SURE = .7  # the confidence of Overture
SAME, NAMED = 60, 400  # metres: the same kind of a place, or the same name, so near is the same place
TILES_MAX = 400
MACHINE = re.compile(r"банкомат|термінал|\batm\b|terminal|bankomat", re.I)  # no bank, a machine in a wall
# the kinds of Overture -> a tag of OpenStreetMap, as needs.py knows them
KINDS = {
    "food_and_beverage_store": "shop=supermarket", "convenience_store": "shop=convenience", "grocery_store": "shop=supermarket", "supermarket": "shop=supermarket",
    "discount_store": "shop=variety_store", "shopping_mall": "shop=mall", "department_store": "shop=department_store",
    "pharmacy_and_drug_store": "amenity=pharmacy", "pharmacy": "amenity=pharmacy", "dental_clinic": "amenity=dentist", "hospital": "amenity=clinic",
    "outpatient_care_facility": "amenity=clinic", "health_care": "amenity=clinic", "specialized_health_care": "amenity=clinic",
    "hardware_home_and_garden_store": "shop=hardware", "fashion_and_apparel_store": "shop=clothes", "electronics_store": "shop=electronics",
    "automotive_service": "shop=car_repair", "auto_dealer": "shop=car", "vehicle_parts_store": "shop=car_parts", "gas_station": "amenity=fuel",
    "restaurant": "amenity=restaurant", "casual_eatery": "amenity=restaurant", "fast_food_restaurant": "amenity=fast_food", "cafe": "amenity=cafe",
    "coffee_shop": "amenity=cafe", "bar": "amenity=bar", "bank_or_credit_union": "amenity=bank", "post_office": "amenity=post_office",
    "sporting_goods_store": "shop=sports", "books_music_and_video_store": "shop=books", "flowers_and_gifts_store": "shop=gift", "gym": "leisure=fitness_centre",
    "police_station": "amenity=police", "library": "amenity=library", "animal_and_pet_store": "shop=pet",
    "bakery": "shop=bakery", "butcher_shop": "shop=butcher", "liquor_store": "shop=alcohol", "tobacco_shop": "shop=tobacco",
}


def _number(b: bytes, i: int) -> tuple[int, int]:
    n = s = 0
    while True:
        v = b[i]
        i += 1
        n |= (v & 127) << s
        s += 7
        if v < 128:
            return n, i


def _entries(b: bytes) -> list[tuple[int, int, int, int]]:
    """A directory of the file: (the first tile, how many alike, length, where)."""
    n, i = _number(b, 0)
    rows, last = [], 0
    for part in range(4):
        row = []
        for k in range(n):
            v, i = _number(b, i)
            if part == 0:
                v = last = last + v
            elif part == 3:
                v = row[-1] + rows[2][k - 1] if v == 0 and k else v - 1
            row.append(v)
        rows.append(row)
    return list(zip(*rows))


def _place(z: int, x: int, y: int) -> int:
    """The number of a tile: along Hilbert's curve, after those of the smaller zooms."""
    d, s, n = (4 ** z - 1) // 3, 2 ** z // 2, 2 ** z
    while s:
        rx, ry = int(x & s > 0), int(y & s > 0)
        d += s * s * ((3 * rx) ^ ry)
        if not ry:
            if rx:
                x, y = n - 1 - x, n - 1 - y
            x, y = y, x
        s //= 2
    return d


class File:
    def __init__(self, day: str):
        self.url, self.name = f"{SHOP}tiles/{day}/places.pmtiles", f"places_{day}"
        b = satellite._get(self.url, self.name + ".top", 0, 16384)
        if b[:7] != b"PMTiles" or b[7] != 3:
            raise ValueError("not the file")
        root, long, _, _, self.leaves, _, self.data, _ = struct.unpack_from("<8Q", b, 8)
        self.pack, self.tile_pack = b[97], b[98]
        self.root = _entries(self._open(b[root:root + long], self.pack))

    @staticmethod
    def _open(b: bytes, how: int) -> bytes:
        if how not in (1, 2):
            raise ValueError("packed in a way unknown here")
        return gzip.decompress(b) if how == 2 else b

    def tile(self, z: int, x: int, y: int) -> bytes:
        want, rows = _place(z, x, y), self.root
        for _ in range(4):
            q = None
            for v in rows:
                if v[0] > want:
                    break
                q = v
            if not q:
                return b""
            if q[1]:
                return self._open(satellite._get(self.url, f"{self.name}_{q[3]}.bin", self.data + q[3], q[2]), self.tile_pack) if want < q[0] + q[1] else b""
            rows = _entries(self._open(satellite._get(self.url, f"{self.name}_l{q[3]}.bin", self.leaves + q[3], q[2]), self.pack))
        return b""


def _fields(b: bytes):
    """The fields of a message of Protocol Buffers: (number, value)."""
    i = 0
    while i < len(b):
        k, i = _number(b, i)
        if (w := k & 7) == 0:
            v, i = _number(b, i)
        else:
            n, i = _number(b, i) if w == 2 else ({1: 8, 5: 4}[w], i)
            v = b[i:i + n]
            i += n
        yield k >> 3, v


def _value(b: bytes):
    for k, v in _fields(b):
        return v.decode() if k == 1 else struct.unpack("<f", v)[0] if k == 2 else struct.unpack("<d", v)[0] if k == 3 else v >> 1 ^ -(v & 1) if k == 6 else v
    return None


def points(b: bytes) -> list[tuple[dict, float, float]]:
    """The points of a vector tile: (tags, x, y), x and y from 0 to 1 in the tile."""
    out = []
    for k, layer in _fields(b):
        if k != 3:
            continue
        keys, values, some, wide = [], [], [], 4096
        for f, v in _fields(layer):
            if f == 2:
                some.append(v)
            elif f == 3:
                keys.append(v.decode())
            elif f == 4:
                values.append(_value(v))
            elif f == 5:
                wide = v
        for v in some:
            q = dict(_fields(v))
            if q.get(3) != 1 or 4 not in q:  # 1: a point
                continue
            row, i = [], 0
            while i < len(q.get(2, b"")):
                n, i = _number(q[2], i)
                row.append(n)
            _, i = _number(q[4], 0)
            x, i = _number(q[4], i)
            y, i = _number(q[4], i)
            out.append(({keys[a]: values[c] for a, c in zip(row[::2], row[1::2])}, (x >> 1 ^ -(x & 1)) / wide, (y >> 1 ^ -(y & 1)) / wide))
    return out


def day() -> str:
    """The newest edition: the server keeps only the last two."""
    def all_(raw: bytes) -> list[str]:
        return re.findall(r"<Prefix>tiles/(\d{4}-\d\d-\d\d\.\d+)/</Prefix>", raw.decode("utf-8", "replace"))
    if not (some := all_(osm._kept("overture.xml") or b"")):
        raw = osm._read(SHOP + "?list-type=2&prefix=tiles/&delimiter=/", timeout=15)
        if not (some := all_(raw)):
            raise ValueError("not the list")
        try:
            osm._keep("overture.xml", raw)
        except OSError:  # the disk is full: the answer is here anyway
            pass
    return max(some)


def fetch(box: list[float]) -> list[dict]:
    """[{"at", "tags"}] of all the places in a box."""
    (x0, y0), (x1, y1) = satellite._tile(box[0], box[3], ZOOM), satellite._tile(box[2], box[1], ZOOM)
    todo = [(x, y) for y in range(int(y0), int(y1) + 1) for x in range(int(x0), int(x1) + 1)]
    if len(todo) > TILES_MAX:
        raise ValueError("too big")
    f, n, out = File(day()), 2 ** ZOOM, {}
    with ThreadPoolExecutor(satellite.AT_ONCE) as pool:
        for (tx, ty), b in zip(todo, pool.map(lambda t: f.tile(ZOOM, *t), todo)):
            for t, x, y in points(b):
                lon, lat = (tx + x) / n * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (ty + y) / n))))
                if box[0] <= lon <= box[2] and box[1] <= lat <= box[3]:
                    out[t.get("id") or (lon, lat)] = {"at": (lon, lat), "tags": t}
    return list(out.values())


def _name(t: str) -> str:
    return re.sub(r"[\W_]+", "", t).lower()


def _title(t: dict) -> str:
    if t.get("@name"):
        return str(t["@name"])
    try:
        return str(json.loads(t.get("names") or "{}").get("primary") or "")
    except (ValueError, AttributeError, TypeError):
        return ""


def add(items: list[dict], some: list[dict]) -> list[dict]:
    """The places OpenStreetMap does not have, as its points."""
    have: dict = {}
    named: dict = {}
    alike: dict = {}
    if not some:
        return []
    lon0, lat0 = some[0]["at"]
    ky, kx = 111320.0, 111320.0 * math.cos(math.radians(lat0))

    def put(p, need, name):
        x, y = (p[0] - lon0) * kx, (p[1] - lat0) * ky
        if need:
            have.setdefault((need, int(x // SAME), int(y // SAME)), []).append((x, y))
        if name:
            named.setdefault(name, []).append((x, y))
            if need and len(name) > 4:
                alike.setdefault(need, []).append((name, x, y))
        return x, y
    for q in items:
        if need := needs.of(q["tags"]):
            pts = q["rings"][0] if q.get("rings") else q.get("line") or [q["at"]]
            put((sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)), need, _name(q["tags"].get("name", "")))
    out = []
    for q in sorted(some, key=lambda q: (-(q["tags"].get("confidence") or 0), str(q["tags"].get("id")))):
        t = q["tags"]
        kind = KINDS.get(t.get("basic_category"))
        if not kind or (t.get("confidence") or 0) < SURE or "closed" in str(t.get("operating_status") or ""):
            continue
        key, value = kind.split("=")
        need, name = needs.of({key: value}), _name(_title(t))
        x, y = (q["at"][0] - lon0) * kx, (q["at"][1] - lat0) * ky
        i, j = int(x // SAME), int(y // SAME)
        if any(math.dist((x, y), p) < SAME for a in (-1, 0, 1) for b in (-1, 0, 1) for p in have.get((need, i + a, j + b), ())) \
                or name and any(math.dist((x, y), p) < NAMED for p in named.get(name, ())) \
                or len(name) > 4 and any((v in name or name in v) and math.dist((x, y), p) < NAMED for v, *p in alike.get(need, ())) \
                or need == "bank" and MACHINE.search(_title(t)):
            continue
        put(q["at"], need, name)
        out.append({"id": f"place/{t.get('id')}", "at": tuple(q["at"]), "tags": {key: value, **({"name": _title(t)} if name else {})}})
    return out


def fill(d: dict, box: list[float], agree: bool) -> dict:
    """The data of a place with the shops it lacks; as it was when the server does not answer."""
    if not agree or not d["items"]:
        return d
    try:
        more = add(d["items"], fetch(box))
    except Exception:  # no answer or a damaged one must not stop the map: this is a help, not a need
        return d
    return {**d, "items": [*d["items"], *more], "credit": f"{d['credit']}; {CREDIT}", "places": len(more)} if more else d
