"""savefix: the plan a mod carries for an existing world, and map_basements.bin read/write/merge."""
import os
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import savefix  # noqa: E402
from pzwe.config import GAME_DIR, RUNS_DIR  # noqa: E402

HAVE_GAME = (GAME_DIR / "media" / "binmap").is_dir()


def _file(placements, buildings):
    return savefix.write_basements({"head": [253, 1], "placements": placements, "buildings": buildings})


class Format(unittest.TestCase):
    def test_round_trip(self):
        p = [{"name": "a", "x": 100, "y": 200, "z": -1, "w": 6, "h": 7}]
        b = [[{"name": "comicstore", "level": -1, "rects": [[100, 200, 6, 7]]}]]
        data = _file(p, b)
        d = savefix.read_basements(data)
        self.assertEqual((d["placements"], d["buildings"]), (p, b))
        self.assertEqual(savefix.write_basements(d), data)
        self.assertEqual(data[:4], b"BSMT")

    def test_merge_adds_skips_and_refuses(self):
        old = _file([{"name": "old", "x": 100, "y": 100, "z": -1, "w": 10, "h": 10}],
                    [[{"name": "r", "level": -1, "rects": [[100, 100, 10, 10]]}]])
        new = {"name": "new", "x": 300, "y": 300, "z": -2, "w": 5, "h": 5,
               "rooms": [{"name": "bunker", "level": -2, "rects": [[300, 300, 5, 5]]}]}
        clash = {"name": "clash", "x": 105, "y": 105, "z": -1, "w": 5, "h": 5, "rooms": []}
        data, r = savefix.merge(old, [new, clash])
        self.assertEqual(r["added"], ["new"])
        self.assertEqual(r["refused"][0]["overlaps"], "old")
        d = savefix.read_basements(data)
        self.assertEqual(len(d["placements"]), 2)
        self.assertEqual(d["buildings"][-1], new["rooms"])
        data2, r2 = savefix.merge(data, [new])  # a second time: nothing new
        self.assertEqual((r2["added"], r2["present"]), ([], ["new"]))
        self.assertEqual(data2, data)

    def test_chunks_of(self):
        self.assertEqual(savefix.chunks_of(8, 8, 8, 8), {(1, 1)})
        self.assertEqual(savefix.chunks_of(7, 8, 2, 1), {(0, 1), (1, 1)})


@unittest.skipUnless(HAVE_GAME, "the game is not installed")
class Plan(unittest.TestCase):
    def test_placement_like_the_game(self):
        # as the game wrote it into a save (18.12.2026): x, y = top of the stairs - stairx/y, z = bottom level,
        # w, h = bounds of the building (6x7 here, the Lua table says 7x8)
        r = savefix.placement("lot_basement_house_23", 10644, 9750, 0)
        self.assertEqual({k: r[k] for k in ("x", "y", "z", "w", "h")}, {"x": 10644, "y": 9750, "z": -1, "w": 6, "h": 7})
        self.assertEqual(r["rooms"], [{"name": "comicstore", "level": -1, "rects": [[10644, 9750, 6, 7]]}])

    def test_plan_and_apply_on_a_copy(self):
        p = {"placements": [{"basement": "lot_basement_house_23", "x": 10644, "y": 9750, "z": 0}],
             "demolished": [{"bbox": [10000, 10000, 4, 4]}]}
        pl = savefix.plan(p)
        self.assertEqual(len(pl["basements"]), 1)
        self.assertIn([10000 // 8, 10000 // 8], pl["chunks"])
        self.assertIn([10644 // 8, 9750 // 8], pl["chunks"])
        save = RUNS_DIR / f"_savefix-test{os.getpid()}"
        shutil.rmtree(save, ignore_errors=True)
        try:
            (save / "map" / "1330").mkdir(parents=True)
            (save / "map" / "1330" / "1218.bin").write_bytes(b"x")       # a chunk of the basement
            (save / "map" / "1330" / "1300.bin").write_bytes(b"x")       # an unrelated chunk
            (save / "map_basements.bin").write_bytes(_file([], []))
            dry = savefix.apply(save, pl)
            self.assertEqual(dry["chunks_deleted"], ["map/1330/1218.bin"])
            self.assertTrue((save / "map" / "1330" / "1218.bin").exists())
            savefix.apply(save, pl, dry_run=False)
            self.assertFalse((save / "map" / "1330" / "1218.bin").exists())
            self.assertTrue((save / "map" / "1330" / "1300.bin").exists())
            d = savefix.read_basements((save / "map_basements.bin").read_bytes())
            self.assertEqual(d["placements"][0]["name"], "lot_basement_house_23")
        finally:
            shutil.rmtree(save, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
