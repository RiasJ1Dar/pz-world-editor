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


if __name__ == "__main__":
    unittest.main()
