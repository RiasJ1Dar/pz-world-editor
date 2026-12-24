"""Streets without asphalt and kitchen gardens."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import ground, realmap, village  # noqa: E402

FLATS = realmap.BUILDING["flats"]


def way(n, x, y, **tags):
    return {"id": f"way/{n}", "line": [(x, y), (x + 40, y)], "tags": {"highway": "residential", **tags}}


def house(n, x, y, kind="house"):
    return {"id": f"b/{n}", "rings": [[(x, y), (x + 9, y), (x + 9, y + 9), (x, y)]], "tags": {"building": kind}}


def told(items, scale=1.0):
    return village.surfaces(items, lambda p: p, scale, realmap.SOFT, FLATS)


class Surfaces(unittest.TestCase):
    def test_a_village_nobody_has_described(self):
        got = told([way(1, 0, 0), way(2, 0, 90, highway="service"), way(3, 0, 200, highway="tertiary"), *(house(i, i * 20, 20) for i in range(30))])
        self.assertEqual(got, {"way/1": "gravel", "way/2": "gravel"})  # a bigger road is not asked about

    def test_a_big_town_nobody_has_described(self):
        many = [house(i, (i % 100) * 20, (i // 100) * 20) for i in range(village.TOWN)]
        self.assertEqual(told([way(1, 900, 500), *many]), {"way/1": None})

    def test_as_the_streets_near_by(self):
        near = [way(i, i * 100, 100, surface="asphalt") for i in range(2, 7)]
        self.assertIsNone(told([way(1, 0, 0), *near])["way/1"])
        near = [way(i, i * 100, 100, surface="ground") for i in range(2, 7)]
        self.assertEqual(told([way(1, 0, 0), *near])["way/1"], "dirt")
        self.assertNotIn("way/2", told([way(1, 0, 0), *near]))  # what is written stays

    def test_one_street_is_one(self):
        near = [way(i, i * 100, 100, surface="ground") for i in range(2, 7)]
        self.assertIsNone(told([way(1, 0, 0, name="А"), way(9, 1500, 0, name="А", surface="asphalt"), *near])["way/1"])

    def test_too_far_to_tell(self):
        far = [way(i, 5000 + i * 100, 0, surface="asphalt") for i in range(2, 7)]
        self.assertEqual(told([way(1, 0, 0), *far])["way/1"], "gravel")

    def test_metres_not_squares(self):
        far = [way(i, 1500 + i * 10, 0, surface="asphalt") for i in range(2, 7)]
        self.assertIsNone(told([way(1, 0, 0), *far])["way/1"])
        self.assertEqual(told([way(1, 0, 0), *far], 2.0)["way/1"], "gravel")

    def test_by_a_block_of_flats(self):
        self.assertIsNone(told([way(1, 0, 0), house(1, 20, 20, "apartments")])["way/1"])

    def test_tracktype(self):
        self.assertEqual(told([way(1, 0, 0, tracktype="grade3")]), {"way/1": "gravel"})
        self.assertEqual(told([way(1, 0, 0, tracktype="grade1")]), {})
        near = [way(i, i * 100, 100, tracktype="grade1") for i in range(2, 7)]
        self.assertIsNone(told([way(1, 0, 0), *near])["way/1"])

    def test_no_line(self):
        self.assertEqual(told([{"id": "way/1", "rings": [[(0, 0), (9, 0), (0, 9), (0, 0)]], "tags": {"highway": "service"}}]), {})

    def test_every_answer_has_its_look(self):
        for what in ("gravel", "dirt", "sand", "dirt_grass"):
            near = [way(i, i * 100, 100, surface={"dirt_grass": "grass", "dirt": "ground"}.get(what, what)) for i in range(2, 7)]
            self.assertEqual(told([way(1, 0, 0), *near])["way/1"], what)
            self.assertIn(what, ground.KINDS)


class Boxes(unittest.TestCase):
    def one(self, w, h, land=(), scale=1.0, **tags):
        ring = [(0, 0), (w, 0), (w, h), (0, h)]
        got = village.boxes([(ring, {"building": "yes", **tags})], list(land), scale, lambda t: t.get("shop"))
        return got[0][1]["building"]

    def test_long_narrow_rows(self):
        self.assertEqual(self.one(6, 40), "garages")
        self.assertEqual(self.one(40, 6), "garages")
        self.assertEqual(self.one(9, 40), "yes")
        self.assertEqual(self.one(6, 20), "yes")
        self.assertEqual(self.one(3, 20, scale=2.0), "garages")

    def test_what_is_known_stays(self):
        self.assertEqual(self.one(6, 40, shop="yes"), "yes")
        self.assertEqual(self.one(6, 40, **{"building:levels": "2"}), "yes")
        self.assertEqual(self.one(6, 40, building="house"), "house")

    def test_on_the_land_of_garages(self):
        land = [[[(-50, -50), (50, -50), (50, 50), (-50, 50)]]]
        self.assertEqual(self.one(4, 6, land), "garage")
        self.assertEqual(self.one(12, 12, land), "garages")
        self.assertEqual(self.one(12, 12), "yes")


class Gardens(unittest.TestCase):
    CODES = {k: v[0] for k, v in ground.KINDS.items()}

    def dig(self, homes=(), others=(), field=255, inside=255, taken=None, base=0):
        from PIL import Image
        im, k = Image.new("L", (128, 128), base), (32, 32)
        n = village.gardens(im, Image.new("L", k, field), list(homes), list(others), Image.new("L", k, inside), taken or [bytearray(128) for _ in range(128)], 4, 1.0, random.Random(1), self.CODES)
        return im, n

    def test_beds_with_paths_between_them(self):
        im, n = self.dig()
        self.assertGreater(n, 10)
        got = set(im.tobytes())
        self.assertLessEqual(got, {0, *(self.CODES[c] for c in village.LOOK)})
        self.assertIn(self.CODES["dirt"], got)
        self.assertIn(0, got)

    def test_nothing_by_the_walls(self):
        im, _ = self.dig(homes=[(50, 50, 10, 10)])
        self.assertEqual(set(im.crop((46, 46, 64, 64)).tobytes()), {0})
        im, n = self.dig(others=[(50, 50, 28, 28)])
        self.assertEqual(set(im.crop((20, 20, 108, 108)).tobytes()), {0})

    def test_not_on_streets(self):
        taken = [bytearray(128) for _ in range(128)]
        for y in range(128):
            taken[y][60:66] = b"\1" * 6
        im, n = self.dig(taken=taken)
        self.assertGreater(n, 5)
        self.assertEqual(set(im.crop((60, 0, 66, 128)).tobytes()), {0})

    def test_only_where_the_satellite_sees_them(self):
        self.assertEqual(self.dig(field=0)[1], 0)
        self.assertEqual(self.dig(inside=0)[1], 0)
        self.assertEqual(self.dig(base=self.CODES["asphalt_light"])[1], 0)

    def test_the_same_every_time(self):
        self.assertEqual(self.dig()[0].tobytes(), self.dig()[0].tobytes())


if __name__ == "__main__":
    unittest.main()
