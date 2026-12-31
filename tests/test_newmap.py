"""A map made from nothing: place, generator, cells, files of the map folder, undo."""
import os
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import basecell, cellrules, ground, history, house_copy, lotbin, newmap, placement, roads, spawns  # noqa: E402
from pzwe import editor_api as E  # noqa: E402
from pzwe.backup import MOD_BACKUPS  # noqa: E402
from pzwe.config import GAME_DIR  # noqa: E402

M = f"WETestNewMapUnit{os.getpid()}"
FOREST, WATER = ground.KINDS["forest"][0], ground.KINDS["water"][0]


class Generator(unittest.TestCase):
    def test_same_numbers_same_map(self):
        a, b, c = ({} for _ in range(3))
        newmap.make(a, seed=7)
        newmap.make(b, seed=7)
        newmap.make(c, seed=8)
        self.assertEqual(a, b)
        self.assertNotEqual(a["ground"], c["ground"])

    def test_more_forest(self):
        n = [sum(r.count(FOREST) for r in newmap.terrain(newmap.options(forest=f))) for f in (0, 20, 60, 100)]
        self.assertEqual(n[0], 0)
        self.assertEqual(n, sorted(n))
        self.assertGreater(n[3], 30000)

    def test_river_and_step(self):
        m = newmap.options(river=True, size=512)
        rows = newmap.terrain(m)
        self.assertTrue(all(8 <= r.count(WATER) <= 11 for r in rows))
        self.assertEqual([len(newmap.terrain(m, 2)), len(newmap.terrain(m, 2)[0])], [256, 256])
        self.assertEqual(bytes(rows[10][::2]), bytes(newmap.terrain(m, 2)[5]))

    def test_streets_lie_above_the_wood(self):
        p = {}
        newmap.make(p, base="town", forest=100, river=True, size=512)
        cells = {tuple(map(int, k.split(","))): ground.unpack(v) for k, v in p["ground"]["cells"].items()}
        C = 256
        left = {cells[x // C, y // C][y % C * C + x % C] for x, y in roads.plan({"lines": p["lines"]})["road"] if (x // C, y // C) in cells}
        self.assertEqual(left, {0, WATER})  # the river stays under its bridges

    def test_refused(self):
        for bad in ({"size": 300}, {"size": 20736}, {"base": "x"}, {"look": "x"}, {"forest": 101}, {"zombies": -1}, {"at": [41, 40]}, {"at": [-1, 0]}):
            with self.assertRaises(ValueError, msg=str(bad)):
                newmap.options(**bad)
        p = {}
        newmap.make(p)
        with self.assertRaises(ValueError):
            newmap.make(p)

    def test_place_is_free(self):
        for n in (1, 4, 8):
            self.assertTrue(newmap.free(*newmap.suggest(n), n, n, 1))

    def test_town(self):
        p = {}
        r = newmap.make(p, base="town", river=True)
        self.assertGreater(r["streets"], 4)
        self.assertEqual(house_copy.drawn(p).keys(), newmap.own_cells(p))

    def test_blank(self):
        p = {}
        newmap.make(p, base="blank")
        self.assertNotIn("ground", p)
        self.assertNotIn("density", p["new_map"])  # crowd.py counts it from the houses

    def test_alone_needs_no_game_cells(self):
        p = {"mod_id": "T", "demolished": [{"cell": [41, 40], "bbox": [10500, 10250, 5, 5]}]}
        with self.assertRaises(ValueError):
            newmap.make(p, alone=True)


class World(unittest.TestCase):
    def test_names(self):
        p = {}
        newmap.make(p, zombies=120)
        x, y = p["new_map"]["cells"][:2]
        w = basecell.world(p)
        self.assertTrue(basecell.has(w, x, y) and basecell.has(w, 41, 40))
        self.assertFalse(basecell.has(basecell.MAP, x, y))
        self.assertEqual(set(cellrules.game_density(x, y, w)), {0})
        newmap.change(p, alone=True)
        self.assertFalse(basecell.has(basecell.world(p), 41, 40))
        self.assertEqual(basecell.world({}), basecell.MAP)


@unittest.skipUnless((GAME_DIR / "media" / "binmap").is_dir(), "the game is not installed")
class Build(unittest.TestCase):
    def setUp(self):
        self.tearDown()

    def tearDown(self):
        for d in (placement.MODS_DIR / M, history.HISTORY_DIR / M, MOD_BACKUPS / M):
            shutil.rmtree(d, ignore_errors=True)

    def test_folder_and_undo(self):
        E.project_new(M, "Мій світ")
        r = E.map_new(M, base="town", river=True, alone=True)
        out, p = house_copy.map_dir(M), placement.open_project(M)
        x, y = r["result"]["changed"]["cells"][:2]
        for n in (f"{x}_{y}.lotheader", f"world_{x}_{y}.lotpack", f"chunkdata_{x}_{y}.bin", f"maps/biomemap_{x}_{y}.png", "map.info",
                  "objects.lua", "spawnpoints.lua", "thumb.png", "worldmap.xml", "worldmap.xml.bin", "worldmap-forest.xml"):
            self.assertTrue((out / n).exists(), n)
        self.assertTrue(newmap.alone(out))
        self.assertEqual(newmap.world_of([placement.MODS_DIR / M]), M)
        _, pk = lotbin.load(out, x, y)
        low = -pk.min_level * 64
        floor = [ch.get(i) for ch in pk.chunks for i in range(low, low + 64)]
        self.assertTrue(all(v and v[1] for v in floor))
        self.assertTrue(any(t.startswith("street_trafficlines") for v in floor for t in v[1]))
        self.assertTrue(lotbin.is_shell(out, x + 1, y + 1))  # zombies count up to the edge of the map
        self.assertEqual(spawns.check(p["spawn_points"][0], {**p, "spawn_points": []})["status"], "ok")
        self.assertEqual(E.density_cells(f"{x}_{y}", M)["cells"][f"{x}_{y}"]["game"].count("00") > 900, True)
        E.ground_paint(M, [{"what": "sand", "shape": "area", "rect": [x * 256 + 2, y * 256 + 2, 4, 4]}])
        E.project_build(M)
        self.assertTrue((placement.MODS_DIR / M / "42" / "worlded-spawns.json").exists())
        v = E.map_view(M, 500, area=[x * 256 + 10, y * 256 + 10, 50, 50])  # one place of the map, not over the picture of all of it
        self.assertEqual((v["cells"], v["part"], Path(v["file"]).name), (1, True, "view-part.jpg"))
        self.assertTrue(450 < v["size"][0] <= 520 and v["size"][1] < 330, v["size"])  # no empty sky
        with self.assertRaises(ValueError):
            E.map_view(M, 500, area=[0, 0, 9, 9])
        E.map_change(M, alone=False)
        self.assertFalse(newmap.alone(out))
        self.assertFalse((out / "spawnpoints.lua").exists())
        E.project_undo(M)
        self.assertTrue(newmap.alone(out) and (out / "spawnpoints.lua").exists())
        E.project_undo(M)
        E.project_undo(M)
        self.assertEqual([f.name for f in out.iterdir() if f.is_file()], [])


if __name__ == "__main__":
    unittest.main()
