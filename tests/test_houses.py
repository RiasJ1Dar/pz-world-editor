"""The buildings of a real place on the map: none gets lost without a reason, none stands where it is not."""
import json
import math
import os
import random
import shutil
import sys
import tempfile
import time
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import bigmap, config, editor_api, facade, footprints, history, house_copy, i18n_en, jobs, leftovers, newmap, outline, placement, plangen, plans, realmap, spawns, tileprops, worldroom, zones  # noqa: E402
from pzwe.dice import Dice  # noqa: E402

M = 111320.0  # metres in a degree of latitude
LAT, LON = 10.0, 20.0


def ring(x, y, w, h):
    """A rectangle of the map in metres from the middle, as the data has it."""
    from math import cos, radians
    k = M * cos(radians(LAT))
    return [(LON + a / k, LAT - b / M) for a, b in ((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))]


def house(i, box, **tags):
    return {"id": f"way/{i}", "tags": {"building": "yes", **{k.replace("__", ":"): v for k, v in tags.items()}}, "rings": [ring(*box)], "holes": []}


def road(i, a, b, kind, **tags):
    from math import cos, radians
    k = M * cos(radians(LAT))
    return {"id": f"way/r{i}", "tags": {"highway": kind, **tags}, "line": [(LON + x / k, LAT - y / M) for x, y in (a, b)]}


