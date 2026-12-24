"""Parts of big GeoTIFF pictures of the Earth, read piece by piece without the rest of the file: the crowns of the trees (Meta and WRI, a pixel
is a metre or two) and where the houses are not homes (GHSL of the European Commission, a pixel is 10 m)."""
from __future__ import annotations

import math
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor

from . import satellite

CROWNS = "https://dataforgood-fb-data.s3.amazonaws.com/forests/v2/global/dinov3_global_chm_v2_ml3/chm/{}.tif"
WORKS = "https://jrc-ghsl.s3.eu-central-1.amazonaws.com/emc-built-s-nres/r2025a/54009/10m/2022/EMC_BUILT_S_NRES_E2022_GLOBE_R2025A_54009_10_V1_0.tif"
CREDIT_CROWNS = "Canopy height by Meta and World Resources Institute (CC BY 4.0), Maxar imagery"
CREDIT_WORKS = "GHSL R2025A, European Commission, JRC (CC BY 4.0)"
LEVEL = 10  # the files with the crowns are squares of this level of the web maps
R = 6378137.0
SIZES = {1: (1, "B"), 2: (1, "s"), 3: (2, "H"), 4: (4, "I"), 12: (8, "d"), 13: (4, "I"), 16: (8, "Q"), 18: (8, "Q")}
BAD = "Супутникові знімки зараз недоступні"


def mercator(lon: float, lat: float) -> tuple[float, float]:
    return R * math.radians(lon), R * math.asinh(math.tan(math.radians(lat)))


def mollweide(lon: float, lat: float) -> tuple[float, float]:
    p = t = math.radians(lat)
    for _ in range(12):
        if abs(c := 2 + 2 * math.cos(2 * t)) < 1e-9:  # a pole
            break
        t -= (2 * t + math.sin(2 * t) - math.pi * math.sin(p)) / c
    return 2 * math.sqrt(2) / math.pi * R * math.radians(lon) * math.cos(t), math.sqrt(2) * R * math.sin(t)


