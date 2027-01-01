"""Small things of a town (pzwe/streetside.py)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pzwe import osm, streetside, tileprops  # noqa: E402
from pzwe.dice import Dice  # noqa: E402

N = 96


def town(spots=(), belts=(), houses=(), paint=None):
    """A street 8 wide from west to east, free ground round it. -> what was put, the map, the counts"""
    taken = [bytearray(1 if 40 <= y < 48 else 0 for _ in range(N)) for y in range(N)]
    if paint:
        paint(taken)
    out = {"decor": [], "houses": list(houses)}
    had = streetside.place(out, list(spots), list(belts), taken, N, 1000, 2000, 500, Dice(1))
    return out["decor"], taken, had


class Kinds(unittest.TestCase):
    def test_what_a_point_is(self):
        for tags, kind in (({"highway": "traffic_signals"}, "light"), ({"highway": "bus_stop"}, "stop"), ({"amenity": "bench"}, "bench"), ({"amenity": "recycling"}, "dumpster"),
                           ({"leisure": "playground"}, "play"), ({"historic": "monument"}, "statue"), ({"highway": "crossing"}, None), ({"shop": "bakery"}, None),
                           ({"emergency": "fire_hydrant", "fire_hydrant:type": "underground"}, None)):
            self.assertEqual(streetside.kind(tags), kind, tags)

    def test_every_picture_is_in_the_game(self):
        g = streetside
        names = {g.POLE, *g.BENCH.values(), *g.DUMPSTER.values(), *g.ONE.values(), *(q[3] for q in g.SWINGS), *(g.PARK + q for q in g.PLAY if q != "swings"),
                 *(f"lighting_outdoor_01_{v}" for d in (g.LAMP, *g.LIGHT) for v in d.values())}
        self.assertEqual([t for t in sorted(names) if not tileprops.exists(t)], [])

    def test_the_map_is_asked_for_them(self):
        q = osm._query((49.5, 25.5, 49.6, 25.6))
        for word in ("traffic_signals", "playground", "monument", "artwork", "fire_hydrant"):
            self.assertIn(word, q)


class Place(unittest.TestCase):
    def test_traffic_lights_stand_on_both_sides_of_the_street(self):
        decor, taken, had = town([("light", (50, 44))])
        self.assertEqual(had, {"light": 2})
        self.assertEqual(sorted(v["y"] - 2000 for v in decor), [39, 48])
        self.assertEqual({q[2] for v in decor for q in v["parts"]}, {0, 1})
        self.assertTrue(all(taken[v["y"] - 2000][v["x"] - 1000] == 2 for v in decor))

    def test_one_crossing_has_one_pair(self):
        self.assertEqual(town([("light", (50 + i, 44)) for i in (0, 4, 8)])[2], {"light": 2})

    def test_a_stop_is_a_bench_and_a_bin(self):
        decor, _, had = town([("stop", (30, 38))])
        self.assertEqual(had, {"stop": 1})
        self.assertEqual({v["tile"] for v in decor}, {streetside.BENCH["S"], streetside.ONE["bin"]})

    def test_nothing_stands_on_a_street_or_on_another_thing(self):
        belts = [([[(4, 55), (90, 55), (90, 92), (4, 92)]], [], {"leisure": "park"}), ([[(10, 60), (34, 60), (34, 84), (10, 84)]], [], {"leisure": "playground"})]

        def path(taken):
            for x in range(4, 90):
                taken[57][x] = 4
        some = [(k, (7 * i % N, 11 * i % N)) for i, k in enumerate([*streetside.REACH, "play"] * 4)]
        decor, taken, had = town(some, belts, paint=path)
        self.assertGreaterEqual(had["play"], 1)
        self.assertGreater(had["bench"], 2)
        at = [(v["x"] - 1000 + i, v["y"] - 2000 + j) for v in decor for i, j in {(q[0], q[1]) for q in v["parts"]}]
        self.assertEqual(len(at), len(set(at)))
        self.assertTrue(all(taken[y][x] == 2 and not 40 <= y < 48 and (y != 57) for x, y in at))
        self.assertEqual(decor, town(some, belts, paint=path)[0])

    def test_benches_by_the_entrances_of_flats(self):
        h = {"own": ["flats", 46, 13, 5, 0], "floors": 5, "side": "s", "bbox": [1020, 2012, 46, 13]}

        def house(taken):
            for y in range(12, 25):
                for x in range(20, 66):
                    taken[y][x] = 2
        decor, _, had = town(houses=[h], paint=house)
        self.assertEqual(had, {"home": 2})
        doors = [x - 1000 for (x, _), _ in streetside.entrances(h)]
        self.assertEqual({v["tile"] for v in decor}, {streetside.BENCH["S"]})
        for v, x in zip(sorted(decor, key=lambda v: v["x"]), doors):
            self.assertTrue(all(v["x"] - 1000 + i != x for i in (0, 1)))  # the way out stays free
        self.assertEqual(streetside.entrances({**h, "floors": 2}), [])


if __name__ == "__main__":
    unittest.main()
