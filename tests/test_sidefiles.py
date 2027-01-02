"""Files that go with a mod's map cells: the game's basements (gamebasements.py) and biome maps (biome.py)."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from pzwe import biome, gamebasements  # noqa: E402
from pzwe.config import GAME_MAPS  # noqa: E402

MAP = "Muldraugh, KY"


@unittest.skipUnless((GAME_MAPS / MAP / "objects.lua").exists(), "needs the game")
class SideFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name) / "media" / "maps" / "T map"
        self.dir.mkdir(parents=True)

    def test_all_places_of_the_game_are_read(self):
        text = (GAME_MAPS / MAP / "objects.lua").read_text(encoding="utf-8")
        self.assertEqual(len(gamebasements.places()), text.count('type = "Basement"'))
        self.assertTrue(all({"StairDirection", "StairX", "StairY"} <= set(q["props"]) for q in gamebasements.places()))

    def test_basements_follow_the_cells(self):
        q = gamebasements.places()[0]
        cell = (q["x"] // 256, q["y"] // 256)
        self.assertEqual(gamebasements.update("T", self.dir, {}), 0)
        (self.dir / f"{cell[0]}_{cell[1]}.lotheader").write_bytes(b"")
        n = gamebasements.update("T", self.dir, {})
        self.assertEqual(n, sum((r["x"] // 256, r["y"] // 256) == cell for r in gamebasements.places()))
        f = self.dir.parents[1] / "lua" / "shared" / "T" / gamebasements.FILE
        text = f.read_text(encoding="utf-8")
        self.assertIn(f"x={q['x']}, y={q['y']}", text)
        self.assertIn('local MAP = "T map"', text)
        # the mod is on, the world was made on another map: registering there stops the loading (seen in the game)
        self.assertLess(text.index("getLotDirectories():contains(MAP) then return end"), text.index("Basements.getAPIv1()"))
        west = [r for r in gamebasements.places() if r["props"]["StairDirection"] == "S"]
        self.assertIn('stairDir="W"', gamebasements.lua("T", "T map", west))  # the game knows N and not N
        for name in re.findall(r'Access="(\w+)"', text):  # the stairs are looked up in the same map
            self.assertRegex(text, rf"(?m)^    {name} = \{{")
        # a demolished house takes its basement with it
        gone = {"demolished": [{"bbox": [q["x"], q["y"], q["w"], q["h"]]}]}
        self.assertEqual(gamebasements.update("T", self.dir, gone), n - 1)
        (self.dir / f"{cell[0]}_{cell[1]}.lotheader").unlink()
        gamebasements.update("T", self.dir, {})
        self.assertFalse(f.exists())

    def test_nothing_grows_on_cleared_squares(self):
        x, y = 41 * 256 - 8, 40 * 256 + 90  # over a cell border
        self.assertEqual(biome.update(self.dir, {"cleared": [{"rect": [x, y, 16, 16]}]}), 2)
        name = "biomemap_41_40.png"
        with Image.open(self.dir / "maps" / name) as a, Image.open(GAME_MAPS / MAP / "maps" / name) as b:
            a, b = a.convert("RGB"), b.convert("RGB")
        self.assertEqual(a.getpixel((0, 90))[0], biome.BARE)
        self.assertEqual(a.getpixel((7, 105))[0], biome.BARE)
        self.assertEqual(a.getpixel((8, 90)), b.getpixel((8, 90)))
        self.assertEqual(a.getpixel((0, 88))[0], biome.BARE)  # a big tree from here would reach the area
        self.assertEqual(a.getpixel((0, 87)), b.getpixel((0, 87)))
        self.assertEqual(a.getpixel((0, 90))[1], b.getpixel((0, 90))[1])  # foraging stays
        self.assertEqual(biome.update(self.dir, {}), 0)
        self.assertFalse((self.dir / "maps").exists())

    def test_foreign_picture_is_left_alone(self):
        f = self.dir / "maps" / "biomemap_41_40.png"
        f.parent.mkdir()
        Image.new("RGB", (256, 256)).save(f)
        before = f.read_bytes()
        self.assertEqual(biome.update(self.dir, {"cleared": [{"rect": [41 * 256 + 9, 40 * 256 + 9, 4, 4]}]}), 0)
        self.assertEqual(f.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
