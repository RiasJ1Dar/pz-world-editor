"""3D models (pzwe/models.py) and the light of a place (pzwe/light.py), both through the installed game's own libraries."""
import math
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from pzwe import light, models as M, objects as O  # noqa: E402
from pzwe.config import GAME_DIR  # noqa: E402

GAME = (GAME_DIR / "media" / "scripts").is_dir()


class Script(unittest.TestCase):
    def test_blocks(self):
        (kind, name, _, inside), = M.blocks("module A { /* model No { mesh = x, } */ model B { mesh = c/d|E, scale = 0.5, attachment world { offset = 1 2 3, } } }")
        self.assertEqual((kind, name, inside[0][:3]), ("module", "A", ["model", "B", {"mesh": "c/d|E", "scale": "0.5"}]))
        self.assertEqual(inside[0][3][0][:3], ["attachment", "world", {"offset": "1 2 3"}])

    def test_lying(self):
        self.assertIsNone(M.lying({}))
        turn, move = M.lying({"world": {"offset": "0 1 0", "rotate": "0 0 90"}})
        for got, want in zip([*move, *turn[0]], [-1, 0, 0, 0, 1, 0]):  # the inverse of: move up, turn about z
            self.assertAlmostEqual(got, want)


@unittest.skipUnless(GAME, "the game is not installed")
class Models(unittest.TestCase):
    def test_catalog(self):
        r = M.catalog("wheel", "", 0, 10)
        self.assertGreater(r["total"], 0)
        self.assertLessEqual(len(r["items"]), 10)
        self.assertGreater(M.catalog("", "", 0, 1)["total"], 2000)
        with self.assertRaises(ValueError):
            M.get("Base.Nope")
        with self.assertRaises(ValueError):
            M.catalog("", "NoSuchMod", 0, 1)

    def test_mesh(self):
        d = M.mesh("Base.Wheel")
        n, f = struct.unpack_from("<2i", d)
        self.assertEqual(len(d), 8 + n * 20 + f * 12)
        self.assertLess(max(struct.unpack_from(f"<{f * 3}i", d, 8 + n * 20)), n)
        self.assertTrue(.4 < M.size("Base.Wheel")[0] < .8)  # squares: a car's wheel

    def test_floor(self):   # what is below the floor is not drawn, as in the game
        seen = lambda up: Image.open(M.picture("Base.SheetDoorClosed", scale=2, up=up)["file"]).getextrema()[3][1]  # noqa: E731
        self.assertGreater(seen(1), 200)
        full, low = (sum(Image.open(M.picture("Base.SheetDoorClosed", scale=2, up=u)["file"]).getchannel("A").histogram()[200:]) for u in (1, 0))
        self.assertLess(low, full / 4)

    def test_picture(self):
        a, b = M.picture("Base.Wheel"), M.picture("Base.Wheel", scale=2)
        self.assertAlmostEqual(b["w"] / a["w"], 2, delta=.1)
        self.assertGreater(Image.open(a["file"]).getextrema()[3][1], 200)
        x, y = M.shift(1, 0, 0)
        self.assertAlmostEqual(x * M.PX, 64)       # a square to the east on the game's large tiles
        self.assertAlmostEqual(y * M.PX, 32)
        self.assertAlmostEqual(M.shift(0, 0, 1)[1] * M.PX, -192, delta=.1)


@unittest.skipUnless(GAME, "the game is not installed")
class Light(unittest.TestCase):
    def test_night(self):
        p = {"objects": [O.make("light", 10600, 10440, color=[0, 0, 1], radius=6)]}
        r = light.compute(10600, 10440, 0, 16, "night", (0, 0, 0), False, p)  # the town has no power: only the own lamp
        at = lambda x, y: r["colors"][y - r["y"]][x - r["x"]]  # noqa: E731
        self.assertEqual((r["lamps"], r["unseen"]), (1, 0))
        self.assertGreater(at(10600, 10440)[2], .8)
        self.assertLess(at(10600, 10440)[0], .05)
        self.assertGreater(at(10602, 10440)[2], at(10604, 10440)[2])
        self.assertLess(at(10607, 10440)[2], .05)

    def test_refused(self):
        for a in ((10600, 10440, 0, 20), (10600, 10440, 40), (10600, 10440, 0, 16, "noon"), (10600, 10440, 0, 16, "night", (2, 0, 0)), (-9000, 0)):
            with self.assertRaises(ValueError, msg=a):
                light.compute(*a)


if __name__ == "__main__":
    unittest.main()
