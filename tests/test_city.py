"""Whole towns: buildings drawn by the program, shops a town needs, jobs with progress, helpers, making a map in parts."""
import json
import random
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import bigmap, jobs, needs, outline, plangen, plans, realmap, replaced, workers  # noqa: E402


def rooms(p):
    return {r["name"] for r in p["rooms"]}


class Drawings(unittest.TestCase):
    def sound(self, p):
        bad = plans.check(p)
        self.assertFalse(bad.get("problems") or bad.get("errors"), bad)

    def test_block_of_flats(self):
        p = plangen.block(42, 12, 5, seed=3)
        self.sound(p)
        self.assertTrue({"kitchen", "bathroom", "bedroom", "livingroom"} <= rooms(p), rooms(p))
        low = min(int(z) for z in p["levels"]) if isinstance(p["levels"], dict) else p["levels"][0]
        self.assertLess(low, 0)  # a cellar under it
        self.assertEqual(json.dumps(p, sort_keys=True), json.dumps(plangen.block(42, 12, 5, seed=3), sort_keys=True))

    def test_kinds_of_houses(self):
        for kind, w, h in (("house", 14, 12), ("house", 9, 8)):
            with self.subTest(kind=kind, w=w):
                self.sound(plangen.design(kind, w, h, seed=5, basements=1))

    def test_a_row_of_shops(self):
        p = plangen.finish(plangen.row(24, 14, [("grocery", "grocerystorage"), ("pharmacy", "pharmacystorage")], seed=2))
        self.sound(p)
        self.assertGreater(len(p["things"]), 5)


class Outline(unittest.TestCase):
    def test_a_corner_house_keeps_its_corner(self):
        ring = [(0, 0), (20, 0), (20, 8), (8, 8), (8, 18), (0, 18), (0, 0)]
        _, _, w, h, cells = outline.fit(ring)
        self.assertEqual((w, h), (20, 18))
        self.assertAlmostEqual(len(cells), 20 * 8 + 8 * 10, delta=30)
        name = outline.text(cells, h)
        self.assertEqual(outline.cells(name), cells)  # the name of the drawing holds the shape
        self.assertEqual(outline.turn(cells, w, h, 4), cells)

    def test_a_plain_box(self):
        self.assertIsNone(outline.fit([(0, 0), (12, 0), (12, 9), (0, 9), (0, 0)])[4])


class Needs(unittest.TestCase):
    def test_from_the_map(self):
        self.assertEqual(needs.of({"shop": "supermarket"}), "food")
        self.assertIsNone(needs.of({"building": "house"}))
        self.assertIn(needs.usual(random.Random(1)), needs.NEEDS)

    def test_what_a_town_lacks(self):
        self.assertIn("food", needs.missing([], 200))
        self.assertNotIn("food", needs.missing(["food"] * 50, 200))
        city = needs.missing([], 190_000)  # more of everything than in a town, but in measure
        self.assertLess(city.count("police"), 25)
        self.assertGreater(city.count("police"), needs.missing([], 14_000).count("police"))
        self.assertLess(city.count("food"), 300)


class Jobs(unittest.TestCase):
    def wait(self):
        for _ in range(200):
            if not jobs.status()["running"]:
                return jobs.status()
            time.sleep(.02)
        self.fail("the job does not end")

    def test_progress_and_result(self):
        go = []

        def work():
            jobs.tell("draw", 3, 10)
            while not go:
                time.sleep(.01)
            return {"ok": 1}
        jobs.start("t", work, mod_id="X")
        time.sleep(.05)
        q = jobs.status()
        self.assertEqual((q["running"], q["stage"], q["done"], q["all"]), (True, "draw", 3, 10))
        self.assertTrue(jobs.holds("X"))
        with self.assertRaises(ValueError):
            jobs.start("second", work)
        go.append(1)
        q = self.wait()
        self.assertEqual((q["result"], q["failed"], jobs.holds("X")), ({"ok": 1}, "", False))
        self.assertNotIn("error", q)  # the window takes an answer with "error" for a failed request

    def test_stop_and_failure(self):
        def long():
            while True:
                jobs.tell("draw", 1, 2)
                time.sleep(.01)
        jobs.start("t", long)
        jobs.stop()
        self.assertTrue(self.wait()["stopped"])

        def bad():
            raise ValueError("ой")
        jobs.start("t", bad)
        self.assertEqual(self.wait()["failed"], "ой")


