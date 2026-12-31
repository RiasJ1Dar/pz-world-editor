"""modcheck: conflicts between the world mods of one server."""
import os
import json
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import modcheck, placement, savefix  # noqa: E402
from pzwe.config import GAME_DIR, RUNS_DIR  # noqa: E402

HAVE_GAME = (GAME_DIR / "media" / "binmap").is_dir()
TMP = RUNS_DIR / f"_modcheck-test{os.getpid()}"


def _mod(name: str, lua: str = "", cells=(), reset: dict | None = None) -> str:
    root = TMP / name
    (root / "42").mkdir(parents=True, exist_ok=True)
    (root / "42" / "mod.info").write_text(f"name={name}\nid={name}\n", encoding="utf-8")
    if lua:
        f = root / "42" / "media" / "lua" / "shared" / name / "Basements.lua"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(lua, encoding="utf-8")
    for cx, cy in cells:
        d = root / "42" / "media" / "maps" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{cx}_{cy}.lotheader").write_bytes(b"")
    if reset:
        (root / "42" / savefix.RESET_FILE).write_text(json.dumps(reset), encoding="utf-8")
    return str(root)


@unittest.skipUnless(HAVE_GAME, "the game is not installed")
class Conflicts(unittest.TestCase):
    def setUp(self):
        shutil.rmtree(TMP, ignore_errors=True)

    def tearDown(self):
        shutil.rmtree(TMP, ignore_errors=True)

    def test_kinds(self):
        house = {"basements": [savefix.placement("lot_basement_house_23", 10644, 9750, 0)], "edits": []}
        a = _mod("A", reset=house)
        b = _mod("B", reset={"basements": [savefix.placement("lot_basement_house_23", 10646, 9752, 0)], "edits": []})
        c = _mod("C", reset={"basements": [], "edits": [{"kind": "demolished", "rect": [10640, 9745, 10, 10]}]},
                 cells=[(10644 // 256, 9750 // 256)])
        d = _mod("D", cells=[(10644 // 256, 9750 // 256)])
        r = modcheck.check([a, b, c, d])
        kinds = {(k["kind"], tuple(k["mods"])) for k in r["conflicts"]}
        self.assertIn(("basements", ("A", "B")), kinds)
        self.assertIn(("edit", ("C", "A")), kinds)
        self.assertIn(("foreign_cell", ("A", "D")), kinds)
        self.assertIn(("cell", ("C", "D")), kinds)
        self.assertEqual(len(r["conflicts"]), len(kinds))   # no repeats
        self.assertEqual(modcheck.check([a, d])["conflicts"][0]["kind"], "foreign_cell")
        self.assertEqual(modcheck.check([a])["conflicts"], [])

    def test_own_cell_is_not_foreign(self):
        a = _mod("A", reset={"basements": [savefix.placement("lot_basement_house_23", 10644, 9750, 0)], "edits": []},
                 cells=[(41, 38)])
        self.assertEqual([k["kind"] for k in modcheck.check([a])["conflicts"]], [])

    def test_a_warning_says_what_to_do(self):
        a, b = _mod("A", cells=[(x, 1) for x in range(5)]), _mod("B", cells=[(x, 1) for x in range(5)])
        text = modcheck.check([a, b])["conflicts"][0]["text"]
        self.assertIn("Світ працюватиме", text)
        self.assertIn("Поставте вище потрібну", text)

    def test_lua_of_another_mod(self):
        # a mod that is not the editor's: its Basements.lua is read for the definitions and spawn locations
        lua = ('local api = Basements.getAPIv1()\n'
               'api:addBasementDefinitions("Muldraugh, KY", {\n'
               '    lot_basement_house_23 = { width=7, height=8, stairx=0, stairy=0, stairDir="N" },\n})\n'
               'api:addSpawnLocations("Muldraugh, KY", {\n'
               '    { x=10644, y=9750, stairDir="N", choices={"lot_basement_house_23"} },\n})\n')
        fp = modcheck.footprint(_mod("L", lua=lua))
        self.assertEqual(fp["source"], "lua")
        self.assertEqual(fp["basements"], [{"name": "lot_basement_house_23", "x": 10644, "y": 9750, "z": -1, "w": 6, "h": 7}])

    def test_editor_mod_from_its_lua_matches_its_plan(self):
        # the same mod read two ways: from 42/worlded-reset.json and, with that file removed, from its Lua
        p = {"mod_id": "WETestCheck", "name": "x", "placements": [{"basement": "lot_basement_house_23", "x": 10644,
                                                                    "y": 9750, "z": 0}]}
        placement.save_project(p, TMP)
        root = TMP / "WETestCheck"
        via_plan = modcheck.footprint(root)["basements"]
        (root / "42" / savefix.RESET_FILE).unlink()
        (root / "worlded-project.json").unlink()
        self.assertEqual(modcheck.footprint(root)["basements"], via_plan)

    def test_mod_spawns_file_and_lua_agree(self):
        # an editor mod: the point from 42/worlded-spawns.json; the same mod as built before 0.5.1 (no file): from Lua
        p = {"mod_id": "WETestCheck", "name": "x", "placements": [{"basement": "lot_basement_house_23", "x": 10644,
                                                                    "y": 9750, "z": 0}]}
        placement.save_project(p, TMP)
        root = TMP / "WETestCheck"
        a = modcheck.mod_spawns(str(root))
        self.assertEqual((a["source"], a["missing"]), ("file", []))
        (root / "42" / "worlded-spawns.json").unlink()
        b = modcheck.mod_spawns(str(root))
        self.assertEqual(b["source"], "lua")
        pick = lambda r: [{k: s[k] for k in ("basement", "x", "y", "z", "room", "free")} for s in r["spawns"]]
        self.assertEqual(pick(b), pick(a))
        self.assertTrue(b["spawns"][0]["free"])

    def test_two_separate_worlds(self):
        def world(name, cell, lots=""):
            d = _mod(name, cells=[cell], reset={"basements": [], "edits": []})
            (Path(d) / "42" / "media" / "maps" / name / "map.info").write_text(f"title={name}\n{lots}", encoding="utf-8")
            return d
        a, b, c = world("A", (41, 66)), world("B", (60, 70)), world("C", (80, 90), "lots=Muldraugh, KY\n")
        self.assertEqual([(q["kind"], q["mods"]) for q in modcheck.check([a, b, c])["conflicts"]], [("worlds", ["A", "B"]), ("worlds", ["A", "C"]), ("worlds", ["B", "C"])])
        self.assertEqual(modcheck.check([c, _mod("D", cells=[(1, 1)])])["conflicts"], [])

    def test_mod_spawns_missing(self):
        lua = ('api:addSpawnLocations("Muldraugh, KY", {\n'
               '    { x=10644, y=9750, stairDir="N", choices={"no_such_basement_xyz"} },\n'
               '    { x=10700, y=9750, stairDir="N" },\n})\n')
        r = modcheck.mod_spawns(_mod("M", lua=lua))
        self.assertEqual(r["spawns"], [])
        self.assertEqual([m["reason"] for m in r["missing"]], ["unknown_basement", "no_choice"])
        self.assertEqual(modcheck.mod_spawns(_mod("E"))["source"], "none")


if __name__ == "__main__":
    unittest.main()
