"""Game zones (pzwe/zones.py): polygons, parking places, 8x8 terrain, the project with undo, the generated Lua."""
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import editor_api as E, history, placement, savefix, zones  # noqa: E402
from pzwe.backup import MOD_BACKUPS  # noqa: E402
from pzwe.config import GAME_DIR, RUNS_DIR, ZOMBOID_ROOT  # noqa: E402

HAVE_GAME = (GAME_DIR / "media" / "binmap").is_dir()
LUAC = ZOMBOID_ROOT / "tools" / "lua51" / "luac.exe"
M = f"WETestZones{os.getpid()}"


def area(rects):
    return sum(r[2] * r[3] for r in rects)


class Geometry(unittest.TestCase):
    def rects(self, pts):
        return zones.rows_to_rects(zones.polygon_rows(zones.check_polygon(pts)))

    def test_cover(self):
        r = self.rects([(0, 0), (8, 0), (8, 2), (2, 2), (2, 8), (0, 8)])
        self.assertEqual(r, [[0, 0, 8, 2], [0, 2, 2, 6]])
        self.assertEqual(area(r), 28)
        self.assertEqual(area(self.rects([(0, 0), (4, 0), (0, 4)])), 6)
        self.assertEqual(self.rects([(0, 0), (1, 0), (0, 1)]), [])
        u = self.rects([(0, 0), (9, 0), (9, 6), (6, 6), (6, 3), (3, 3), (3, 6), (0, 6)])  # two arms stay apart
        self.assertEqual((area(u), len(u)), (45, 3))

    def test_direction_of_the_outline_does_not_matter(self):
        p = [(3, 1), (17, 4), (12, 19), (5, 13)]
        self.assertEqual(self.rects(p), self.rects(p[::-1]))

    def test_bad_outlines(self):
        for pts in ([(0, 0), (4, 0)],                          # two corners
                    [(0, 0), (4, 0), (8, 0)],                  # no area
                    [(0, 0), (4, 4), (4, 0), (0, 4)],          # a bow tie
                    [(0, 0), (8, 0), (4, 0), (4, 5)],          # back along itself
                    [(0, 0), (8, 0), (8, 8), (4, 0), (0, 8)],  # a corner touches a side
                    [(0, 0), (4, 0), (0, 0), (0, 4)],          # a corner twice
                    [(0, 0), (4.5, 0), (0, 4)],
                    [(i, i * i) for i in range(zones.MAX_POINTS + 1)]):
            with self.assertRaises(ValueError, msg=str(pts[:5])):
                zones.check_polygon(pts)

    def test_stalls(self):
        self.assertEqual(zones.stalls(10, 10, 12, 7, "E"), [11, 10, 10, 6])
        self.assertEqual(zones.stalls(0, 0, 4, 11, "N"), [0, 0, 3, 10])
        self.assertEqual(zones.stalls(0, 0, 12, 7), [0, 1, 12, 5])
        self.assertIsNone(zones.stalls(0, 0, 4, 2, "N"))

    def test_terrain_follows_chunks(self):
        self.assertEqual(zones.chunk_rects([[8, 8, 16, 8]]), [[8, 8, 16, 8]])
        self.assertEqual(zones.chunk_rects([[5, 8, 14, 8]]), [[8, 8, 8, 8]])      # 3 and 3 columns of 8: under a half
        self.assertEqual(zones.chunk_rects([[4, 8, 16, 8]]), [[0, 8, 24, 8]])     # exactly a half counts
        self.assertEqual(zones.chunk_rects([[9, 9, 2, 2]]), [[8, 8, 8, 8]])       # a small one takes its chunk

    def test_make(self):
        q = zones.make("ParkingStall", rect=[0, 0, 12, 7])
        self.assertEqual((q["name"], q["dir"], q["rects"], zones.places(q)), ("parkingstall", "N", [[0, 1, 12, 5]], 4))
        for bad in ({"type": "Lake", "rect": [0, 0, 9, 9]}, {"type": "ZombiesType", "rect": [0, 0, 9, 9]},
                    {"type": "ParkingStall", "rect": [0, 0, 4, 2]}, {"type": "ParkingStall", "rect": [0, 0, 9, 9], "z": 1},
                    {"type": "Forest"}, {"type": "Forest", "rect": [0, 0, 9, 9], "points": [[0, 0], [9, 0], [0, 9]]},
                    {"type": "Forest", "rect": [0, 0, zones.EDGE + 1, 9]}, {"type": "Forest", "rect": [0, 0, 0, 9]},
                    {"type": "Forest", "name": "a\nb", "rect": [0, 0, 9, 9]}, {"type": "Forest", "rect": [-1, 0, 9, 9]},
                    {"type": "ZombiesType", "name": "Police", "points": [[0, 0], [1, 0], [0, 1]]}):
            with self.assertRaises(ValueError, msg=str(bad)):
                zones.make(**bad)

    def test_an_old_world_gets_the_zones_too(self):
        """A save made before the mod drops what OnLoadMapZones has registered: the file adds it once more after that (seen on a server)."""
        z = zones.make(zones.ZOMBIES, "Police", rect=[100, 100, 40, 40])
        text = zones.lua({"game_zones": [z]})
        self.assertIn("Events.OnLoadedMapZones.Add", text)
        self.assertIn("not known(q)", text)
        self.assertIn("OnLoadedMapZones", zones.PATHS_TEMPLATE)
        p = {"mod_id": "x", "game_zones": [z]}
        pl = savefix.plan(p)
        self.assertEqual((pl.get("new_world"), pl["ids"]["zones"]), (None, ""))

    @unittest.skipUnless(LUAC.exists(), "no luac")
    def test_lua_compiles(self):
        p = {"game_zones": [zones.make("ParkingStall", "police", rect=[100, 100, 9, 5], dir="S"),
                            zones.make("ZombiesType", 'My "odd\\ name', points=[[0, 0], [8, 0], [8, 2], [2, 2], [2, 8], [0, 8]])]}
        tmp = RUNS_DIR / f"_zones-test{os.getpid()}"
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            f = Path(zones.write(tmp, "T", p))
            r = subprocess.run([str(LUAC), "-p", str(f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            s = f.read_text(encoding="utf-8")
            self.assertIn('x = 100, y = 100, z = 0, w = 9, h = 5, dir = "S", face = true', s)
            self.assertEqual(s.count('type = "ZombiesType"'), 2)
            self.assertIn('ModData.getOrCreate("WorldEdZones.T")', s)
            # the last zone is taken out: the file stays, or worlds played with the zones would keep them for ever
            self.assertEqual(zones.write(tmp, "T", {}), str(f))
            s = f.read_text(encoding="utf-8")
            self.assertNotIn("ZombiesType", s)
            self.assertIn("removeZone", s)
            r = subprocess.run([str(LUAC), "-p", str(f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIsNone(zones.write(tmp, "Never", {}))  # never had any: no file
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


@unittest.skipUnless(HAVE_GAME, "the game is not installed")
class Animals(unittest.TestCase):
    def test_a_path_gets_places_to_eat_and_sleep(self):
        path = zones.make("AnimalPath", "deer", points=[[100, 100], [160, 100], [170, 170], [90, 150]])
        got = zones.animal_lines({"game_zones": [path]})
        self.assertEqual([(a, k) for _, a, k in got], [("Follow", "deer"), ("Eat", ""), ("Sleep", "")])
        self.assertEqual(got[0][0][0], got[0][0][-1])  # closed: they walk round
        for line, _, _ in got[1:]:
            self.assertIn(line[0], path["points"])  # a branch starts on the path: that is how the game joins them

    def test_a_drawn_place_joins_the_near_path(self):
        path = zones.make("AnimalPath", "rabbit", rect=[100, 100, 60, 60])
        near, far = zones.make("AnimalEat", rect=[165, 120, 6, 6]), zones.make("AnimalEat", rect=[11000, 9000, 6, 6])
        eat = [v for v, a, _ in zones.animal_lines({"game_zones": [path, near, far]}) if a == "Eat"]
        self.assertEqual(eat, [[[160, 123], [168, 123]]])
        there = {"game_zones": [zones.make("AnimalPath", "rabbit", rect=[10990, 8940, 60, 40])]}
        self.assertFalse([w for w in zones.check(far, there)["warnings"] if "стежки" in w])
        self.assertTrue(zones.check(far, {"game_zones": [path]})["warnings"])

    def test_wrong(self):
        for bad in ({"type": "Ranch", "rect": [0, 0, 9, 9]}, {"type": "Ranch", "name": "cow", "rect": [0, 0, 9, 9], "z": 1}):
            with self.assertRaises(ValueError):
                zones.make(**bad)

    def test_names_and_lua(self):
        n = zones.names()
        for lst, t in ((zones.RANCH_NAMES, "Ranch"), (zones.PATH_NAMES, "AnimalPath")):
            self.assertEqual(set(lst) ^ set(n[t]), set())
        p = {"game_zones": [zones.make("AnimalPath", "deer", rect=[100, 100, 60, 60]), zones.make("Ranch", "cow", rect=[300, 300, 20, 20])]}
        text = zones.lua(p)
        self.assertIn('type = "Ranch", x = 300', text)
        self.assertNotIn('type = "AnimalPath"', text)  # not a zone type of the game
        self.assertIn('registerGeometryZone("", "Animal"', text)
        if LUAC.is_file():
            r = subprocess.run([str(LUAC), "-p", "-"], input=text.encode(), capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr)


class Project(unittest.TestCase):
    def setUp(self):
        self.tearDown()

    def tearDown(self):
        for d in (placement.MODS_DIR / M, history.HISTORY_DIR / M, MOD_BACKUPS / M):
            shutil.rmtree(d, ignore_errors=True)

    def test_names_of_the_game(self):
        n = zones.names()
        self.assertTrue({"parkingstall", "police", "trafficjamn"} <= set(n["ParkingStall"]))
        self.assertNotIn("middleClass", n["ParkingStall"])  # the game never finds a name with capitals
        self.assertTrue({"Police", "Army", "Farm"} <= set(n["ZombiesType"]))
        for lst, t in ((zones.CARS_NAMES, "ParkingStall"), (zones.ZOMBIE_NAMES, "ZombiesType")):
            self.assertEqual(set(lst) - set(n[t]), set())   # every translated name exists

    def test_add_edit_undo_build(self):
        E.project_new(M)
        E.zone_add(M, "ZombiesType", "Police", rect=[10560, 9700, 40, 30])
        with self.assertRaises(ValueError):  # the same layer
            E.zone_add(M, "ZombiesType", "Army", rect=[10590, 9720, 40, 30])
        p = E.zone_add(M, "Forest", rect=[10560, 9700, 40, 30])  # another layer may overlap
        self.assertEqual(p["game_zones"][1]["rects"][0][0] % 8, 0)
        p = E.zone_edit(M, 0, name="Army")
        self.assertEqual((p["game_zones"][0]["name"], p["game_zones"][0]["rect"]), ("Army", [10560, 9700, 40, 30]))
        p = E.zone_edit(M, 0, points=[[10560, 9700], [10600, 9700], [10560, 9740]])
        self.assertNotIn("rect", p["game_zones"][0])
        r = E.project_build(M)
        f = Path(r["mod"]) / "42" / "media" / "lua" / "server" / M / zones.LUA_NAME
        self.assertIn(str(f), r["files"])
        self.assertIn('name = "Army"', f.read_text(encoding="utf-8"))
        self.assertEqual([q["placements"] for q in E.projects_list() if q["mod_id"] == M], [2])
        self.assertEqual(E.project_history(M)["undo"], "Зміна зони")
        E.project_undo(M)
        self.assertEqual(E.project_undo(M)["game_zones"][0]["name"], "Police")
        self.assertEqual(len(E.project_undo(M)["game_zones"]), 1)
        self.assertEqual(len(E.project_redo(M)["game_zones"]), 2)
        E.zone_remove(M, 1)
        self.assertNotIn("game_zones", E.zone_remove(M, 0))
        with self.assertRaises(ValueError):
            E.zone_remove(M, 0)
        E.project_build(M)  # nothing is left in the project, and the mod still tells the played worlds so
        self.assertNotIn("Army", f.read_text(encoding="utf-8"))

    def test_game_check_button(self):
        """«Перевірити в грі» with zones only (the game itself is replaced by its answer)."""
        import time
        from unittest import mock
        E.project_new(M)
        E.zone_add(M, "ZombiesType", "Police", rect=[10560, 9700, 40, 30])
        E.zone_add(M, "Forest", rect=[10640, 9700, 16, 16])
        vals = {"zones 10580,9715,0": "Region=Muldraugh ZombiesType=Police", "zones 10648,9708,0": "Region=Muldraugh Nav="}
        with mock.patch("pzwe.preview.game_preview", return_value={"exit_code": 0, "result": {"values": vals}}) as g:
            tid = E.test_start(M)["id"]
            for _ in range(100):
                s = E.test_status(tid)
                if s["state"] != "running":
                    break
                time.sleep(0.05)
        self.assertEqual(g.call_args.args[:3], (10580, 9715, 0))
        self.assertEqual((s["state"], s["ok"]), ("done", False), s)
        self.assertEqual(s["extras"]["lines"], ["Зона 1 (Тип зомбі) є в грі.", "Зони 2 (Ліс) у грі не видно."])

    def test_place(self):
        from pzwe import worldmap  # noqa: F401  (loads with the map)
        house = E.zone_check("ParkingStall", rect=[10640, 9740, 20, 20])
        self.assertEqual(house["status"], "block")           # over a house of Muldraugh
        out = E.zone_check("Forest", rect=[29000, 29000, 16, 16])
        self.assertIn("поза картою", " ".join(out["problems"]))
        x, y, w, h = next(g for g in zones.game_parking() if g[2] >= 15 and g[3] == 5)
        mine = E.zone_check("ParkingStall", rect=[x, y, w, h])
        self.assertTrue(any("стоянка гри" in t for t in mine["warnings"]), mine)
        self.assertTrue(E.zone_check("ZombiesType", "NoSuch", rect=[10560, 9700, 8, 8])["warnings"])


if __name__ == "__main__":
    unittest.main()
