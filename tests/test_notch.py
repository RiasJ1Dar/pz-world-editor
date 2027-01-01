"""Houses of a real town that share the ground: small ones of their own size, one in the corner another leaves free, one that steps back."""
import math
import random
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_realmap as t  # noqa: E402
from test_edge import place  # noqa: E402
from pzwe import bend, district, outline, placement, planstore, realmap  # noqa: E402

setUpModule, tearDownModule = t.setUpModule, t.tearDownModule
ELL = frozenset((i, j) for i in range(20) for j in range(16) if i < 7 or j >= 9)  # an L: the corner up to the right is free


def house(x, y, w, h, shape=None):
    return {"own": ("warehouse", w, h, 1, 0, *([outline.text(shape, h)] if shape else [])), "bbox": [x, y, w, h], "type": "x", "floors": 1}


class Notch(unittest.TestCase):
    def test_a_booth_has_its_own_size(self):
        p = place((-20, 40, 2.2, 2.2), (10, 40, 4, 3))
        self.assertEqual(sorted(tuple(sorted(m["bbox"][2:])) for m in p["moved"])[0], (2, 2))
        self.assertLessEqual(max(max(m["bbox"][2:]) for m in p["moved"]), 5)

    def test_the_squares_of_a_house(self):
        h = house(100, 50, 20, 16, ELL)
        own = {(x, y) for y, a, b in realmap._spans(h, 90, 40) for x in range(a, b)}
        self.assertEqual(own, {(i + 10, j + 10) for i, j in ELL})
        more = {(x, y) for y, a, b in realmap._spans(h, 90, 40, 1) for x in range(a, b)}
        self.assertEqual(more, {(x + i, y + j) for x, y in own for i in (-1, 0, 1) for j in (-1, 0, 1)})
        self.assertEqual(realmap._spans(house(100, 50, 3, 2), 90, 40), [(10, 10, 13), (11, 10, 13)])

    def test_a_house_in_the_corner_of_another(self):
        taken, out, plans = [bytearray(80) for _ in range(80)], {"houses": [], "lots": [], "yard": []}, {}
        put = lambda kind, box, shape=None: realmap._own(out, plans, kind, 1, box, taken, 80, 0, 0, shape, random.Random(1), False, 1)  # noqa: E731
        self.assertTrue(put("warehouse" if "warehouse" in realmap.OWN else "industry", (20, 20, 20, 16), ELL))
        self.assertEqual(sum(map(sum, taken)), 2 * len(ELL))
        self.assertTrue(put("shed", (29, 20, 10, 7)))  # a square of room on each side
        self.assertEqual(sum(map(sum, taken)), 2 * (len(ELL) + 70))
        self.assertFalse(put("shed", (29, 22, 10, 7)))  # it would lie on the other
        notes = {**out, "notes": []}
        realmap._review(notes, [bytearray(80) for _ in range(80)], 0, 0)
        self.assertEqual(len(notes["houses"]), 2)

    def test_a_neighbour_steps_back(self):
        n, out, plans = 120, {"houses": [], "lots": [], "yard": []}, {}
        taken = [bytearray(n) for _ in range(n)]
        taken[30][:] = b"\1" * n  # a street north of them
        clear = [zlib.compress(r) for r in taken]
        given, spots = [[[house(40, 40, 20, 12)], [[39, 39, 22, 14]], []], [[house(64, 60, 10, 10)], [[63, 59, 12, 12]], []]], [((40, 40, 20, 12), None), ((59, 40, 10, 10), None)]
        for (h, ), _, _ in given:
            realmap._count(out, plans, [h], 1)
            for y, a, b in realmap._spans(h, 0, 0):
                taken[y][a:b] = b"\2" * (b - a)

        def find(i):
            x, y, w, h = spots[i][0]
            if not any(any(taken[v][x - 1:x + w + 1]) for v in range(y - 1, y + h + 1)):
                q = house(x, y, w, h)
                realmap._count(out, plans, [q], 1)
                out["houses"].append(q)
                out["lots"].append([x - 1, y - 1, w + 2, h + 2])
                for v in range(y, y + h):
                    taken[v][x:x + w] = b"\2" * w
        realmap._again(out, plans, given, spots, find, lambda i: None, clear, taken, n, 0, 0)
        self.assertEqual([q[0][0]["bbox"] for q in given], [[38, 40, 20, 12], [59, 40, 10, 10]])  # two squares, no more
        self.assertEqual(given[0][1], [[37, 39, 22, 14]])
        self.assertEqual(sum(v == 2 for r in taken for v in r), 340)
        self.assertEqual(sum(v == 1 for r in taken for v in r), n)
        self.assertEqual((sum(plans.values()), out["houses"]), (2, []))

    def test_what_did_not_help_is_put_back(self):
        n, out, plans = 120, {"houses": [], "lots": [], "yard": []}, {}
        taken = [bytearray(n) for _ in range(n)]
        clear = [zlib.compress(r) for r in taken]
        given = [[[house(40, 40, 20, 12)], [[39, 39, 22, 14]], []], [[], [], []]]
        for v in range(40, 52):
            taken[v][40:60] = b"\2" * 20
        realmap._count(out, plans, given[0][0], 1)
        was = [bytes(r) for r in taken]
        realmap._again(out, plans, given, [((40, 40, 20, 12), None), ((59, 40, 10, 10), None)], lambda i: None, lambda i: None, clear, taken, n, 0, 0)
        self.assertEqual(given[0][0][0]["bbox"], [40, 40, 20, 12])
        self.assertEqual(([bytes(r) for r in taken], sum(plans.values())), (was, 1))

    def test_a_way_ends_at_the_street_where_it_did(self):
        at = [house(40, 40, 20, 12)]
        path = {"kind": "road", "width": 1, "points": [[50, 39], [50, 30]]}
        self.assertEqual(realmap._led(path, at, 2, 3)["points"], [[52, 42], [52, 30]])
        self.assertEqual(realmap._led({**path, "points": path["points"][::-1]}, at, 0, -2)["points"], [[50, 37], [50, 30]])
        self.assertIsNone(realmap._led(path, at, 0, -9))  # the door is at the street
        drive = {"kind": "parking", "dir": "N", "points": [[42, 31], [45, 39]]}
        self.assertEqual(realmap._led(drive, at, 1, 2)["points"], [[43, 31], [46, 41]])
        self.assertEqual(realmap._led({**drive, "dir": "E", "points": [[60, 42], [69, 45]]}, at, -2, 1)["points"], [[58, 43], [69, 46]])
        self.assertIsNone(realmap._led(drive, at, 0, -6))

    def test_a_corner_cut_off_leaves_one_building(self):
        taken, out, plans = [bytearray(90) for _ in range(90)], {"houses": [], "lots": [], "yard": []}, {}
        for y in range(20, 30):
            taken[y][44:60] = b"\1" * 16  # a street over the corner
        kind = next(k for k in ("office", "shop", "school") if k in realmap.OWN)
        self.assertTrue(realmap._carve(out, plans, kind, 2, (20, 20, 36, 26), None, taken, 90, 0, 0, random.Random(1)))
        (h, ) = out["houses"]
        self.assertEqual(len(h["own"]), 6)
        self.assertGreater(sum(v == 2 for r in taken for v in r), .75 * 36 * 26)

    def test_the_house_in_the_corner_goes_with_its_own_way(self):
        big, small = {"to": [100, 100], "bbox": [100, 100, 30, 30], "group": "g"}, {"to": [118, 100], "bbox": [118, 100, 12, 10], "group": "g"}
        lots = [[99, 99, 32, 32], [117, 99, 14, 12]]
        line = lambda *q: {"group": "g", "points": [list(v) for v in q]}  # noqa: E731
        made = lambda: {"moved": [dict(big), dict(small)], "districts": [{"id": "g", "rules": {}, "lots": [list(q) for q in lots]}],  # noqa: E731
                        "lines": [line((105, 131), (105, 130)), line((120, 110), (120, 111))], "decor": []}
        p = made()
        self.assertEqual([placement.moved_at(p, *q) for q in ((120, 105), (105, 105), (10, 10))], [1, 0, None])
        district.drop(p, 1)
        self.assertEqual((p["districts"][0]["lots"], len(p["lines"])), (lots[:1], 1))
        self.assertEqual(p["lines"][0]["points"][0], [105, 131])
        p = made()
        district.drop(p, 0)
        self.assertEqual((p["districts"][0]["lots"], len(p["lines"])), (lots[1:], 1))
        self.assertEqual(p["lines"][0]["points"][0], [120, 110])

    def test_no_room_lies_outside_the_outline(self):
        """The corner an outline leaves free may be somebody else's."""
        put = lambda kind, shape: (out := {"houses": [], "lots": [], "yard": []}, realmap._own(  # noqa: E731
            out, {}, kind, 1, (20, 20, 20, 16), [bytearray(80) for _ in range(80)], 80, 0, 0, shape, random.Random(1), False, 1))[0]["houses"]
        self.assertEqual(put("boxes", ELL), [])  # garages and rows of shops know no outline: not at all ...
        self.assertEqual(put("shop+bank+food", ELL), [])
        most = frozenset((i, j) for i in range(20) for j in range(16) if i < 16 or j >= 4)
        for kind in ("boxes", "shop+bank+food"):
            (h, ) = put(kind, most)
            self.assertEqual(len(h["own"]), 5)  # ... or as a box that has all of its ground
        odd = frozenset((i, j) for i in range(20) for j in range(16) if (i + j) % 7 or i < 9 and j < 9)  # nothing can be drawn along this
        for kind in ("shed", "shop", "house0", "office", "shop+church", "warehouse"):
            for shape in (ELL, odd):
                p = realmap.own_plan((kind, 20, 16, 1, 0, outline.text(shape, 16)), False)
                self.assertFalse([(x, y) for z, rows in p["levels"].items() if int(z) >= 0 for y, r in enumerate(rows) for x, v in enumerate(r) if v and (x, y) not in shape], kind)

    def test_the_ground_is_not_pressed_to_half(self):
        n = bend.Net(24, 8, 8, [0.0] * 64, [0.0] * 64)
        for p in range(64):
            n.dx[p] = -10.0 * max(0, p % 8 - 3) if p % 8 < 6 else -20.0  # two meshes in a row lose ten squares each
        bend._unfold(n)
        self.assertGreaterEqual(min(1 + (n.dx[p + 1] - n.dx[p]) / 24 for p in range(64) if p % 8 < 7), bend.LEAST - .01)

    def test_a_small_house_gets_the_size_most_like_its_own(self):
        box = lambda w, h: [(0, 0), (w, 0), (w, h), (0, h), (0, 0)]
        self.assertEqual(outline._rectangle(box(2.8, 5.0))[2:], (3, 5))
        self.assertEqual(outline._rectangle(box(6.6, 9.2))[2:], (7, 9))
        k = 4.6 * .29  # a kiosk of 4.6 x 4.6 with its corners cut off
        cut = [(k, 0), (4.6 - k, 0), (4.6, k), (4.6, 4.6 - k), (4.6 - k, 4.6), (k, 4.6), (0, 4.6 - k), (0, k), (k, 0)]
        self.assertEqual(outline._rectangle(cut)[2:], (4, 4))

    def test_likeness_is_measured_to_a_quarter_of_a_square(self):
        rows = lambda x, y, w, h: {v: ((1 << w) - 1) << x for v in range(y, y + h)}
        ring = [(10.1, 20.3), (12.9, 20.3), (12.9, 25.3), (10.1, 25.3), (10.1, 20.3)]
        self.assertGreater(outline.alike(ring, rows(40, 40, 3, 5)), .88)
        self.assertLess(outline.alike(ring, rows(40, 40, 3, 3)), .68)
        self.assertLess(outline.alike(ring, rows(40, 40, 5, 5)), .65)
        self.assertEqual(outline.alike(ring, {}), 0.0)

    def test_the_lost_one_gets_its_ground_and_the_neighbour_goes_round(self):
        """A shed stands in the middle of the ground of a big house: the house is placed first now, the shed after it."""
        n, out, plans = 120, {"houses": [], "lots": [], "yard": []}, {}
        taken = [bytearray(n) for _ in range(n)]
        clear = [zlib.compress(r) for r in taken]
        given = [[[house(48, 44, 5, 5)], [[47, 43, 7, 7]], []], [[], [], []]]
        spots = [((62, 44, 5, 5), None), ((40, 40, 20, 12), None)]
        for v in range(44, 49):
            taken[v][48:53] = b"\2" * 5
        realmap._count(out, plans, given[0][0], 1)

        def find(i):
            x, y, w, h = spots[i][0]
            if not any(any(taken[v][x - 1:x + w + 1]) for v in range(y - 1, y + h + 1)):
                q = house(x, y, w, h)
                realmap._count(out, plans, [q], 1)
                out["houses"].append(q)
                out["lots"].append([x - 1, y - 1, w + 2, h + 2])
                for v in range(y, y + h):
                    taken[v][x:x + w] = b"\2" * w
        realmap._again(out, plans, given, spots, find, lambda i: None, clear, taken, n, 0, 0)
        self.assertEqual([q[0][0]["bbox"] for q in given], [[62, 44, 5, 5], [40, 40, 20, 12]])
        self.assertEqual((sum(v == 2 for r in taken for v in r), sum(plans.values())), (265, 2))

    def test_a_house_aside_goes_back_to_its_own_ground(self):
        n, out, plans = 120, {"houses": [], "lots": [], "yard": []}, {}
        taken = [bytearray(n) for _ in range(n)]
        clear = [zlib.compress(r) for r in taken]
        given = [[[house(46, 43, 20, 12)], [[45, 42, 22, 14]], []]]
        for v in range(43, 55):
            taken[v][46:66] = b"\2" * 20
        realmap._count(out, plans, given[0][0], 1)
        realmap._again(out, plans, given, [((40, 40, 20, 12), None)], lambda i: None, lambda i: None, clear, taken, n, 0, 0)
        self.assertEqual(given[0][0][0]["bbox"], [40, 40, 20, 12])
        self.assertEqual(sum(v == 2 for r in taken for v in r), 240)

    def test_a_school_is_not_lost_for_a_house(self):
        """Two want the same ground and only one has room: the one that serves something keeps it."""
        def run(main):
            n, out, plans = 60, {"houses": [], "lots": [], "yard": []}, {}
            taken = [bytearray(b"\1" * n) for _ in range(n)]
            for v in range(19, 33):
                taken[v][19:41] = bytes(22)
            clear = [zlib.compress(r) for r in taken]
            given = [[[house(20, 20, 20, 7)], [[19, 19, 22, 9]], []], [[], [], []]]
            for v in range(20, 27):
                taken[v][20:40] = b"\2" * 20
            realmap._count(out, plans, given[0][0], 1)
            spots = [((20, 20, 20, 12), None), ((20, 20, 20, 12), None)]

            def find(i):
                x, y, w, h = spots[i][0]
                if not any(any(taken[v][x - 1:x + w + 1]) for v in range(y - 1, y + h + 1)):
                    q = house(x, y, w, h)
                    realmap._count(out, plans, [q], 1)
                    out["houses"].append(q)
                    out["lots"].append([x - 1, y - 1, w + 2, h + 2])
                    for v in range(y, y + h):
                        taken[v][x:x + w] = b"\2" * w
            realmap._again(out, plans, given, spots, find, lambda i: None, clear, taken, n, 0, 0, main)
            return [len(q[0]) for q in given]
        self.assertEqual(run(frozenset()), [0, 1])
        self.assertEqual(run(frozenset({0})), [1, 0])

    def test_two_on_the_same_ground_share_the_way_aside(self):
        n, out, plans = 70, {"houses": [], "lots": [], "yard": []}, {}
        taken = [bytearray(n) for _ in range(n)]
        for v in range(n):  # a path right beside them: it gives way
            taken[v][32] = 4
        clear = [zlib.compress(r) for r in taken]
        given = [[[house(20, 20, 10, 10)], [[19, 19, 12, 12]], []], [[house(20, 31, 10, 10)], [[19, 30, 12, 12]], []]]
        spots = [((20, 20, 10, 10), None), ((20, 27, 10, 10), None)]
        for (q, _, _) in given:
            realmap._count(out, plans, q, 1)
            x, y, w, h = q[0]["bbox"]
            for v in range(y, y + h):
                taken[v][x:x + w] = b"\2" * w
        realmap._again(out, plans, given, spots, lambda i: None, lambda i: None, clear, taken, n, 0, 0)
        a, b = (q[0][0]["bbox"] for q in given)
        self.assertLess(math.dist(a[:2], (20, 20)), 3)
        self.assertLess(math.dist(b[:2], (20, 27)), 3)
        self.assertGreater(b[1], a[1] + a[3])  # and they do not touch
        self.assertEqual(sum(v == 2 for r in taken for v in r), 200)

    def test_a_wing_behind_a_thin_passage_is_not_lost(self):
        ring = [(0, 0), (20, 0), (20, 9), (30, 9), (30, 0), (50, 0), (50, 20), (30, 20), (30, 11), (20, 11), (20, 20), (0, 20), (0, 0)]
        *_, w, h, cells = outline.fit([(float(x), float(y)) for x, y in ring])
        self.assertEqual((w, h), (50, 20))
        self.assertEqual(len(outline._parts(cells)), 1)
        self.assertIn(sum(20 <= x < 30 for x, _ in cells), range(30, 41))  # three squares wide or four: one can walk there

    def test_a_house_looks_further_for_its_place_when_asked_to(self):
        self.assertLessEqual(max(math.hypot(i, j) for _, i, j in realmap._tries((0, ))), 7)
        self.assertGreater(max(math.hypot(i, j) for _, i, j in realmap._tries((0, ), 12)), 11)

    def test_the_outline_matters_more_than_the_cellar(self):
        for key in (("house0", 19, 17, 1, 1, "6x0-10,2x0-15,1x3-15,3x3-18,5x11-18"), ("house0", 19, 17, 1, 0, "6x0-10,2x0-15,1x3-15,3x3-18,5x11-18")):
            drawn = sum(v > 0 for row in realmap.own_plan(key)["levels"]["0"] for v in row)
            self.assertEqual(drawn, len(outline.cells(key[5])))

    def test_a_simpler_house_stands_where_its_rooms_are(self):
        h, rows = {"bbox": [1000, 2000, 17, 19]}, [[0] * 17 for _ in range(3)] + [[0] * 5 + [1] * 12 for _ in range(8)] + [[0] * 17 for _ in range(8)]
        plan = {"levels": {"0": rows}, "rooms": {1: {"name": "hall"}}}
        realmap._where(h, {"bbox": list(planstore.bounds(plan))})
        self.assertEqual(h["bbox"], [1005, 2003, 12, 8])
        h = {"bbox": [1000, 2000, 12, 104]}
        realmap._where(h, {"bbox": [0, 0, 11, 104]})
        self.assertEqual(h["bbox"], [1000, 2000, 12, 104])


if __name__ == "__main__":
    unittest.main()
