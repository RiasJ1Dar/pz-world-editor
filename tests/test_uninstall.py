"""installer.do_uninstall: what is the user's stays."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import config, installer  # noqa: E402


class Uninstall(unittest.TestCase):
    def run_it(self, work):
        with mock.patch.object(installer, "editor_running", return_value=False), mock.patch.object(installer, "remove_shortcuts"), contextlib.redirect_stdout(io.StringIO()):
            installer.do_uninstall(work)

    def test_backups_history_and_mods_stay(self):
        with tempfile.TemporaryDirectory() as t:
            w = Path(t) / "w"
            for f in ("mods/M/a", "tools/PZ_Tiles/a", "temp/worlded-backups/M/a", "temp/worlded-history/M/a", "temp/runs/a", "temp/note.txt", config.MARKER, installer.EXE_NAME):
                (w / f).parent.mkdir(parents=True, exist_ok=True)
                (w / f).write_text("x")
            self.run_it(w)
            self.assertEqual({f.relative_to(w).as_posix() for f in w.rglob("*") if f.is_file()}, {"mods/M/a", "temp/worlded-backups/M/a", "temp/worlded-history/M/a"})

    def test_a_folder_that_is_not_ours_is_left_alone(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "temp").mkdir()
            (Path(t) / "temp" / "mine.txt").write_text("x")
            with self.assertRaises(RuntimeError):
                self.run_it(Path(t))
            self.assertTrue((Path(t) / "temp" / "mine.txt").exists())

    def test_nothing_of_the_users_leaves_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            w = Path(t) / "w"
            (w / "temp" / "runs").mkdir(parents=True)
            (w / config.MARKER).write_text("{}")
            self.run_it(w)
            self.assertFalse(w.exists())


if __name__ == "__main__":
    unittest.main()
