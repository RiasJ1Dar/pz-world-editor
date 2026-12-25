"""Maps of real places: reading geographic data, laying it out. No internet: the servers are replaced."""
import json
import math
import random
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import config, needs, osm, outline, placement, plangen, realmap, roads  # noqa: E402

_mods = tempfile.TemporaryDirectory(dir=config.RUNS_DIR, prefix="test-")
_there = mock.patch.object(placement, "MODS_DIR", Path(_mods.name))
_alone = mock.patch.object(realmap.footprints, "fill", lambda d, box, agree: d)
_closed = mock.patch.object(realmap.overture, "fill", lambda d, box, agree: d)


def setUpModule():
    """The buildings of the test's own mod do not go among the person's mods."""
    _there.start()
    _alone.start()
    _closed.start()


def tearDownModule():
    _there.stop()
    _closed.stop()
    _alone.stop()
    _mods.cleanup()

LAT, LON = 50.0, 30.0


def at(x, y, turn=0.0):
    """The point x, y metres east and south of the centre of the test place."""
    f = realmap.Frame(LAT, LON, 256, 1, turn)
    return f.back(x + 128, y + 128)


def way(id_, tags, pts):
    return {"type": "way", "id": id_, "tags": tags, "geometry": [{"lon": a, "lat": b} for a, b in pts]}


def town(turn=0.0):
    p = lambda *q: [at(x, y, turn) for x, y in q]  # noqa: E731
    box = lambda x, y, w, h: p((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))  # noqa: E731
    return [way(1, {"highway": "residential"}, p((-120, 0), (0, 1), (120, 0))), way(2, {"highway": "residential"}, p((0, 1), (1, 120))),
            way(3, {"building": "house"}, box(-60, 12, 12, 10)), way(4, {"building": "house"}, box(-60, -24, 11, 11)),
            way(5, {"natural": "wood"}, box(40, 40, 60, 60)), way(6, {"waterway": "river"}, p((-90, -120), (-90, 120))),
            way(7, {"landuse": "residential"}, box(-80, -60, 70, 100)), way(8, {"barrier": "fence"}, p((20, -20), (60, -20), (60, -50)))]


def answer(elements, **more):
    return json.dumps({"osm3s": {"timestamp_osm_base": "2026-12-01T00:00:00Z"}, "elements": elements, **more}).encode()