class Sheet:
    """A tiled TIFF of one byte a pixel on a server; small: the first copy in it that is so many times smaller."""

    def __init__(self, url: str, name: str, small: int = 1, always: bool = False):
        """always: the file must be there; of the others the server has none for the sea."""
        self.url, self.name = url, name
        self.head = satellite._get(url, name + (".top" if always else ".head"), 0, satellite.HEAD)
        self.there = bool(self.head)
        if not self.there:
            return
        b = self.head
        if b[:4] not in (b"II*\0", b"II+\0"):
            raise satellite.NoAnswer(BAD)
        self.big = b[2] == 43
        at = struct.unpack_from("<Q", b, 8)[0] if self.big else struct.unpack_from("<I", b, 4)[0]
        self.tags, at = self._tags(at)
        if any(k not in self.tags for k in (256, 33550, 33922)):
            raise satellite.NoAnswer(BAD)
        wide, scale, tie = self.value(256)[0], self.value(33550), self.value(33922)
        if small > 1:
            for _ in range(12):
                if not at:
                    raise satellite.NoAnswer(BAD)
                self.tags, at = self._tags(at)
                if not (self.value(254) or (0,))[0] & 4 and self.value(256)[0] * small == wide:  # 4: a mask
                    break
            else:
                raise satellite.NoAnswer(BAD)
        if any(k not in self.tags for k in (256, 257, 258, 259, 322, 323, 324, 325)):
            raise satellite.NoAnswer(BAD)
        self.wide, self.high, self.side = (self.value(k)[0] for k in (256, 257, 322))
        if self.value(259)[0] not in (8, 32946) or (self.value(317) or (1,))[0] != 1 or self.value(258)[0] != 8 or self.value(323)[0] != self.side:
            raise satellite.NoAnswer(BAD)
        self.px, self.west, self.north = scale[0] * small, tie[3] - tie[0] * scale[0], tie[4] + tie[1] * scale[1]

    def _part(self, first: int, count: int, name: str) -> bytes:
        if first + count <= len(self.head):
            return self.head[first:first + count]
        b = satellite._get(self.url, f"{self.name}_{name}.bin", first, count)
        if len(b) < count and name[0] != "d":  # the list of the tags may be the end of the file
            raise satellite.NoAnswer(BAD)
        return b

    def _tags(self, at: int) -> tuple[dict, int]:
        b = self._part(at, 4096, f"d{at}")
        (n,), i, k, m, form = (struct.unpack_from("<Q", b), 8, 20, 8, "<Q") if self.big else (struct.unpack_from("<H", b), 2, 12, 4, "<I")
        out = {}
        for _ in range(n):
            tag, kind = struct.unpack_from("<HH", b, i)
            count = struct.unpack_from(form, b, i + 4)[0]
            size = SIZES.get(kind, (0, ""))[0] * count
            p = i + 4 + m
            out[tag] = kind, count, (b[p:p + size] if size <= m else struct.unpack_from(form, b, p)[0])
            i += k
        return out, struct.unpack_from(form, b, i)[0]

    def value(self, tag: int, first: int = 0, count: int | None = None) -> tuple | None:
        if tag not in self.tags:
            return None
        kind, all_, where = self.tags[tag]
        size, code = SIZES[kind]
        count = all_ - first if count is None else count
        b = where[first * size:(first + count) * size] if isinstance(where, bytes) else self._part(where + first * size, count * size, f"v{where}_{first}_{count}")
        return struct.unpack(f"<{count}{code}", b)

    def window(self, x0: float, y0: float, x1: float, y1: float):
        """The picture of a box (its west, south, east and north in the units of the sheet) -> (picture, its west, its north) or None."""
        from PIL import Image
        a, b = max(0, math.floor((x0 - self.west) / self.px)), max(0, math.floor((self.north - y1) / self.px))
        c, d = min(self.wide, math.ceil((x1 - self.west) / self.px)), min(self.high, math.ceil((self.north - y0) / self.px))
        if a >= c or b >= d:
            return None
        s, row, im, todo = self.side, math.ceil(self.wide / self.side), Image.new("L", (c - a, d - b), 0), []
        first, last = a // s, (c - 1) // s
        for ty in range(b // s, (d - 1) // s + 1):
            at, long = (self.value(k, ty * row + first, last - first + 1) for k in (324, 325))
            todo += [(o, n, tx * s - a, ty * s - b) for tx, o, n in zip(range(first, last + 1), at, long) if n]

        def one(q):
            o, n, x, y = q
            try:
                return Image.frombytes("L", (s, s), zlib.decompress(self._part(o, n, f"t{o}"))), (x, y)
            except (zlib.error, ValueError) as e:
                raise satellite.NoAnswer(BAD) from e
        with ThreadPoolExecutor(satellite.AT_ONCE) as pool:
            for q in pool.map(one, todo):
                im.paste(*q)
        return im, self.west + a * self.px, self.north - b * self.px


def _around(box: list[float], to) -> tuple[float, float, float, float]:
    """The box of a box of degrees in another projection."""
    at = [to(box[0] + (box[2] - box[0]) * i / 8, box[1] + (box[3] - box[1]) * j / 8) for i in range(9) for j in range(9)]
    xs, ys = zip(*at)
    return min(xs), min(ys), max(xs), max(ys)


def crowns(box: list[float]) -> list:
    """How high the trees are, in metres: [(picture, west, north, a pixel in metres of the web maps)]"""
    n, out = 2 ** LEVEL, []
    (x0, y0), (x1, y1) = satellite._tile(box[0], box[3], LEVEL), satellite._tile(box[2], box[1], LEVEL)
    for y in range(int(y0), int(y1) + 1):
        for x in range(int(x0), int(x1) + 1):
            key = "".join(str((x >> i & 1) + 2 * (y >> i & 1)) for i in range(LEVEL - 1, -1, -1))
            sheet = Sheet(CROWNS.format(key), "crowns_" + key, 2)
            if sheet.there and (q := sheet.window(*_around(box, mercator))):
                out.append((*q, sheet.px))
    return out


def works(box: list[float]):
    """How many square metres of each 100 are roofs of something other than homes: (picture, west, north, a pixel in metres) or None."""
    sheet = Sheet(WORKS, "works", always=True)
    q = sheet.there and sheet.window(*_around(box, mollweide))
    return (*q, sheet.px) if q else None
