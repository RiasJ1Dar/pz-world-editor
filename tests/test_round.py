"""A street of a real town goes round the houses it was drawn over, and only there."""
import math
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


if __name__ == "__main__":
    unittest.main()
