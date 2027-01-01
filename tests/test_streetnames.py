"""The names of streets for the map of the game (pzwe/streetnames.py)."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pzwe import newmap, streetnames as sn  # noqa: E402

OWN = {"cells": [10, 10, 2, 2], "ground": "grass", "alone": True}


class Names(unittest.TestCase):
    def test_short(self):
        self.assertEqual(sn.short("вулиця Івана Франка"), "вул. Івана Франка")
        self.assertEqual(sn.short("проспект Степана Бандери"), "просп. Степана Бандери")
        self.assertEqual(sn.short("High Street"), "High St")

    def test_ways_of_one_street_are_one(self):
        q = sn.chain([("A", 6, [(0, 0), (50, 0)]), ("B", 4, [(50, 0), (50, 40)]), ("A", 6, [(90, 0), (50, 0)]), ("A", 6, [(90, 0), (90, 30)]), ("A", 6, [(200, 0), (240, 0)])])
        self.assertEqual(len(q), 3)
        self.assertIn(sorted([[0, 0], [50, 0], [90, 0], [90, 30]]), [sorted(v[2]) for v in q])

    def test_a_ring_ends(self):
        self.assertEqual(len(sn.chain([("A", 6, [(0, 0), (50, 0), (50, 50)]), ("A", 6, [(50, 50), (0, 50), (0, 0)])])), 1)

    def test_split_at_the_cells(self):
        q = sn.split([(200, 10), (800, 10)], lambda x, y: x // 256 == 1)
        self.assertEqual([[tuple(round(v) for v in p) for p in part] for part in q], [[(256, 10), (512, 10)]])
        self.assertEqual(len(sn.split([(200, 10), (300, 10), (200, 20)], lambda x, y: x < 256)), 2)

    def test_a_long_street_is_cut_for_the_game(self):
        root = ElementTree.fromstring(sn.to_xml([["Тиха \"5\" & <b>", 6, [(i, i % 2) for i in range(500)]]], "mark").encode())
        self.assertEqual({s.get("name") for s in root}, {"Тиха \"5\" & <b>"})
        many = [list(s.iter("point")) for s in root]
        self.assertTrue(all(2 <= len(v) <= sn.POINTS for v in many))
        self.assertEqual(sum(len(v) - 1 for v in many), 499)

    def test_what_the_game_hides(self):
        self.assertEqual(sn.hides({(10, 10)}), set())
        self.assertTrue(sn.hides({(x, y) for x in (10, 11) for y in (10, 11)}))


class Write(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        for x in (10, 11):
            for y in (10, 11):
                (self.d / f"{x}_{y}.lotheader").write_bytes(b"")

    def names(self, p):
        t = sn.text(self.d, p, "mark")
        return sorted(s.get("name") for s in ElementTree.fromstring(t.encode())) if t else None

    def test_a_town_and_a_street_of_the_person(self):
        p = {"mod_id": "T", "new_map": {**OWN, "names": [["вул. Тиха", 6, [[10, 10], [200, 10]]], ["за краєм", 6, [[900, 10], [999, 10]]], ["мала", 6, [[1, 1], [5, 1]]]]},
             "lines": [{"kind": "road", "name": "Моя", "width": 8, "points": [[2600, 2600], [2700, 2600]]}, {"kind": "fence", "name": "ні", "points": [[2600, 2600], [2700, 2600]]}]}
        self.assertEqual(self.names(p), ["Моя", "вул. Тиха"])
        self.assertIn('x="2570.0"', sn.text(self.d, p, "mark"))

    def test_names_of_the_game_come_back(self):
        game = (("Oak St", 8, [(2600.0, 2750.0), (4000.0, 2750.0)]),)
        with mock.patch.object(sn, "of_game", lambda f: game):
            self.assertEqual(self.names({"mod_id": "T"}), ["Oak St"])
            self.assertIsNone(self.names({"mod_id": "T", "new_map": OWN}))  # a world of its own has nothing below it
            self.assertIsNone(self.names({"mod_id": "T", "new_map": {**OWN, "alone": False}}))  # the land is new

    def test_nothing_to_write(self):
        self.assertIsNone(self.names({"mod_id": "T", "new_map": OWN}))

    def test_the_file_of_a_converted_map_stays(self):
        p = {"mod_id": "T", "name": "T", "lines": [{"kind": "road", "name": "Моя", "width": 8, "points": [[2600, 2600], [2700, 2600]]}]}
        newmap.write(self.d, p)
        f = self.d / sn.FILE
        self.assertIn("Моя", f.read_text("utf8"))
        newmap.write(self.d, {**p, "lines": []})
        self.assertNotIn("Моя", f.read_text("utf8") if f.exists() else "")
        f.write_text("<streets/>", "utf8")
        newmap.write(self.d, p)
        self.assertEqual(f.read_text("utf8"), "<streets/>")


if __name__ == "__main__":
    unittest.main()
