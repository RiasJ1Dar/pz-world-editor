"""The project looked over (pzwe/doctor.py) and the way on foot to a place (pzwe/access.py)."""
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import access as A, doctor as D, i18n_en, objects as O, tileprops as T  # noqa: E402
from pzwe.config import GAME_DIR  # noqa: E402

GAME = (GAME_DIR / "media" / "tile_definitions").is_dir()
HALL = (10637, 10417, 0)  # the hall of the Muldraugh police station


def tiles_file(number=5, **props) -> bytes:
    out = b"tdef" + struct.pack("<ii", 1, 1) + b"fixture\nfixture.png\n" + struct.pack("<iiii", 2, 1, number, 1)
    return out + struct.pack("<i", len(props)) + "".join(f"{k}\n{v}\n" for k, v in props.items()).encode()


class Compare(unittest.TestCase):
    def run_two(self, a, b):
        with tempfile.TemporaryDirectory() as d:
            for n, data in (("a", a), ("b", b)):
                (Path(d) / f"{n}.tiles").write_bytes(data)
            return D.tiles_compare(str(Path(d) / "a.tiles"), str(Path(d) / "b.tiles"))

    def test_compare(self):
        r = self.run_two(tiles_file(custom="old", gone=""), tiles_file(6, custom="new"))
        self.assertEqual([(q["kind"], q["field"], q["before"], q["after"]) for q in r["differences"]],
                         [("structure", "number", 5, 6), ("property", "custom", "old", "new"), ("property", "gone", "", None)])
        self.assertEqual(self.run_two(tiles_file(a="1"), tiles_file(a="1"))["status"], "ok")
        self.assertEqual(self.run_two(tiles_file(), tiles_file(SnowTile="nothing_3"))["missing"][0]["missing"], "nothing_3")
        with self.assertRaises(ValueError):
            self.run_two(tiles_file(a="1"), tiles_file(a="1")[:-3])


@unittest.skipUnless(GAME, "the game is not installed")
class Walk(unittest.TestCase):
    def test_route(self):
        r = A.to_place(10637, 10417, 1)
        self.assertTrue(r["ok"])
        self.assertEqual({q[2] for q in r["path"]}, {0, 1})  # by the stairs
        for a, b in zip(r["path"], r["path"][1:]):  # one step, or straight
            self.assertTrue(a[0] == b[0] or a[1] == b[1])

    def test_locked_in(self):
        """All doors of the hall locked: nobody comes in; with the key outside, everybody does; with it inside, nobody."""
        area = A.Area(10600, 10380, 80, 80)
        room = next(r for r in area.rooms if HALL in r["squares"])
        sq, before = set(room["squares"]), area.walk()
        self.assertIn(HALL, before)
        shut = []
        for s in sq:
            for n, edge in area.steps(*s):
                if n not in sq and edge is True:
                    d = "N" if n[1] != s[1] else "W"
                    at = max(s, n) if n[2] == s[2] else s
                    shut.append({"kind": "door", "x": at[0], "y": at[1], "z": at[2], "dir": d, "key": 9, "locked": True})
        p = {"objects": shut}
        self.assertNotIn(HALL, A.Area(10600, 10380, 80, 80, p).walk())
        self.assertFalse(A.to_place(*HALL, p)["ok"])
        out = {"objects": shut + [{"kind": "key", "x": 10605, "y": 10440, "z": 0, "key": 9}]}
        self.assertTrue(A.to_place(*HALL, out)["ok"])
        inside = {"objects": shut + [{"kind": "key", "x": HALL[0], "y": HALL[1], "z": 0, "key": 9}]}
        self.assertFalse(A.to_place(*HALL, inside)["ok"])
        p = {**p, "mod_id": "WETestNone", "placements": [], "spawn_points": [dict(zip("xyz", HALL))]}
        r = D._Report()
        D._check_keys(r, p)
        D._check_access(r, p)
        texts = " ".join(f["text"] for f in r.findings)
        self.assertIn("ключа до них ніде немає", texts)
        self.assertIn("не вийти надвір", texts)

    def test_vanilla(self):
        """Few whole rooms of a real town are taken for closed (shafts and empty corners)."""
        area = A.Area(10560, 10340, 192, 192)
        closed = [r for r in A.closed_rooms(area, area.walk()) if r["name"] != "empty"]
        self.assertLess(len(closed), 12)
        with self.assertRaises(ValueError):
            A.Area(0, 0, 300, 10)

    def test_tiles(self):
        self.assertTrue(T.exists("carpentry_01_16"))
        self.assertFalse(T.exists("carpentry_01_99999"))
        self.assertFalse(T.exists("nothing"))

    def test_clean_project(self):
        p = {"mod_id": "WETestNone", "name": "x", "placements": [],
             "objects": [O.make("obstacle", 10600, 10440, tile="industry_01_22")]}
        with tempfile.TemporaryDirectory() as d:
            r = D._Report()
            D._check_things(r, p), D._check_tiles(r, p, Path(d))
            self.assertEqual(r.out()["status"], "ok")
            p["objects"].append(dict(p["objects"][0], tile="nothing_1"))
            r = D._Report()
            D._check_things(r, p), D._check_tiles(r, p, Path(d))
            self.assertEqual(r.out()["status"], "error")

    def test_no_picture(self):
        """A tile the game knows but has no picture for is told; the tree the game makes in its code is not."""
        p = {"mod_id": "WETestNone", "name": "x", "placements": [], "objects": [
            {"tile": t, "x": 1, "y": 1} for t in ("blends_street_01_60", "jumbo_tree_01_0", "blends_street_01_56")]}
        with tempfile.TemporaryDirectory() as d:
            r = D._Report()
            D._check_tiles(r, p, Path(d))
        said = [q["text"] for q in r.out()["findings"]]
        self.assertEqual(len(said), 1, said)
        self.assertIn("blends_street_01_60", said[0])


class English(unittest.TestCase):
    def test_words(self):
        for s in ("Двері 6: Тут немає одвірка, двері стоятимуть самі по собі.", "Точка появи 2: сюди не дійти.",
                  "Старт гри: сюди не дійти.", "Бункер 1: Над підземною частиною стоїть будівель: 1 (житло). Під землею вона їм не заважає.",
                  *D.TITLES.values()):
            self.assertNotRegex(i18n_en.tr(s), "[а-яіїєґ]", s)
        for m in (A, D):
            for s in re.findall(r'"([^"\n]*[а-яіїєґ][^"\n]*[.!])"', Path(m.__file__).read_text(encoding="utf-8")):
                s = re.sub(r"\{[^}]*\}", "7", s.removeprefix("{name}: "))
                self.assertNotRegex(i18n_en.tr(s), "[а-яіїєґ]", s)


if __name__ == "__main__":
    unittest.main()
