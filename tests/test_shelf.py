"""The shelf of drawn buildings (pzwe/shelf.py)."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pzwe import config, planstore, realmap, shelf, workers  # noqa: E402


class Shelf(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)  # fails when the database is left open
        self.f = Path(t.name) / "plans" / "own-9-1.db"

    def test_keeps_and_gives_back(self):
        self.assertIsNone(shelf.get(self.f, "a"))
        self.assertEqual(shelf.names(self.f), {})
        self.assertFalse(self.f.exists())
        shelf.put(self.f, "a", {"назва": [1, 2.5]})
        shelf.put(self.f, "b", {"x": 1}, less=True)
        self.assertEqual(shelf.get(self.f, "a"), {"назва": [1, 2.5]})
        self.assertIsNone(shelf.get(self.f, "c"))
        self.assertEqual(shelf.names(self.f), {"a": False, "b": True})

    def test_a_damaged_file_is_thrown_away(self):
        self.f.parent.mkdir()
        self.f.write_bytes(b"not a database, but long enough to look at" * 40)
        self.assertIsNone(shelf.get(self.f, "a"))
        shelf.put(self.f, "a", {"x": 1})
        self.assertEqual(shelf.get(self.f, "a"), {"x": 1})

    def test_many_helpers_write_at_once(self):
        code = ("import sys; from pathlib import Path; from pzwe import shelf\n"
                "for i in range(40): shelf.put(Path(sys.argv[1]), f'{sys.argv[2]}-{i}', {'v': [i] * 500})")
        ps = [subprocess.Popen([sys.executable, "-c", code, str(self.f), str(k)], cwd=ROOT) for k in range(4)]
        self.assertEqual([p.wait(60) for p in ps], [0] * 4)
        self.assertEqual(len(shelf.names(self.f)), 160)
        self.assertEqual(shelf.get(self.f, "3-39"), {"v": [39] * 500})

    def test_only_old_leavings_of_other_versions_go(self):
        shelf.put(self.f, "a", {"x": 1})
        d, past = self.f.parent, time.time() - shelf.OLD - 60
        for n in ("own-8-1-house-1.json", "own-8-1.db", "own-7-1.db", "abc.pzby"):
            (d / n).write_text("x")
            os.utime(d / n, (past, past) if n != "own-7-1.db" else None)
        os.utime(self.f, (past, past))
        shelf.tidy(self.f, wait=True)
        self.assertEqual({p.name for p in d.iterdir()} - {self.f.name + "-journal"}, {self.f.name, "own-7-1.db", "abc.pzby"})

    def test_a_disk_that_takes_nothing_is_told(self):
        self.assertTrue(shelf.put(self.f, "a", {"x": 1}))
        os.chmod(self.f, 0o444)
        self.addCleanup(lambda: self.f.exists() and os.chmod(self.f, 0o666))
        self.assertFalse(shelf.put(self.f, "b", {"x": 2}))
        self.assertEqual(shelf.get(self.f, "a"), {"x": 1}, "what was there stays")
        os.chmod(self.f, 0o666)
        self.assertTrue(shelf.put(self.f, "b", {"x": 2}))


@unittest.skipUnless((config.GAME_DIR / "media").is_dir(), "the game is not installed")
class NoPlace(unittest.TestCase):
    """The plans cannot be kept: the town is made all the same, and the notes say all there is to say."""
    KEY = ("house0", 11, 9, 1, 0)

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        (self.dir / "full").write_text("", encoding="utf-8")  # a file where the folder should be: nothing can be written there
        for p in (mock.patch.object(realmap, "_drew", {}), mock.patch.object(realmap, "_lost", set()),
                  mock.patch.object(planstore, "CACHE", self.dir / "full"),
                  mock.patch.object(realmap, "_own_bare", mock.Mock(side_effect=ValueError("too odd")))):
            p.start()
            self.addCleanup(p.stop)

    def check(self):
        simple, lost = realmap.simpler([(self.KEY, 3)])
        self.assertIn(": 3.", simple)
        self.assertIn(": 1.", lost)
        self.assertIn("місця", lost)

    def test_here(self):
        self.assertTrue(realmap.own_plan(self.KEY)["rooms"])
        self.check()
        with mock.patch.object(planstore, "CACHE", self.dir / "free"):  # there is place again
            realmap.own_plan(self.KEY)
            self.assertEqual(len(realmap.simpler([(self.KEY, 3)])), 1, "the disk is no longer complained of")

    def test_from_a_helper(self):
        for turn in (0, 1):
            news = workers._job("plan", [[*self.KEY[:4], turn], True])
            realmap._drew.clear()
            realmap._lost.clear()
            self.assertEqual(realmap.simpler([(self.KEY, 3)]), [])
            realmap.own_heard(news)
            self.check()


if __name__ == "__main__":
    unittest.main()
