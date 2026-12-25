"""Petrol pumps and places for cars of a town made after a real one."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image, ImageDraw  # noqa: E402

from pzwe import decor, ground, parking, tileprops  # noqa: E402
from pzwe.dice import Dice  # noqa: E402

N = 160


class Cars(unittest.TestCase):
    def setUp(self):
        self.im = Image.new("P", (N, N), ground.KINDS["grass"][0])
        self.pen = ImageDraw.Draw(self.im)
        self.taken = [bytearray(N) for _ in range(N)]
        for y in range(100, 107):  # a street along x
            self.taken[y][:] = b"\1" * N
        self.out = {"lines": [], "decor": [], "houses": []}

    def house(self, x, y, w, h, **more):
        for j in range(y - 1, y + h + 1):
            self.taken[j][x - 1:x + w + 1] = b"\2" * (w + 2)
        self.out["houses"].append({"bbox": [x + 1000, y + 2000, w, h], "type": "home", "floors": 1, "wealth": "", **more})
        return x, y, w, h

    def test_a_station_has_pumps(self):
        box = self.house(60, 70, 14, 10)
        self.assertEqual(parking.pumps(self.out, [box], self.pen, self.taken, 1000, 2000, Dice(1)), 1)
        tiles = [s for v in self.out["decor"] for s in decor.squares(v)]
        self.assertTrue(all(tileprops.exists(t) for *_, t in tiles))
        full = [s for s in tiles if "fuelAmount" in tileprops.game()[s[3]]]
        self.assertGreaterEqual(len(full), 4)
        self.assertEqual(len({s[:2] for s in tiles if s[2] == 2}), 13 * 13)  # the roof
        for a, b, _, _ in full:
            x, y = a - 1000, b - 2000
            self.assertEqual(self.taken[y][x], 2)
            self.assertEqual(self.im.getpixel((x, y)), ground.KINDS["asphalt_light"][0])
            self.assertFalse(60 <= x < 74 and 70 <= y < 80)

    def test_no_room_beside_it(self):
        """Neighbours on both sides: the pumps stand a little further, still with a way to the street."""
        box = self.house(60, 88, 14, 10)
        self.house(40, 88, 17, 10)
        self.house(77, 88, 10, 10)
        self.assertEqual(parking.pumps(self.out, [box], self.pen, self.taken, 1000, 2000, Dice(1)), 1)

    def test_a_canopy_stands_either_way(self):
        for brand in parking.PUMPS:
            for rows in (1, 2):
                a, b = (parking.canopy(brand, rows, k) for k in (True, False))
                self.assertEqual({(x, y) for x, y, z, _ in a if z == 2}, {(y, x) for x, y, z, _ in b if z == 2})
                self.assertEqual({(x, y) for x, y, _, t in a if "fuelAmount" in tileprops.game()[t]}, {(y, x) for x, y, _, t in b if "fuelAmount" in tileprops.game()[t]})

    def test_no_street(self):
        self.taken[:] = [bytearray(N) for _ in range(N)]
        self.assertEqual(parking.pumps(self.out, [(60, 70, 14, 10)], self.pen, self.taken, 0, 0, Dice(1)), 0)
        self.assertFalse(self.out["decor"])

    def test_yard_of_a_block(self):
        self.house(30, 70, 40, 12, type="flats", floors=5, wealth="rich")
        self.house(130, 74, 20, 20, type="services", need="police")
        n = sum(parking.places(self.out, lambda h: h["type"] == "flats", self.pen, self.taken, 1, 9, 1000, 2000, Dice(k)) for k in range(4))
        cars = [q["cars"] for q in self.out["lines"]]
        self.assertGreaterEqual(n, 8)
        self.assertIn("good", cars)
        self.assertIn("police", cars)
        for q in self.out["lines"]:
            (a, b), (c, d) = q["points"]
            self.assertTrue(all(self.taken[y - 2000][x - 1000] == 2 for x in range(a, c + 1) for y in range(b, d + 1)))
            for h in self.out["houses"]:
                x, y, w, k = h["bbox"]
                self.assertTrue(c < x or a >= x + w or d < y or b >= y + k)

    def test_every_side(self):
        """Stalls 3 x 5 or 5 x 3, whatever wall they are at."""
        for x, y in ((60, 80), (110, 88)):
            self.house(x, y, 8, 8)
            for k in range(40):
                parking.places(self.out, lambda h: False, self.pen, self.taken, 1, 99, 1000, 2000, Dice(k))
        self.assertGreaterEqual({q["dir"] for q in self.out["lines"]}, {"N", "W"})


class Rails(unittest.TestCase):
    def test_rails_are_no_street(self):
        from pzwe import realmap, roads
        taken = [bytearray(40) for _ in range(40)]
        street = roads.make({"kind": "road", "surface": "asphalt", "width": 4, "points": [[20, 0], [20, 39]]})
        rail = roads.make({"kind": "rail", "points": [[0, 10], [39, 10]]})
        realmap._roads_on([street, rail], taken, 40, 0, 0, [False, False])
        self.assertEqual((taken[10][5], taken[10][20], taken[30][20]), (5, 1, 1))  # the crossing stays a street
        self.assertIsNone(realmap._far((2, 14, 6, 6), "n", taken, 40))
