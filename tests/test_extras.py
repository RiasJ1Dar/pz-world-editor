"""Stashes, cars, zombie-free zones and the start point (pzwe/extras.py): project editing, «Облаштувати бункер»
and the generated Lua. Skipped without the game (bunker rooms come from its .pzby files)."""
import os
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pzwe import extras, placement  # noqa: E402
from pzwe.config import GAME_DIR, RUNS_DIR, ZOMBOID_ROOT  # noqa: E402

HAVE_GAME = (GAME_DIR / "media" / "binmap").is_dir()
LUAC = ZOMBOID_ROOT / "tools" / "lua51" / "luac.exe"


class Editing(unittest.TestCase):
    def test_add_remove(self):
        p = {"placements": []}
        extras.add(p, "stash", 100, 200, kits=["food", "nope"])
        extras.add(p, "vehicle", 110, 200, script="Base.PickUpTruck", dir="E")
        extras.add(p, "zone", 100, 200, r=15)
        extras.add(p, "spawn", 101, 201, -1)
        self.assertEqual(p["stashes"][0]["kits"], ["food"])
        self.assertTrue(extras.has_any(p))
        self.assertEqual(len(extras.summary(p)), 4)
        for kind in ("stash", "vehicle", "zone", "spawn"):
            extras.remove(p, kind, 0)
        self.assertFalse(extras.has_any(p))

    def test_refuses(self):
        p = {}
        with self.assertRaises(ValueError):
            extras.add(p, "vehicle", 1, 1, script="Base.Tank")
        with self.assertRaises(ValueError):
            extras.add(p, "vehicle", 1, 1, z=-1)
        with self.assertRaises(ValueError):
            extras.add(p, "zone", 1, 1, r=500)
        with self.assertRaises(ValueError):
            extras.add(p, "stash", 1, 1, kits=["nope"])

    @unittest.skipUnless(LUAC.exists(), "no luac")
    def test_lua_compiles(self):
        p = {}
        extras.add(p, "stash", 100, 200, -2, kits=list(extras.KITS))
        extras.add(p, "vehicle", 110, 200, script="Base.Van", dir="W")
        extras.add(p, "zone", 100, 200, r=30)
        extras.add(p, "spawn", 101, 201, -2)
        tmp = RUNS_DIR / f"_extras-test{os.getpid()}"
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            f = Path(extras.write(tmp, "T", p))
            r = subprocess.run([str(LUAC), "-p", str(f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('"Base.PetrolCan", 2, "petrol"', f.read_text(encoding="utf-8"))
            self.assertIsNone(extras.write(tmp, "T", {}))
            self.assertFalse(f.exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


@unittest.skipUnless(HAVE_GAME, "the game is not installed")
class Furnish(unittest.TestCase):
    def test_first_real_level(self):
        # cold war bunker: -1..-3 are the stairwell, the rooms are on -4; secret government bunker: the
        # elevator shaft goes to -12, the first real floor is -13
        for name, x, y, z in (("lot_basement_coldwar_bunker_01", 5997, 5414, -4),
                              ("lot_basement_government_06_secret", 8175, 12399, -13),
                              ("lot_basement_house_07_B", 10000, 10000, -1)):
            p = {"placements": [{"basement": name, "x": x, "y": y, "z": 0}]}
            r = extras.furnish(p, 0)
            with self.subTest(name):
                self.assertEqual(r["z"], z)
                self.assertNotEqual((p["spawn"]["x"], p["spawn"]["y"]), (p["stashes"][0]["x"], p["stashes"][0]["y"]))
                self.assertEqual(p["safe_zones"], [{"x": x, "y": y, "r": 20}])

    def test_spawn_point_is_free_floor(self):
        for name, x, y, z in (("lot_basement_coldwar_bunker_01", 5997, 5414, -4),
                              ("lot_basement_government_06_secret", 8175, 12399, -13),
                              ("lot_basement_house_23", 10000, 10000, -1)):   # its floor is a motel tile
            s = extras.spawn_point(name, x, y)
            with self.subTest(name):
                self.assertTrue(s["free"])
                self.assertEqual(s["z"], z)
                room = next(r for r in extras.bunker_rooms(name, x, y) if r["z"] == s["z"] and r["name"] == s["room"]
                            and any(a <= s["x"] < a + w and b <= s["y"] < b + h for a, b, w, h in r["rects"]))
                ox, oy = room["origin"]
                self.assertIn((s["x"] - ox, s["y"] - oy), extras.free_squares(name)[room["level"]])

    def test_save_project_writes_spawns(self):
        tmp = RUNS_DIR / "_extras-mods"
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            p = {"mod_id": "WETestS", "name": "S", "placements": [
                {"basement": "lot_basement_coldwar_bunker_01", "x": 5997, "y": 5414, "z": 0}]}
            r = placement.save_project(p, tmp)
            f = tmp / "WETestS" / "42" / extras.SPAWNS_FILE
            self.assertIn(str(f), r["files"])
            j = json.loads(f.read_text(encoding="utf-8"))
            self.assertEqual(j["api"], 1)
            row = j["spawns"][0]
            self.assertEqual(row["kind"], "basement")
            self.assertEqual((row["index"], row["basement"], row["z"], row["free"]),
                             (0, "lot_basement_coldwar_bunker_01", -4, True))
            self.assertEqual(row["entry"], {"x": 5997, "y": 5414, "z": 0})
            self.assertEqual(p["placements"][0]["spawn"]["x"], row["x"])   # kept in the project too
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_save_project_writes_lua(self):
        tmp = RUNS_DIR / "_extras-mods"
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            p = {"mod_id": "WETestX", "name": "X", "placements": []}
            extras.add(p, "stash", 10600, 9600, kits=["food"])
            r = placement.save_project(p, tmp)
            self.assertTrue(any(f.endswith(extras.LUA_NAME) for f in r["files"]))
            self.assertTrue((tmp / "WETestX" / "42" / "mod.info").exists())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
