"""Houses over the edge of a map cell, as the game itself has them, and houses that stand close to each other."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_realmap as t  # noqa: E402
from pzwe import house_copy, lotbin, osm, placement, realmap  # noqa: E402

setUpModule, tearDownModule = t.setUpModule, t.tearDownModule
C = 256


def place(*houses, size=512, q=None, **more):
    """A street and houses (metres from the corner where four cells meet): the project with them."""
    p = lambda *q: [t.at(x, y) for x, y in q]  # noqa: E731
    box = lambda x, y, w, h: p((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))  # noqa: E731
    some = [t.way(1, {"highway": "residential"}, p((-120, 60), (120, 60)))] + [t.way(3 + i, {"building": "house"}, box(*b)) for i, b in enumerate(houses)]
    d = {"items": osm.overpass({"elements": some}), "date": "2026-12-01", "credit": osm.CREDIT, "requests": 1}
    q = q or {"mod_id": "x", "name": "x"}
    with mock.patch.object(osm, "fetch", return_value=d):
        realmap.make(q, True, lat=t.LAT, lon=t.LON, size=size, at=[90, 90], place="Тест", sky=False, **more)
    return q


class Edge(unittest.TestCase):
    def test_a_house_stands_over_the_edge(self):
        p = place((-7, 30, 15, 11))
        (m,) = p["moved"]
        x, y = m["to"]
        edge = (x // C + 1) * C
        self.assertTrue(x < edge < x + m["bbox"][2], m)
        a, b = (x // C, y // C), (x // C + 1, y // C)
        self.assertEqual(set(house_copy.cells_of(m)), {a, b})
        self.assertLessEqual({a, b}, set(house_copy._content(p)))
        (ha, pa, _), (hb, pb, _) = house_copy.compose(p, *a), house_copy.compose(p, *b)
        self.assertEqual((len(ha.buildings), len(hb.buildings), len(hb.rooms)), (1, 0, 0))  # the rooms are written once
        self.assertGreater(max(q[0] + q[2] for r in ha.rooms for q in r.rects), C)
        self.assertTrue(hb.guests)
        for X, Y in {(q[0] + i, q[1] + j) for r in ha.rooms if not r.level for q in r.rects for i in range(q[2]) for j in range(q[3])}:
            pack, lx = (pa, X) if X < C else (pb, X - C)
            under = house_copy._get(pack, lx, Y, -1)  # over the stairs of a cellar there is a hole
            self.assertTrue(floor(house_copy._get(pack, lx, Y, 0)) or under and any("stairs" in v for v in under[1]), (X, Y))
        flags = lotbin.nav_flags(hb, pb)
        some = next((q[0] + q[2] - 1 - C, q[1]) for r in ha.rooms if not r.level for q in r.rects if q[0] + q[2] > C)
        self.assertTrue(flags[some[1] // 8 * 32 + some[0] // 8][some[1] % 8 * 8 + some[0] % 8] & lotbin.ROOM)

    def test_only_a_house_of_a_town(self):
        r = {"cell": [1, 1], "to": [500, 300], "bbox": [500, 300, 20, 10]}
        self.assertEqual(house_copy.cells_of(r), [(1, 1)])
        self.assertEqual(set(house_copy.cells_of({**r, "lot": True})), {(1, 1), (2, 1)})

    def test_the_floors_of_the_neighbour_stay(self):
        pack = SimpleNamespace(min_level=0, max_level=1, chunks=[{} for _ in range(1024)])
        house_copy._set(pack, 5, 5, 1, (3, ["floors_interior_carpet_01_11"]))
        house_copy._set(pack, 6, 5, 1, (-1, [house_copy.TREES[0] + "_1"]))
        self.assertTrue(house_copy._others(pack, 5, 5, 1, False))
        self.assertFalse(house_copy._others(pack, 5, 5, 1, True))  # its own room is stronger
        self.assertFalse(house_copy._others(pack, 6, 5, 1, False))  # a tree is nobody's
        self.assertFalse(house_copy._others(pack, 7, 5, 1, False))

    def test_the_nearest_way_to_stand(self):
        some = realmap._tries((0, 6))
        self.assertEqual(some[0], (0, 0, 0))
        self.assertLess(some.index((1, 0, 0)), some.index((0, 0, 4)))  # a little smaller in its place rather than far aside
        self.assertLess(some.index((0, 0, 2)), some.index((1, 0, 0)))

    def test_a_square_more_is_a_lot_for_a_shed(self):
        self.assertLess(realmap._common((4, 4), (5, 5)), .7)
        self.assertGreater(realmap._common((12, 10), (11, 10)), .9)
        self.assertEqual(realmap._common((4, 6), (4, 6)), 1)

    def test_a_lane_between_houses_is_narrow(self):
        street = lambda: [(2, {"kind": "road", "width": 6, "usual": True, "points": [[0, 50], [100, 50]]})]  # noqa: E731
        ring = lambda x, y: ([(x, y), (x + 10, y), (x + 10, y + 8), (x, y + 8), (x, y)], {"building": "house"})  # noqa: E731
        q = street()
        realmap._make_room(q, [ring(20, 52), ring(60, 40)], 0, 0)
        self.assertEqual((q[0][1]["width"], "usual" in q[0][1]), (4, False))
        q = street()
        realmap._make_room(q, [ring(20, 60)], 0, 0)
        self.assertEqual(q[0][1]["width"], 6)

    def test_a_wide_street_gives_way_to_houses_too(self):
        street = lambda **more: [(3, {"kind": "road", "width": 10, "points": [[0, 50], [100, 50]], **more})]  # noqa: E731
        ring = lambda x, y: ([(x, y), (x + 10, y), (x + 10, y + 8), (x, y + 8), (x, y)], {"building": "house"})  # noqa: E731
        q = street(walk=2, curb=True)
        realmap._make_room(q, [ring(20, 57)], 0, 0)
        self.assertEqual((q[0][1]["width"], q[0][1]["walk"]), (10, 1))  # the pavement first
        q = street()
        realmap._make_room(q, [ring(20, 51), ring(60, 41)], 0, 0)
        self.assertEqual(q[0][1]["width"], 7)  # never less than two thirds of it
        q = street(bridge=True)
        realmap._make_room(q, [ring(20, 51)], 0, 0)
        self.assertEqual(q[0][1]["width"], 10)

    def test_a_street_steps_aside_from_the_houses_on_it(self):
        ring = lambda x, y: [(x, y), (x + 10, y), (x + 10, y + 8), (x, y + 8), (x, y)]  # noqa: E731
        dry = lambda x, y: False  # noqa: E731
        main, side = [(0, 50), (50, 50), (100, 50)], [(50, 50), (50, 90)]
        go = lambda rings, fixed=(False, False), wet=dry: realmap._step_aside([main, side], [4, None], list(fixed), rings, wet)  # noqa: E731
        below, above = ring(20, 52), ring(70, 39)
        self.assertEqual(go([below]), [[(0, 48), (50, 48), (100, 48)], [(50, 48), (50, 90)]])  # two squares up, and the side street with it
        self.assertEqual(go([ring(20, 40)])[0][0], (0, 52))
        self.assertEqual(go([ring(20, 60)])[0], main)  # room enough
        self.assertIn(go([below, above])[0][0][1], (49, 50, 51))  # houses on both sides: the middle
        self.assertEqual(go([below], (True, False))[0], main)  # a bridge stays
        self.assertEqual(go([below], wet=lambda x, y: y < 50)[0], main)  # not into the water
        k = .6
        slant = [(x, 50 + k * x) for x in range(0, 101, 20)]
        house = [(x, y + 50 + k * 50) for x, y in ((45, 4), (55, 4), (55, 14), (45, 14), (45, 4))]
        got = realmap._step_aside([slant], [4], [False], [house], dry)[0]
        self.assertLess(got[2][1] - k * got[2][0], 50)  # away from the house
        self.assertLessEqual(max(abs(a - c) + abs(b - d) for (a, b), (c, d) in zip(got, slant)), realmap.YIELDS * 1.5)

    def test_the_ground_of_a_neighbour_is_a_square_off_its_walls(self):
        from pzwe import outline
        ring = [(10, 10), (30, 14), (27, 30), (9, 26), (10, 10)]
        rows = outline.rows(ring, 0)
        has = {(x, y) for y, v in rows.items() for x in range(64) if v >> x & 1}
        want = {(x, y) for x, y in has if {(x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)} <= has}
        x, y, w, h = outline.fit(ring)[:4]
        got = [(x, y) for y, a, b in realmap._ground(ring, (x - w / 2, y - h / 2, w, h)) for x in range(a, b)]
        self.assertEqual(len(got), len(set(got)))
        self.assertLessEqual(set(got), want)
        self.assertGreater(len(got), .8 * len(want))

    def test_a_house_aside_or_of_another_size_is_worse(self):
        like = lambda x, y, w, h: realmap._like([{"bbox": (x, y, w, h)}], (20, 20, 12, 10), None, 0, 0)  # noqa: E731
        self.assertAlmostEqual(like(20, 20, 12, 10), 1)
        self.assertGreater(like(21, 20, 12, 10), like(22, 20, 12, 10))
        self.assertLess(like(24, 20, 12, 10), realmap.LIKE)
        self.assertLess(like(20, 20, 8, 10), .75)

    def test_a_house_leaves_their_ground_to_its_neighbours(self):
        stand = lambda others, taken, out: realmap._stand(  # noqa: E731
            out, {}, {}, "home", 1, (100, 100, 14, 12), None, [], None, None, taken, 256, 0, 0, realmap.Dice(1), others)
        new = lambda: ([bytearray(256) for _ in range(256)], {"houses": [], "lots": [], "yard": []})  # noqa: E731
        others = [(y, 112, 130) for y in range(95, 120)]  # a corner of two squares
        taken, out = new()
        self.assertTrue(stand(others, taken, out))
        self.assertTrue(all(h["bbox"][0] + h["bbox"][2] <= 112 for h in out["houses"]), out["houses"])
        self.assertFalse(any(realmap.HELD in r for r in taken))  # nothing is held any more
        taken, out = new()
        self.assertTrue(stand([(y, 90, 130) for y in range(90, 125)], taken, out))  # all its ground is asked for: it stands all the same
        x, y, w, h = out["houses"][0]["bbox"]
        self.assertLess(abs(x + w / 2 - 107) + abs(y + h / 2 - 106), 3)
        self.assertFalse(any(realmap.HELD in r for r in taken))

    def test_a_try_given_up_leaves_nothing_behind(self):
        taken, out, plans_ = [bytearray(256) for _ in range(256)], {"houses": [], "lots": [], "yard": []}, {}
        others = [(y, 106, 125) for y in range(95, 120)]  # half of its ground: the small house of the first try is given up
        self.assertTrue(realmap._stand(out, {}, plans_, "home", 1, (100, 100, 14, 10), None, [], None, None, taken, 256, 0, 0, realmap.Dice(1), others))
        self.assertEqual(plans_, {h["own"]: 1 for h in out["houses"]})
        self.assertEqual([k for v in out["alike"].values() for k in v], list(plans_))
        house, used = {"src": "x", "bbox": [0, 0, 5, 5]}, realmap.Used()
        out["took"] = {id(house): (house, used, realmap.Used.cell(0, 0))}
        for more in (1, -1, 1):
            realmap._count(out, plans_, [house], more)
        self.assertEqual(used[realmap.Used.cell(0, 0)], 1)

    def test_a_strip_between_walls_gets_a_lower_house(self):
        import random
        taken = [bytearray(256) for _ in range(256)]
        for y in (*range(80, 100), *range(108, 130)):  # the neighbours: eight squares are left between them, six with the gaps
            taken[y][60:140] = b"\2" * 80
        out, plans_ = {"houses": [], "lots": [], "yard": []}, {}
        args = (5, (80, 98, 30, 13), None, [], taken, 256, 0, 0, random.Random(1))
        self.assertFalse(realmap._carve(out, plans_, "flats", *args[:3], *args[4:]))
        self.assertTrue(realmap._narrow(out, plans_, *args))
        for h in out["houses"]:
            x, y, w, d = h["bbox"]
            self.assertTrue(100 < y and y + d < 108, h)
            self.assertLessEqual(h["floors"], 3)

    def test_a_town_of_any_size(self):
        from PIL import Image
        q = {"mod_id": "x", "name": "x"}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(placement, "MODS_DIR", Path(d)), mock.patch.object(Image, "MAX_IMAGE_PIXELS", 90_000), \
                mock.patch.object(placement, "check_writable", lambda f: f):
            border = [t.at(x, y) for x, y in ((-600, -600), (300, -600), (-600, 300), (-600, -600))]
            got = place((-20, 20, 14, 11), size=1280, q=q, alone=True, town=border, turn=0)  # a town wider than 13 km is over the limit of Pillow; here the limit is low
        self.assertTrue(got["new_map"]["shape"])


def floor(v) -> bool:
    return bool(v) and any("floor" in q or "carpet" in q for q in v[1])


if __name__ == "__main__":
    unittest.main()
