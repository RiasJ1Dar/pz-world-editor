"""What the satellites see at a real place: the land cover of ESA WorldCover (a class for every 10 m) and the colours of the
Sentinel-2 picture without clouds. OpenStreetMap says what people wrote down; this says what is there: the colour of each field,
trees and meadows nobody has drawn. Both may be used for any purpose, with their names given."""
from __future__ import annotations

import http.client
import math
import os
import struct
import threading
import time
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor

from . import osm

CREDIT = "ESA WorldCover 2021 (contains modified Copernicus Sentinel data, CC BY 4.0); Sentinel-2 cloudless 2016 by EOX (CC BY 4.0)"
COVER = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{}_Map.tif"
PHOTO = "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{}/{}/{}.jpg"
TREE, SHRUB, GRASS, CROP, TOWN, BARE, SNOW, SEA, MARSH, MANGROVE, MOSS = 10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100
PER = 12000  # pixels of WorldCover in a degree
TILES_MAX = 160
HEAD = 65536
AT_ONCE = 6
PART_MAX = 4_000_000  # bytes
_heads: dict = {}
_asked: dict = {}  # a lock for each file
_lock = threading.Lock()


class NoAnswer(ValueError):
    pass


def _get(url: str, name: str, first: int | None = None, count: int = 0) -> bytes:
    """A file or a part of it, kept on the disk: these pictures do not change."""
    with _lock:
        mine = _asked.setdefault(name, threading.Lock())
    with mine:  # several threads may want the same part at once
        return _fetched(url, name, first, count)


def _fetched(url: str, name: str, first: int | None, count: int) -> bytes:
    f = osm.CACHE / "sky" / name
    if f.is_file():
        return f.read_bytes()
    head = dict(osm.UA)
    if first is not None:
        head["Range"] = f"bytes={first}-{first + count - 1}"
    for again in (True, False):
        try:
            with osm._open(urllib.request.Request(url, headers=head), 15) as r:
                b = r.read(PART_MAX)
                told = getattr(r, "headers", None) or {}
                if len(b) < min(int(told.get("Content-Length") or count), PART_MAX) or str(told.get("Content-Type") or "").startswith("text/") \
                        or first is not None and getattr(r, "status", 206) != 206:  # cut on the way, or a page of the network instead of the file
                    raise OSError("not the whole answer")
            break
        except (OSError, http.client.HTTPException) as e:
            code = getattr(e, "code", None)
            if code in (403, 404) and name.endswith(".head"):  # nothing there: the sea
                if code == 403:  # or the server does not let us in now: ask again the next time
                    return b""
                b = b""
                break
            if not again:
                raise NoAnswer("Супутникові знімки зараз недоступні") from e
            time.sleep(1)
    tmp = f.with_suffix(f".{os.getpid()}_{threading.get_ident()}.tmp")
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(b)
        tmp.replace(f)
    except OSError:  # another program has just written the same, or the disk is full: the answer is here anyway
        tmp.unlink(missing_ok=True)
    return b


def _sheet(name: str) -> dict | None:
    """Where the pieces of a sheet of WorldCover (a GeoTIFF of 3 x 3 degrees) lie in its file."""
    with _lock:
        if name in _heads:
            return _heads[name]
    b = _get(COVER.format(name), name + ".head", 0, HEAD)
    out = None
    if b:
        if b[:4] != b"II*\0":
            raise NoAnswer("Супутникові знімки зараз недоступні")
        at = struct.unpack_from("<I", b, 4)[0]
        tag = {}
        for i in range(struct.unpack_from("<H", b, at)[0]):
            k, kind, n, v = struct.unpack_from("<HHII", b, at + 2 + i * 12)
            size, code = {3: (2, "H"), 4: (4, "I")}.get(kind, (0, ""))
            if size:
                tag[k] = struct.unpack_from(f"<{n}{code}", b, at + 10 + i * 12 if n * size <= 4 else v)
        if tag[259][0] not in (8, 32946) or tag.get(317, (1,))[0] != 1:
            raise NoAnswer("Супутникові знімки зараз недоступні")
        out = {"wide": tag[256][0], "side": tag[322][0], "at": tag[324], "long": tag[325]}
    if out or (osm.CACHE / "sky" / (name + ".head")).is_file():  # without a file the server only did not let us in: ask again the next time
        with _lock:
            _heads[name] = out
    return out


