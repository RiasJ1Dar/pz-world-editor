"""Houses of the game in changed cells: the game takes them from the mod and from its own map, one copy has to go."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import basecell, doubles, editor_api as E, history, house_copy, lotbin, placement  # noqa: E402
from pzwe.backup import MOD_BACKUPS  # noqa: E402

GAME = basecell.game_dir(basecell.MAP)
CELL = (31, 48)  # a few houses near Rosewood
M = f"WETestDoubles{os.getpid()}"


@unittest.skipUnless((GAME / "31_48.lotheader").exists(), "the game is not here")
class Doubles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.out = self.tmp / "media" / "maps" / "T"
        self.out.mkdir(parents=True)
        self.lua = self.tmp / "media" / "lua" / "shared" / "T" / doubles.FILE
        self._take(*CELL)

    def _take(self, x, y):
        shutil.copy2(GAME / f"{x}_{y}.lotheader", self.out)

    def test_one_cell(self):
        self.assertEqual(doubles.write("T", self.out, {}), 1)
        text = self.lua.read_text(encoding="utf-8")
        self.assertIn("{31, 48}", text)
        self.assertIn("{32, 49}", text)  # a house may reach over the edge

    def test_own_old_cells_need_nothing(self):
        doubles.write("T", self.out, {})
        for x in range(29, 34):
            for y in range(46, 51):
                if (GAME / f"{x}_{y}.lotheader").exists():
                    self._take(x, y)
        self.assertNotIn(CELL, doubles.cells(self.out, {}))

    def test_no_houses_left(self):
        doubles.write("T", self.out, {})
        f = self.out / "31_48.lotheader"
        h = lotbin.parse_header(f.read_bytes())
        h.rooms, h.buildings = [], []
        f.write_bytes(lotbin.header_bytes(h))
        self.assertEqual(doubles.write("T", self.out, {}), 0)  # taken down houses are the business of write_demolish_lua
        self.assertFalse(self.lua.exists())

    def test_a_world_of_its_own(self):
        p = {"new_map": {"cells": [34, 34, 2, 2], "alone": True}}
        self.assertEqual(doubles.cells(self.out, p), [])

    def test_a_mod_of_an_older_version(self):
        """Its cells are there, the file is not: saving the mod is enough, nothing is drawn again."""
        for d in (placement.MODS_DIR / M, history.HISTORY_DIR / M, MOD_BACKUPS / M):
            self.assertFalse(d.exists())
            self.addCleanup(shutil.rmtree, d, True)
        E.project_new(M)
        E.extra_add(M, "spawn", 10500, 9510)
        self.out = house_copy.map_dir(M)
        self.out.mkdir(parents=True, exist_ok=True)
        self._take(*CELL)
        lua = placement.MODS_DIR / M / "42" / "media" / "lua" / "shared" / M / doubles.FILE
        old = (self.out / "31_48.lotheader").read_bytes()
        base = lua.with_name("GameBasements.lua")
        base.parent.mkdir(parents=True, exist_ok=True)
        base.write_text("-- of an older version", encoding="utf-8")
        E.project_build(M)
        self.assertFalse(base.exists() and "older version" in base.read_text(encoding="utf-8"))  # written anew, or not needed
        self.assertIn("{31, 48}", lua.read_text(encoding="utf-8"))
        self.assertEqual((self.out / "31_48.lotheader").read_bytes(), old)
        (self.out / "31_48.lotheader").unlink()
        E.project_build(M)
        self.assertFalse(lua.exists())


if __name__ == "__main__":
    unittest.main()
