"""What a town remembers of its houses, corrections of one building, a part of the town made anew."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import quarter, realmap  # noqa: E402


def house(x, y, w=10, h=10, **q):
    return {"bbox": [x, y, w, h], "own": ["house", w, h, 1, 0], "side": "s", "floors": 1, "type": "home", **q}


def ring(x, y, w=10, h=10):
    return [x, y, x + w, y, x + w, y + h, x, y + h]


def town(**more):
    rows = [(house(100, 100), ["way/1"]), (house(1020, 500), ["way/2"]), (house(1500, 500), ["way/3"])]
    return {"at": [0, 0], "fix": {}, "facts": {}, "houses": [h for h, _ in rows], "of": [of for _, of in rows],
            "real": {"way/1": [ring(100, 100), 0, .95], "way/2": [ring(1020, 500), 5, .8], "way/3": [ring(1500, 500, 30, 30), 12, .4], "way/4": [ring(300, 300, 20, 20), -1, 0]}, **more}


class Fixes(unittest.TestCase):
    def item(self):
        return {"id": "way/1", "rings": [[(0, 0), (1, 0), (1, 1), (0, 0)]], "tags": {"building": "yes", "height": "9", "shop": "books", "building:colour": "red"}}

    def test_a_building_as_a_person_says(self):
        v = self.item()
        self.assertIs(realmap.mended(v, None), v)
        self.assertIsNone(realmap.mended(v, {"gone": True}))
        t = realmap.mended(v, {"kind": "flats", "floors": 5, "front": "e"})["tags"]
        self.assertEqual((t["building"], t["building:levels"], t[realmap.FRONT], t["building:colour"]), ("apartments", "5", "e", "red"))
        self.assertNotIn("shop", t)
        self.assertNotIn("height", t)
        self.assertEqual(v["tags"]["building"], "yes")  # the data stay as they were

    def test_what_a_correction_may_be(self):
        self.assertEqual(realmap.fixed({"gone": True, "floors": 3}), {"gone": True})
        self.assertEqual(realmap.fixed({"kind": None, "floors": "4", "front": ""}), {"floors": 4})
        for bad in ({"kind": "castle"}, {"floors": 99}, {"front": "up"}):
            with self.assertRaises(ValueError):
                realmap.fixed(bad)

    def test_the_side_a_person_wants(self):
        out = {"fronts": [(50, 50, 8, "e")]}
        self.assertEqual(realmap._told(out, (45, 45, 10, 10)), "e")
        self.assertIsNone(realmap._told(out, (145, 45, 10, 10)))


class Mix(unittest.TestCase):
    def mix(self, some, fresh, hot=(), blocks=("0-0",)):
        return quarter._mix(some, {"fix": {}, **fresh}, set(blocks), set(hot), 0, 0)

    def test_only_the_block_is_new(self):
        new = [(house(104, 100), ["way/1"]), (house(1024, 500), ["way/2"]), (house(1504, 500), ["way/3"])]
        out, n = self.mix(town(), {"houses": [h for h, _ in new], "of": [of for _, of in new], "real": {"way/1": [ring(100, 100), 4, .9]}})
        where = {of[0]: h["bbox"][0] for h, of in zip(out["houses"], out["of"])}
        self.assertEqual(where, {"way/1": 104, "way/2": 1020, "way/3": 1500})  # way/2 lies over the edge: as it was
        self.assertEqual(n, 1)
        self.assertEqual(out["real"]["way/1"][1], 4)
        self.assertEqual(out["real"]["way/3"][1], 12)

    def test_a_building_that_is_gone_can_come_back(self):
        out, _ = self.mix(town(), {"fix": {"way/1": {"gone": True}}, "houses": [], "of": [], "real": {}}, hot=["way/1"])
        self.assertNotIn(["way/1"], out["of"])
        self.assertNotIn("way/1", out["real"])
        self.assertEqual(out["gone"]["way/1"], [100, 100, 110, 110])
        self.assertEqual(quarter.spot(out, "way/1"), [100, 100, 10, 10])
        back, _ = self.mix(out, {"houses": [house(100, 100)], "of": [["way/1"]], "real": {"way/1": [ring(100, 100), 0, 1]}}, hot=["way/1"])
        self.assertIn(["way/1"], back["of"])
        self.assertNotIn("gone", back)

    def test_all_the_pieces_of_a_building_stay_or_none(self):
        some = town()
        for x in (900, 950, 1020):  # a long block in three pieces, the last of them over the edge
            some["houses"].append(house(x, 700))
            some["of"].append(["way/9"])
        out, _ = self.mix(some, {"houses": [house(901, 700), house(951, 700)], "of": [["way/9"], ["way/9"]], "real": {}})
        self.assertEqual(sorted(h["bbox"][0] for h, of in zip(out["houses"], out["of"]) if of == ["way/9"]), [900, 950, 1020])
        out, _ = self.mix(some, {"houses": [house(901, 700)], "of": [["way/9"]], "real": {}}, hot=["way/9"])
        self.assertEqual([h["bbox"][0] for h, of in zip(out["houses"], out["of"]) if of == ["way/9"]], [901])

    def test_a_new_house_never_lies_on_one_that_stays(self):
        some = town()
        some["houses"][1]["bbox"][0] = 1012
        out, _ = self.mix(some, {"houses": [house(1005, 500)], "of": [["way/9"]], "real": {}})
        self.assertNotIn(["way/9"], out["of"])


class Shown(unittest.TestCase):
    def setUp(self):
        self.p = {"mod_id": "T", "new_map": {"cells": [0, 0, 8, 8], "real": {"lat": 1}, "kept": town(houses=[], of=[])}}

    def test_the_worst_first(self):
        r = quarter.doubtful(self.p)
        self.assertEqual([q["id"] for q in r["rows"]], ["way/4", "way/3", "way/2"])
        self.assertEqual([q["state"] for q in r["rows"]], ["lost", "off", "near"])
        self.assertEqual([q["id"] for q in quarter.doubtful(self.p, what="lost")["rows"]], ["way/4"])
        self.assertEqual(len(quarter.doubtful(self.p, 1, 1)["rows"]), 1)

    def test_outlines_of_a_place(self):
        self.assertEqual([r[0] for r in quarter.outlines(self.p, [90, 90, 50, 50])["rings"]], ["way/1"])

    def test_a_town_that_was_moved(self):
        self.p["new_map"]["cells"][0] = 2
        self.assertEqual(quarter.at(self.p, 512 + 105, 105)["id"], "way/1")
        self.assertIsNone(quarter.at(self.p, 105, 105))

    def test_counts(self):
        a = quarter.about(self.p)
        self.assertEqual((a["known"], a["small"], dict(a["counts"])), (True, True, {"ok": 1, "near": 1, "off": 1, "lost": 1}))
        self.assertFalse(quarter.about({"mod_id": "T", "new_map": {"cells": [0, 0, 8, 8], "real": {"lat": 1}}})["known"])

    def test_a_small_town_has_the_usual_buttons(self):
        with self.assertRaises(ValueError):
            quarter.correct(self.p, "way/1", {"gone": True})


if __name__ == "__main__":
    unittest.main()
