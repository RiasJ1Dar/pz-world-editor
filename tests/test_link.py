"""The road and the power line from a new map to the game's world, and cells added under lines."""
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import basecell, link, lotbin, newmap, placement, power, roads  # noqa: E402
from pzwe import editor_api as E  # noqa: E402
from pzwe.backup import MOD_BACKUPS  # noqa: E402
from pzwe.config import GAME_MAPS  # noqa: E402

M, C = f"WETestLinkUnit{os.getpid()}", 256


def tiles(d, x, y, _kept={}):  # noqa: B006
    c = (str(d), x // C, y // C)
    if c not in _kept:
        _kept[c] = lotbin.load(d, *c[1:])
    _, pk = _kept[c]
    i, j = x % C, y % C
    return {k // 64 + pk.min_level: v[1] for k, v in pk.chunks[i // 8 * 32 + j // 8].items() if k % 64 == i % 8 * 8 + j % 8}


class PowerLine(unittest.TestCase):
    def test_like_the_game(self):
        d = GAME_MAPS / basecell.MAP
        for pts in ([[12756, 7910], [13062, 7910]], [[9486, 8844], [9486, 9000]]):
            for (x, y, z), ts in power.squares(pts, 2000).items():
                if pts[0][1] > 8000 and y > 8990:
                    continue  # the second tower is not there in the game
                self.assertEqual([t for t in tiles(d, x, y).get(z, []) if t.startswith(power.SHEET)], ts, (x, y, z))

    def test_towers(self):
        self.assertEqual(len(power.towers([[0, 0], [900, 0], [900, 600]], 300)), 6)
        with self.assertRaises(ValueError):
            roads.make({"kind": "power", "points": [[1000, 1000], [1100, 1050]]})
        self.assertGreater(len(link.towers()), 80)


class Beside(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = {}
        newmap.make(cls.p, base="town", size=512)
        cls.r = link.lay(cls.p)

    def test_road_goes_from_street_to_road(self):
        way = [q for q in self.p["lines"] if q.get("group") == link.GROUP and q["kind"] == "road"]
        a, b = way[0]["points"][0], way[-1]["points"][-1]
        x, y, w, h = self.p["new_map"]["cells"]
        self.assertTrue(x * C <= a[0] < (x + w) * C and y * C <= a[1] < (y + h) * C)
        self.assertIn((b[0] // C, b[1] // C), newmap._game_cells())
        self.assertEqual(roads.game_at(*b), 1)  # on the road, not beside it
        for q, r in zip(way, way[1:]):
            self.assertEqual(q["points"][-1], r["points"][0])
        self.assertGreater(self.r["wires"], 1)

    def test_no_hole_under_the_road(self):
        world = basecell.world(self.p)
        self.assertTrue(self.p["new_map"]["road"])
        for c in roads.touched(self.p):
            self.assertTrue(basecell.has(world, *c), c)

    def test_houses_are_passed_by(self):
        for q in self.p["lines"]:
            if q.get("group") == link.GROUP and q["kind"] == "road":
                self.assertFalse(any(roads.game_at(*s) & 4 for s in roads.strip(q["points"], q["width"]) if s[1] // C < self.p["new_map"]["cells"][1]))

    def test_again_and_away(self):
        n = len(self.p["lines"])
        link.lay(self.p)
        self.assertEqual(len(self.p["lines"]), n)
        q = {**self.p, "lines": list(self.p["lines"]), "new_map": dict(self.p["new_map"])}
        link.drop(q)
        self.assertNotIn("road", q["new_map"])
        self.assertFalse([v for v in q["lines"] if v.get("group") == link.GROUP])

    def test_highway_of_a_city(self):
        q = {**self.p, "lines": list(self.p["lines"]), "new_map": dict(self.p["new_map"])}
        r = link.lay(q, sort="city")
        way = [v for v in q["lines"] if v.get("group") == link.GROUP and v["kind"] == "road" and v["surface"] == "asphalt"]
        self.assertEqual((r["sort"], {v["width"] for v in way}, {v["center"] for v in way}), ("city", {14}, {"double"}))
        x, y = way[-1]["points"][-1]
        self.assertTrue(link._Land(q).at((x // C, y // C))["primary"])
        near = {s for v in way for s in roads.strip(v["points"], v["width"])}
        self.assertFalse([s for s in near if roads.game_at(*s) & 4])
        self.assertTrue(any(m[3].endswith("_20") for m in roads.plan(q)["marks"]))

    def test_alone_has_none(self):
        with self.assertRaises(ValueError):
            link.lay({"new_map": {**self.p["new_map"], "alone": True}})


class Files(unittest.TestCase):
    def setUp(self):
        other = mock.patch.object(newmap, "_own_maps", return_value=[])  # the other maps in the folder are in nobody's way here
        other.start()
        self.addCleanup(other.stop)

    def tearDown(self):
        shutil.rmtree(placement.MODS_DIR / M, ignore_errors=True)
        shutil.rmtree(MOD_BACKUPS / M, ignore_errors=True)

    def test_by_itself_and_by_hand(self):
        E.project_new(M, "Test")
        r = E.map_new(M, size=256, base="town")
        self.assertGreater(r["result"]["changed"]["link"]["road"], 0)
        p = placement.open_project(M)
        d = placement.MODS_DIR / M / "42" / "media" / "maps" / p["map"] if "map" in p else None
        out = next(iter((placement.MODS_DIR / M).rglob("*.lotpack"))).parent
        self.assertTrue(d is None or out.exists())
        for x, y in p["new_map"]["road"]:
            self.assertTrue((out / f"{x}_{y}.lotheader").exists())
        for q in p["lines"]:
            if q.get("group") == link.GROUP:
                for x, y in q["points"]:
                    x -= 2 * (q["kind"] == "power")
                    y -= 3 * (q["kind"] == "power")
                    self.assertTrue(tiles(out, x, y).get(0), (x, y))  # ground everywhere, past the edge of the game's map too
        i = next(i for i, q in enumerate(p["lines"]) if q.get("group") == link.GROUP)
        E.line_remove(M, i, True)
        p = placement.open_project(M)
        self.assertNotIn("road", p["new_map"])
        x, y, w, h = p["new_map"]["cells"]  # a road into the empty east brings its ground with it
        r = E.line_check(M, [{"kind": "road", "points": [[(x + w) * C - 20, y * C + 100], [(x + w) * C + 100, y * C + 100]]}])
        self.assertEqual(r["status"], "warn")
        E.line_add(M, r["lines"])
        self.assertIn([x + w, y], placement.open_project(M)["new_map"]["road"])


if __name__ == "__main__":
    unittest.main()