class Parts(unittest.TestCase):
    def test_estimate(self):
        small, big = bigmap.estimate(1024), bigmap.estimate(10240)
        self.assertEqual((small["cells"], big["cells"]), (16, 1600))
        self.assertLess(small["minutes"], big["minutes"])
        self.assertGreater(big["parts"], small["parts"])
        self.assertTrue(small["fits"])
        with mock.patch.object(workers, "free_memory", return_value=1), mock.patch.object(bigmap.shutil, "disk_usage", return_value=mock.Mock(free=1)):
            self.assertFalse(bigmap.estimate(10240)["fits"])

    def test_helpers(self):
        self.assertGreaterEqual(workers.count(), 1)
        self.assertLessEqual(workers.count(), max(1, workers.cores()[0]))


class Replaced(unittest.TestCase):
    def test_towns(self):
        got = replaced.towns(1)
        self.assertTrue(got)
        self.assertEqual(len({json.dumps(t, sort_keys=True, ensure_ascii=False) for t in got}), len(got))


class WholeTown(unittest.TestCase):
    """The program finds the middle, the size and the turn from the border of the town."""
    ring = [[25.78, 49.00], [25.80, 49.00], [25.80, 49.03], [25.79, 49.035], [25.78, 49.03]]

    def house(self, lon, lat):
        return {"id": f"w{lon}{lat}", "tags": {"building": "yes"}, "rings": [[[lon, lat], [lon + 1e-4, lat], [lon + 1e-4, lat + 1e-4], [lon, lat]]], "holes": []}

    def test_all_of_the_border_is_on_the_map(self):
        for turn in (0.0, 30.0, -44.0):
            asked = []

            def data(m, agree):
                asked.append(realmap._data_box(m))
                return {"items": [self.house(25.785, 49.01)], "date": "", "credit": ""}
            with mock.patch.object(realmap, "data", data), mock.patch.object(realmap, "street_turn", return_value=(turn, .9)):
                m, d = realmap.settle(dict(lat=0, lon=0, size=512, town=self.ring, fit=True, alone=True), True)
            r = m["real"]
            f = realmap.Frame(r["lat"], r["lon"], m["size"], r["scale"], r["turn"])
            at = [v for q in self.ring for v in f.put(q)]
            self.assertTrue(min(at) >= 20 and max(at) <= m["size"] - 20, (turn, m["size"], min(at), max(at)))
            self.assertEqual((r["turn"], m["size"] % 256), (turn, 0))
            self.assertLess(m["size"], 5200)
            self.assertEqual(realmap.outside(d["items"], m), 0)
            box, last = realmap._data_box(m), asked[-1]
            self.assertTrue(last[0] <= box[0] and last[1] <= box[1] and last[2] >= box[2] and last[3] >= box[3])  # the corners have data too

    def test_the_town_moves_off_the_lines_between_cells(self):
        m = realmap.options(49.02, 25.79, size=1536, alone=True, town=self.ring, turn=0)
        f = realmap.frame_of(m)
        at = lambda x, y: list(f.back(x, y))  # noqa: E731
        m["real"]["town"] = [tuple(at(*q)) for q in ((60, 60), (1330, 60), (1330, 1440), (60, 1440), (60, 60))]
        row = [{"id": f"w{i}", "tags": {"building": "yes"}, "rings": [[at(x + 1024 - 10, y), at(x + 1024 + 10, y), at(x + 1024 + 10, y + 12), at(x + 1024 - 10, y + 12), at(x + 1024 - 10, y)]]}
               for i, (x, y) in enumerate(((0, 300), (0, 560), (0, 1100), (-512, 330)))]
        lon, lat = realmap._off_the_lines(row, m)
        m["real"] |= {"lon": lon, "lat": lat}
        g = realmap.frame_of(m)
        for q in row:
            for i in (0, 1):
                v = [g.put(p)[i] for p in q["rings"][0]]
                self.assertEqual((min(v) - 3) // 256, (max(v) + 3) // 256)
        v = [g.put(p) for p in m["real"]["town"]]
        self.assertTrue(min(map(min, v)) >= 20 and max(p[0] for p in v) <= 1536 - 20 and max(p[1] for p in v) <= 1536 - 20, v)
        self.assertIsNone(realmap._off_the_lines(row, m))  # nothing better any more
        self.assertIsNone(realmap._off_the_lines([], m))

    def test_what_stays_outside_is_counted(self):
        m = realmap.options(49.001, 25.781, size=256, alone=True, town=self.ring, turn=0)
        far, near, other = self.house(25.79, 49.02), self.house(25.781, 49.001), self.house(25.9, 49.02)
        self.assertEqual(realmap.outside([far, near, other], m), 1)  # the house of another town does not count

    def test_border_of_an_answer(self):
        sq = lambda a: [[0, 0], [a, 0], [a, a], [0, a], [0, 0]]  # noqa: E731
        q = {"category": "boundary", "geojson": {"type": "MultiPolygon", "coordinates": [[sq(1)], [sq(3), sq(1)]]}}
        self.assertEqual(realmap.osm._border(q), sq(3))
        self.assertIsNone(realmap.osm._border({**q, "category": "highway"}))
        self.assertIsNone(realmap.osm._border({"category": "place", "geojson": {"type": "Point", "coordinates": [1, 2]}}))
        with self.assertRaises(ValueError):
            realmap.options(49, 25, town=[[1, 2]])


class Preview(unittest.TestCase):
    def test_a_big_place_is_made_smaller_for_the_window(self):
        from test_realmap import LAT, LON, town
        d = {"items": realmap.osm.overpass({"elements": town()}), "date": "2026-12-01", "credit": "x", "requests": 1}
        with mock.patch.object(realmap, "data", return_value=d):
            r = realmap.preview(True, lat=LAT, lon=LON, size=1536, sky=False)
        self.assertGreater(len(r["png"]), 1000)
        self.assertEqual(r["count"]["buildings"], 2)

    def test_slow_servers_and_the_file_of_the_region(self):
        m = {"size": 512, "real": {"lat": 49.0, "lon": 25.0, "scale": 1, "turn": 0, "file": ""}}
        got, R = [], realmap.regions
        near = {"key": "a", "size": 1000, "have": True}

        def fetch(box, agree, progress, patience=None):
            got.append(patience)
            raise realmap.osm.NoAnswer("busy")
        with mock.patch.object(realmap.osm, "fetch", fetch), mock.patch.object(realmap, "region_data", return_value="file"), \
                mock.patch.object(realmap.footprints, "fill", lambda d, box, agree: d), mock.patch.object(realmap.overture, "fill", lambda d, box, agree: d):
            with mock.patch.object(R, "any_here", return_value=True), mock.patch.object(R, "find", return_value=[near]):
                self.assertEqual((realmap.data(m, True), got), ("file", []))  # on the disk already: nobody is asked
            with mock.patch.object(R, "any_here", return_value=False), mock.patch.object(R, "find", return_value=[near | {"have": False}]):
                self.assertEqual((realmap.data(m, True), got), ("file", [60]))
            with mock.patch.object(R, "any_here", return_value=False), mock.patch.object(R, "find", return_value=[near | {"have": False, "size": 9e8}]):
                with self.assertRaises(realmap.osm.NoAnswer):
                    realmap.data(m, True)
                self.assertEqual(got[1:], [60, None])  # too big a file: the servers again, without hurry


class Truth(unittest.TestCase):
    """How true a town is, building by building."""
    def setUp(self):
        self.m = realmap.options(49.0, 25.0, size=512, alone=True, turn=0)
        self.f = realmap.frame_of(self.m)
        self.x0, self.y0 = (v * 256 for v in self.m["cells"][:2])

    def item(self, id_, x, y, w, h, **tags):
        return {"id": id_, "tags": {"building": "yes", **tags}, "rings": [[list(self.f.back(*p)) for p in ((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))]], "holes": []}

    def house(self, x, y, w, h, floors=2):
        return {"bbox": [self.x0 + x, self.y0 + y, w, h], "floors": floors}

    def truth(self, items, stand):
        return realmap._truth(self.m, {v["id"]: v for v in items}, stand, self.x0, self.y0)

    def test_place_shape_and_floors(self):
        items = [self.item("a", 50, 50, 20, 12, **{"building:levels": "2"}), self.item("b", 100, 50, 20, 12, **{"building:levels": "5"}), self.item("c", 150, 50, 30, 20)]
        t = self.truth(items, [(self.house(50, 50, 20, 12), ["a"]), (self.house(120, 50, 20, 12), ["b"]), (self.house(150, 50, 30, 6), ["c"])])
        self.assertEqual((t["all"], t["place"], t["shape"], t["floors"], t["floors_same"]), (3, 33, 67, 2, 1))
        self.assertEqual({(v["far"], v["like"]) for v in t["worst"]}, {(20, 100), (7, 30)})

    def test_a_row_is_judged_as_one(self):
        t = self.truth([self.item("a", 50, 50, 10, 12), self.item("b", 60, 50, 10, 12)], [(self.house(50, 50, 20, 12), ["a", "b"])])
        self.assertEqual((t["all"], t["place"], t["shape"], t["worst"]), (1, 100, 100, []))
        self.assertEqual(self.truth([], []), {})


class Corrected(unittest.TestCase):
    """The floors a person gives a building."""
    def test_all_the_parts_of_the_building_get_them(self):
        m = realmap.options(49.0, 25.0, size=512, alone=True, turn=0, extra=[{"floors": 9, "addr": "49.0, 25.0"}])
        f, homes = realmap.frame_of(m), []
        for x, who in ((250, "a"), (262, "a"), (300, "b")):
            homes.append(([(x, 250), (x + 12, 250), (x + 12, 262), (x, 262), (x, 250)], {"building": "yes", realmap.WHOSE: who}))
        notes = []
        realmap._extra(m["real"]["extra"], homes, [], f, 1.0, notes)
        self.assertEqual([t.get("building:levels") for _, t in homes], ["9", "9", None])
        self.assertEqual(notes, [])

    def test_the_last_word_counts_and_no_other_house_is_taken(self):
        ring = lambda x: [(x, 250), (x + 12, 250), (x + 12, 262), (x, 262), (x, 250)]  # noqa: E731
        homes = [(ring(250), {"building": "yes", "addr:street": "Садова", "addr:housenumber": n, realmap.WHOSE: n}) for n in ("5", "7")]
        notes, f = [], realmap.frame_of(realmap.options(49.0, 25.0, size=512, alone=True, turn=0))
        got = realmap._extra([{"floors": 9, "addr": "Садова, 5"}, {"floors": 5, "addr": "Садова, 5"}, {"floors": 3, "addr": "Садова, 99"}], homes, [], f, 1.0, notes)
        self.assertEqual(([t.get("building:levels") for _, t in homes], got, len(notes)), (["5", None], {"5": 5}, 1))

    def test_only_sensible_numbers(self):
        for n in (0, 17, True, "5", 2.5):
            with self.assertRaises(ValueError):
                realmap.options(49.0, 25.0, extra=[{"floors": n, "addr": "49.0, 25.0"}])

    def test_a_thin_corner_is_cut_into_its_wings(self):
        ring = [(0, 0), (22, 0), (22, 4), (4, 4), (4, 22), (0, 22), (0, 0)]
        self.assertGreater(len(outline.pieces(ring)), 1)
        thick = [(0, 0), (22, 0), (22, 12), (12, 12), (12, 22), (0, 22), (0, 0)]
        self.assertEqual(len(outline.pieces(thick)), 1)


if __name__ == "__main__":
    unittest.main()
