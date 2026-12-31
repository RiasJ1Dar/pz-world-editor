"""The quick ways of counting squares (a row as one number) give the same as the plain ones."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import outline, roads  # noqa: E402


def _squares(rows: dict, west: int) -> set:
    return {(west + i, y) for y, r in rows.items() for i in range(r.bit_length()) if r >> i & 1}


class Quick(unittest.TestCase):
    def setUp(self):
        self.r = random.Random(7)

    def test_rows_of_a_street(self):
        for n in range(150):
            pts = [(self.r.randint(-40, 60), self.r.randint(-40, 60)) for _ in range(self.r.randint(2, 6))]
            if n % 3 == 0:  # streets along the axes have full corners
                pts = [p for a, b in zip(pts, pts[1:]) for p in (a, (b[0], a[1]))] + pts[-1:]
            for width, curve, narrow in ((1, False, 0), (4, True, 0), (7, False, 0), (9, True, 3)):
                with self.subTest(pts=pts, width=width, curve=curve, narrow=narrow):
                    rows = roads.runs(pts, width, curve, narrow)
                    self.assertEqual({(x, y) for y, a, b in rows for x in range(a, b + 1)}, roads.strip(pts, width, curve, narrow))
                    self.assertEqual(len({(y, a) for y, a, _ in rows}), len(rows))

    def test_rows_of_an_outline(self):
        for _ in range(200):
            ring = [(self.r.uniform(-30, 30), self.r.uniform(-30, 30)) for _ in range(self.r.randint(3, 9))]
            ring.append(ring[0])
            plain, rows = outline.squares(ring), outline.rows(ring, -40)
            self.assertEqual(_squares(rows, -40), plain)
            if plain:
                n, x, y = outline.middle(rows, -40)
                self.assertEqual(n, len(plain))
                self.assertAlmostEqual(x, sum(p[0] for p in plain) / n)
                self.assertAlmostEqual(y, sum(p[1] for p in plain) / n)

    def test_without_thin_parts(self):
        for _ in range(200):
            cells = {(x, y) for x in range(-5, 12) for y in range(-5, 9) if self.r.random() < .85}
            for n in (2, 3, 4):
                plain = {(x + i, y + j) for x, y in cells if all((x + a, y + b) in cells for a in range(n) for b in range(n)) for i in range(n) for j in range(n)}
                self.assertEqual(outline._open(cells, n), plain)
        self.assertEqual(outline._open(set()), set())


if __name__ == "__main__":
    unittest.main()
