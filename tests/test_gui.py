"""The WorldEd window helper must work on a Windows of any language."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pzwe import gui  # noqa: E402


class Alive(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "tasklist")
    def test_this_process_is_alive(self):
        self.assertTrue(gui._alive(os.getpid()))

    def test_words_in_another_code_page(self):
        def run(*a, **k):
            out = "Зображення 4321 Консоль ".encode("cp866") + b"9\xff600 K"
            return mock.Mock(stdout=out.decode("utf-8") if k.get("text") else out)
        with mock.patch.object(gui.subprocess, "run", run):
            self.assertTrue(gui._alive(4321))
            self.assertFalse(gui._alive(4322))


class CellsWithErrors(unittest.TestCase):
    def test_the_list_of_errors_is_a_result(self):
        self.assertIn(gui.ERRORS_TITLE, gui.RESULT_TITLES)  # or the program would wait for another window till the timeout
        self.assertNotIn(gui.ERRORS_TITLE, gui.OK_TITLES)
        d = mock.Mock()
        d.descendants = lambda control_type: [mock.Mock(window_text=lambda t=t: t) for t in ("Cell 0,3: no tileset", "")]
        self.assertEqual(gui._dialog_list(d), ["Cell 0,3: no tileset"])


if __name__ == "__main__":
    unittest.main()
