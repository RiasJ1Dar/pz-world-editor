"""roads.strip with another width at the end: a highway that turns into a street narrows step by step."""
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import roads  # noqa: E402


class Wedge(unittest.TestCase):
    def test_narrows_evenly(self):
        for pts, axis in (([[0, 0], [60, 0]], 0), ([[0, 0], [0, 60]], 1)):
            wide = Counter(q[axis] for q in roads.strip(pts, 16, narrow=6))
            row = [wide[i] for i in range(2, 58)]
            self.assertAlmostEqual(row[0], 16, delta=2)
            self.assertAlmostEqual(row[-1], 6, delta=2)
            self.assertLessEqual(max(abs(a - b) for a, b in zip(row, row[1:])), 2)  # no steps
            self.assertTrue(all(b <= a + 1 for a, b in zip(row, row[1:])))

    def test_the_same_width_changes_nothing(self):
        pts = [[0, 0], [30, 0], [30, 30]]
        self.assertEqual(roads.strip(pts, 8), roads.strip(pts, 8, narrow=8))


if __name__ == "__main__":
    unittest.main()
