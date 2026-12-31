"""A test game with a mod whose require= is missing would start without its map and say nothing."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pzwe import game_session as g, objects  # noqa: E402


class Needed(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)

    def mod(self, name, require=""):
        d = self.root / name
        (d / "42").mkdir(parents=True)
        (d / "42" / "mod.info").write_text(f"name={name}\nid={name}\n" + (f"require={require}\n" if require else ""), encoding="utf-8")
        return d

    def order(self, *found, here=()):
        with mock.patch.object(objects, "mods_here", lambda: {d.name: d for d in here}):
            return [d.name for d in g._with_needed(list(found), lambda d: d.name)]

    def test_needed_ones_come_first(self):
        a, b, c = self.mod("A", "\\B, C"), self.mod("B", "C"), self.mod("C")
        self.assertEqual(self.order(a, here=(b, c)), ["C", "B", "A"])
        self.assertEqual(self.order(a, b, c), ["C", "B", "A"])
        self.assertEqual(self.order(c), ["C"])

    def test_two_that_need_each_other(self):
        self.assertEqual(self.order(self.mod("A", "B"), self.mod("B", "A")), ["B", "A"])

    def test_a_missing_one_is_named(self):
        with self.assertRaisesRegex(ValueError, r"Tiles \(A\)"):
            self.order(self.mod("A", "Tiles"))


class Again(unittest.TestCase):
    def test_a_mod_saved_again_reaches_the_old_profile(self):
        from pzwe import gamerun
        with tempfile.TemporaryDirectory() as t:
            m, p = Path(t) / "M", Path(t) / "profile"
            (m / "42").mkdir(parents=True)
            (m / "42" / "mod.info").write_text("id=M\n", encoding="utf-8")
            (m / "42" / "old.lua").write_text("1", encoding="utf-8")
            self.assertEqual(gamerun.add(p, [m]), ["M"])
            (m / "42" / "old.lua").unlink()
            (m / "42" / "new.lua").write_text("2", encoding="utf-8")
            gamerun.add(p, [m])
            self.assertEqual(sorted(f.name for f in (p / "mods" / "M" / "42").iterdir()), ["mod.info", "new.lua"])


if __name__ == "__main__":
    unittest.main()
