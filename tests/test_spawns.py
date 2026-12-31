"""Spawn points (pzwe/spawns.py): the square, professions, the project with undo, the mod's Lua run with the game faked."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import editor_api as E, history, placement, spawns  # noqa: E402
from pzwe.backup import MOD_BACKUPS  # noqa: E402
from pzwe.config import GAME_DIR, ZOMBOID_ROOT  # noqa: E402

HAVE_GAME = (GAME_DIR / "media" / "binmap").is_dir()
LUA = next((f for f in (ZOMBOID_ROOT / "tools" / "lua51").glob("lua*.exe") if f.stem in ("lua", "lua5.1", "lua51")), None)
M = f"WETestSpawns{os.getpid()}"

FAKE = """
local handler
SERVER = arg[2] == "server"
function isServer() return SERVER end
Events = { OnSpawnRegionsLoaded = { Add = function(f) handler = f end } }
dofile(arg[1])
local regions = { { name = "Muldraugh, KY", points = {} } }
handler(regions); handler(regions)  -- twice: still one region
print(#regions, regions[2].name)
local keys = {}
for k in pairs(regions[2].points) do keys[#keys + 1] = k end
table.sort(keys)
for _, k in ipairs(keys) do
    local s = {}
    for _, q in ipairs(regions[2].points[k]) do s[#s + 1] = q.posX .. "," .. q.posY .. "," .. q.posZ end
    print(k, table.concat(s, " "))
end
"""


class Tables(unittest.TestCase):
    P = {"mod_id": "T", "name": "Мій \"мод\"", "spawn_points": [
        {"x": 1, "y": 2, "z": 0, "room": ""}, {"x": 3, "y": 4, "z": 1, "room": "bedroom"},
        {"x": 5, "y": 6, "z": 0, "room": "policeoffice", "professions": ["policeofficer"]}]}

    def test_make(self):
        self.assertEqual(spawns.make(1, 2, 0, ["fitnessInstructor"])["professions"], ["fitnessinstructor"])
        self.assertNotIn("professions", spawns.make(1, 2, 0, [k for k, _, _ in spawns.PROFESSIONS]))
        for bad in ((1, 2, -1), (-1, 2, 0), (1, 2, 0, ["wizard"])):
            with self.assertRaises(ValueError):
                spawns.make(*bad)

    def test_professions(self):
        t = spawns.by_profession(self.P)
        self.assertEqual(t["unemployed"], [(1, 2, 0), (3, 4, 1)])
        self.assertEqual(t["policeofficer"], [(5, 6, 0), (1, 2, 0), (3, 4, 1)])
        only = {"spawn_points": [self.P["spawn_points"][2]]}  # nobody may be left without a point
        self.assertEqual(spawns.by_profession(only)["unemployed"], [(5, 6, 0)])

    @unittest.skipUnless(LUA, "no Lua 5.1")
    def test_lua(self):
        with tempfile.TemporaryDirectory() as d:
            f, fake = spawns.write(Path(d), "T", self.P), Path(d) / "fake.lua"
            fake.write_text(FAKE, encoding="utf-8")

            def run(side):
                r = subprocess.run([str(LUA), str(fake), f, side], capture_output=True, timeout=20)
                self.assertEqual(r.returncode, 0, r.stderr)
                return r.stdout.decode("utf-8").split("\n")
            single, server = run("single"), run("server")
            self.assertTrue(Path(f).read_text(encoding="utf-8").split("local NAME")[1].split("\n")[0].isascii())  # the game loses other letters
            self.assertEqual(single[0].strip(), '2\tМій "мод"')
            self.assertIn("unemployed\t1,2,0 3,4,1", [s.strip() for s in single])
            self.assertIn("unemployed\t1,2,0 3,4,1 3,4,1", [s.strip() for s in server])  # the last one twice
            self.assertIsNone(spawns.write(Path(d), "T", {}))
            self.assertFalse(Path(f).exists())

    @unittest.skipUnless(LUA, "no Lua 5.1")
    def test_a_world_of_its_own_has_no_towns_of_kentucky(self):
        fake = """
local handler
MAP = arg[2]
function isServer() return true end
function getWorld() return { getMap = function() return MAP end } end
Events = { OnSpawnRegionsLoaded = { Add = function(f) handler = f end } }
dofile(arg[1])
local regions = {
    { name = "Muldraugh, KY", points = { unemployed = { { posX = 10600, posY = 9900, posZ = 0 } } } },
    { name = "Old", points = { unemployed = { { worldX = 1, worldY = 2, posX = 10, posY = 20, posZ = 0 } } } },
    { name = "Empty", points = {} },
}
handler(regions)
for _, r in ipairs(regions) do print(r.name) end
"""
        with tempfile.TemporaryDirectory() as d:
            p = {"mod_id": "T", "name": "Mine", "spawn_points": [{"x": 300, "y": 600, "z": 0, "room": ""}],
                 "new_map": {"cells": [1, 2, 2, 2], "alone": True}}
            f, g = spawns.write(Path(d), "T", p), Path(d) / "fake.lua"
            g.write_text(fake, encoding="utf-8")

            def names(world):
                r = subprocess.run([str(LUA), str(g), f, world], capture_output=True, timeout=20)
                self.assertEqual(r.returncode, 0, r.stderr)
                return r.stdout.decode("utf-8").split()
            self.assertEqual(names("T"), ["Old", "Mine"])  # 1 * 300 + 10, 2 * 300 + 20 lies in this world
            self.assertIn("Muldraugh,", names("T;Muldraugh"))


@unittest.skipUnless(HAVE_GAME, "the game is not installed")
class Project(unittest.TestCase):
    def setUp(self):
        self.tearDown()

    def tearDown(self):
        for d in (placement.MODS_DIR / M, history.HISTORY_DIR / M, MOD_BACKUPS / M):
            shutil.rmtree(d, ignore_errors=True)

    def test_vanilla_points_are_good(self):
        """Most of the game's own points in Muldraugh must be accepted, in a house."""
        import re
        s = (GAME_DIR / "media" / "maps" / "Muldraugh, KY" / "spawnpoints.lua").read_text(encoding="utf-8")
        pts = sorted({tuple(map(int, q)) for q in re.findall(r"posX = (\d+), posY = (\d+), posZ = (\d+)", s)})[:12]
        r = [E.spawn_check(*q) for q in pts]
        self.assertGreaterEqual(sum(q["status"] != "block" and bool(q["point"]["room"]) for q in r), 10, r)

    def test_places(self):
        self.assertEqual(E.spawn_check(29000, 29000)["status"], "block")
        self.assertEqual(E.spawn_check(10500, 9500, 3)["status"], "block")  # no house here
        self.assertEqual(E.spawn_check(10500, 9500, -1)["status"], "block")

    def test_project(self):
        E.project_new(M)
        E.spawn_add(M, 10500, 9500)
        with self.assertRaises(ValueError):
            E.spawn_add(M, 10500, 9500)  # the same square
        p = E.spawn_add(M, 10637, 10418, professions=["policeofficer"])
        self.assertTrue(p["spawn_points"][1]["room"])
        E.extra_add(M, "spawn", 10500, 9510)
        E.project_build(M)
        root = placement.MODS_DIR / M / "42"
        j = json.loads((root / "worlded-spawns.json").read_text(encoding="utf-8"))
        self.assertEqual((j["api"], j["region"]["self"]), (1, True))
        self.assertEqual([q["kind"] for q in j["spawns"]], ["start", "point", "house"])
        self.assertEqual(j["spawns"][2]["professions"], ["policeofficer"])
        lua = root / "media" / "lua" / "shared" / M / spawns.LUA_NAME
        self.assertTrue(lua.exists())
        ex = "\n".join(f.read_text(encoding="utf-8") for f in (root / "media" / "lua").rglob("*.lua") if f != lua)
        self.assertIn(f'local REGION = "{M}"', ex)  # a chosen spawn point wins over «Почати гру тут»
        E.spawn_edit(M, 1, professions=[])
        self.assertNotIn("professions", E.project_open(M)["spawn_points"][1])
        E.project_undo(M)
        self.assertEqual(E.project_open(M)["spawn_points"][1]["professions"], ["policeofficer"])
        E.spawn_remove(M, 0)
        E.spawn_remove(M, 0)
        E.project_build(M)
        self.assertFalse(lua.exists())
        self.assertNotIn("region", json.loads((root / "worlded-spawns.json").read_text(encoding="utf-8")))

    def test_game_answer(self):
        p = {"mod_id": M, "name": M, "spawn_points": [{"x": 1, "y": 2, "z": 0}]}
        self.assertTrue(spawns.test_result(p, {"spawn_regions": f"Muldraugh, KY=40|{M}=1"})["ok"])
        self.assertFalse(spawns.test_result(p, {"spawn_regions": "Muldraugh, KY=40"})["ok"])
        cyr = {**p, "name": "Моя точка"}
        self.assertTrue(spawns.test_result(cyr, {"spawn_regions": "A=2|" + "".join(
            c if ord(c) < 128 else f"&#{ord(c)};" for c in spawns.region_name(cyr)) + "=1"})["ok"])


if __name__ == "__main__":
    unittest.main()
