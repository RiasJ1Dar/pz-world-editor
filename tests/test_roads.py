import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pzwe import ground, house_copy, i18n_en, lotbin, roads, zones  # noqa: E402
from pzwe.config import GAME_MAPS  # noqa: E402

M = GAME_MAPS / "Muldraugh, KY"
PRE = {k: line for k, _, _, line in roads.PRESETS}
X, Y = 10242, 9796  # a wood without houses in cell 40_38


def line(preset, *pts, **f):
    return roads.make({**PRE[preset], "points": [[X + a, Y + b] for a, b in pts], **f})


def fence(style, *pts, **f):
    return roads.make({"kind": "fence", "style": style, "points": [list(q) for q in pts], **f})


def sides(q):
    out = roads._new()
    roads._fence(out, q)
    return {s[:2]: {k: v[0].rpartition("_")[2] for k, v in d.items() if v} for s, d in out["fence"].items()}


class Shapes(unittest.TestCase):
    def test_strip_is_as_wide_as_asked(self):
        for w in (1, 2, 5, 8):
            s = roads.strip([[100, 100], [120, 100]], w)
            self.assertEqual(len(s), 21 * w)
            self.assertEqual(min(y for _, y in s), 100 - w // 2)
        turned = roads.strip([[100, 100], [120, 100], [120, 120]], 4)
        self.assertIn((121, 98), turned)  # the outer corner is full
        self.assertEqual(roads.strip([[120, 120], [120, 100], [100, 100]], 4), turned)

    def test_curve_goes_through_its_points(self):
        s = roads.strip([[100, 100], [130, 110], [140, 140]], 3, True)
        self.assertTrue({(100, 100), (130, 110), (140, 140)} <= s)

    def test_bad_lines_are_refused(self):
        for q in ({"kind": "moat"}, {"kind": "road", "points": [[1, 1]]}, {"kind": "rail", "points": [[10, 10], [20, 20]]},
                  {"kind": "road", "points": [[10, 10], [20, 10]], "width": 99}, {"kind": "road", "points": [[10, 10], [20, 10]], "surface": "cheese"},
                  {"kind": "parking", "points": [[10, 10], [11, 11]]}, {"kind": "road", "points": [[10, 10], [30, 10]], "level": 1, "access": "ramps"},
                  {"kind": "fence", "style": "wire", "points": [[10, 10], [20, 10]], "gates": [{"at": 1, "kind": "single"}]}):
            with self.assertRaises(ValueError, msg=q):
                roads.make(q)

    def test_presets_and_templates_are_good_lines(self):
        for k, q in PRE.items():
            pts = [[0, 0], [8, 0]] if k == "zebra" else [[0, 0], [90, 0]] if k != "parking" else [[0, 0], [20, 10]]
            line(k, *pts)
        for w in roads.TEMPLATES:
            for turn in range(4):
                for q in roads.template(w, 5000, 5000, turn=turn)["lines"]:
                    roads.make(q)


class Fences(unittest.TestCase):
    def test_yard(self):
        s = sides(fence("picket", (100, 100), (103, 100), (103, 102), (100, 102), (100, 100)))
        self.assertEqual(s[100, 100], {"N": "6"})  # corner
        self.assertEqual((s[101, 100], s[100, 101], s[100, 102], s[103, 100]), ({"N": "5"}, {"W": "4"}, {"N": "5"}, {"W": "4"}))
        self.assertEqual(s[103, 102], {"post": "7"})  # the far corner has only a post

    def test_direction_of_drawing_does_not_matter(self):
        for k in roads.FENCES:
            self.assertEqual(sides(fence(k, (10, 10), (17, 10), (17, 15))), sides(fence(k, (17, 15), (17, 10), (10, 10))), k)

    def test_gates(self):
        s = sides(fence("chain_high", (10, 10), (20, 10), gates=[{"at": 3, "kind": "wide"}]))
        self.assertEqual([s[x, 10]["N"] for x in range(13, 17)], ["66", "67", "74", "75"])
        back = sides(fence("chain_high", (20, 10), (10, 10), gates=[{"at": 3, "kind": "wide"}]))
        self.assertEqual([back[x, 10]["N"] for x in range(13, 17)], ["66", "67", "74", "75"])
        q = fence("picket", (20, 10), (10, 10), gates=[{"at": 2, "kind": "single"}])
        side, x, y = roads.pieces(q)[2]
        self.assertEqual(sides(q)[x, y][side], "9")
        with self.assertRaises(ValueError):
            fence("picket", (10, 10), (20, 10), gates=[{"at": 2, "kind": "single"}, {"at": 2, "kind": "single"}])


@unittest.skipUnless((M / "40_38.lotheader").exists(), "no game")
class Cell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lines = [line("street", (0, 20), (100, 20)), line("lane", (30, 20), (30, 100)), line("rail", (60, 0), (60, 100)),
                     line("flyover", (38, 70), (55, 70)), line("parking", (36, 40), (53, 49)), line("flyover", (10, 85), (25, 85), level=-1, piers=0)]
        cls.p = {"mod_id": "x", "map": "Muldraugh, KY", "lines": cls.lines}
        cls.h, cls.pk = cls.build(cls.p)

    @staticmethod
    def build(p):
        h, pk = lotbin.load(M, 40, 38)
        land = roads.merged(p)
        ground.apply(h, pk, land, 40, 38, p["map"])
        roads.apply(h, pk, p, 40, 38, p["map"])
        return h, pk

    def at(self, x, y, z=0, pk=None):
        v = house_copy._get(pk or self.pk, X + x - 40 * 256, Y + y - 38 * 256, z)
        return v[1] if v else []

    def test_street(self):
        self.assertTrue(self.at(10, 20)[0].startswith("blends_street_01_"))
        self.assertIn("street_trafficlines_01_22", self.at(10, 19))
        self.assertIn("street_trafficlines_01_18", self.at(10, 20))
        self.assertIn("street_curbs_01_10", self.at(10, 23))  # the south side is the edge of the road itself
        self.assertIn("street_curbs_01_8", self.at(10, 15))  # the north side is the edge of the pavement
        self.assertFalse([t for t in self.at(30, 23) if t.startswith("street_curbs")])  # open to the side street

    def test_track_is_three_wide_and_crosses(self):
        for y in (5, 20):
            self.assertEqual([self.at(x, y)[-1] for x in (59, 60, 61)], [f"industry_railroad_01_{n}" for n in range(3)])

    def test_flyover_and_tunnel(self):
        self.assertTrue(self.at(45, 70, 1))
        self.assertIn("fencing_01_1", self.at(45, 68, 1))
        self.assertTrue(any(t.startswith("carpentry_02") or "stairs" in t for x in range(36, 42) for y in range(70, 78) for t in self.at(x, y)))
        self.assertTrue(self.at(15, 85, -1))
        self.assertLessEqual(self.pk.min_level, -1)

    def test_parking_gives_places_for_cars(self):
        z, = roads.zones_of(self.p)
        self.assertEqual((z["type"], z["rects"]), ("ParkingStall", [[X + 36, Y + 40, 18, 10]]))
        self.assertTrue(zones.has_any(self.p))

    def test_hand_paint_lies_above_and_houses_stay(self):
        p = {**self.p}
        ground.paint(p, "sand", "area", rect=[X + 10, Y + 18, 3, 3])
        _, pk = self.build(p)
        self.assertFalse(self.at(11, 19, pk=pk)[0].startswith("blends_street"))
        self.assertTrue(self.at(11, 22, pk=pk)[0].startswith("blends_street"))

    def test_cells_know_a_change(self):
        a = roads.cells(self.p)
        b = roads.cells({**self.p, "lines": [{**self.lines[0], "curb": False}, *self.lines[1:]]})
        self.assertIn((40, 38), a)
        self.assertNotEqual(a[40, 38], b[40, 38])
        self.assertEqual(roads.cells({"lines": []}), {})


@unittest.skipUnless((M / "41_36.lotheader").exists(), "no game")
class Water(unittest.TestCase):
    def test_road_stops_at_water_and_bridge_goes_over(self):
        for preset, wet in (("lane", True), ("bridge", False)):
            q = roads.make({**PRE[preset], "points": [[10692, 9256], [10742, 9256]]})
            p = {"mod_id": "x", "map": "Muldraugh, KY", "lines": [q]}
            h, pk = lotbin.load(M, 41, 36)
            ground.apply(h, pk, roads.merged(p), 41, 36, p["map"])
            roads.apply(h, pk, p, 41, 36, p["map"])
            t = house_copy._get(pk, 10715 - 41 * 256, 9256 - 36 * 256, 0)[1][0]
            self.assertEqual(t.startswith("blends_natural_02"), wet, preset)
            self.assertEqual(roads.game_at(10715, 9256), 2)


class List(unittest.TestCase):
    def test_add_edit_remove(self):
        p = {"mod_id": "x", "map": "Muldraugh, KY"}
        roads.add(p, roads.template("cross", X + 50, Y + 50)["lines"])
        n = len(p["lines"])
        roads.add(p, [line("lane", (0, 10), (20, 10))])
        roads.edit(p, n, {"width": 4})
        self.assertEqual(p["lines"][n]["width"], 4)
        with self.assertRaises(ValueError):
            roads.edit(p, n, {"width": 0})
        roads.remove(p, 0, group=True)
        self.assertEqual(len(p["lines"]), 1)
        roads.remove(p, 0)
        roads.tidy(p)
        self.assertNotIn("lines", p)

    def test_messages_have_english(self):
        import re
        src = (Path(roads.__file__)).read_text(encoding="utf-8")
        for m in re.findall(r'_bad\([^\n]*?, (f?)"([^"]*[а-яі][^"]*)"\)', src):
            text = re.sub(r"\{[^}]*\}", "7", m[1])
            self.assertFalse(re.search("[а-яі]", i18n_en.tr(text)), text)


if __name__ == "__main__":
    unittest.main()