def _name(lat: int, lon: int) -> str:
    return f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}{'E' if lon >= 0 else 'W'}{abs(lon):03d}"


def cover(box: list[float]):
    """-> (a picture whose values are the classes, its west and north edges); a pixel is 1/12000 of a degree."""
    from PIL import Image
    x0, x1 = math.floor(box[0] * PER), math.ceil(box[2] * PER)
    y0, y1 = math.floor(-box[3] * PER), math.ceil(-box[1] * PER)  # from the north to the south
    im = Image.new("L", (x1 - x0, y1 - y0), 0)
    jobs, big = [], 3 * PER
    for sy in range(y0 // big, (y1 - 1) // big + 1):
        for sx in range(x0 // big, (x1 - 1) // big + 1):
            name = _name(-(sy + 1) * 3, sx * 3)
            if not (q := _sheet(name)):
                continue
            s, row = q["side"], math.ceil(q["wide"] / q["side"])
            left, top = sx * big, sy * big
            for ty in range(max(0, y0 - top) // s, (min(big, y1 - top) - 1) // s + 1):
                for tx in range(max(0, x0 - left) // s, (min(big, x1 - left) - 1) // s + 1):
                    jobs.append((name, q, ty * row + tx, left + tx * s - x0, top + ty * s - y0))

    def one(j):
        name, q, i, x, y = j
        if not q["long"][i]:
            return None
        b = zlib.decompress(_get(COVER.format(name), f"{name}_{i}.bin", q["at"][i], q["long"][i]))
        return Image.frombytes("L", (q["side"], q["side"]), b), (x, y)
    with ThreadPoolExecutor(AT_ONCE) as pool:
        for v in pool.map(one, jobs):
            if v:
                im.paste(*v)
    return im, x0 / PER, -y0 / PER


def _tile(lon: float, lat: float, z: int) -> tuple[float, float]:
    n = 2 ** z
    return (lon + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n


def photo(box: list[float]):
    """-> (the picture, its zoom, the numbers of its first tile)"""
    from PIL import Image
    import io
    for z in range(14, 8, -1):
        (x0, y0), (x1, y1) = _tile(box[0], box[3], z), _tile(box[2], box[1], z)
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        if (x1 - x0 + 1) * (y1 - y0 + 1) <= TILES_MAX:
            break
    im = Image.new("RGB", ((x1 - x0 + 1) * 256, (y1 - y0 + 1) * 256))

    def one(t):
        b = _get(PHOTO.format(z, t[1], t[0]), f"p_{z}_{t[0]}_{t[1]}.jpg")
        return (Image.open(io.BytesIO(b)).convert("RGB") if b else None), t
    with ThreadPoolExecutor(AT_ONCE) as pool:
        for q, t in pool.map(one, [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]):
            if q:
                im.paste(q, ((t[0] - x0) * 256, (t[1] - y0) * 256))
    return im, z, (x0, y0)


COLOURS = (("dirt", 3), ("dirt_grass", 8), ("grass_light", 12), ("grass", 16), ("grass_dark", 999))  # how much greener than red, below
LIKE = {TREE: "tree", SHRUB: "grass_dark", GRASS: "grass", MARSH: "grass_dark", MOSS: "grass_dark", BARE: "dirt_grass", SEA: "water"}


def grounds(sky: dict) -> dict:
    """The kinds of ground both pictures speak of: {kind: a mask}, a pixel for step() squares; "field" says where fields are."""
    from PIL import Image, ImageChops, ImageFilter
    red, green, _ = sky["photo"].filter(ImageFilter.MedianFilter(3)).split()
    more = ImageChops.subtract(green, red, 1, 128)
    land, half = sky["cover"], [255 if v > 127 else 0 for v in range(256)]
    crop = land.point([255 if v == CROP else 0 for v in range(256)])
    out, low = {"field": crop}, -999
    for kind, top in COLOURS:
        out[kind] = more.point([255 if low <= v - 128 < top else 0 for v in range(256)]).filter(ImageFilter.BoxBlur(2)).point(half)
        low = top
    for code, kind in LIKE.items():
        mask = land.point([255 if v == code else 0 for v in range(256)])
        out["is_" + kind] = ImageChops.lighter(out["is_" + kind], mask) if "is_" + kind in out else mask
    return out


GREEN, GREY = 9, 1  # so much greener than red: a lawn; less than the second: asphalt alone, between them both side by side


def paved(sky: dict, built: object = None, below: int = GREEN) -> object:
    """A mask of the squares without grass between the houses: built-up or bare in the one picture and not green in the other.
    built: a mask where the picture of 2016 is too old to ask, because the houses are newer."""
    from PIL import Image, ImageChops, ImageFilter
    red, green, _ = sky["photo"].filter(ImageFilter.MedianFilter(3)).split()
    grey = ImageChops.subtract(green, red, 1, 128).point([255 if v - 128 < below else 0 for v in range(256)])
    if built is not None:
        grey = ImageChops.lighter(grey, built)
    town = sky["cover"].point([255 if v in (TOWN, BARE) else 0 for v in range(256)])
    return ImageChops.multiply(town, grey).filter(ImageFilter.ModeFilter(3)).convert("L")


def step(size: int) -> int:
    """Squares of the map in a pixel of the pictures below."""
    return 4 if size <= 4096 else 8


def on_map(frame, agree: bool) -> dict:
    """Both pictures turned and stretched as the map lies: {"cover", "photo"}, a pixel for step() squares; and, when their servers answer,
    "high" (metres of the crowns, a pixel for trees.STEP squares) and "works" (square metres of roofs that are no homes, of 100)."""
    from PIL import Image, ImageChops
    from . import sheets, trees
    if not agree:
        raise ValueError("Для цього потрібен інтернет: дозвольте редактору звертатися до серверів OpenStreetMap")
    box = frame.box(40)
    n = math.ceil(frame.size / (s := step(frame.size)))
    def may(f):
        try:
            return f(box)
        except Exception:  # a damaged file must not stop the map: this is a help, not a need
            return None
    with ThreadPoolExecutor(4) as pool:
        a, b, c, d = pool.submit(cover, box), pool.submit(photo, box), pool.submit(may, sheets.crowns), pool.submit(may, sheets.works)
        (land, west, north), (pic, z, first), crowns, works = a.result(), b.result(), c.result(), d.result()

    def lay(im, where, how, s=s):
        """where(lon, lat) -> the pixel; over a town the Earth is flat, three corners tell everything when the town is not bent."""
        n = math.ceil(frame.size / s)
        if frame.bend:
            k = 32 // s * 2
            at = {(i, j): where(*frame.back(i * s, j * s)) for i in range(0, n + k, k) for j in range(0, n + k, k)}
            m = math.ceil(n / k) * k
            return im.transform((m, m), Image.Transform.MESH, [((i, j, i + k, j + k), (*at[i, j], *at[i, j + k], *at[i + k, j + k], *at[i + k, j]))
                                                               for i in range(0, m, k) for j in range(0, m, k)], how).crop((0, 0, n, n))
        o, x, y = (where(*frame.back(*p)) for p in ((0, 0), (n * s, 0), (0, n * s)))
        k = [((x[i] - o[i]) / n, (y[i] - o[i]) / n, o[i]) for i in (0, 1)]
        return im.transform((n, n), Image.Transform.AFFINE, (*k[0], *k[1]), how)

    def on(q, to):
        return lambda lon, lat: (lambda x, y: ((x - q[1]) / q[3], (q[2] - y) / q[3]))(*to(lon, lat))
    out = {"cover": lay(land, lambda lon, lat: ((lon - west) * PER, (north - lat) * PER), Image.Resampling.NEAREST),
           "photo": lay(pic, lambda lon, lat: tuple((v - w) * 256 for v, w in zip(_tile(lon, lat, z), first)), Image.Resampling.BILINEAR)}
    for q in crowns or ():
        im = lay(q[0], on(q, sheets.mercator), Image.Resampling.BILINEAR, trees.STEP)
        out["high"] = ImageChops.lighter(out["high"], im) if "high" in out else im
    if works:
        out["works"] = lay(works[0], on(works, sheets.mollweide), Image.Resampling.NEAREST)
    return out
