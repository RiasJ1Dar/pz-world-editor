"""Zombies of a new map: as many as the game has among as many houses (crowd.py), and the old maps in the new numbers."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pzwe import basecell, convert, crowd, lotbin  # noqa: E402
from pzwe.lotsrc import Room  # noqa: E402


def cell(d: Path, cx: int, cy: int, rooms=()) -> None:
    h = basecell.blank_header()
    h.rooms = [Room("bedroom", z, [r], []) for z, r in rooms]
    (d / f"{cx}_{cy}.lotheader").write_bytes(lotbin.header_bytes(h))


class Crowd(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)

    def test_nobody_lives_in_a_field(self):
        cell(self.d, 10, 10)
        self.assertEqual(crowd.numbers(self.d, 10, 10), bytes(1024))
        few = crowd.numbers(self.d, 10, 10, wild=True)
        self.assertTrue(20 < sum(few) < 90, sum(few))

    def test_a_street_of_houses_and_a_quarter_of_flats(self):
        cell(self.d, 10, 10, [(0, (x, y, 10, 10)) for x in range(4, 120, 24) for y in range(4, 250, 24)])
        cell(self.d, 11, 10, [(z, (x, y, 24, 24)) for z in range(9) for x in range(4, 220, 40) for y in range(4, 220, 40)])
        a, b = crowd.numbers(self.d, 10, 10), crowd.numbers(self.d, 11, 10)
        near = [a[i * 32 + j] for i in range(2, 13) for j in range(2, 30)]
        self.assertTrue(1.2 < sum(near) / len(near) < 1.8, sum(near) / len(near))
        self.assertEqual({a[i * 32 + j] for i in range(18, 29) for j in range(32)}, {0})  # the field between them
        self.assertTrue(any(a[31 * 32 + j] for j in range(32)))  # the flats across the line of the cells count
        flats = [b[i * 32 + j] for i in range(3, 26) for j in range(3, 26)]
        self.assertTrue(2.8 < sum(flats) / len(flats) < 3.2, sum(flats) / len(flats))
        self.assertLessEqual(max(a + b), crowd.MOST)

    def test_the_setting(self):
        cell(self.d, 10, 10, [(0, (x, y, 14, 14)) for x in range(4, 230, 24) for y in range(4, 230, 24)])
        none, usual, many = (crowd.numbers(self.d, 10, 10, z) for z in (0, 90, 255))
        self.assertEqual(none, bytes(1024))
        self.assertAlmostEqual(sum(many) / sum(usual), 255 / 90, delta=.2)
        self.assertEqual(usual, crowd.numbers(self.d, 10, 10, 90))  # the same every time

    def test_rooms_under_the_ground_do_not_count(self):
        cell(self.d, 10, 10, [(-1, (4, 4, 60, 60))])
        self.assertEqual(crowd.numbers(self.d, 10, 10), bytes(1024))

    def test_written_to_the_finished_cells_with_the_paint_on_top(self):
        cell(self.d, 10, 10, [(0, (100, 100, 60, 60))])
        p = {"mod_id": "x", "new_map": {"cells": [10, 10, 1, 1], "zombies": 90, "base": "blank"}, "density": {"paint": {"320,320": 9}}}
        f = self.d / "10_10.lotheader"
        t = f.stat().st_mtime_ns
        self.assertEqual(crowd.write(p, self.d), 1)
        end = f.read_bytes()[-1024:]
        self.assertEqual((end[0], end[1], end[14 * 32 + 14] > 0, f.stat().st_mtime_ns), (9, 0, True, t))
        self.assertEqual(crowd.write(p, self.d), 0)

    @unittest.skipUnless((basecell.GAME_MAPS / "Muldraugh, KY" / "31_45.lotheader").exists(), "no game")
    def test_a_town_of_the_game_comes_out_as_it_is(self):
        d = basecell.GAME_MAPS / "Muldraugh, KY"
        cells = [(x, y) for x in (30, 31, 32) for y in (44, 45, 46)]
        ours = sum(sum(crowd.numbers(d, *c)) for c in cells)
        game = sum(sum((d / f"{x}_{y}.lotheader").read_bytes()[-1024:]) for x, y in cells)
        self.assertTrue(.5 < ours / game < 1.5, (ours, game))


class Old(unittest.TestCase):
    def test_the_numbers_of_b41_become_those_of_b42(self):
        for old, new in ((0, 0), (16, 0), (48, 1), (112, 2), (208, 3), (255, 4)):
            with self.subTest(old):
                c = SimpleNamespace(cx=0, cy=0, density=bytes([old]) * 900)
                text = convert._density({(0, 0): c}, 0, 0)
                self.assertEqual(max(map(int, text[text.index("{") + 1:text.rindex("}")].split())), new)


if __name__ == "__main__":
    unittest.main()