class Net(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        for k, v in (("CACHE", Path(self.dir.name)), ("_wait", lambda: None), ("PAUSE", 0)):
            q = mock.patch.object(osm, k, v)
            q.start()
            self.addCleanup(q.stop)

    def read(self, *answers):
        """The servers answer this in turn; an exception is raised."""
        m = mock.Mock(side_effect=answers)
        q = mock.patch.object(osm, "_read", m)
        q.start()
        self.addCleanup(q.stop)
        return m

    def test_nothing_goes_out_without_a_yes(self):
        m = self.read()
        for call in (lambda: osm.search("Київ"), lambda: osm.fetch([30, 50, 30.001, 50.001]), lambda: osm.tile(3, 1, 1)):
            with self.assertRaises(ValueError):
                call()
        m.assert_not_called()

    def test_search(self):
        m = self.read(json.dumps([{"display_name": "A", "lat": "51.5", "lon": "-0.1", "boundingbox": ["51.50", "51.52", "-0.13", "-0.11"]}, {"display_name": "B"}]).encode())
        r = osm.search("  Лондон  ", True)
        self.assertEqual([q["box"] for q in r], [[-.13, 51.5, -.11, 51.52]])
        osm.search("лондон", True)  # kept
        self.assertEqual(m.call_count, 1)
        with self.assertRaises(ValueError):
            osm.search("x" * 181, True)

    def test_pieces(self):
        self.assertEqual(len(osm.pieces([30, 50, 30.04, 50.02])), 4)
        self.assertEqual(len(osm.pieces([30, 50, 30.02, 50.04])), 4)
        for bad in ([30, 50, 30.3, 50.08], [31, 50, 30, 51], [30, 50, 181, 51]):
            with self.assertRaises(ValueError):
                osm.pieces(bad)

    def test_next_server_whole_answers_and_the_cache(self):
        long, short = way(1, {"highway": "service"}, [(30, 50), (30.01, 50), (30.03, 50)]), way(1, {"highway": "service"}, [(30, 50), (30.01, 50)])
        m = self.read(OSError("503"), answer([short]), answer([], remark="runtime error"), answer([long]))
        r = osm.fetch([30, 50, 30.03, 50.001], True)
        self.assertEqual((m.call_count, r["requests"], len(r["items"]), len(r["items"][0]["line"])), (4, 4, 1, 3))
        self.assertEqual(r["date"], "2026-12-01")
        self.assertEqual(osm.fetch([30, 50, 30.03, 50.001], True)["requests"], 0)

    def test_small_place_from_the_last_server(self):
        xml = b'<osm><node id="1" lat="50" lon="30"/><node id="2" lat="50" lon="30.001"/><way id="5"><nd ref="1"/><nd ref="2"/><tag k="highway" v="path"/></way></osm>'
        self.read(*[OSError()] * 2, xml)
        self.assertEqual(osm.fetch([30, 50, 30.001, 50.001], True)["items"][0]["id"], "way/5")
        self.read(*[OSError()] * 6)
        with self.assertRaises(osm.NoAnswer):
            osm.fetch([31, 50, 31.001, 50.001], True)


class Files(unittest.TestCase):
    def test_relation_with_a_hole(self):
        sq = lambda a, b: [(a, a), (b, a), (b, b), (a, b), (a, a)]  # noqa: E731
        o, i = sq(0, 10), sq(4, 6)
        r = osm._relation("r", {}, [("outer", o[:3]), ("outer", o[:1:-1]), ("inner", i)])
        self.assertEqual((len(r["rings"]), len(r["rings"][0]), len(r["holes"])), (1, 5, 1))

    def test_geojson(self):
        d = {"type": "FeatureCollection", "features": [
            {"properties": {"building": "yes", "building:levels": 2}, "geometry": {"type": "Polygon", "coordinates": [[[30, 50], [30.1, 50], [30.1, 50.1], [30, 50]]]}},
            {"properties": {"name": "nothing"}, "geometry": {"type": "Point", "coordinates": [30, 50]}}]}
        items, ours = osm.parse(json.dumps(d).encode())
        self.assertEqual((len(items), ours, items[0]["tags"]["building:levels"]), (1, False, "2"))
        self.assertEqual(osm.bounds(items), [30, 50, 30.1, 50.1])

    def test_pbf(self):
        def var(v):
            out = b""
            while v > 127:
                out, v = out + bytes([v & 127 | 128]), v >> 7
            return out + bytes([v])
        zig = lambda v: var((v << 1) ^ (v >> 63))  # noqa: E731
        fld = lambda k, v: var(k << 3 | 2) + var(len(v)) + v if isinstance(v, bytes) else var(k << 3) + var(v)  # noqa: E731
        steps = lambda vs: b"".join(zig(b - a) for a, b in zip([0, *vs], vs))  # noqa: E731
        words = [b"", b"highway", b"residential"]
        dense = fld(1, steps([7, 8])) + fld(8, steps([500000000, 500010000])) + fld(9, steps([300000000, 300020000])) + fld(10, b"\0\0")
        w = fld(1, 9) + fld(2, var(1)) + fld(3, var(2)) + fld(8, steps([7, 8]))
        block = fld(1, b"".join(fld(1, s) for s in words)) + fld(2, fld(2, dense)) + fld(2, fld(3, w))
        raw = b""
        for kind, data in ((b"OSMHeader", b""), (b"OSMData", block)):
            blob = fld(2, len(data)) + fld(3, zlib.compress(data))
            head = fld(1, kind) + fld(3, len(blob))
            raw += struct.pack(">I", len(head)) + head + blob
        items, ours = osm.parse(raw)
        self.assertTrue(ours)
        self.assertEqual(items[0]["tags"], {"highway": "residential"})
        self.assertAlmostEqual(items[0]["line"][1][0], 30.002)
        self.assertEqual(osm.parse(raw, [10, 10, 11, 11])[0], [])
        with self.assertRaises(ValueError):
            osm.parse(raw[:-9])

    def test_not_data(self):
        for raw in (b"hello", b"<html></html>", b"{}", b"\0\1\2"):
            with self.assertRaises(ValueError):
                osm.parse(raw)


class Layout(unittest.TestCase):
    def test_width(self):
        for tags, want in (({"width": "20 ft"}, 6.096), ({"width": "12'6\""}, 3.81), ({"width": "7,5"}, 7.5), ({"est_width": "8 m", "lanes": "4"}, 8), ({"width": "3;9", "lanes": "3"}, 10.6),
                           ({"lanes:forward": "2", "lanes:backward": "1", "lanes:both_ways": "1"}, 13.8), ({"highway": "service"}, 3.5), ({"highway": "residential", "oneway": "-1"}, 4.2),
                           ({"highway": "motorway", "oneway": "yes"}, 24), ({"junction": "roundabout", "oneway": "no", "lanes:forward": "1"}, 6), ({"lanes": "99"}, 26.6), ({"width": "1000", "est_width": "6"}, 6)):
            self.assertAlmostEqual(realmap.road_width(tags), want, msg=str(tags))

    def test_a_long_slanting_building_goes_in_steps(self):
        """One building with its walls in steps on its own ground; with a neighbour beside it, it stays straight."""
        def bar(turn, long=70, wide=14):
            a = math.radians(turn)
            return [(x * math.cos(a) - y * math.sin(a) + 128, x * math.sin(a) + y * math.cos(a) + 128)
                    for x, y in ((-long / 2, -wide / 2), (long / 2, -wide / 2), (long / 2, wide / 2), (-long / 2, wide / 2), (-long / 2, -wide / 2))]
        for turn in (15, 30, 45, -20, 75, 110):
            x, y, w, h, cells = outline.stepped(bar(turn))
            own, stands = outline.squares(bar(turn)), {(round(x - w / 2) + i, round(y - h / 2) + j) for i, j in cells}
            self.assertGreater(len(own & stands), .8 * len(own), turn)
            self.assertAlmostEqual(outline.slant(bar(turn)), min(abs(turn) % 90, 90 - abs(turn) % 90), 3)
        self.assertIsNone(outline.stepped(bar(3)))
        self.assertIsNone(outline.stepped(bar(30, wide=6)))
        for others, steps in (([], True), ([(150, 118)], False)):
            out = {"houses": [], "lots": [], "yard": [], "mids": [(128, 128), *others]}
            taken = [bytearray(256) for _ in range(256)]
            self.assertTrue(realmap._block(out, {"industry": []}, {}, "industry", 1, (93, 121, 70, 14), None, [], bar(30), "industrial", taken, 256, 0, 0, random.Random(1)))
            self.assertEqual([len(q["own"]) > 5 for q in out["houses"]], [steps])

    def test_frame_there_and_back(self):
        f = realmap.Frame(LAT, LON, 512, 1.5, 23)
        x, y = f.put(f.back(100, 300))
        self.assertAlmostEqual(x, 100, 3)
        self.assertAlmostEqual(y, 300, 3)
        self.assertGreater(realmap.Frame(LAT, LON, 512, 1, 0).put((LON + .001, LAT))[0], 256)  # east is to the right, north is up
        self.assertLess(realmap.Frame(LAT, LON, 512, 1, 0).put((LON, LAT + .001))[1], 256)

    def test_turn_follows_the_streets(self):
        for turn in (20, -33, 0):
            got, share = realmap.street_turn(osm.overpass({"elements": town(turn)}), realmap.Frame(LAT, LON, 256, 1, 0))
            self.assertAlmostEqual(got, turn, delta=1.3)
            self.assertGreater(share, .9)

    def test_straight_streets_still_meet(self):
        a, b = realmap.straighten([[(0, 0), (50, 2), (100, 0)], [(50, 2), (52, 60)]])
        self.assertEqual(len({p[1] for p in a}), 1)
        self.assertEqual(a[1], b[0])
        self.assertEqual(b[0][0], b[1][0])
        self.assertEqual(realmap.straighten([[(0, 0), (50, 50)]])[0], [(0, 0), (50, 50)])

    def test_clip_and_join(self):
        self.assertEqual(realmap.clip([(-10, 5), (20, 5), (20, 50)], 0, 30), [[(0, 5), (20, 5), (20, 30)]])
        self.assertEqual(len(realmap.clip([(5, 5), (50, 5), (50, 9), (5, 9)], 0, 30)), 2)
        s = ("road",)
        self.assertEqual(len(realmap.join([(s, [(0, 0), (5, 0)]), (s, [(9, 0), (5, 0)]), (("path",), [(9, 0), (12, 0)])])), 2)

    def test_a_house_keeps_its_purpose(self):
        """A church, a bank in an office, a library in a school: the game puts goods there by the names of the rooms."""
        for kind in ("office", "school", "clinic", "shop", "apartments", "warehouse", "industrial"):
            for need in ("church", "bank", "library", "police", "fuel", "food"):
                for floors in (1, 3):
                    with self.subTest(kind=kind, need=need, floors=floors):
                        p = realmap._own_bare(f"{kind}+{need}", 26, 16, floors, None, 5)
                        used = {v for rows in p["levels"].values() for row in rows for v in row if v}
                        self.assertIn(needs.NEEDS[need]["main"], {p["rooms"][v - 1]["name"] for v in used})
        school = realmap._own_bare("school+library", 26, 16, 3, None, 5)
        self.assertIn("classroom", {r["name"] for r in school["rooms"]})
        self.assertEqual(needs.of({"building": "church"}), "church")
        self.assertEqual(needs.of({"building": "church", "shop": "books"}), "books")

    def test_a_church_has_rows_of_pews(self):
        p = plangen.finish(realmap._own_bare("office+church", 20, 28, 1, None, 5), 5)
        pews = [t for t in p["things"] if t["tile"].startswith("location_community_church_small_01_") and int(t["tile"].rsplit("_", 1)[1]) in range(48, 64)]
        self.assertGreater(len(pews), 8)
        self.assertEqual(len({t["tile"] for t in pews}), 1)  # all look one way
        rows = sorted({t["y"] for t in pews})
        self.assertGreaterEqual(min(b - a for a, b in zip(rows, rows[1:])), 2)  # with room to walk between them

    def test_the_place_becomes_a_map(self):
        m = realmap.options(LAT, LON, size=256, at=[90, 90])
        q = realmap.convert(osm.overpass({"elements": town()}), m)
        self.assertEqual(m["real"]["turn"], 0)
        self.assertEqual((q["count"]["buildings"], q["count"]["houses"]), (2, 2))
        self.assertEqual({h["side"] for h in q["houses"]}, {"n", "s"})  # both look at the street between them
        way = set(roads.plan({"lines": [v for v in q["lines"] if v["kind"] == "road"]})["road"])
        for x, y, w, h in (v["bbox"] for v in q["houses"]):
            self.assertFalse(way & {(i, j) for i in range(x, x + w) for j in range(y, y + h)})
        self.assertTrue(any(v.get("bridge") for v in q["lines"]))  # the street crosses the river
        self.assertEqual(q["raster"].getpixel((128 + 70, 128 + 70)), 20)
        self.assertEqual(q["raster"].getpixel((128 - 90, 128 + 60)), 8)
        self.assertEqual({z["type"] for z in q["zones"]} - {"Ranch"}, {"TownZone", "Forest"})
        self.assertTrue(any(v["kind"] == "fence" for v in q["lines"]))

    def test_into_a_project(self):
        d = {"items": osm.overpass({"elements": town()}), "date": "2026-12-01", "credit": osm.CREDIT, "requests": 1}
        p = {"mod_id": "x", "name": "x"}
        with mock.patch.object(osm, "fetch", return_value=d):
            r = realmap.make(p, True, lat=LAT, lon=LON, size=256, at=[90, 90], place="Тест", sky=False)
            with self.assertRaises(ValueError):
                realmap.make(p, True, lat=LAT, lon=LON)
        self.assertEqual((len(p["moved"]), p["districts"][0]["real"], p["new_map"]["real"]["credit"]), (2, True, osm.CREDIT))
        self.assertEqual(r["count"]["houses"], 2)
        from pzwe import district, newmap
        self.assertIn("OpenStreetMap", newmap._info(p, "x"))
        with self.assertRaises(ValueError):
            district.plan(p, p["districts"][0]["rect"], "district-1")
        district.remove(p, "district-1")
        self.assertFalse(p["moved"])


if __name__ == "__main__":
    unittest.main()
