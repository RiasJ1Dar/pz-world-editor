"""The look inside a building of the catalogue (pzwe/inside.py)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import inside, room_words  # noqa: E402

FLOOR, WALL = "floors_interior_tilesandwood_01_40", "walls_interior_house_01_0"


class Look(unittest.TestCase):
    """A room of 2×2 squares: its far walls stand on the squares beside it, outside the room."""

    def setUp(self):
        room = {(x, y, -1) for x in range(2) for y in range(2)}
        sq = {k: [FLOOR] + ([WALL] if k[1] == 0 else []) for k in room}
        sq.update({(x, 2, -1): [WALL] for x in range(2)})
        sq[0, 0, -2] = [FLOOR]
        self.s = {"squares": sq, "rooms": room, "rect": (0, 0, 3, 3), "levels": [-1, -2], "margin": 0}

    def walls(self, how):
        sq, low = inside._look(self.s, -1, how)
        self.assertEqual({k[2] for k in sq}, {-1})
        self.assertTrue(all(FLOOR in sq[k] for k in self.s["rooms"] if k[2] == -1))
        return sum(ts.count(WALL) for ts in sq.values()), low

    def test_walls(self):
        self.assertEqual(self.walls("all"), (4, set()))
        self.assertEqual(self.walls("low"), (4, {WALL}))
        self.assertEqual(self.walls("near"), (2, set()))
        self.assertEqual(self.walls("none"), (0, set()))

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            inside.picture("basement", "x", -1, "thick")
        with self.assertRaises(ValueError):
            inside.info("ship", "x")


class Words(unittest.TestCase):
    def test_every_name_has_words_or_stays(self):
        from pzwe.catalog_names import ROOM_UK
        for n in {*ROOM_UK, *room_words.WORDS, "noSuchRoom"}:
            for lang in ("uk", "en"):
                self.assertTrue(isinstance(room_words.word(n, lang), str) and room_words.word(n, lang), n)
        self.assertEqual(room_words.word("noSuchRoom"), "noSuchRoom")


class Void(unittest.TestCase):
    def test_empty_parts(self):
        """The game has no map north-west of the river; the towns are never covered."""
        from pzwe import editor_api
        void = editor_api._void()
        self.assertTrue(void)
        hit = lambda x, y: any(a <= x < a + w and b <= y < b + h for a, b, w, h in void)  # noqa: E731
        self.assertTrue(hit(3000, 2000))
        for x, y in ((10830, 9565), (12500, 1800), (6500, 5300), (8100, 11600)):  # Muldraugh, Louisville, Riverside, Rosewood
            self.assertFalse(hit(x, y))


class OnTheMap(unittest.TestCase):
    def test_a_house_of_the_map(self):
        from pzwe import houses
        d = next(houses.design(q["id"]) for q in houses.catalog(limit=5)["items"])
        x, y = d["places"][0]
        for a in range(x, x + d["w"]):  # some square of it lies in a room
            try:
                q = inside.info("map", f"{a},{y + d['h'] // 2}")
                break
            except ValueError:
                continue
        self.assertEqual((q["w"], q["h"]), (d["w"], d["h"]))
        self.assertIn(0, q["levels"])

    def test_no_house_there(self):
        for k in ("0,0", "x", "1,2,3", ""):
            with self.assertRaises(ValueError):
                inside.info("map", k)


if __name__ == "__main__":
    unittest.main()
