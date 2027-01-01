"""What was made faster gives the same as the slow way (pzwe/plans.py, pzwe/bend.py)."""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import bend, plangen, plans, realmap  # noqa: E402


class Same(unittest.TestCase):
    def test_a_building_that_looks_several_ways_is_one_job(self):
        keys = [("home", 10, 12, 1, 0), ("home", 10, 12, 1, 2), ("home", 10, 12, 2, 0), ("home", 10, 12, 1, 1, 5, 7), ("home", 10, 12, 1, 3)]
        self.assertEqual(realmap.own_jobs(keys), [[list(keys[0]), list(keys[1]), list(keys[4])], [list(keys[2])], [list(keys[3])]])

    def test_places_for_furniture_are_not_weighed_again_for_nothing(self):
        real, seen = plans._Spots.changed, []

        def changed(spots, squares):
            real(spots, squares)
            seen.append(spots.worth == [spots._weigh(s) for s in spots.stands])

        plans._Spots.changed = changed
        self.addCleanup(setattr, plans._Spots, "changed", real)
        for kind, main in (("shop", "furniturestore"), ("house", None)):
            plangen.design(kind, 24, 18, 1, seed=3, **({"main": main, "back": ("storage",)} if main else {}))
        self.assertGreater(len(seen), 20)
        self.assertTrue(all(seen))

    def test_a_free_way_is_known_without_walking_the_whole_room(self):
        real, seen = plans._Walk.less, []

        def less(walk, squares):
            real(walk, squares)
            if walk.whole and walk.open:
                seen.append(len(walk._seen(walk.open)) == len(walk.open))

        plans._Walk.less = less
        self.addCleanup(setattr, plans._Walk, "less", real)
        plangen.design("shop", 24, 18, 1, seed=5, main="furniturestore", back=("storage",))
        self.assertGreater(len(seen), 5)
        self.assertTrue(all(seen))

    def test_springs(self):
        r = random.Random(2)
        for w, h in ((7, 6), (6, 7)):
            n = w * h
            right = [r.random() if p % w < w - 1 else 0.0 for p in range(n)]
            down = [r.random() if p // w < h - 1 else 0.0 for p in range(n)]
            own, e, x = [r.random() for _ in range(n)], [r.random() - .5 for _ in range(n)], [r.random() for _ in range(n)]
            got, y = x[:], x[:]
            bend._solve(got, w, h, right, down, own, e, 9, 1.6)
            for _ in range(9):
                for odd in (0, 1):
                    for p in range(n):
                        if (p // w + p % w) % 2 == odd:
                            pulls = [(right[p - 1], p - 1) if p % w else (0, 0), (right[p], p + 1), (down[p - w], p - w) if p >= w else (0, 0), (down[p], p + w)]
                            s = sum(k for k, _ in pulls) + own[p]
                            y[p] += 1.6 * ((sum(k * y[o] for k, o in pulls if k) + e[p]) / s - y[p])
            for a, b in zip(got, y):
                self.assertAlmostEqual(a, b, 9)


if __name__ == "__main__":
    unittest.main()
