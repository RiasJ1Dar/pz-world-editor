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


def _street(blocks) -> list:
    """Streets as the ground gives them: a rectangle for each block."""
    k = atlas.BLOCK
    return [("Polygon", [[(x * k, y * k), (x * k + k, y * k), (x * k + k, y * k + k), (x * k, y * k + k)]], [("highway", "secondary")]) for x, y in blocks]


class Streets(unittest.TestCase):
    def test_a_slanting_street_has_straight_borders(self):
        out = atlas.streets(_street({(x, y) for x in range(128) for y in range(128) if abs(x - y) < 4}))
        self.assertEqual(len(out), 1)
        self.assertLess(len(out[0][1][0]), 12)

    def test_a_slanting_path_stays_whole(self):
        out = atlas.streets(_street({(i, i) for i in range(10, 100)}))
        self.assertEqual(len(out), 1)
        xs = [x for x, _ in out[0][1][0]]
        self.assertEqual((min(xs), max(xs)), (20, 200))

    def test_a_yard_inside_a_street_stays_empty(self):
        out = atlas.streets(_street({(x, y) for x in range(40) for y in range(40) if not (10 <= x < 30 and 10 <= y < 30)}))
        self.assertEqual([len(f[1]) for f in out], [2])
        self.assertEqual(atlas._area(out[0][1][0]) + atlas._area(out[0][1][1]), (40 * 40 - 20 * 20) * atlas.BLOCK ** 2)

    def test_streets_of_two_cells_meet(self):
        whole = {(x, y) for x in range(256) for y in range(128) if abs(y * 3 - x) < 12}
        left = atlas.streets(_street({q for q in whole if q[0] < 128}))
        right = atlas.streets(_street({(x - 128, y) for x, y in whole if x >= 128}))
        ends = [sorted({y for f in fs for r in f[1] for x, y in r if x == e}) for fs, e in ((left, 256), (right, 0))]
        self.assertTrue(all(ends))
        self.assertLessEqual(max(abs(a - b) for a, b in zip(ends[0], ends[1])), atlas.BLOCK)

    def test_the_game_can_show_any_cell(self):
        import random
        rnd = random.Random(1)
        full = _street({(rnd.randrange(128), rnd.randrange(128)) for _ in range(7000)})
        self.assertGreater(atlas.weight(full), atlas.CORNERS)
        with tempfile.TemporaryDirectory() as d:
            atlas.write(Path(d), "worldmap.xml", {(40, 40): full})
            got = atlas.read_cell(Path(d) / "worldmap.xml.bin", 40, 40)
        self.assertTrue(got)
        self.assertLessEqual(atlas.weight(got), atlas.CORNERS)

    def test_a_house_over_the_edge_is_in_both_cells(self):
        house = ("Polygon", [[(200, 250), (300, 250), (300, 290), (200, 290)]], [("building", "Residential")])
        got = atlas.spread({(40, 40): [house], (41, 40): []}, [(40, 41)])
        self.assertEqual(got[41, 40][0][1][0][0], (-56, 250))
        self.assertEqual(got[40, 41][0][1][0][0], (200, -6))
        self.assertNotIn((41, 41), got)  # not ours
        self.assertEqual(atlas.spread(got, [(40, 41)]), got)

    def test_an_older_town_is_mended_once(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            heavy = _street({(x, y) for x in range(0, 128) for y in range(0, 128) if x % 6 == 0 and y % 6 < 4 or y % 30 == 0})
            self.assertGreater(atlas.weight(heavy), atlas.CORNERS)
            (d / "worldmap.xml").write_text(atlas.MARK, encoding="utf-8")
            (d / "worldmap.xml.bin").write_bytes(atlas.to_bytes({(40, 40): heavy}))
            self.assertTrue(atlas.mend(d))
            self.assertLessEqual(atlas.weight(atlas.read_cell(d / "worldmap.xml.bin", 40, 40)), atlas.CORNERS)
            self.assertFalse(atlas.mend(d))
            (d / "worldmap.xml").write_text("the map of another program", encoding="utf-8")
            self.assertFalse(atlas.mend(d))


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
