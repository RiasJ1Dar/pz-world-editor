"""Zombie density and room names of the map (cellrules.py)."""
import os
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pzwe import cellrules as R, editor_api as E, history, house_copy, lotbin, lotsrc, placement  # noqa: E402

CX, CY = 41, 38  # Muldraugh
MOD = f"WETestCellRules{os.getpid()}"
X0, Y0 = CX * 256, CY * 256


def house():
    """A building of the cell with a bedroom, and a square in it."""
    h = lotbin.parse_header((R.GAME_MAPS / R.MAP / f"{CX}_{CY}.lotheader").read_bytes())
    for rooms in h.buildings:
        names = [h.rooms[i].name for i in rooms]
        r = next((h.rooms[i] for i in rooms if h.rooms[i].name == "kitchen"), None)
        if "bedroom" in names and r:
            return X0 + r.rects[0][0], Y0 + r.rects[0][1], names
    raise AssertionError("no house")


class Density(unittest.TestCase):
    def test_mean_of_a_block(self):
        old = R.game_density(CX, CY)
        full = {"density": {"areas": [R.density_area(64, [X0, Y0, 8, 8]), R.density_area(192, [X0, Y0, 4, 8])]}}
        self.assertEqual(R.density(full, CX, CY)[0], 128)  # the later area wins on its half
        row = {"density": {"areas": [R.density_area(200, [X0 + 8, Y0, 1, 8])]}}
        now = R.density(row, CX, CY)
        self.assertEqual(now[32], (200 * 8 + old[32] * 56 + 32) // 64)
        self.assertEqual([i for i in range(1024) if now[i] != old[i]], [32])

    def test_paint(self):
        p = {}
        self.assertEqual(R.paint(p, [[CX * 32, CY * 32, 9], [CX * 32 + 1, CY * 32, 255]]), [[CX, CY]])
        self.assertEqual(list(R.density(p, CX, CY)[i] for i in (0, 32)), [9, 255])
        R.paint(p, [[CX * 32, CY * 32, None], [CX * 32 + 1, CY * 32, None]])
        self.assertEqual(p, {})

    def test_refusals(self):
        for v in (-1, 256):
            with self.assertRaises(ValueError):
                R.density_area(v, [X0, Y0, 8, 8])
        for bad in ({}, {"rect": [X0, Y0, 0, 5]}, {"rect": [29000, 100, 8, 8]}):
            with self.assertRaises(ValueError):
                R.density_area(5, **bad)
        with self.assertRaises(ValueError):
            R.room_rule("invented_loot_zone", rect=[X0, Y0, 8, 8])
        with self.assertRaises(ValueError):
            R.room_rule("bedroom", rect=[X0, Y0, 8, 8], mode="centre")


class Rooms(unittest.TestCase):
    def test_modes(self):
        h = lotsrc.Header(1, 0, 1, [], [lotsrc.Room("hall", 0, [(10, 10, 8, 8)], []), lotsrc.Room("hall", 1, [(10, 10, 8, 8)], [])],
                          [[0, 1]], "")
        a = R.room_rule("warehouse", rect=[X0 + 10, Y0 + 10, 1, 1])
        self.assertEqual(R.hits(h, CX, CY, a), [0, 1])
        self.assertEqual(R.hits(h, CX, CY, {**a, "level": 0}), [0])
        self.assertEqual(R.hits(h, CX, CY, {**a, "mode": "contained"}), [])
        self.assertEqual(R.hits(h, CX, CY, {**a, "from": "kitchen"}), [])
        self.assertEqual(R.hits(h, CX, CY, R.room_rule("warehouse", rect=[X0 + 10, Y0 + 10, 8, 8], mode="contained")), [0, 1])


class Project(unittest.TestCase):
    def setUp(self):
        self.tearDown()
        E.project_new(MOD)

    def tearDown(self):
        shutil.rmtree(placement.MODS_DIR / MOD, ignore_errors=True)
        shutil.rmtree(history.HISTORY_DIR / MOD, ignore_errors=True)

    def test_into_the_map_and_back(self):
        f = house_copy.map_dir(MOD) / f"{CX}_{CY}.lotheader"
        x, y, names = house()
        E.density_add(MOD, 40, rect=[X0, Y0, 16, 16])
        self.assertEqual(f.read_bytes()[-1024], 40)
        # the game takes the density only for old 300x300 cells the mod has whole
        have = {tuple(map(int, g.stem.split("_"))) for g in f.parent.glob("*.lotheader")}
        self.assertIn((X0 // 300, Y0 // 300), lotbin.old_cells_of(have))
        self.assertEqual(lotbin.complete(have), have)
        self.assertTrue(all(lotbin.is_shell(f.parent, *c) for c in have))
        self.assertEqual(lotbin.load(f.parent, CX, CY)[1].chunks, lotbin.load(R.GAME_MAPS / R.MAP, CX, CY)[1].chunks)
        r = E.room_rename(MOD, {"bedroom": "medical"}, at=[x, y])
        self.assertEqual(r["result"]["rooms_renamed"], names.count("bedroom"))
        self.assertEqual(f.read_bytes()[-1024], 40)
        now = placement.building_at(x, y, mod_id=MOD)["rooms"]
        self.assertNotIn("bedroom", now)
        rooms = {q["id"]: q for q in E.building_rooms(x, y, MOD)["rooms"]}  # the old names, with what they became
        self.assertEqual((rooms["bedroom"]["to"], rooms["kitchen"]["to"]), ("medical", None))
        # the same house again: the earlier renaming is replaced
        p = E.room_rename(MOD, {"kitchen": "bar"}, at=[x, y])["project"]
        self.assertEqual([(q["from"], q["to"]) for q in p["room_names"]], [("kitchen", "bar")])
        E.project_undo(MOD)
        self.assertNotIn("bedroom", placement.building_at(x, y, mod_id=MOD)["rooms"])
        E.room_rename(MOD, {}, at=[x, y])
        E.density_remove(MOD, 0)
        self.assertEqual(list(f.parent.glob("*.lotheader")), [])  # nothing left to change in the cell
        self.assertNotIn("density", E.project_open(MOD))


if __name__ == "__main__":
    unittest.main()