def town(items, size=512):
    m = {"cells": [40, 40, size // 256, size // 256], "alone": True, "base": "real", "look": "mixed", "ground": "grass", "seed": 1, "size": size, "zombies": 90,
         "real": {"lat": LAT, "lon": LON, "scale": 1.0, "turn": 0.0, "houses": True, "paths": True, "fences": True, "wealth": True, "supply": False, "form": "map"}}
    q = realmap._all_of(m, {"items": items, "date": "", "credit": ""}, False)
    return m, q


class Places(unittest.TestCase):
    def test_every_building_is_counted(self):
        items = [house(i, (-200 + 40 * i, -100, 14, 11), addr__housenumber=str(i)) for i in range(8)]
        _, q = town(items)
        self.assertEqual((q["count"]["given"], q["count"]["lost"]), (8, 0), q["notes"])
        self.assertGreaterEqual(len(q["houses"]), 8)
        self.assertFalse([h for h in q["houses"] if "of" in h])

    def test_a_part_gets_the_shops_the_whole_town_got(self):
        items = lambda: [house(i, (-230 + 24 * (i % 18), -200 + 50 * (i // 18), 14, 11)) for i in range(54)] + [house(99, (-200, 60, 150, 12), building="commercial")]  # noqa: E731
        m, _ = town([], 512)
        m["real"]["supply"] = True
        q = realmap._all_of(m, {"items": items(), "date": "", "credit": ""}, False)
        shops = q["facts"]["shops"]
        self.assertTrue(shops)
        self.assertEqual(len(shops), sum(bool(h.get("need")) for h in q["houses"]))  # each house of a long building by itself
        again = realmap._all_of(m, {"items": items(), "date": "", "credit": ""}, False, (0, 0, 512, 512), json.loads(json.dumps(q["facts"])))
        self.assertEqual([(h["own"], h.get("need")) for h in again["houses"] if h.get("own")], [(h["own"], h.get("need")) for h in q["houses"] if h.get("own")])

    def test_a_building_drawn_twice_is_one(self):
        items = [house(1, (-60, -60, 24, 14), building="apartments"), house(2, (-60, -60, 24, 14), building="residential"), house(3, (20, -60, 24, 14))]
        _, q = town(items)
        self.assertEqual((q["count"]["given"], q["count"]["lost"]), (2, 0), q["notes"])
        self.assertTrue(any("двічі" in v for v in q["notes"]))

    def test_stepped_towers_stay_apart(self):
        items = [house(i, (-60 + 22 * i, -60 + 22 * i, 19, 19), building="apartments", building__levels="10") for i in range(4)]
        _, q = town(items)
        tall = [h for h in q["houses"] if h["floors"] == 10]
        self.assertEqual(len(tall), 4, tall)

    def test_a_path_gives_way_and_a_street_does_not(self):
        block = house(1, (10, 20, 60, 13), building="apartments", building__levels="5")
        _, q = town([block, road(1, (40, -100), (41, 120), "footway")])
        self.assertEqual(q["count"]["lost"], 0)
        _, q = town([block, road(1, (-200, 26), (200, 26.5), "primary", bridge="yes")])  # one that can not go round
        streets = [h for h in q["houses"] if h["bbox"][1] < 40 * 256 + 256 + 26 < h["bbox"][1] + h["bbox"][3]]
        self.assertFalse(streets)

    def test_a_street_goes_round_a_house(self):
        block = house(1, (10, 20, 60, 13), building="apartments", building__levels="5")
        _, q = town([block, road(1, (-200, 26), (200, 26.5), "primary")])
        self.assertEqual(q["count"]["lost"], 0)
        x, y, w, h = q["houses"][0]["bbox"]
        self.assertTrue(w >= 58 and h >= 12 and abs(y + h / 2 - (40 * 256 + 256 + 26.5)) < 4, (w, h, y))
        way = next(v for v in q["lines"] if v["kind"] == "road" and v["width"] > 5)
        for (a, b), (c, d) in zip(way["points"], way["points"][1:]):
            for j in range(101):
                p, r = a + (c - a) * j / 100, b + (d - b) * j / 100
                self.assertFalse(x < p < x + w and y < r < y + h, (p, r))

    def test_a_big_nameless_building_is_no_block_of_flats(self):
        park = {"id": "way/9", "tags": {"leisure": "park"}, "rings": [ring(-150, -150, 300, 300)], "holes": []}
        blocks = [house(10 + i, (-240, -240 + 30 * i, 40, 14), building="apartments", building__levels="5") for i in range(3)]
        _, q = town([park, house(1, (20, 20, 40, 30)), *blocks])
        there = [h for h in q["houses"] if h["bbox"][0] > 41 * 256]
        self.assertTrue(there)
        self.assertLessEqual(max(h["floors"] for h in there), 2)

    def test_a_row_of_garages_is_one_building(self):
        items = [house(i, (-100 + 4 * i, 40, 4, 6), building="garage") for i in range(12)]
        _, q = town(items)
        self.assertEqual(q["count"]["lost"], 0)
        self.assertLessEqual(len(q["houses"]), 3)

    def test_a_block_stands_over_the_edge_of_a_cell(self):
        _, q = town([house(1, (-7, 20, 14, 70), building="apartments", building__levels="5")])  # the middle of the map is such an edge
        self.assertEqual(q["count"]["lost"], 0)
        self.assertTrue(any(h["bbox"][0] // 256 != (h["bbox"][0] + h["bbox"][2] - 1) // 256 for h in q["houses"]))  # it stays where it stands


    def test_a_house_beside_a_garage_stays_a_house(self):
        _, q = town([house(1, (20, 20, 8, 6), building="house"), house(2, (28, 20, 4, 6), building="garage")])
        self.assertIn("home", {h["type"] for h in q["houses"]})

    def test_a_row_mostly_under_a_street_is_not_all_there(self):
        items = [house(i, (-100 + 4 * i, 40, 4, 6), building="garage") for i in range(12)]
        _, q = town([*items, road(1, (-76, 43), (0, 43), "primary", bridge="yes")])
        self.assertGreater(q["count"]["lost"], 2)
        self.assertLess(q["count"]["lost"], 12)

    def test_what_is_sold_is_counted_when_it_stands(self):
        shop = house(1, (20, 20, 14, 12), shop="supermarket")
        _, q = town([shop])
        self.assertEqual(sum(q["count"]["needs"].values()), 1)
        _, q = town([shop, road(1, (0, 24), (60, 24), "primary"), road(2, (0, 30), (60, 30), "primary")])
        self.assertEqual(bool(q["count"]["needs"]), q["count"]["lost"] == 0)


class Shapes(unittest.TestCase):
    def test_a_long_building_keeps_its_yard(self):
        shape = frozenset((x, y) for x in range(50) for y in range(116) if x < 12 or y < 12 or y > 103)
        parts = realmap._slices((100, 200, 50, 116), shape, 2)
        self.assertEqual(sum(len(s) if s else b[2] * b[3] for b, s in parts), len(shape))
        self.assertTrue(all(s for _, s in parts))
        self.assertEqual([round(b[1]) for b, _ in parts], [200, 258])

    def test_a_bent_row_becomes_straight_pieces(self):
        bent = [(0, 0), (60, 40), (56, 46), (24, 25), (4, 60), (-3, 56), (0, 0)]
        got = outline.pieces(bent)
        self.assertGreater(len(got), 1)
        self.assertAlmostEqual(sum(abs(realmap._area([p if p[0] == p[-1] else [*p, p[0]]])) for p in got), abs(realmap._area([bent])), delta=12)
        corner = [(0, 0), (20, 0), (20, 8), (8, 8), (8, 18), (0, 18), (0, 0)]
        self.assertEqual(len(outline.pieces(corner)), 1)

    def test_holes_in_a_map_are_filled(self):
        self.assertEqual(realmap._no_holes(["111", "101", "111"]), ["111", "111", "111"])


class Limits(unittest.TestCase):
    """The limits are those of the game: a building in a cell, levels to 31, a world to cell 250."""

    def test_the_world_goes_to_its_edge(self):
        self.assertEqual(zones.EDGE, newmap.ROOM * 256)
        self.assertEqual(spawns.make(45000, 50000)["x"], 45000)
        z = zones.make("Forest", rect=[40000, 40000, 3000, 1500])
        text = zones.lua({"game_zones": [z]})
        self.assertEqual(text.count('type = "Forest"'), 6)  # the game takes 1200 squares a side at once
        self.assertNotIn("w = 3000", text)

    def test_big_buildings(self):
        self.assertFalse(plans.check(plangen.design("warehouse", 240, 30, 1, seed=2)).get("problems"))
        tower = plangen.block(20, 12, 31, seed=1)
        self.assertFalse(plans.check(tower).get("problems"))


    def test_a_hall_is_furnished_in_parts(self):
        hall = {(x, y) for x in range(90) for y in range(50)}
        parts = plans._bays(hall)
        self.assertGreater(len(parts), 4)
        self.assertEqual(set().union(*parts), hall)
        self.assertEqual(sum(map(len, parts)), len(hall))
        small = {(x, y) for x in range(20) for y in range(20)}
        self.assertEqual(plans._bays(small), [small])

    def test_no_roof_like_a_tower(self):
        for seed in range(40):
            p = plangen.design("house", 9, 12, 1, seed=seed, furniture=False)
            self.assertNotEqual(p["roof"]["type"], "shed", seed)


class Work(unittest.TestCase):
    """What a review found: the work that is stopped, moved, or done by two copies of the program."""

    def test_moving_takes_the_density_and_the_start_along(self):
        p = {"mod_id": "x", "new_map": {"cells": [40, 40, 2, 2], "size": 512}, "spawn": {"x": 40 * 256 + 5, "y": 40 * 256 + 5, "z": 0},
             "density": {"areas": [{"rect": [40 * 256, 40 * 256, 64, 64], "value": 9, "cells": [[40, 40]]}, {"rect": [0, 0, 64, 64], "value": 3, "cells": [[0, 0]]}],
                         "paint": {f"{40 * 8 + 1},{40 * 8}": 7, "3,3": 1}}}
        worldroom.shift(p, 2, -1)
        self.assertEqual((p["spawn"]["x"], p["spawn"]["y"]), (42 * 256 + 5, 39 * 256 + 5))
        self.assertEqual(p["density"]["areas"][0]["rect"][:2], [42 * 256, 39 * 256])
        self.assertEqual(p["density"]["areas"][1]["rect"][:2], [0, 0])
        self.assertEqual(p["density"]["paint"], {f"{42 * 8 + 1},{39 * 8}": 7, "3,3": 1})

    def test_the_way_back_can_not_be_stopped(self):
        done = []

        def work():
            try:
                while True:
                    jobs.tell("a", 1, 2)
                    time.sleep(.01)
            except jobs.Stopped:
                with jobs.quiet():
                    jobs.tell("back", 1, 2)
                    done.append(1)
                raise
        jobs.start("t", work)
        jobs.stop()
        for _ in range(300):
            if not jobs.status()["running"]:
                break
            time.sleep(.02)
        self.assertTrue(jobs.status()["stopped"])
        self.assertEqual(done, [1])

    def test_another_copy_of_the_program(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(jobs, "_file", lambda m: Path(d) / f"{m}.json"):
            self.assertFalse(jobs.holds("WETestJobs"))
            jobs._file("WETestJobs").write_text("1", encoding="utf-8")
            self.assertTrue(jobs.holds("WETestJobs"))
            with self.assertRaises(ValueError):
                jobs.start("t", lambda: None, mod_id="WETestJobs")
            os.utime(jobs._file("WETestJobs"), (1, 1))  # that copy has ended long ago
            self.assertFalse(jobs.holds("WETestJobs"))


class Second(unittest.TestCase):
    """What the second review found."""

    def _fence(self, pts, blocks=(), n=256, what=2):
        out, taken = {"yard": [], "lines": []}, [bytearray(n) for _ in range(n)]
        for x, y, w, h in blocks:
            for v in range(y, y + h):
                taken[v][x:x + w] = bytes([what]) * w
        realmap._fences(out, [(pts, "wood_low")], [], taken, n, 0, 0)
        return [q["points"] for q in out["lines"]]

    def test_a_slanting_fence_goes_in_long_steps(self):
        for b in ((180, 140), (140, 180), (180, 180), (20, 60), (180, 103), (100, 20)):
            (line, ) = self._fence([(100, 100), b])
            self.assertEqual((line[0], line[-1]), ([100, 100], list(b)))
            long = [max(abs(c[0] - a[0]), abs(c[1] - a[1])) for a, c in zip(line, line[1:])]
            self.assertTrue(all(a[0] == c[0] or a[1] == c[1] for a, c in zip(line, line[1:])))
            self.assertLessEqual(len(long), 2 * 80 / 7 + 1)
            far = math.dist((100, 100), b)
            self.assertLess(max(abs((b[0] - 100) * (100 - y) - (100 - x) * (b[1] - 100)) / far for x, y in line), 4.6)

    def test_a_house_takes_the_free_ground_that_is_its_own(self):
        n = 128
        taken = [bytearray(n) for _ in range(n)]
        for y in range(n):
            taken[y][70:] = b"\1" * (n - 70)  # a street over the east end of its ground
        (x, y, w, h), = realmap._grown([(44, 44, 6, 6)], (40, 40, 40, 20), None, taken, n, [False])
        self.assertEqual((x, y, w, h), (40, 40, 29, 20))  # up to the street with a square between
        for k in range(36, 64):
            taken[k][50] = 2  # a neighbour's wall goes through: the bigger half, and never through the wall
        (x, y, w, h), = realmap._grown([(44, 44, 5, 5)], (40, 40, 40, 20), None, taken, n, [False])
        self.assertEqual((x, y, w, h), (52, 40, 17, 20))
        two = realmap._grown([(40, 40, 6, 6), (54, 40, 6, 6)], (40, 40, 40, 20), None, taken, n, [False, False])
        self.assertEqual(two, [(40, 40, 9, 20), (52, 40, 17, 20)])
        (_, _, w, h), = realmap._grown([(54, 42, 12, 10)], (52, 40, 30, 5), None, taken, n, [True])
        self.assertGreater(min(w, h), 8)  # a block of flats does not get thinner than its rooms

    def test_pieces_of_one_building_stand_wall_to_wall(self):
        n = 96
        house = lambda x, y, w, h, side, turn: {"own": ("office", w, h, 2, turn), "bbox": [x, y, w, h], "side": side, "type": "office", "floors": 2}  # noqa: E731
        lot = lambda h: [h["bbox"][0] - 1, h["bbox"][1] - 1, h["bbox"][2] + 2, h["bbox"][3] + 2]  # noqa: E731

        def moved(mine, dx, dy):
            return [[{**h, "bbox": [h["bbox"][0] + dx, h["bbox"][1] + dy, *h["bbox"][2:]]} for h in mine[0]], [[x + dx, y + dy, w, h] for x, y, w, h in mine[1]], mine[2]]

        free = [bytearray(n) for _ in range(n)]
        two = [house(20, 20, 30, 12, "n", 0), house(20, 33, 10, 20, "w", 1)]
        new = realmap._glued([two, [lot(h) for h in two], []], free, n, 0, 0, moved)
        self.assertEqual([h["bbox"] for h in new[0]], [[20, 20, 30, 12], [20, 32, 10, 20]])  # an L
        self.assertEqual(new[1][1], [19, 31, 12, 22])
        self.assertEqual(new[0][1]["blind"], [[], [[i, 0] for i in range(10)]])  # the wall they share has no windows
        self.assertNotIn("blind", new[0][0])
        two[1] = house(20, 33, 10, 20, "n", 0)  # its entrance looks into the slit: it is turned round
        new = realmap._glued([two, [lot(h) for h in two], []], free, n, 0, 0, moved)
        self.assertEqual((new[0][1]["side"], new[0][1]["own"][4], new[0][1]["bbox"][1]), ("s", 2, 32))
        for y in range(52, 60):
            free[y][10:40] = b"\2" * 30  # no room in front of the other side: the slit stays, one can go in
        self.assertIsNone(realmap._glued([two, [lot(h) for h in two], []], free, n, 0, 0, moved))

    def test_pieces_of_one_building_look_alike(self):
        keys = [("flats", 26, 13, 5, 0), ("flats", 14, 12, 5, 1), ("boxes", 26, 6, 1, 0)]
        mine = [{"own": q, "bbox": [40 * i, 0, q[1], q[2]], "floors": q[3]} for i, q in enumerate(keys)]
        facade.dress(mine, {}, "", Dice(1))
        self.assertEqual(mine[0]["look"], mine[1]["look"])
        self.assertNotIn("look", mine[2])  # a row of garages keeps its own
        again = [{"own": q, "bbox": [40 * i, 0, q[1], q[2]], "floors": q[3]} for i, q in enumerate(keys)]
        facade.dress(again, {}, "", Dice(1))
        self.assertEqual(mine, again)

    def test_the_look_of_the_data_comes_first(self):
        home = lambda **t: (h := {"own": ("house0", 12, 10, 1, 0), "bbox": [5, 5, 12, 10], "floors": 1}, facade.dress([h], t, "", Dice(1)))[0]["look"]  # noqa: E731
        q = home(**{"building:material": "brick", "building:colour": "#6b3018", "roof:shape": "hipped", "roof:colour": "red"})
        self.assertEqual((q["outer"], q["roof"]), ("walls_exterior_house_02_64", {"type": "hip", "sheet": "roofs_30_09"}))
        self.assertEqual(facade.GROUP[home(**{"building:material": "wood"})["outer"]], "wood")
        self.assertEqual(home(**{"building:colour": "white"})["outer"], "location_shop_mall_01_0")
        self.assertIsNone(facade.colour("no such colour"))
        block = {"own": ("flats", 26, 13, 5, 0), "bbox": [5, 5, 26, 14], "floors": 5}
        facade.dress([block], {"roof:shape": "gabled"}, "", Dice(1))
        self.assertNotIn("type", block["look"]["roof"])  # people walk on it

    def test_every_look_can_be_built(self):
        pl = realmap.own_plan(("house0", 12, 10, 2, 0))
        for wall in facade.COLOUR:
            window, door = facade.REST[facade.GROUP[wall]]
            for kind in set(facade.SHAPES.values()) if wall.endswith("house_02_36") else ("gable",):
                new = {**pl, "style": {**pl["style"], "outer": wall, "window": window, "door_out": door}, "roof": {**pl["roof"], "type": kind, "sheet": "roofs_30_06"}}
                tiles = {t for _, ts in plans.build(new)["squares"].values() for t in ts}
                self.assertIn(plans.wall_set(wall)["N"], tiles)
                self.assertEqual([t for t in tiles if not tileprops.exists(t)], [])

    def test_a_shared_wall_has_no_windows(self):
        from pzwe import house_copy
        self.assertEqual(house_copy._solid(["walls_exterior_house_01_24", "fixtures_windows_01_24", "floors_interior_tilesandwood_01_42"], False, True),
                         ["walls_exterior_house_01_16", "floors_interior_tilesandwood_01_42"])
        self.assertEqual(house_copy._solid(["walls_exterior_house_01_24"], True, False), ["walls_exterior_house_01_24"])  # the other wall keeps its window

    def test_a_balcony_against_the_rooms_next_door_has_a_wall(self):
        from pzwe import house_copy
        floor, north, west, window = "floors_exterior_tilesandstone_01_3", "walls_exterior_house_01_17", "walls_exterior_house_01_16", "walls_exterior_house_01_24"
        self.assertEqual(house_copy._walled([floor, north], [window]), [floor, north, west])
        self.assertEqual(house_copy._walled([floor, west], [west]), [floor, west])

    def test_the_stairs_of_a_block_go_on_to_its_roof(self):
        for turn in range(4):
            p = realmap.own_plan(("flats", 26, 13, 5, turn))
            v = plans.View(p)
            self.assertEqual(plans.check(p)["status"], "ok", plans.check(p))
            doors = [k for k in p["edges"] if k.startswith("5,") and (e := v.edge(*map(int, k.split(",")[1:3]), 5, k[-1])) and e["kind"] == "door" and e["out"]]
            self.assertEqual(len(doors), sum(s["z"] == 4 for s in p["stairs"]))
            self.assertTrue(doors)
            tiles = Counter(t for (x, y, z), (_, ts) in plans.build(p)["squares"].items() if z == 5 for t in ts if "railings" in t)
            self.assertGreater(min(tiles[plangen.RAIL[s]] for s in "NW"), 10)
            on = {(t["x"], t["y"]) for t in p["things"] if t["z"] == 5}
            self.assertTrue(all((x, y, 5) in v.at_ for x, y in on))  # the furniture of a flat does not stand on the roof
        self.assertNotIn("3", realmap.own_plan(("flats", 26, 13, 3, 0))["levels"])  # a low block has none

    def test_a_porch_leaves_the_wall_of_the_house_next_door(self):
        from pzwe import house_copy
        floor, west = "floors_exterior_tilesandstone_01_4", "walls_exterior_house_01_16"
        self.assertEqual(house_copy._laid(["blends_natural_01_21", west], [floor]), [floor, west])
        self.assertEqual(house_copy._laid(["blends_natural_01_21"], [floor]), [floor])

    def test_a_fence_along_a_slanting_street_is_whole(self):
        n = 256
        taken = [bytearray(n) for _ in range(n)]
        for y in range(n):  # the edge of the street goes along the fence, with the teeth a slanting line has on squares
            for x in range(n):
                if 0 <= x - y // 3 - 60 < 8:
                    taken[y][x] = 1
        out = {"yard": [], "lines": []}
        realmap._fences(out, [([(60 + 30 / 3, 30), (60 + 210 / 3, 210)], "wood_low")], [], taken, n, 0, 0)
        self.assertEqual(len(out["lines"]), 1)
        (x0, y0), (x1, y1) = out["lines"][0]["points"][0], out["lines"][0]["points"][-1]
        self.assertGreater(abs(y1 - y0), 165)
        self.assertLessEqual(max(abs(x0 - 70), abs(x1 - 130)), 8)
        out = {"yard": [], "lines": []}  # one that crosses the street stays where it is
        realmap._fences(out, [([(20, 90), (200, 90)], "wood_low")], [], taken, n, 0, 0)
        self.assertEqual({y for q in out["lines"] for _, y in q["points"]}, {90})
        self.assertEqual(len(out["lines"]), 2)

    def test_a_fence_does_not_go_back_along_itself(self):
        for c in ((110, 140), (140, 138), (125, 160)):
            for line in self._fence([(100, 140), (118, 100), c]):
                way = realmap._steps(line)
                self.assertFalse([p for p, q in zip(way, way[2:]) if p == q])

    def test_what_is_left_of_a_cut_fence_does_not_stand_alone(self):
        self.assertEqual(self._fence([(20, 100), (200, 100)], [(20, 90, 80, 20), (112, 90, 90, 20)], what=1), [])  # 12 squares out of 180, between two streets
        self.assertEqual(len(self._fence([(20, 100), (200, 100)], [(60, 90, 20, 20)])), 2)  # a street across it
        self.assertEqual(self._fence([(20, 100), (32, 108)]), [])  # a short one shuts nothing even when it is so on the map
        self.assertEqual(self._fence([(20, 100), (32, 108)], [(10, 90, 9, 20)]), [])  # nor does it with one end at a house
        for (a, b), (c, d), wall in (((62, 108), (70, 101), [(50, 90, 9, 30), (72, 90, 9, 30)]), ((108, 62), (101, 70), [(90, 50, 30, 9), (90, 72, 30, 9)])):
            (line, ) = self._fence([(a, b), (c, d)], wall)  # between two houses it does: straight, from wall to wall
            self.assertEqual(sorted({p[a > b] for p in line}), [59, 72])
            self.assertEqual(len(line), 2)
        self.assertEqual(len(self._fence([(20, 100), (25, 100), (25, 105), (20, 105), (20, 100)])), 1)  # and round a small yard
        self.assertEqual(len(self._fence([(100, 100), (130, 100)], [(109, 90, 3, 20)])), 2)  # a shed in the middle

    def test_a_fence_leaves_the_path_to_the_door(self):
        out = {"yard": [{"kind": "road", "width": 1, "points": [[130, 90], [130, 110]]}], "lines": []}
        realmap._fences(out, [([(110, 100), (150, 100)], "wood_low")], [], [bytearray(256) for _ in range(256)], 256, 0, 0)
        self.assertEqual(len(out["lines"]), 2)
        for q in out["lines"]:
            xs = [v[0] for v in q["points"]]
            self.assertFalse(min(xs) <= 130 <= max(xs), q["points"])

    def test_old_files_of_the_caches_go(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "files").mkdir()
            for name, days in (("a.json", 90), ("b.json", 1), ("c.part", 10), ("files/mine.osm", 400)):
                (d / name).write_text("x")
                os.utime(d / name, (time.time() - days * 86400,) * 2)
            self.assertEqual(leftovers.sweep(d, keep=("files",)), 2)
            self.assertEqual(sorted(f.name for f in d.rglob("*") if f.is_file()), ["b.json", "mine.osm"])

    def test_a_copy_that_fails_brings_the_old_mod_back(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            src, dest = d / "src", d / "me" / "mods" / "WETestCopy"
            for f in (src, dest):
                (f / "42").mkdir(parents=True)
            (src / "42" / "mod.info").write_text("new")
            (dest / "42" / "mod.info").write_text("old")
            true, calls = shutil.copytree, []

            def copy(a, b, *rest, **kw):  # called again for every folder in it
                if Path(b).name == "worlded-new-WETestCopy" and not calls:  # the copy into the game itself
                    calls.append(b)
                    Path(b).mkdir()
                    raise OSError(28, "No space left")
                return true(a, b, *rest, **kw)
            with mock.patch.object(config, "PLAYER_PROFILE", d / "me"), mock.patch.object(config, "ZOMBOID_ROOT", d), mock.patch.object(shutil, "copytree", copy):
                with self.assertRaises(ValueError):
                    editor_api._copy_into_game(src, "WETestCopy")
            self.assertEqual((dest / "42" / "mod.info").read_text(), "old")
            with mock.patch.object(config, "PLAYER_PROFILE", d / "me"), mock.patch.object(config, "ZOMBOID_ROOT", d):
                editor_api._copy_into_game(src, "WETestCopy")
            self.assertEqual((dest / "42" / "mod.info").read_text(), "new")

    def test_a_mod_that_is_held_or_can_not_be_copied_stays_whole(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            src, dest = d / "src", d / "me" / "mods" / "WETestCopy"
            for f in (src, dest):
                (f / "42").mkdir(parents=True)
            (src / "42" / "mod.info").write_text("new")
            (dest / "42" / "mod.info").write_text("old")
            with mock.patch.object(config, "PLAYER_PROFILE", d / "me"), mock.patch.object(config, "ZOMBOID_ROOT", d):
                for what, how in (("rename", OSError(13, "in use")), ("copytree", OSError(28, "No space left"))):
                    with mock.patch.object(Path if what == "rename" else shutil, what, side_effect=how), self.assertRaises(ValueError):
                        editor_api._copy_into_game(src, "WETestCopy")
                    self.assertEqual((dest / "42" / "mod.info").read_text(), "old", what)
                    self.assertEqual([f.name for f in (d / "temp/worlded-backups/game-mods/WETestCopy").iterdir()], [])
                dest.rename(d / "me" / "worlded-aside-WETestCopy")  # the program was closed in the middle
                (d / "me" / "worlded-new-WETestCopy").mkdir()
                editor_api._copy_into_game(src, "WETestCopy")
                self.assertEqual((dest / "42" / "mod.info").read_text(), "new")
                self.assertEqual((next((d / "temp/worlded-backups/game-mods/WETestCopy").iterdir()) / "42/mod.info").read_text(), "old")
                self.assertEqual([f.name for f in (d / "me").iterdir()], ["mods"])
                old = d / "me" / "worlded-aside-WETestCopy"  # an older version that could not be deleted then
                old.mkdir()
                (src / "42" / "mod.info").write_text("newer")
                editor_api._copy_into_game(src, "WETestCopy")
                self.assertEqual((dest / "42" / "mod.info").read_text(), "newer")
                self.assertEqual({(f / "42/mod.info").read_text() for f in (d / "temp/worlded-backups/game-mods/WETestCopy").iterdir()}, {"old", "new"})
                self.assertEqual([f.name for f in (d / "me").iterdir()], ["mods"])

    def test_a_step_back_that_fails_can_be_tried_again(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "p.json"
            f.write_text("{}", encoding="utf-8")
            with mock.patch.object(history, "_file", lambda m: f), mock.patch.object(history, "_cells", lambda t: {(1, 1): [t]}), \
                    mock.patch.object(placement, "check_writable", lambda q: q), mock.patch.object(placement, "write_project_file", lambda q, t: q.write_text(t, encoding="utf-8")), \
                    mock.patch.object(house_copy, "rebuild_cells", side_effect=OSError("disk")):
                with self.assertRaises(OSError):
                    history._switch("x", "{}", '{"a": 1}', "l")
            self.assertEqual(f.read_text(encoding="utf-8"), "{}")

    def test_a_map_that_never_got_into_the_mod_is_noticed(self):
        with tempfile.TemporaryDirectory() as d:
            mod = Path(d) / "M"
            base, out = mod / "worlded-base" / "a", mod / "42" / "media" / "maps" / "M"
            base.mkdir(parents=True)
            out.mkdir(parents=True)
            for f in (base / "1_1.lotheader", base / "1_2.lotheader", out / "1_1.lotheader", out / "9_9.lotheader"):
                f.write_bytes(b"")
            self.assertEqual(bigmap.lost(base), 1)
            (out / "1_2.lotheader").write_bytes(b"")
            self.assertEqual(bigmap.lost(base), 0)

    def test_a_town_moved_keeps_its_border_and_picture(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            old = d / "worlded-base" / "a"
            (old / "pic").mkdir(parents=True)
            (old / "pic" / "0-0-0.png").write_bytes(b"x")
            (old / "town.json").write_text("[[1, 2]]")
            (old / "base.json").write_text(json.dumps({"m": {"cells": [40, 40, 2, 2], "size": 512}, "parts": {}}))
            with mock.patch.object(worldroom, "check_writable", lambda q: q, create=True), mock.patch.object(config, "check_writable", lambda q: q), mock.patch.object(bigmap, "mains", lambda q: {}):
                out = worldroom.base(old, "b", 1, 1)
            self.assertTrue((out / "town.json").exists() and (out / "pic" / "0-0-0.png").exists())


class Footprints(unittest.TestCase):
    def test_only_where_the_map_is_empty(self):
        have = [house(i, (-200 + 20 * i, -100, 10, 10)) for i in range(12)]
        new = [ring(-195 + 20 * i, -98, 10, 10) for i in range(12)]
        far = [ring(2000 + 20 * i, 2000, 10, 10) for i in range(12)]
        got = footprints.add(have, new + far)
        added = [v for v in got if v["id"].startswith("seen/")]
        self.assertEqual(len(added), 12)
        self.assertTrue(all(v["holes"] == [] and v["tags"]["building"] == "yes" for v in added))

    def test_a_hall_and_a_shed_nobody_has_drawn(self):
        k = 1 / 111320  # metres in degrees, on the equator
        box = lambda x, y, w, h: [(x * k, y * k), ((x + w) * k, y * k), ((x + w) * k, (y + h) * k), (x * k, (y + h) * k), (x * k, y * k)]  # noqa: E731
        item = lambda i, tags, **q: {"id": str(i), "tags": tags, "rings": [], "holes": [], **q}  # noqa: E731
        have = [item(i, {"building": "yes"}, rings=[box(20 + 20 * i, 20, 10, 10)]) for i in range(10)]
        have.append(item("two", {"building": "yes"}, rings=[box(20, 40, 5, 5), box(20, 60, 30, 30)]))  # a building of two parts
        road = item("road", {"highway": "primary"}, line=[(20 * k, 210 * k), (300 * k, 210 * k)])
        del road["rings"]
        have += [road, item("pond", {"landuse": "basin"}, rings=[box(20, 240, 60, 60)])]
        hall, shed, there, cars, pool = box(100, 100, 40, 30), box(100, 150, 9, 9), box(25, 65, 20, 20), box(100, 200, 40, 20), box(30, 250, 30, 30)
        have += [item("park", {"leisure": "park"}, rings=[box(120, 240, 60, 60)]), item("dead", {"landuse": "cemetery"}, rings=[box(200, 240, 60, 60)])]
        got = footprints.add(have, [hall, shed, there, cars, pool, box(150, 150, 4, 4), box(140, 260, 9, 9), box(220, 260, 9, 9)])
        self.assertEqual([v["rings"][0] for v in got if v["id"].startswith("seen/")], [hall, shed])
        alone = [box(100, 100, 40, 30), box(140, 260, 9, 9), box(100, 160, 9, 9), box(100, 180, 9, 9), box(100, 200, 9, 9)]  # where few houses are drawn
        got = footprints.add([v for v in have if v["id"] in ("park", "0")], alone)
        self.assertEqual(len([v for v in got if v["id"].startswith("seen/")]), 4)


class Storeys(unittest.TestCase):
    def test_as_in_the_blocks_round_it(self):
        box = lambda x, y, w=40, h=12: [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]  # noqa: E731
        t = lambda n="", year="": {"building": "apartments", **({"building:levels": n} if n else {}), **({"start_date": year} if year else {})}  # noqa: E731
        homes = [(box(60 * i, 0), t("5", "1972")) for i in range(6)] + [(box(60 * i, 100), t("9", "1991-05")) for i in range(6)]
        homes += [(box(100, 50), t("", "1974")), (box(100, 50), t("", "1990")), (box(100, 130), t()), (box(5000, 5000), t()), (box(100, 50, 10, 10), t()),
                  (box(100, 50), {"building": "yes"})]
        realmap._storeys(homes, 1)
        self.assertEqual([v.get(realmap.GUESS) for _, v in homes[12:]], ["5", "9", "9", "9", None, None])
        self.assertTrue(all(realmap.GUESS not in v for _, v in homes[:12]))


class Yards(unittest.TestCase):
    """Blocks of flats joined into one, round a yard or bent: the outline stays, and the yard is not built over."""

    @staticmethod
    def box(x, y, w, h):
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]

    def town(self, ring, holes, tags):
        m = realmap.options(50.0, 25.0)
        f = realmap.frame_of(m)
        back = lambda r: [f.back(x + 128, y + 128) for x, y in r]  # noqa: E731
        q = realmap.convert([{"id": "way/1", "tags": tags, "rings": [back(ring)], "holes": [back(h) for h in holes]},
                             {"id": "way/2", "tags": {"highway": "residential"}, "line": [f.back(20, 60), f.back(236, 60)]}], m)
        x0, y0 = (v * 256 + 128 for v in m["cells"][:2])
        have = []
        for h in q["houses"]:
            x, y, w, k = h["bbox"]
            o = h["own"]
            have += [(x + i - x0, y + j - y0) for i, j in (outline.turn(outline.cells(o[5]), o[1], o[2], o[4]) if len(o) > 5 else ((i, j) for i in range(w) for j in range(k)))]
        return q, have

    def test_flats_and_schools_keep_the_outline(self):
        ring = [(48 * math.cos(math.radians(a)), 48 * math.sin(math.radians(a))) for a in range(0, 361, 10)]
        inner = [(33 * math.cos(math.radians(a)), 33 * math.sin(math.radians(a))) for a in range(0, 361, 10)]
        cases = {"yard": (self.box(-40, -35, 80, 70), [self.box(-26, -21, 52, 42)]), "ring": (ring, [inner]),
                 "horseshoe": ([(-40, -40), (40, -40), (40, 40), (26, 40), (26, -26), (-26, -26), (-26, 40), (-40, 40), (-40, -40)], [])}
        for tags in ({"building": "apartments", "building:levels": "9"}, {"building": "school", "building:levels": "2"}):
            for name, (out, holes) in cases.items():
                with self.subTest(name, tags=tags):
                    q, have = self.town(out, holes, tags)
                    area = outline._area(out) - sum(map(outline._area, holes))
                    self.assertGreater(len(have), .65 * area)
                    self.assertLess(len(have), 1.15 * area)
                    self.assertEqual(len(have), len(set(have)))
                    self.assertFalse([p for p in have if abs(p[0]) < 14 and abs(p[1]) < 14])  # the yard is free
                    self.assertTrue(any("жоден не стоїть" in v for v in q["notes"]))

    def test_a_building_round_a_yard_is_whole(self):
        area = outline.squares(outline.with_yard(self.box(0, 0, 50, 44), [self.box(13, 13, 24, 18)]))
        p = realmap._own_bare("school", 50, 44, 2, [outline.text(area, 44)], 5)
        self.assertEqual({(x, y) for y, r in enumerate(p["levels"]["0"]) for x, v in enumerate(r) if v}, area)
        self.assertEqual(plans.check(p)["status"], "ok")

    def test_a_closed_yard_has_its_door_and_is_no_way_in(self):
        def doors(p):
            v = plans.View(p)
            yard = set().union(*v.yards())
            keys = [k for k, e in p["edges"].items() if e["kind"] == "door" and k.startswith("0,")]
            sides = [{(x, y), (x, y - 1) if s == "N" else (x - 1, y)} for _, x, y, s in ((*map(int, k.split(",")[:3]), k[-1]) for k in keys)]
            out = [q for q in sides if any(v.room(*c, 0) is None for c in q)]
            return sum(bool(q & yard) for q in out), sum(not q & yard for q in out)
        for kind in ("school", "industrial", "shop", "clinic", "warehouse"):
            for box, seed in (((50, 44), 5), ((33, 60), 2), ((21, 37), 3)):
                with self.subTest(kind, box=box):
                    w, h = box
                    area = outline.squares(outline.with_yard(self.box(0, 0, w, h), [self.box(7, 8, w - 14, h - 19)]))
                    p = realmap._own_bare(kind, w, h, 1, [outline.text(area, h)], seed)
                    yard, street = doors(p)
                    self.assertGreaterEqual(yard, 1)
                    self.assertGreaterEqual(street, 2 if len(area) > plans.BIG_HALL else 1)
                    self.assertEqual(plans.check(p)["status"], "ok", plans.check(p))

    def test_a_yard_door_alone_lets_nobody_in(self):
        area = outline.squares(outline.with_yard(self.box(0, 0, 21, 21), [self.box(7, 7, 7, 7)]))
        p = plans.clean({"name": "x", "w": 21, "h": 21, "rooms": [{"name": "hall"}], "stairs": [], "things": [],
                         "levels": {"0": [[int((x, y) in area) for x in range(21)] for y in range(21)]},
                         "edges": {"0,10,7,N": {"kind": "door"}}, "style": {}, "roof": {"type": "flat"}})
        self.assertFalse(plans.reach(plans.View(p))[0])
        self.assertEqual(len(plans.reach(plans.View(plans.auto_openings(p)))[0]), len(area))

    def test_no_room_one_square_wide(self):
        g = {(x, y): "hall" if y < 2 else "classroom#1" for x in range(20) for y in range(3)} | {(x, y): "classroom#1" for x in range(6) for y in range(2, 6)}
        plangen._tails(g)
        self.assertEqual({q for q, k in g.items() if k != "hall"}, {(x, y) for x in range(6) for y in range(2, 6)})

    def test_no_pole_beside_a_block(self):
        for kind, w, h in (("flats", 3, 5), ("flats", 6, 9), ("home", 5, 5), ("shop", 6, 12)):
            taken = [bytearray(80) for _ in range(80)]
            self.assertFalse(realmap._own({"houses": [], "lots": [], "yard": []}, {}, kind, 9, (30, 30, w, h), taken, 80, 0, 0, None, random.Random(1)))

    def test_a_long_outline_in_parts(self):
        self.assertEqual([tuple(map(round, outline._box(r))) for r in outline.lengths(self.box(0, 0, 90, 12), 3)], [(0, 0, 30, 12), (30, 0, 60, 12), (60, 0, 90, 12)])

    def test_the_last_look(self):
        ground = [bytearray(60) for _ in range(60)]
        for r in ground:
            r[20:26] = b"\1" * 6
            r[50:60] = b"\3" * 10
        boxes = [(2, 2, 10, 10), (15, 2, 10, 10), (45, 2, 10, 10), (8, 8, 10, 10), (30, 30, 10, 10)]
        out = {"houses": [{"bbox": (100 + x, 200 + y, w, h)} for x, y, w, h in boxes], "lots": [(99 + x, 199 + y, w + 2, h + 2) for x, y, w, h in boxes], "notes": []}
        realmap._review(out, ground, 100, 200)
        self.assertEqual([h["bbox"][:2] for h in out["houses"]], [(102, 202), (130, 230)])
        self.assertEqual(len(out["lots"]), 2)
        self.assertEqual(out["notes"], ["Перевірка прибрала будинки, що стояли не на місці: на дорозі 1, у воді 1, в іншому будинку 1"])
        self.assertEqual(i18n_en.tr(out["notes"][0]).count("1"), 3)
        self.assertNotRegex(i18n_en.tr(out["notes"][0]), "[а-яі]")


if __name__ == "__main__":
    unittest.main()
