import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import drawn, lotbin, roads  # noqa: E402


class Drawn(unittest.TestCase):
    P = {"mod_id": "x", "lines": [roads.make({"kind": "road", "points": [[10240, 9800], [10280, 9800]], "width": 6})]}

    def test_compares_what_the_game_has(self):
        want = {(1, 2, 0): ["blends_street_01_85", "blends_natural_01_22"], (3, 2, 0): ["street_curbs_01_11"]}
        good = {"sq 1,2,0": "blends_street_01_85,f_bushes_1_3", "sq 3,2,0": "street_curbs_01_11"}
        self.assertEqual(drawn.result(want, good), {"ok": True, "squares": 2, "right": 2})
        self.assertFalse(drawn.result(want, {**good, "sq 3,2,0": "x"})["ok"])

    def test_squares_the_game_has_not_loaded(self):
        want = {(1, 2, 0): ["a"], (3, 2, 0): ["b"]}
        self.assertEqual(drawn.result(want, {"sq 1,2,0": "a", "sq 3,2,0": "nil"}), {"ok": True, "squares": 1, "right": 1})
        self.assertFalse(drawn.result(want, {})["ok"])

    def test_empty_project(self):
        self.assertFalse(drawn.has_any({"mod_id": "x"}))
        self.assertFalse(drawn.has_any({"mod_id": "x", "ground": {}, "lines": []}))

    def test_nothing_built_is_not_a_crash(self):
        with mock.patch.object(lotbin, "load", side_effect=AssertionError):
            at, want = drawn.spots(self.P, Path("nowhere"))
        self.assertEqual(len(at), 3)
        self.assertTrue(want)


if __name__ == "__main__":
    unittest.main()
