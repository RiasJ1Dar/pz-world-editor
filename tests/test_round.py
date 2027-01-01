"""A street of a real town goes round the houses it was drawn over, and only there."""
import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import realmap  # noqa: E402


def ring(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]


def touched(way, half, box):
    """Does a street so wide touch the box?"""
    x, y, w, h = box
    for a, b in zip(way, way[1:]):
        m = max(1, math.ceil(math.dist(a, b) * 2))
        for j in range(m + 1):
            p, q = a[0] + (b[0] - a[0]) * j / m, a[1] + (b[1] - a[1]) * j / m
            if x - half < p < x + w + half and y - half < q < y + h + half:
                return True
    return False


class Round(unittest.TestCase):
    N = 300

    def go(self, ways, rings, sides=None, fixed=None, wet=lambda x, y: False):
        return realmap._go_round(ways, sides or [3] * len(ways), fixed or [False] * len(ways), realmap._built(rings, self.N), self.N, wet)

    def test_it_goes_round_and_comes_back(self):
        way = [(20, 100), (280, 120)]
        box = (145, 107, 9, 9)
        got = self.go([way], [ring(*box)])[0]
        self.assertTrue(touched(way, 2, box))
        self.assertFalse(touched(got, 2, box))
        self.assertEqual((got[0], got[-1]), (way[0], way[1]))
        for x, y in got:  # and nowhere far from where it was
            self.assertLess(abs(y - (100 + (x - 20) / 13)), realmap.ROUND + 1)
        self.assertTrue(all(abs(y - (100 + (x - 20) / 13)) < .6 for x, y in got if abs(x - 150) > 60))

    def test_it_stays_where_nothing_is_in_its_way(self):
        way = [(20, 100), (280, 120)]
        self.assertEqual(self.go([way], [ring(145, 140, 9, 9)])[0], way)

    def test_a_crossing_a_bridge_and_a_street_that_does_not_ask_stay(self):
        ways = [[(20, 100), (150, 100)], [(150, 100), (280, 100)], [(150, 100), (150, 250)]]
        got = self.go(ways, [ring(146, 96, 8, 8)])
        for w, g in zip(ways, got):
            self.assertEqual((g[0], g[-1]), (w[0], w[-1]))
        way = [(20, 100), (280, 100)]
        self.assertEqual(self.go([way], [ring(145, 96, 8, 8)], fixed=[True])[0], way)
        self.assertEqual(self.go([way], [ring(145, 96, 8, 8)], sides=[None])[0], way)

    def test_not_into_the_water_nor_onto_another_street(self):
        box, way = (140, 97, 12, 8), [(20, 100), (280, 100)]
        got = self.go([way], [ring(*box)], wet=lambda x, y: y < 97)[0]
        self.assertFalse(touched(got, 2, box))
        self.assertTrue(all(y >= 97 for _, y in got))
        got = self.go([way, [(20, 91), (280, 91)]], [ring(*box)])
        self.assertTrue(all(y >= 97 for _, y in got[0]))

    def test_a_row_of_houses_over_the_whole_width_changes_nothing(self):
        way = [(20, 100), (280, 100)]
        self.assertEqual(self.go([way], [ring(140, 60, 12, 80)])[0], way)

    def test_at_the_edge_of_the_map(self):
        for way in ([(0, 3), (299, 3)], [(-20, 100), (320, 100)], [(150, 100)], [(150, 100), (150, 100)]):
            got = self.go([way], [ring(140, 1, 12, 8), ring(290, 96, 12, 8), ring(-5, 96, 12, 8)])
            self.assertEqual((got[0][0], got[0][-1]), (way[0], way[-1]))


    def test_two_streets_do_not_become_one(self):
        box = lambda x, y, x2, y2: ring(x, y, x2 - x, y2 - y)  # noqa: E731
        for ways, rings, half in (
                ([[(20, 100), (280, 100)], [(20, 80), (280, 80)]], [box(140, 97, 160, 125)], 3),
                ([[(10, 100), (290, 100)], [(10, 120), (290, 120)]], [box(140, 80, 160, 106), box(140, 114, 160, 139)], 4),
                ([[(10, 100), (290, 100)], [(10, 118), (290, 118)]], [box(140, 95, 152, 105), box(140, 114, 152, 124)], 4)):
            a, b = self.go(ways, rings, [half] * 2)
            at = lambda w, x: next(p[1] + (q[1] - p[1]) * (x - p[0]) / (q[0] - p[0]) for p, q in zip(w, w[1:]) if p[0] <= x <= q[0] and p[0] < q[0])  # noqa: E731
            self.assertGreaterEqual(min(abs(at(a, x) - at(b, x)) for x in range(20, 280)), 2 * half)

    def test_an_end_stays(self):
        way = [(20, 100), (280, 100)]
        got = self.go([way], [ring(240, 98, 15, 18)], [6])[0]
        self.assertEqual((got[0], got[-1]), (way[0], way[-1]))

    def test_a_wide_street_keeps_its_edge_out_of_the_water(self):
        got = self.go([[(20, 100), (280, 100)]], [ring(130, 102, 40, 28)], [6], wet=lambda x, y: y < 90)[0]
        self.assertGreaterEqual(min(y for _, y in got) - 6, 89)

    def test_no_loops_whatever_stands_there(self):
        rnd, moved = random.Random(5), 0

        def cross(a, b, c, d):
            side = lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])  # noqa: E731
            return side(a, b, c) * side(a, b, d) < -1e-6 and side(c, d, a) * side(c, d, b) < -1e-6
        for _ in range(250):
            turn, half = math.radians(rnd.randint(20, 130)) * rnd.choice((-1, 1)), rnd.choice((3, 4, 6, 8))
            way = [(60, 150), (150, 150), (150 + 90 * math.cos(turn), 150 + 90 * math.sin(turn))]
            rings = [ring(rnd.randint(100, 190), rnd.randint(110, 180), rnd.randint(4, 20), rnd.randint(4, 20)) for _ in range(rnd.randint(1, 4))]
            got = self.go([way], rings, [half])[0]
            moved += got != way
            self.assertTrue(all(math.isfinite(v) for p in got for v in p))
            self.assertFalse([1 for i in range(len(got) - 1) for j in range(i + 2, len(got) - 1) if cross(*got[i:i + 2], *got[j:j + 2])], (way, rings, half))
            for p in got:  # nowhere far from where it was
                self.assertLess(min(math.dist(p, (a[0] + (b[0] - a[0]) * k / 90, a[1] + (b[1] - a[1]) * k / 90)) for a, b in zip(way, way[1:]) for k in range(91)),
                                realmap.ROUND + 1)
        self.assertGreater(moved, 60)

    def test_a_ditch_is_seen_however_narrow(self):
        for half in (3, 6, 8):
            for far in range(1, 9):
                top = 100 - half - far
                wet = lambda x, y: top <= y < top + 1 and 120 < x < 190  # noqa: E731
                got = self.go([[(20, 100), (280, 100)]], [ring(135, 99, 40, 30)], [half], wet=wet)[0]
                for p, q in zip(got, got[1:]):
                    for x in range(math.ceil(p[0]), int(q[0])):
                        y = p[1] + (q[1] - p[1]) * (x - p[0]) / (q[0] - p[0])
                        self.assertFalse(any(wet(x, int(y + t + 1e-6)) for t in range(-half, half + 1)), (half, far, got))

    def test_a_dead_end_near_by_is_not_crossed(self):
        for turned in (False, True):
            for at in range(136, 166):
                for end in (94, 97):
                    ways, house = [[(20, 100), (280, 100)], [(at, 40), (at, end)]], ring(146, 97, 9, 12)
                    if turned:
                        ways, house = [[p[::-1] for p in w] for w in ways], [p[::-1] for p in house]
                    got = self.go(ways, [house], [3, 3])[0]
                    i = 1 if not turned else 0
                    y = next(p[i] + (q[i] - p[i]) * (at - p[1 - i]) / (q[1 - i] - p[1 - i]) for p, q in zip(got, got[1:]) if p[1 - i] <= at <= q[1 - i] and p[1 - i] < q[1 - i])
                    self.assertGreater(y, end, (turned, at, got))

    def test_many_streets_are_all_seen(self):
        main, other = [(20, 100), (280, 100)], [(20, 93), (280, 93)]
        for more in (0, 249, 254, 509):
            away = [[(5 + k % 50 * 5, 250 + k // 50), (7 + k % 50 * 5, 250 + k // 50)] for k in range(more)]
            got = self.go([main, *away, other], [ring(146, 99, 9, 30)], [3] * (more + 2))
            self.assertGreater(min(y for _, y in got[0]), 95)


if __name__ == "__main__":
    unittest.main()
