"""Districts: houses along the streets, doors to the street, one step of undo, taken away as a whole."""
import os
import random
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import basecell, camp, plans, district, history, house_copy, placement, tileprops  # noqa: E402
from pzwe import editor_api as E  # noqa: E402
from pzwe.backup import MOD_BACKUPS  # noqa: E402

M = f"WETestDistrictUnit{os.getpid()}"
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

    def test_ground_stays_under_the_strip_along_a_trailer(self):
        old = ["blends_natural_01_21", "vegetation_trees_01_8"]
        self.assertEqual(house_copy._laid(old, ["location_trailer_01_17", "location_trailer_01_0"]),
                         ["blends_natural_01_21", "location_trailer_01_17", "location_trailer_01_0"])
        self.assertEqual(house_copy._laid(old, ["floors_exterior_street_01_16"]), ["floors_exterior_street_01_16"])  # a porch is the ground
        self.assertEqual(house_copy._laid(old, []), ["blends_natural_01_21"])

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

    def test_a_neighbour_at_the_wall_stays_behind(self):
        """A laundry that shares its wall with a pizzeria: the floor, tables and counter of the pizzeria are not the laundry's."""
        c = house_copy._cut_new(12479, 1995, district.MARGIN, basecell.MAP)
        x, y, w, h = c["bbox"]
        self.assertFalse([t for room, tiles in c["squares"].values() for t in tiles if "pizzawhirled" in t])
        self.assertTrue(any("WallN" in tileprops.props(t) for (z, X, Y), (room, tiles) in c["squares"].items() if (z, Y) == (0, y + h) for t in tiles))
        self.assertEqual(house_copy._shared(["location_restaurant_pizzawhirled_01_16", "location_restaurant_pizzawhirled_01_1"], True, False),
                         ["location_restaurant_pizzawhirled_01_1"])  # one wall for both: it stays, the floor does not
        self.assertTrue(all(room < len(c["rooms"]) for room, _ in c["squares"].values()))
        q = next(q for q in district.fronts(12479 // 256, 1995 // 256).values() if q["src"] == [12479, 1995])
        self.assertTrue(q["beside"])
        pool = district._pool([(1, ("shop",), None, 30, 3000)], [1, 8], random.Random(1))
        self.assertTrue(any(pool.values()) and not any(q["beside"] for v in pool.values() for q in v))


class Camp(unittest.TestCase):
    """The emergency camp: turned to the street, its buildings can be opened, taken away with everything."""

    @classmethod
    def setUpClass(cls):
        clean()
        E.project_new(M, "Unit camp")
        E.map_new(M, size=256, base="blank", at=AT, alone=True)
        E.line_add(M, [{"kind": "road", "surface": "asphalt", "width": 6, "points": [[X + 128, Y], [X + 128, Y + 255]]}])

    tearDownClass = classmethod(lambda cls: clean())

    def test_1_every_building_is_whole(self):
        for part in camp.HOUSES:
            for turns in range(4):
                plan, size, (x, y, side) = camp._built(part, turns, 1)
                self.assertEqual(plans.check(plan)["status"], "ok", part)
                self.assertEqual(side, "swne"[turns])
                self.assertIn({"s": y - size[1] + 1, "n": y, "w": x, "e": x - size[0] + 1}[side], (0, ), part)

    def test_2_gateway_to_the_street(self):
        for rect, side in (([X + 131, Y + 60, 100, 100], "w"), ([X + 20, Y + 60, 109, 100], "e")):
            d = E.district_plan(M, rect, use="camp")
            self.assertEqual((len(d["houses"]), d["warnings"]), (4, []))
            x, y, w, h = d["lots"][0]
            self.assertEqual((w, h), (60, 72))
            road = [q for q in d["lines"] if q["kind"] == "road" and q["width"] == 4]
            ends = [a for q in road for a, _ in q["points"]]
            self.assertTrue(min(ends) <= X + 133 if side == "w" else max(ends) >= X + 123, (side, ends))
            fence = next(q for q in d["lines"] if q["kind"] == "fence")["points"]
            self.assertEqual(abs(fence[0][1] - fence[-1][1]), 4)  # a car gets in
            for a in d["houses"]:
                for b in d["houses"]:
                    A, B = a["bbox"], b["bbox"]
                    self.assertTrue(a is b or A[0] + A[2] < B[0] or B[0] + B[2] < A[0] or A[1] + A[3] < B[1] or B[1] + B[3] < A[1])
        self.assertFalse(E.district_plan(M, [X, Y, 60, 60], use="camp")["houses"])  # no room: only a warning

    def test_3_put_and_taken_away(self):
        r = E.district_put(M, [X + 131, Y + 60, 100, 100], use="camp")
        self.assertEqual(r["result"]["changed"]["houses"], 4)
        p = r["project"]
        self.assertEqual({q["name"] for q in p["plans"]}, {n[0][0] for n in camp.HOUSES.values()})
        self.assertGreater(sum(q["tile"] in camp.TENT.values() for q in p["decor"]), 8)
        r = E.district_put(M, [X + 131, Y + 60, 100, 100], use="camp", seed=5, replace="district-1", fences=False)
        self.assertEqual((len(r["project"]["plans"]), len(r["project"]["moved"])), (4, 4))
        self.assertFalse([q for q in r["project"]["lines"] if q["kind"] == "fence"])
        p = E.district_remove(M, "district-1")["project"]
        self.assertFalse(p.get("plans") or p.get("moved") or p.get("decor") or p.get("districts"))
        self.assertEqual(len(p["lines"]), 1)

    def test_4_house_by_house(self):
        p = E.district_put(M, [X + 131, Y + 60, 100, 100], use="camp")["project"]
        for left in (3, 2, 1, 0):
            district.drop(p, len(p["moved"]) - 1)
            self.assertEqual((len(p["plans"]), len(p["moved"])), (left, left))
        self.assertFalse([q for k in ("lines", "decor") for q in p.get(k, []) if q.get("group")])
        E.district_remove(M, "district-1")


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
