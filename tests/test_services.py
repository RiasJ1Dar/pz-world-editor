"""Institutions of a real town: compared with the finished map, given to the right buildings; churches; the stops of a round in the game."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import churches, needs, plans, realmap, services, tour  # noqa: E402

SQUARE = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]


def ring(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]


class Services(unittest.TestCase):
    def test_a_place_drawn_twice_counts_once(self):
        items = [{"tags": {"amenity": "place_of_worship", "building": "church", "name": "А"}, "rings": [ring(100, 100, 20, 30)]},
                 {"tags": {"amenity": "place_of_worship"}, "at": (110, 110)},
                 {"tags": {"amenity": "school"}, "at": (200, 200)},
                 {"tags": {"amenity": "bench"}, "at": (50, 50)},
                 {"tags": {"amenity": "police"}, "at": (2, 2)}]  # at the edge: not built there
        got = services.places(items, lambda p: p, 256)
        self.assertEqual(sorted(q[0] for q in got), ["church", "school"])
        self.assertIn("А", [q[5] for q in got])

    def test_what_is_lost_is_said(self):
        p = {"mod_id": "x", "new_map": {"cells": [40, 40, 1, 1], "real": {"places": [["church", 100, 100, 20, 30, "Б"], ["police", 200, 200, 1, 1, ""], ["fuel", 20, 20, 1, 1, ""]]}}}
        o = 40 * services.C
        there = {(40, 40): [((o + 98, o + 100, 22, 30), {"church"}), ((o + 195, o + 195, 12, 12), {"bedroom"})]}
        with mock.patch.object(services, "_rooms", return_value=there):
            r = services.check(p, Path("."))
        self.assertEqual(r["kinds"], {"church": [1, 1], "police": [1, 0], "fuel": [1, 0]})
        self.assertEqual({v["need"]: v["why"] for v in r["lost"]}, {"police": "other", "fuel": "none"})
        said = services.notes(r)
        self.assertIn("церква 1/1", said[0])
        self.assertIn(f"{o + 200}, {o + 200}", said[1])
        self.assertEqual(services.notes({"kinds": {}, "lost": []}), [])


class Grounds(unittest.TestCase):
    def test_the_largest_building_of_the_grounds_is_the_institution(self):
        homes = [(ring(10, 10, 8, 8), {"building": "yes"}), (ring(30, 10, 20, 12), {"building": "yes"}), (ring(60, 60, 40, 40), {"building": "yes"})]
        land = ([ring(0, 0, 55, 40)], [], {"amenity": "police"})
        got = realmap._grounds(homes, [land], [])
        self.assertEqual(got, [((40, 16), "services", "police")])

    def test_grounds_with_their_building_named_add_nothing(self):
        homes = [(ring(10, 10, 8, 8), {"building": "yes", "amenity": "police"}), (ring(30, 10, 20, 12), {"building": "yes"})]
        self.assertEqual(realmap._grounds(homes, [([ring(0, 0, 55, 40)], [], {"amenity": "police"})], []), [])

    def test_garages_are_no_police(self):
        got = realmap._grounds([(ring(10, 10, 8, 8), {"building": "garages"})], [([ring(0, 0, 40, 40)], [], {"amenity": "police"})], [])
        self.assertEqual(got, [((20, 20), "services", "police")])

    def test_only_what_needs_a_hall_stays_off_the_ground_floor_of_flats(self):
        self.assertFalse({"police", "library", "bank", "medical"} & needs.HEAVY)
        self.assertLessEqual({"fuel", "fire"}, needs.HEAVY)


class Churches(unittest.TestCase):
    def test_every_size_can_be_built(self):
        for w, h in ((8, 10), (10, 16), (12, 20), (20, 12), (16, 30)):
            for seed in (1, 2):
                with self.subTest(size=(w, h), seed=seed):
                    p = churches.design(w, h, seed)
                    r = plans.check(p)
                    self.assertFalse(r.get("warnings"), r.get("warnings"))
                    self.assertIn("church", {q["name"] for q in p["rooms"]})

    def test_the_cross_is_put_on_once(self):
        p = churches.crown(churches.design(12, 20, 1))
        self.assertEqual(churches.crown(p), p)

    def test_a_church_of_the_town_is_such_a_church(self):
        p = realmap._own_bare("office+church", 12, 20, 1, [], 5)
        self.assertEqual(p, churches.design(12, 20, 5))
        self.assertNotIn("church", {q["name"] for q in realmap._own_bare("office+police", 12, 20, 1, [], 5)["rooms"]})


class Tour(unittest.TestCase):
    HOUSES = [{"box": (0, 0, 9, 9), "names": {"bedroom", "livingroom"}, "top": 1, "mid": {"livingroom": (5, 5)}},
              {"box": (300, 0, 9, 9), "names": {"church"}, "top": 0, "mid": {"church": (305, 5)}},
              {"box": (900, 0, 9, 9), "names": {"church"}, "top": 0, "mid": {"church": (905, 5)}},
              {"box": (400, 0, 9, 9), "names": {"hall", "bedroom", "policeoffice"}, "top": 8, "mid": {"hall": (404, 4), "policeoffice": (406, 4)}}]

    def test_each_kind_once_and_far_apart(self):
        with mock.patch.object(tour, "buildings", return_value=self.HOUSES):
            got = tour.stops(Path("."))
        self.assertEqual(sorted(q["kind"] for q in got), ["church", "home", "tall"])
        self.assertEqual(next(q["x"] for q in got if q["kind"] == "church"), 905)

    def test_the_game_s_own_houses_by_the_link_road_are_not_the_town(self):
        with mock.patch.object(tour, "buildings", return_value=self.HOUSES):
            got = tour.stops(Path("."), town_cells={(0, 0), (1, 0)})
            self.assertEqual(next(q["x"] for q in got if q["kind"] == "church"), 305)
            self.assertEqual(len(tour.stops(Path("."), town_cells={(9, 9)})), 3)  # nothing stands in the town: the rest will do

    def test_a_town_with_nothing_to_look_at(self):
        with mock.patch.object(tour, "buildings", return_value=[{**self.HOUSES[0], "top": 2, "rooms": {}}]), mock.patch.object(tour, "_is", return_value=None):
            self.assertEqual(tour.stops(Path(".")), [])

    def test_stopped_before_the_first_look(self):
        g = mock.Mock(cmd=mock.Mock(return_value={"ok": True, "answer": ""}), shot=mock.Mock(return_value={}))
        self.assertEqual(tour._look(g, "a", {"kind": "home", "x": 1, "y": 1, "z": 0, "top": 0}, 0, lambda: True)["problems"], ["loading"])

    def test_nothing_goes_into_a_cell_the_town_does_not_have(self):
        taken = [[0] * 512 for _ in range(512)]
        taken[300][300] = 1
        realmap._outside({"shape": ["11", "10"]}, taken, 512)
        self.assertEqual((taken[255][300], taken[300][255], taken[300][256], taken[300][300], taken[511][511]), (0, 0, 3, 1, 3))

    def test_an_answer_of_the_game_is_read(self):
        s = tour.read("at=5,5|squares=3249|nofloor=2|stairs=3|badstairs=1|where=5,6,0;|containers=9|empty=4|items=20|cars=1|zombies=7|fps=60|rooms=church:2:0;-:1:3;")
        self.assertEqual((s["bad_stairs"], s["where"], s["rooms"]["church"]), (1, [[5, 6, 0]], [2, 0]))
        self.assertEqual(tour.problems({**s, "kind": "church", "top": 0}), ["stairs", "loot"])
        self.assertEqual(tour.problems({**tour.read(""), "kind": "home", "top": 0}), ["loading"])

    def test_the_finished_map_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(tour.stops(Path(d)), [])


if __name__ == "__main__":
    unittest.main()
