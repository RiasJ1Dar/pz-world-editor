"""The building editor: plans.py, roofs.py, pzby.py, planstore.py, plan_api.py, plan_tools.py."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import basements, editor_api as E, history, house_copy, placement, plan_api, plan_tools, plans, planstore, pzby, roofs, tileprops  # noqa: E402
from pzwe.backup import MOD_BACKUPS  # noqa: E402
from pzwe.config import GAME_DIR  # noqa: E402

HAVE_GAME = (GAME_DIR / "media" / "binmap").is_dir()
M = f"WETestPlanSuite{os.getpid()}"
HOUSE = [{"op": "room", "name": "livingroom", "rect": [1, 1, 7, 7]}, {"op": "room", "name": "kitchen", "rect": [8, 1, 4, 7]}, {"op": "openings", "z": 0}]
CELLAR = [{"op": "room", "name": "basement", "rect": [0, 0, 8, 8], "z": -1}, {"op": "stairs", "x": 2, "y": 1, "z": -1, "dir": "N"}]
DEEP = [{"op": "room", "name": "bunker", "rect": [0, 0, 20, 12], "z": -2}, {"op": "room", "name": "basement", "rect": [0, 0, 8, 12], "z": -1},
        {"op": "stairs", "x": 2, "y": 1, "z": -1, "dir": "N"}, {"op": "stairs", "x": 5, "y": 1, "z": -2, "dir": "N"}]


def house():
    return plan_tools.draw(plans.new("Дім", 14, 10, 0), HOUSE)


def cellar(steps=CELLAR, w=20, h=12):
    return plan_tools.draw(plans.new("Льох", w, h, -1), steps)


class Roofs(unittest.TestCase):
    CELLS = {(x, y) for x in range(8) for y in range(6)}

    def test_every_type_covers_the_house(self):
        for kind in roofs.TYPES:
            if kind in ("none", "flat"):
                continue
            h = roofs.heights(self.CELLS, kind)
            self.assertTrue(h, kind)
            self.assertGreaterEqual(min(h.values()), 0)

    def test_ridge_goes_along_the_longer_side(self):
        self.assertNotEqual(roofs.heights(self.CELLS, "gable", ridge="NS"), roofs.heights(self.CELLS, "gable", ridge="EW"))


class Pzby(unittest.TestCase):
    def test_round_trip(self):
        sq = {(0, 0, 0): ["floors_interior_carpet_01_9"], (3, 9, 1): ["floors_interior_carpet_01_9", "walls_interior_house_03_25"]}
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.pzby"
            pzby.write(f, 12, 11, 2, [("basement", 0, [(0, 0, 4, 10)], []), ("storage", 1, [(3, 9, 1, 1)], [])], [[0, 1]], sq)
            r = pzby.read(f)
        self.assertEqual({k: list(v) for k, v in r["squares"].items()}, sq)
        self.assertEqual([(q[0], q[1], list(map(tuple, q[2]))) for q in r["rooms"]], [("basement", 0, [(0, 0, 4, 10)]), ("storage", 1, [(3, 9, 1, 1)])])


@unittest.skipUnless(HAVE_GAME, "the game is not installed")
class Plan(unittest.TestCase):
    def test_draw_and_check(self):
        p = house()
        self.assertEqual(plans.check(p)["status"], "ok")
        doors = [k for k, e in p["edges"].items() if e["kind"] == "door"]
        self.assertGreaterEqual(len(doors), 2)  # one outside, one between the rooms
        self.assertEqual(plans.clean(p), p)
        self.assertEqual(plans.check(plans.new("x", 5, 5, 0))["status"], "block")
        with self.assertRaisesRegex(ValueError, "Крок 0"):
            plan_tools.draw(p, [{"op": "room", "name": "hall", "rect": [10, 5, 9, 9]}])

    def test_a_shop_has_goods_and_room_to_walk(self):
        from pzwe import plangen
        for main, back in (("gunstore", "gunstorestorage"), ("electronicsstore", "electronicsstorage"), ("pharmacy", "pharmacystorage"), ("grocery", "grocerystorage")):
            for seed in (1, 2):
                p = plans.furnish(plangen.row(12, 12, [(main, back)], seed=seed), seed=seed)
                room = next(q for r, z, q in plans.View(p).parts() if p["rooms"][r]["name"] == main)
                here = [t["tile"] for t in p["things"] if t["z"] == 0 and (t["x"], t["y"]) in room]
                holds = [t for t in here if "container" in tileprops.props(t)]
                self.assertGreaterEqual(len(holds), len(room) / 9, main)
                self.assertLess(len(here), len(room) * .7, main)

    def test_furniture_stands_inside(self):
        p = plan_api.plan_auto(house(), "furniture", 0)["plan"]
        self.assertGreater(len(p["things"]), 8)
        self.assertEqual(plans.check(p)["status"], "ok")

    def test_turn_twice(self):
        p = house()
        q = plans.transpose(plans.transpose(p))
        self.assertEqual((q["levels"], q["edges"]), (p["levels"], p["edges"]))

    def test_level_names(self):
        p = plan_tools.draw(house(), [{"op": "stairs", "x": 2, "y": 5, "z": 0, "dir": "N"}])
        self.assertIn("(поверх 1)", " ".join(plans.check(p)["problems"]))

    def test_join(self):
        h, u = house(), cellar(DEEP)
        x, y, d = plans.top(u)
        self.assertEqual((x, y, d), (2, 2, "N"))
        p = plans.join(h, u, 3, 4)
        self.assertEqual(sorted(map(int, p["levels"])), [-2, -1, 0])
        self.assertEqual(p.get("off", [0, 0]), [0, 0])
        a, b, j = (plans.build(q, roof=False)["squares"] for q in (h, u, p))
        for (i, k, z), (_, ts) in b.items():
            self.assertEqual(j[i + 1, k + 2, z][1], ts)
        changed = {k for k, (_, ts) in a.items() if j.get(k, (0, None))[1] != ts}
        self.assertEqual(changed, {(3, 4, 0), (3, 5, 0), (3, 6, 0)} & set(a))  # only the hole over the stairs
        w = plans.join(h, u, 1, 2)  # the basement reaches further west: the sheet grows and remembers it
        self.assertEqual((w["off"], planstore.bounds(w)[:2], planstore.bounds(h)[:2]), ([1, 0], (2, 1), (1, 1)))
        with self.assertRaisesRegex(ValueError, "уже є підвал"):
            plans.join(p, u, 3, 4)

    def test_place_for_stairs(self):
        r = plan_api.plan_auto(house(), "join", basement="lot_basement_house_S2_03")
        self.assertEqual(r["check"]["status"], "ok")
        self.assertIn("-1", r["plan"]["levels"])
        small = plan_tools.draw(plans.new("x", 4, 4, 0), [{"op": "room", "name": "shed", "rect": [0, 0, 3, 3]}])
        with self.assertRaisesRegex(ValueError, "немає місця для сходів"):
            plan_api.plan_auto(small, "join", basement="lot_basement_house_S2_03")

    def test_pictures(self):
        p = plan_api.plan_auto(house(), "furniture", 0)["plan"]
        got = {w: plan_api.plan_picture(p, 0, walls=w, scale=0.25) for w in plan_api.WALLS}
        self.assertEqual(len({q["jpg"] for q in got.values()}), 4)
        self.assertEqual({q["m"] for q in got.values()}, {4})
        self.assertEqual(plan_api.plan_picture(cellar(), -1, scale=0.25)["m"], 1)
        with self.assertRaises(ValueError):
            plan_api.plan_picture(p, 0, walls="glass")

    def test_game_basement_is_read_back(self):
        d = basements._parse_vanilla()["basements"]["lot_basement_coldwar_bunker_01"]
        p = plans.from_basement("lot_basement_coldwar_bunker_01")
        self.assertEqual(plans.top(p), (d["stairx"], d["stairy"], d["stairDir"]))
        self.assertTrue(plans.is_basement(p))


@unittest.skipUnless(HAVE_GAME, "the game is not installed")
class Project(unittest.TestCase):
    AT = (10260, 10030)  # a wood without buildings

    def setUp(self):
        self.tearDown()
        E.project_new(M)

    def tearDown(self):
        for d in (placement.MODS_DIR / M, history.HISTORY_DIR / M, MOD_BACKUPS / M):
            shutil.rmtree(d, ignore_errors=True)

    def moved(self):
        return placement.open_project(M)["moved"][0]

    def tiles(self, x, y, z):
        from pzwe import render
        got = render.lot_squares(x, y, 1, 1, [z], rooms=False, mod_id=M)[0]
        return next(iter(got.values()), [])

    def test_house_on_the_map_follows_its_plan(self):
        a = plan_api.plan_save(M, house())["result"]["plan"]["id"]
        E.house_move(M, 0, 0, *self.AT, source={"plan": a})
        self.assertEqual(self.moved()["bbox"], [*self.AT, 11, 7])
        p = plans.join(house(), cellar(CELLAR), 1, 2)  # one more column on the west: the house stays where it was
        self.assertEqual(p["off"], [1, 0])
        p = plan_tools.draw(p, [{"op": "floor", "rect": [7, 6, 1, 1], "tile": "floors_interior_carpet_01_9"}])
        plan_api.plan_save(M, p, a)
        self.assertEqual(self.moved()["to"], list(self.AT))
        self.assertIn("floors_interior_carpet_01_9", self.tiles(self.AT[0] + 5, self.AT[1] + 5, 0))
        E.project_undo(M)
        self.assertNotIn("floors_interior_carpet_01_9", self.tiles(self.AT[0] + 5, self.AT[1] + 5, 0))
        with self.assertRaisesRegex(ValueError, "стоїть на карті"):
            plan_api.plan_remove(M, a)

    def test_house_and_bunker_become_one(self):
        a = plan_api.plan_save(M, house())["result"]["plan"]["id"]
        u = plan_api.plan_save(M, cellar(DEEP))["result"]["plan"]
        self.assertEqual(u["kind"], "basement")
        E.house_move(M, 0, 0, *self.AT, source={"plan": a})
        name, x, y = planstore.name_of(M, u["id"]), self.AT[0] + 1, self.AT[1] + 3
        E.project_add(M, name, x, y, force=True)
        for args in ({"x": x, "y": y}, {"x": x, "y": y, "basement": name}):  # both ways open both
            r = plan_api.plan_from(**args, mod_id=M)
            self.assertEqual((r["id"], sorted(map(int, r["plan"]["levels"]))), (a, [-2, -1, 0]))
        plan_api.plan_save(M, r["plan"], a)
        p = placement.open_project(M)
        self.assertEqual((p["placements"], p["moved"][0]["bbox"]), ([], [*self.AT, 11, 7]))
        self.assertEqual(p["moved"][0]["deep"], [self.AT[0] - 1, self.AT[1], 20, 13])
        self.assertTrue(self.tiles(self.AT[0] + 15, self.AT[1] + 5, -2))  # wider than the house
        lift = planstore.lifts(p)
        self.assertEqual((len(lift), lift[0]["surface"]), (1, {"x": x, "y": y - 1, "z": 0}))
        p.pop("mtime", None)
        placement.save_project(p)
        self.assertTrue(list((placement.MODS_DIR / M / "42").rglob("BunkerLiftData.lua")))
        E.project_undo(M)
        self.assertEqual(len(placement.open_project(M)["placements"]), 1)

    def test_basement_alone(self):
        b = "lot_basement_house_S2_03"
        E.project_add(M, b, *self.AT, force=True)
        r = plan_api.plan_from(*self.AT, basement=b, mod_id=M)
        self.assertTrue(r["basement"])
        i = plan_api.plan_save(M, r["plan"])["result"]["plan"]["id"]
        plan_api.plan_replace(M, i)
        q = placement.open_project(M)["placements"]
        self.assertEqual([(v["basement"], v["x"], v["y"]) for v in q], [(planstore.name_of(M, i), *self.AT)])
        self.assertEqual(plan_api.plan_from(*self.AT, basement=q[0]["basement"], mod_id=M)["id"], i)
        p = placement.open_project(M)
        p.pop("mtime", None)
        placement.save_project(p)
        self.assertTrue((placement.MODS_DIR / M / "42" / "media" / "binmap" / f"{q[0]['basement']}.pzby").exists())

    def test_near_the_edge_of_a_cell(self):
        u = plan_api.plan_save(M, plans.join(house(), cellar(DEEP), 3, 4))["result"]["plan"]["id"]
        c = house_copy.plan(0, 0, 41 * 256 - 14, 10030, 1, 2, mod_id=M, source={"plan": u})
        self.assertIn("Підземна частина", " ".join(c["problems"]))


if __name__ == "__main__":
    unittest.main()
