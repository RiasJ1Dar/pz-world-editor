"""The in-game map (atlas.py)."""
import os
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pzwe import atlas, editor_api as E, history, house_copy, placement  # noqa: E402

GAME = atlas.GAME_MAPS / "Muldraugh, KY"
MOD = f"WETestAtlas{os.getpid()}"
X, Y = 10637, 10417  # the police station of Muldraugh


class Format(unittest.TestCase):
    def test_round_trip(self):
        src = GAME / "worldmap.xml.bin"
        maps = {c: atlas.read_cell(src, *c) for c in atlas.cells(src)}
        self.assertGreater(len(maps), 1000)
        with tempfile.TemporaryDirectory() as d:
            atlas.write(Path(d), "worldmap.xml", maps)
            again = Path(d) / "worldmap.xml.bin"
            self.assertEqual({c: atlas.read_cell(again, *c) for c in atlas.cells(again)}, maps)
            xml = ET.parse(Path(d) / "worldmap.xml").getroot()
            self.assertEqual((xml.get("cellSize"), len(xml)), ("256", len(maps)))

    def test_outline(self):
        self.assertEqual(atlas.outline({(0, 0), (1, 0)}), [[(0, 0), (2, 0), (2, 1), (0, 1)]])
        ring = {(x, y) for x in range(3) for y in range(3)} - {(1, 1)}
        self.assertEqual(sorted(len(r) for r in atlas.outline(ring)), [4, 4])  # the border and the hole
        self.assertEqual(len(atlas.outline({(0, 0), (1, 1)})), 2)  # touching at a corner


class House(unittest.TestCase):
    def tearDown(self):
        shutil.rmtree(placement.MODS_DIR / MOD, ignore_errors=True)
        shutil.rmtree(history.HISTORY_DIR / MOD, ignore_errors=True)

    def test_moved_house(self):
        self.tearDown()
        E.project_new(MOD)
        E.house_move(MOD, X, Y, 10540, 10360)
        f = house_copy.map_dir(MOD) / "worldmap.xml.bin"
        old, new = atlas.read_cell(GAME / "worldmap.xml.bin", 41, 40), atlas.read_cell(f, 41, 40)
        added = new[len(old):]
        self.assertEqual(new[:len(old)], old)
        self.assertTrue(added and all(("building" in dict(q)) for _, _, q in added))
        xs = [x for _, rs, _ in added for r in rs for x, _ in r]
        self.assertLessEqual(abs(min(xs) + 41 * 256 - 10540), 2)
        E.house_move_remove(MOD, 0)
        self.assertFalse(f.exists())
        # a demolished house loses its outline
        b = placement.building_at(X, Y)
        gone = {"moved": [], "demolished": [{"cell": b["cell"], "bbox": b["bbox"]}]}
        f.parent.mkdir(parents=True, exist_ok=True)
        (f.parent / "41_40.lotheader").write_bytes(b"")
        self.assertEqual(atlas.update(f.parent, gone), 1)
        self.assertEqual(len(old) - len(atlas.read_cell(f, 41, 40)), len(added))


if __name__ == "__main__":
    unittest.main()
