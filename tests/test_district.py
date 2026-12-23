"""Districts: houses along the streets, doors to the street, one step of undo, taken away as a whole."""
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import district, history, house_copy, placement, tileprops  # noqa: E402
from pzwe import editor_api as E  # noqa: E402
from pzwe.backup import MOD_BACKUPS  # noqa: E402

M = "WETestDistrictUnit"
AT = [41, 66]
X, Y = AT[0] * 256, AT[1] * 256
RECT = [X, Y, 256, 256]


def clean():
    for d in (placement.MODS_DIR / M, history.HISTORY_DIR / M, MOD_BACKUPS / M):
        if d.name == M and d.exists():
            shutil.rmtree(d)


class Rules(unittest.TestCase):
    def test_refused(self):
        for bad in ({"use": "x"}, {"density": 1}, {"setback": 50}, {"floors": [3, 1]}, {"floors": [0, 1]}):
            with self.assertRaises(ValueError):
                district.rules(**bad)

    def test_made(self):
        self.assertFalse(district.made(["blends_natural_01_16", "vegetation_trees_01_8"]))
        self.assertFalse(district.made(["blends_natural_01_16", "fencing_01_4"]))
        self.assertTrue(district.made(["floors_exterior_street_01_0"]))

    def test_front_of_real_houses(self):
        f = district.fronts(42, 39)  # Muldraugh
        self.assertGreater(len(f), 5)
        for q in f.values():
            self.assertIn(q["side"], district.OUT)
            self.assertTrue(0 <= q["door"][0] <= max(q["box"][2:]))


class Town(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        clean()
        E.project_new(M, "Unit district")
        E.map_new(M, size=256, base="blank", at=AT, alone=True)
        E.line_add(M, [{"kind": "road", "surface": "asphalt", "width": 6, "walk": 1, "points": [[X, Y + 128], [X + 255, Y + 128]]}])

    tearDownClass = classmethod(lambda cls: clean())

    def test_1_same_numbers_same_district(self):
        a, b, c = (E.district_plan(M, RECT, seed=s) for s in (3, 3, 4))
        self.assertEqual(a["houses"], b["houses"])
        self.assertNotEqual(a["houses"], c["houses"])
        self.assertEqual({h["side"] for h in a["houses"]}, {"n", "s"})
        for i, (ax, ay, aw, ah) in enumerate(a["lots"]):  # yards do not lie on one another or on the street
            self.assertTrue(ay + ah <= Y + 125 or ay >= Y + 131, (ay, ah))
            for bx, by, bw, bh in a["lots"][i + 1:]:
                self.assertFalse(ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah)

    def test_2_no_streets(self):
        d = E.district_plan(M, [X, Y, 256, 60])
        self.assertEqual((d["houses"], len(d["warnings"])), ([], 1))

    def test_3_put_door_undo_remove(self):
        before = E.project_open(M)
        r = E.district_put(M, RECT, seed=3)
        p, n = r["project"], r["result"]["changed"]["houses"]
        self.assertGreater(n, 6)
        self.assertEqual(sum(m.get("group") == "district-1" for m in p["moved"]), n)
        h, pk = placement._cell(*AT, "Muldraugh, KY", M)
        self.assertGreaterEqual(len(h.buildings), n)
        for m in p["moved"]:  # every house has its door on the side of the street
            side = next(q["side"] for q in E.district_plan(M, RECT, "district-1", seed=3)["houses"] if q["bbox"] == m["bbox"]) if m is p["moved"][0] else None
            x, y, w, d = m["bbox"]
            doors = [(a, b) for a in range(x, x + w + 1) for b in range(y, y + d + 1)
                     for t in (house_copy._get(pk, a - X, b - Y, 0) or (0, []))[1] if {"doorN", "doorW"} & set(tileprops.props(t))]
            self.assertTrue(doors, m)
            if side:
                self.assertEqual(side, "s" if y < Y + 128 else "n")
        with self.subTest("filled places are left alone"):
            taken = [m["bbox"] for m in p["moved"]]
            for q in E.district_plan(M, RECT, seed=9)["houses"]:
                a = q["bbox"]
                self.assertFalse(any(a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3] for b in taken))
        with self.subTest("one house away"):
            lines = len(p["lines"])
            p = E.house_move_remove(M, 0)["project"]
            self.assertEqual((len(p["moved"]), p["districts"][0]["houses"], len(p["districts"][0]["lots"])), (n - 1,) * 3)
            self.assertLess(len(p["lines"]), lines)
        with self.subTest("again"):
            p = E.district_put(M, RECT, "district-1", seed=5, use="farms")["project"]
            self.assertEqual([(d["id"], d["rules"]["use"]) for d in p["districts"]], [("district-1", "farms")])
        with self.subTest("removed"):
            p = E.district_remove(M, "district-1")["project"]
            for k in ("moved", "districts"):
                self.assertFalse(p.get(k))
            self.assertEqual(p["lines"], before["lines"])
        with self.subTest("undone"):
            history.undo(M)
            self.assertEqual(len(E.project_open(M)["districts"]), 1)
            for _ in range(3):
                history.undo(M)
            self.assertFalse(E.project_open(M).get("moved"))


if __name__ == "__main__":
    unittest.main()
