"""The other sources of a real place: crowns of trees and buildings nobody lives in (GeoTIFF), places of Overture (PMTiles), outlines set straight."""
import gzip
import http.client
import io
import math
import random
import struct
import sys
import tempfile
import unittest
import urllib.error
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pzwe import footprints, overture, realmap, satellite, sheets, trees


def tiff(big: bool = False, side: int = 16, wide: int = 48, small: bool = False) -> bytes:
    """A tiled sheet; the value of a pixel is x + 2 * y; small: with a mask and a copy half as big, its pixels 200."""
    out = bytearray(struct.pack("<2sHHHQ", b"II", 43, 8, 0, 0) if big else struct.pack("<2sHI", b"II", 42, 0))
    back = 8 if big else 4
    many = [(wide, 0, lambda x, y: x + 2 * y)] + ([(wide, 4, lambda x, y: 1), (wide // 2, 5, lambda x, y: 1), (wide // 2, 1, lambda x, y: 200)] if small else [])
    for w, sub, f in many:
        n = -(-w // side)
        at, long = [], []
        for ty in range(n):
            for tx in range(n):
                b = zlib.compress(bytes(f(tx * side + x, ty * side + y) & 255 for y in range(side) for x in range(side)))
                at.append(len(out))
                long.append(len(b))
                out += b
        arrays = [(254, 4, [sub]), (256, 3, [w]), (257, 3, [w]), (258, 3, [8]), (259, 3, [8]), (322, 3, [side]), (323, 3, [side]), (324, 16 if big else 4, at),
                  (325, 4, long), (33550, 12, [10.0, 10.0, 0.0]), (33922, 12, [0.0, 0.0, 0.0, 1000.0, 2000.0, 0.0])]
        rows = []
        for tag, kind, v in arrays:
            b = struct.pack(f"<{len(v)}{sheets.SIZES[kind][1]}", *v)
            m = 8 if big else 4
            if len(b) > m:
                where = len(out)
                out += b
                b = struct.pack("<Q" if big else "<I", where)
            rows.append(struct.pack("<HHQ" if big else "<HHI", tag, kind, len(v)) + b.ljust(m, b"\0"))
        struct.pack_into("<Q" if big else "<I", out, back, len(out))
        out += struct.pack("<Q" if big else "<H", len(rows)) + b"".join(rows)
        back = len(out)
        out += bytes(8 if big else 4)
    return bytes(out)


def server(raw: bytes):
    def get(url, name, first=None, count=0):
        return raw if first is None else raw[first:first + count]
    return mock.patch.object(satellite, "_get", get)


class Sheets(unittest.TestCase):
    def test_window_of_both_kinds_of_files(self):
        for big in (False, True):
            for head in (64, 65536):  # the lists in the first piece and beyond it
                with self.subTest(big=big, head=head), server(tiff(big)), mock.patch.object(satellite, "HEAD", head):
                    im, west, north = sheets.Sheet("u", "n").window(1100, 1700, 1290, 1905)
                    self.assertEqual((west, north), (1100, 1910))
                    self.assertEqual(im.size, (19, 21))
                    self.assertEqual([im.getpixel(p) for p in ((0, 0), (18, 0), (5, 20))], [10 + 18, 28 + 18, 15 + 58])

    def test_the_smaller_copy_and_not_its_mask(self):
        with server(tiff(small=True)):
            q = sheets.Sheet("u", "n", 2)
            self.assertEqual((q.wide, q.px), (24, 20))
            self.assertEqual(q.window(1000, 1600, 1200, 2000)[0].getextrema(), (200, 200))
            with self.assertRaises(satellite.NoAnswer):
                sheets.Sheet("u", "n", 3)

    def test_outside_and_nothing_there(self):
        with server(tiff()):
            self.assertIsNone(sheets.Sheet("u", "n").window(9000, 0, 9100, 100))
        with mock.patch.object(satellite, "_get", lambda *a: b""):
            self.assertFalse(sheets.Sheet("u", "n").there)
            self.assertEqual(sheets.crowns([25.0, 49.0, 25.01, 49.01]), [])
            self.assertIsNone(sheets.works([25.0, 49.0, 25.01, 49.01]))

    def test_a_torn_file_is_no_answer(self):
        raw = tiff()
        with server(raw[:len(raw) - 60]), mock.patch.object(satellite, "HEAD", 64), self.assertRaises((satellite.NoAnswer, struct.error)):
            sheets.Sheet("u", "n").window(1000, 1600, 1200, 2000)

    def test_a_head_of_zeros_is_no_answer(self):
        with server(struct.pack("<2sHI", b"II", 42, 8) + bytes(9000)), self.assertRaises(satellite.NoAnswer):
            sheets.works([25.0, 49.0, 25.01, 49.01])

    def test_projections(self):
        x, y = sheets.mollweide(0, 0)
        self.assertAlmostEqual(math.hypot(x, y), 0, 6)
        self.assertAlmostEqual(sheets.mollweide(180, 0)[0], 2 * math.sqrt(2) * sheets.R, 0)
        self.assertAlmostEqual(sheets.mollweide(30, 90)[1], math.sqrt(2) * sheets.R, 0)
        self.assertAlmostEqual(sheets.mercator(180, 0)[0], math.pi * sheets.R, 3)


class Kept(unittest.TestCase):
    """What the servers send is kept for ever, so only whole and right answers may be."""

    class Answer(io.BytesIO):
        def __init__(self, b, long=None, status=206, kind="image/tiff"):
            super().__init__(b)
            self.status, self.headers = status, {"Content-Length": str(len(b) if long is None else long), "Content-Type": kind}

    def test_only_whole_answers(self):
        bad = [lambda: self.Answer(b"abc", 10), lambda: self.Answer(b"abc", ""), lambda: self.Answer(b"<html>12345", kind="text/html"), lambda: self.Answer(b"0123456789", status=200)]
        with tempfile.TemporaryDirectory() as d, mock.patch.object(satellite.osm, "CACHE", Path(d)), mock.patch.object(satellite.time, "sleep"):
            for one in bad:
                with mock.patch.object(satellite.osm, "_open", lambda *a: one()), self.assertRaises(satellite.NoAnswer):
                    satellite._get("https://x.test/u", "part.bin", 5, 10)
            with mock.patch.object(satellite.osm, "_open", side_effect=http.client.BadStatusLine("x")), self.assertRaises(satellite.NoAnswer):
                satellite._get("https://x.test/u", "part.bin", 5, 10)
            self.assertFalse((Path(d) / "sky" / "part.bin").exists())
            with mock.patch.object(satellite.osm, "_open", lambda *a: self.Answer(b"0123456789")):
                self.assertEqual(satellite._get("https://x.test/u", "part.bin", 5, 10), b"0123456789")
            self.assertEqual(satellite._get("https://x.test/u", "part.bin", 5, 10), b"0123456789")  # from the disk

    def test_many_ask_for_the_same_part(self):
        asked = []
        with tempfile.TemporaryDirectory() as d, mock.patch.object(satellite.osm, "CACHE", Path(d)), \
                mock.patch.object(satellite.osm, "_open", lambda *a: asked.append(1) or self.Answer(b"0123456789")), ThreadPoolExecutor(8) as pool:
            for i in range(40):
                self.assertEqual(set(pool.map(lambda _: satellite._get("https://x.test/u", f"p{i}.bin", 0, 10), range(24))), {b"0123456789"})
        self.assertEqual(len(asked), 40)


class Crowns(unittest.TestCase):
    def test_no_trees_grow_out_of_roofs(self):
        high, dice, homes = Image.new("L", (600, 600), 0), random.Random(1), []
        pen = ImageDraw.Draw(high)
        for i in range(10):
            for j in range(10):
                x, y = 100 + i * 80 + dice.randrange(20), 100 + j * 80 + dice.randrange(20)
                homes.append([(x, y), (x + 20, y), (x + 20, y + 16), (x, y + 16), (x, y)])
                pen.rectangle([x / 2 + 11 - 4, y / 2 - 6, x / 2 + 11 + 5, y / 2 + 14 - 6], fill=9)  # beside each house, but seen 4 pixels to the west
        dx, dy = trees.aside(high, homes)
        self.assertGreaterEqual(dx, 3)
        now = trees.moved(high, (dx, dy))
        self.assertEqual(now.size, high.size)
        self.assertEqual(now.getpixel((300 + dx, 300 + dy)), high.getpixel((300, 300)))
        self.assertEqual(trees.aside(high, homes[:5]), (0, 0))  # too few to tell

    def test_a_few_trees_are_no_wood(self):
        high = Image.new("L", (400, 400), 0)
        pen = ImageDraw.Draw(high)
        pen.rectangle([0, 0, 199, 199], fill=15)
        for i in range(210, 400, 16):
            for j in range(0, 400, 16):
                pen.ellipse([i, j, i + 4, j + 4], fill=6)
        k = 200
        built = Image.new("L", (k, k), 0)
        wood = trees.woods(high, k, 4, built)
        self.assertEqual(wood.size, (k, k))
        self.assertGreater(wood.crop((10, 10, 90, 90)).getextrema()[0], 0)
        self.assertEqual(wood.crop((115, 0, 200, 200)).getextrema()[1], 0)
        spots = trees.single(high, lambda x, y: x < 400 and y < 400, 5000, [])
        crowns = sum(1 for i in range(210, 400, 16) for j in range(0, 400, 16))
        self.assertTrue(crowns <= len(spots) <= crowns * 1.05, len(spots))  # one tree in each, though they are flat on top
        self.assertTrue(all(x >= 400 for x, _ in spots))

    def test_not_more_than_asked_and_evenly(self):
        dice = random.Random(2)
        high = Image.frombytes("L", (300, 300), bytes(dice.randrange(3, 30) for _ in range(90000)))
        spots = trees.single(high, lambda x, y: False, 400, [(300, 300)])
        self.assertLessEqual(len(spots), 400)
        self.assertGreater(len(spots), 100)
        self.assertTrue(all(any(a <= x < a + 300 and b <= y < b + 300 for x, y in spots) for a in (0, 300) for b in (0, 300)))
        self.assertTrue(all(math.dist(p, (300, 300)) > 2 for p in spots))
        self.assertEqual(trees.single(high, lambda x, y: False, -3, []), [])


def number(n: int) -> bytes:
    out = b""
    while n > 127:
        out, n = out + bytes([n & 127 | 128]), n >> 7
    return out + bytes([n])


def field(k: int, v) -> bytes:
    return number(k << 3) + number(v) if isinstance(v, int) else number(k << 3 | 2) + number(len(v)) + v


def vector(places: list) -> bytes:
    keys, values, body = [], [], b""
    for t, x, y in places:
        row = b""
        for k, v in t.items():
            keys.append(k)
            values.append(field(4, field(1, v.encode()) if isinstance(v, str) else number(3 << 3 | 1) + struct.pack("<d", v)))
            row += number(len(keys) - 1) + number(len(values) - 1)
        body += field(2, field(2, row) + field(3, 1) + field(4, number(9) + number(x * 2) + number(y * 2)))
    return field(3, field(1, b"place") + body + b"".join(field(3, k.encode()) for k in keys) + b"".join(values) + field(5, 4096))


def directory(rows: list) -> bytes:
    out, last = number(len(rows)), 0
    for q in rows:
        out, last = out + number(q[0] - last), q[0]
    return out + b"".join(number(q[1]) for q in rows) + b"".join(number(q[2]) for q in rows) + b"".join(number(q[3] + 1) for q in rows)


class MadeAgain(unittest.TestCase):
    def test_a_source_that_did_not_answer_is_named(self):
        full = f"© OpenStreetMap contributors; {satellite.CREDIT}; {sheets.CREDIT_WORKS}"
        self.assertEqual(realmap._fewer(full, full), [])
        self.assertEqual(realmap._fewer("© OpenStreetMap contributors", full), [])  # more than before is no news
        said, = realmap._fewer(full, f"© OpenStreetMap contributors; {satellite.CREDIT}")
        self.assertIn(sheets.CREDIT_WORKS.split(" (")[0], said)
        self.assertNotIn("OpenStreetMap", said)


class Places(unittest.TestCase):
    box = [25.0, 49.0, 25.015, 49.01]

    def file(self, places: list) -> bytes:
        (x, y), _ = (map(int, satellite._tile(25.005, 49.005, 14)), 0)
        tile = gzip.compress(vector(places))
        leaf = gzip.compress(directory([(overture._place(14, x, y), 1, len(tile), 0)]))
        root = gzip.compress(directory([(0, 0, len(leaf), 0)]))
        head = b"PMTiles\3" + struct.pack("<8Q", 127, len(root), 0, 0, 127 + len(root), len(leaf), 127 + len(root) + len(leaf), len(tile)) + bytes(25) + b"\2\2"
        return head.ljust(127, b"\0") + root + leaf + tile

    def test_numbers_of_tiles(self):
        self.assertEqual([overture._place(*q) for q in ((0, 0, 0), (1, 0, 0), (1, 0, 1), (1, 1, 1), (1, 1, 0), (2, 0, 0))], [0, 1, 2, 3, 4, 5])
        self.assertEqual(len({overture._place(4, x, y) for x in range(16) for y in range(16)}), 256)

    def test_a_place_is_read_where_it_lies(self):
        raw = self.file([({"id": "a", "basic_category": "cafe", "confidence": .9, "@name": "Кава"}, 1024, 2048)])
        with server(raw), mock.patch.object(overture, "day", lambda: "2026-01-01.0"):
            tx, ty = (int(v) for v in satellite._tile(25.005, 49.005, 14))
            got = overture.fetch([*overture_corner(tx, ty)])
        self.assertEqual(got[0]["tags"]["@name"], "Кава")
        self.assertAlmostEqual(got[0]["at"][0], (tx + .25) / 2 ** 14 * 360 - 180, 7)

    def test_only_sure_useful_and_new(self):
        at = lambda metres: (25.0 + metres / (111320 * math.cos(math.radians(49))), 49.0)  # noqa: E731
        q = lambda i, m, kind, sure=.9, **t: {"at": at(m), "tags": {"id": i, "basic_category": kind, "confidence": sure, "@name": i, **t}}  # noqa: E731
        items = [{"id": "n1", "at": at(0), "tags": {"amenity": "pharmacy", "name": "Аптека №1"}}, {"id": "n2", "at": at(0), "tags": {"shop": "clothes", "name": "Мода"}}]
        got = overture.add(items, [q("там сама", 40, "pharmacy_and_drug_store"), q("інша", 90, "pharmacy_and_drug_store"), q("не певна", 900, "cafe", .5), q("Мода", 200, "electronics_store"),
                                   q("офіс", 900, "professional_service"), q("зачинено", 900, "cafe", operating_status="permanently_closed"), q("кафе", 900, "cafe"), q("теж кафе", 920, "cafe", .8)])
        self.assertEqual({v["tags"]["name"] for v in got}, {"інша", "кафе"})
        self.assertIn({"amenity": "pharmacy", "name": "інша"}, [v["tags"] for v in got])
        self.assertTrue(all(realmap.needs.of(dict([k.split("=")])) for k in overture.KINDS.values()))

    def test_a_longer_name_and_a_cash_machine(self):
        at = lambda metres: (25.0 + metres / (111320 * math.cos(math.radians(49))), 49.0)  # noqa: E731
        q = lambda i, m, kind: {"at": at(m), "tags": {"id": i, "basic_category": kind, "confidence": .9, "@name": i}}  # noqa: E731
        items = [{"id": "n1", "at": at(0), "tags": {"shop": "car_repair", "name": "СТО \"Сафрон\""}}]
        got = overture.add(items, [q("Сафрон", 138, "automotive_service"), q("Сафрон Люкс", 200, "cafe"), q("Банкомат Банк", 900, "bank_or_credit_union"), q("Банк", 1500, "bank_or_credit_union")])
        self.assertEqual({v["tags"]["name"] for v in got}, {"Сафрон Люкс", "Банк"})

    def test_the_file_of_places_is_asked_again(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(satellite.osm, "CACHE", Path(d)), mock.patch.object(satellite.time, "sleep"):
            gone = urllib.error.HTTPError("https://x.test", 404, "", {}, None)
            with mock.patch.object(satellite.osm, "_open", side_effect=gone):
                self.assertRaises(satellite.NoAnswer, overture.File, "2030-01-01.0")
                self.assertRaises(satellite.NoAnswer, sheets.works, [25.0, 49.0, 25.01, 49.01])
            self.assertEqual([f for f in Path(d).rglob("*") if f.is_file()], [])

    def test_no_answer_changes_nothing(self):
        d = {"items": [{"id": "n1", "at": (25, 49), "tags": {}}], "credit": "c"}
        for e in (OSError(), ValueError(), struct.error()):
            with mock.patch.object(overture, "fetch", side_effect=e):
                self.assertIs(overture.fill(d, self.box, True), d)
        with mock.patch.object(overture, "fetch", side_effect=AssertionError):
            self.assertIs(overture.fill(d, self.box, False), d)

    def test_a_page_of_the_network_is_not_kept_as_the_list(self):
        good, kept = b"<Prefix>tiles/2026-11-18.0/</Prefix>", []
        for answer in (b"<html>login</html>", good):
            with mock.patch.object(overture.osm, "_kept", lambda n: b"<html>old</html>"), mock.patch.object(overture.osm, "_read", lambda *a, **k: answer), \
                    mock.patch.object(overture.osm, "_keep", lambda n, raw: kept.append(raw)):
                if answer is good:
                    self.assertEqual(overture.day(), "2026-11-18.0")
                else:
                    self.assertRaises(ValueError, overture.day)
        self.assertEqual(kept, [good])

    def test_newest_edition(self):
        raw = b"<Prefix>tiles/2026-09-16.0/</Prefix><Prefix>tiles/2026-10-21.0/</Prefix><Prefix>tiles/x/</Prefix>"
        with mock.patch.object(overture.osm, "_kept", lambda n: raw):
            self.assertEqual(overture.day(), "2026-10-21.0")


def overture_corner(tx, ty):
    n = 2 ** 14
    lat = lambda y: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))  # noqa: E731
    return (tx + .01) / n * 360 - 180, lat(ty + .99), (tx + .99) / n * 360 - 180, lat(ty + .01)


class Straight(unittest.TestCase):
    ky = 111320.0
    kx = ky * math.cos(math.radians(49))

    def ring(self, x, y, w=10, h=8):
        return [(25 + a / self.kx, 49 + b / self.ky) for a, b in ((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))]

    def test_each_quarter_by_its_own_houses(self):
        dice = random.Random(3)
        spots = [(i * 24 + dice.randrange(8), j * 24 + dice.randrange(8)) for i in range(20) for j in range(9)]
        items = [{"id": f"w{i}", "tags": {"building": "yes"}, "rings": [self.ring(*p)], "holes": []} for i, p in enumerate(spots)]
        aside = lambda x: (7, 4) if x < 245 else (0, 0)  # noqa: E731
        seen = [self.ring(x - aside(x)[0], y - aside(x)[1]) for x, y in spots]
        got = footprints.straight(items, seen)
        off = [math.hypot((a[0][0] - b["rings"][0][0][0]) * self.kx, (a[0][1] - b["rings"][0][0][1]) * self.ky) for a, b in zip(got, items)]
        self.assertLess(sorted(off)[len(off) * 8 // 10], 1.5)
        self.assertEqual(footprints.add(items, seen), [])  # none is a second copy of a drawn house

    def test_too_few_houses_move_nothing(self):
        items = [{"id": "w", "tags": {"building": "yes"}, "rings": [self.ring(0, 0)], "holes": []}]
        seen = [self.ring(5, 5), self.ring(300, 0)]
        self.assertEqual([[tuple(p) for p in r] for r in footprints.straight(items, seen)], [[tuple(p) for p in r] for r in seen])
        self.assertEqual(footprints.straight([], seen), seen)
        self.assertEqual(footprints.straight(items, []), [])


class Works(unittest.TestCase):
    def homes(self, kind, x):
        return [([(x, y), (x + 30, y), (x + 30, y + 20), (x, y + 20), (x, y)], {"building": kind}) for y in range(0, 400, 40)]

    def test_asked_about_the_known_ones_first(self):
        pic = Image.new("L", (100, 100), 0)
        pic.paste(60, (0, 0, 50, 100))  # the west: nobody lives there
        plain = self.homes("yes", 100) + self.homes("yes", 300)
        notes = []
        got = realmap._works(self.homes("industrial", 20) + self.homes("apartments", 220) + plain, pic, 4, 1, notes)
        self.assertEqual([t.get(realmap.WORK) for _, t in got[20:]], ["yes"] * 10 + ["no"] * 10)
        self.assertEqual(len(notes), 1)
        wrong = self.homes("apartments", 20) + self.homes("industrial", 220) + plain  # an old town where it does not know
        self.assertIs(realmap._works(wrong, pic, 4, 1, notes), wrong)
        self.assertEqual(len(notes), 1)


if __name__ == "__main__":
    unittest.main()
