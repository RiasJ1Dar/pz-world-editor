"""The satellite's look at a place and the straightening of its quarters; nothing here goes to the internet."""
import math
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image  # noqa: E402

from pzwe import bend, ground, outline, realmap, satellite as sky  # noqa: E402


def grid(x, y, turn, n=8, side=60):
    """The streets of a quarter turned by so many degrees."""
    a = math.radians(turn)
    put = lambda u, v: (x + u * math.cos(a) - v * math.sin(a), y + u * math.sin(a) + v * math.cos(a))  # noqa: E731
    h = n * side / 2
    return [([put(-h + i * side, v) for v in range(-int(h), int(h) + 1, 20)], 1) for i in range(n + 1)] + \
           [([put(v, -h + i * side) for v in range(-int(h), int(h) + 1, 20)], 1) for i in range(n + 1)]


class Bend(unittest.TestCase):
    def setUp(self):
        self.lines = grid(600, 600, 25) + grid(1900, 1900, -20)
        self.net = bend.net(self.lines, 2560)

    def test_each_quarter_gets_straight(self):
        self.assertGreater(bend.askew(self.lines), 20)
        self.assertLess(bend.askew(self.lines, self.net), 5)

    def test_there_and_back(self):
        n = bend.read(bend.text(self.net))
        for p in ((300, 700), (1280, 1280), (2000, 1700)):
            q = n.back(*n.move(*p))
            self.assertLess(math.dist(p, q), 1)

    def test_nothing_is_folded(self):
        n = self.net
        for x in range(0, 2400, 80):
            for y in range(0, 2400, 80):
                a, b, c = n.move(x, y), n.move(x + 40, y), n.move(x, y + 40)
                self.assertGreater((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]), 0)

    def test_an_empty_place(self):
        self.assertIsNone(bend.net([], 512))

    def test_the_frame_keeps_its_middle_and_goes_back(self):
        k = realmap.Frame(49.5, 25.6, 2560, 1, 0)
        lon, lat = k.back(1290, 1290)
        half = (self.net.w - 1) * self.net.step / 2
        lon, lat = k.back(half, half)
        f = realmap.Frame(49.5, 25.6, 2560, 1, 0, {"lat": lat, "lon": lon, "net": bend.text(self.net)})
        self.assertLess(math.dist(f.put((25.6, 49.5)), (1280, 1280)), 1)
        for p in ((25.595, 49.503), (25.61, 49.495)):
            self.assertLess(math.dist(f.back(*f.put(p)), p), 1e-5)


    def test_a_point_of_the_picture(self):
        m = realmap.options(49.5, 25.6, 1024, turn=0)
        m["real"]["bend"] = {"lat": 49.505, "lon": 25.59, "net": bend.text(self.net)}
        g, f = realmap._grid(m), realmap.frame_of(m)
        w, n = m["cells"][2] * 256, realmap.GRID
        for u, v in ((3.5, 4.5), (20.5, 27.5)):
            x, y = int(u), int(v)
            lat, lon = [(g[y][x][i] + g[y][x + 1][i] + g[y + 1][x][i] + g[y + 1][x + 1][i]) / 4 for i in (0, 1)]
            self.assertLess(math.dist(f.put((lon, lat)), (u * w / n, v * w / n)), 3)


class Group(unittest.TestCase):
    def halls(self, turn):
        a, out = math.radians(turn), []
        for i in range(3):
            r = [(i * 40, 0), (i * 40 + 40, 0), (i * 40 + 40, 60), (i * 40, 60), (i * 40, 0)]
            out.append([(300 + x * math.cos(a) - y * math.sin(a), 300 + x * math.sin(a) + y * math.cos(a)) for x, y in r])
        return out

    def test_a_works_stays_in_one_row(self):
        fits = [outline.fit(r) for r in outline.together(self.halls(27), lambda x, y: True)]
        self.assertLess(max(q[1] for q in fits) - min(q[1] for q in fits), 1)
        self.assertEqual({q[2:4] for q in fits}, {(40, 60)})

    def test_not_over_streets(self):
        rings = self.halls(27)
        self.assertEqual(outline.together(rings, lambda x, y: False), rings)


class Look(unittest.TestCase):
    N = 256

    def pictures(self):
        k = self.N // sky.step(self.N)
        land, photo = Image.new("L", (k, k), sky.CROP), Image.new("RGB", (k, k), (60, 90, 50))
        land.paste(sky.TREE, (0, 0, 20, 20))
        land.paste(sky.SEA, (40, 0, 60, 20))
        photo.paste((100, 80, 60), (0, 32, 64, 64))
        return {"cover": land, "photo": photo}

    def test_fields_woods_and_water(self):
        im, notes = Image.new("L", (self.N,) * 2, 0), []
        im.paste(realmap.MARK, (0, 90, 256, 256))
        im.paste(realmap.WETLAND, (150, 0, 256, 90))
        realmap._seen(im, self.pictures(), [], [], notes)
        code = {v[0]: k for k, v in ground.KINDS.items()}
        self.assertEqual(code[im.getpixel((30, 30))], ground.FOREST)
        self.assertEqual(code[im.getpixel((200, 40))], ground.WATER)
        self.assertEqual(code[im.getpixel((100, 110))], "grass_dark")
        self.assertEqual(code[im.getpixel((100, 200))], "dirt")
        self.assertFalse({realmap.MARK, realmap.WETLAND} & set(im.tobytes()))
        self.assertTrue(any("поля збігаються на 100 %" in q for q in notes))

    def test_trees_between_houses_stand_alone(self):
        im = Image.new("L", (self.N,) * 2, 0)
        trees = realmap._seen(im, self.pictures(), [[[(0, 0), (90, 0), (90, 90), (0, 90)]]], [], [])
        self.assertEqual(im.getpixel((30, 30)), 0)
        self.assertGreater(len(trees), 20)

    def test_only_after_a_yes(self):
        with mock.patch.object(sky, "_get", side_effect=AssertionError), self.assertRaises(ValueError):
            sky.on_map(realmap.Frame(50, 30, 256, 1, 0), False)

    def test_without_the_satellite_the_map_is_still_made(self):
        def none(f):
            raise sky.NoAnswer("Супутникові знімки зараз недоступні")
        ring = [(30.0, 50.0), (30.002, 50.0), (30.002, 50.002), (30.0, 50.002), (30.0, 50.0)]
        q = realmap.convert([{"id": "way/1", "tags": {"landuse": "farmland"}, "rings": [ring], "holes": []}], realmap.options(50.001, 30.001, 256, turn=0), none)
        self.assertTrue(any("недоступні" in v for v in q["notes"]))
        self.assertNotIn(realmap.MARK, set(q["raster"].tobytes()))


if __name__ == "__main__":
    unittest.main()
