"""history: undo and redo of project changes, map cells rebuilt with them."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import bigmap, editor_api as E, history, house_copy, placement  # noqa: E402
from pzwe.backup import MOD_BACKUPS  # noqa: E402
from pzwe.config import GAME_DIR  # noqa: E402

HAVE_GAME = (GAME_DIR / "media" / "binmap").is_dir()
M = f"WETestUndo{os.getpid()}"


@unittest.skipUnless(HAVE_GAME, "the game is not installed")
class Undo(unittest.TestCase):
    def setUp(self):
        self.tearDown()

    def tearDown(self):
        for d in (placement.MODS_DIR / M, history.HISTORY_DIR / M, MOD_BACKUPS / M):
            shutil.rmtree(d, ignore_errors=True)

    def test_steps(self):
        E.project_new(M)
        self.assertEqual(E.project_history(M)["undo"], None)
        E.project_add(M, "lot_basement_house_23", 10644, 9750)
        E.project_add(M, "lot_basement_house_23", 10700, 9750, force=True)
        E.project_set(M, name="Нова назва")
        h = E.project_history(M)
        self.assertEqual((h["undo"], h["undo_steps"], h["redo"]), ("Перейменування", 3, None))
        self.assertEqual(E.project_undo(M)["name"], M)
        p = E.project_undo(M)
        self.assertEqual((len(p["placements"]), p["history"]["redo_steps"]), (1, 2))
        p = E.project_redo(M)
        self.assertEqual(len(p["placements"]), 2)
        E.project_remove(M, 0)  # a new change drops what could be redone
        h = E.project_history(M)
        self.assertEqual((h["redo"], h["undo"]), (None, "Видалення підвалу"))
        with self.assertRaises(ValueError):
            E.project_redo(M)

    def test_failed_call_is_no_step(self):
        E.project_new(M)
        with self.assertRaises(Exception):
            E.project_remove(M, 5)
        self.assertEqual(E.project_history(M)["undo_steps"], 0)

    def test_map_cell_follows(self):
        E.project_new(M)
        E.area_clear(M, 10560, 9700, 12, 12, "all")
        md = house_copy.map_dir(M)
        self.assertEqual(len(list(md.glob("*.lotheader"))), 1)
        p = E.project_undo(M)
        self.assertEqual((p.get("cleared", []), p["history"]["cells"]), ([], [[41, 37]]))
        self.assertEqual(list(md.glob("*.lotheader")), [])  # the cell is the game's again
        E.project_redo(M)
        self.assertEqual(len(list(md.glob("*.lotheader"))), 1)

    def test_outside_change_refused(self):
        E.project_new(M)
        E.project_add(M, "lot_basement_house_23", 10644, 9750)
        f = placement.MODS_DIR / M / placement.PROJECT_FILE
        p = json.loads(f.read_text(encoding="utf-8"))
        p["name"] = "edited by hand"
        f.write_text(json.dumps(p), encoding="utf-8")
        with self.assertRaises(ValueError):
            E.project_undo(M)


class BigMaps(unittest.TestCase):
    def test_only_the_last_ones_stay(self):
        """A map of a town is gigabytes: it is not kept for a hundred steps back."""
        t = lambda c, n=0: json.dumps({"n": n, "new_map": {"city": c}})  # noqa: E731
        texts = [None, t("a"), t("a", 1), t("b"), t("b", 1), t("c"), t("c", 1)]
        h = {"undo": [{"label": "", "before": a, "after": b} for a, b in zip(texts, texts[1:])], "redo": []}
        with mock.patch.object(history, "_load", return_value=h), mock.patch.object(history, "_save") as save:
            self.assertEqual(history.forget_bases("x", "c"), {"b", "c"})
            self.assertEqual([s["after"] for s in h["undo"]], texts[4:])  # the step from "a" to "b" would need "a"
            self.assertEqual(history.forget_bases("x", "c"), {"b", "c"})
        self.assertEqual(save.call_count, 1)

    def test_a_stopped_map_does_not_push_out_the_whole_one(self):
        t = lambda c: json.dumps({"new_map": {"city": c}})  # noqa: E731
        h = {"undo": [{"label": "", "before": t(a), "after": t(b)} for a, b in ("ab", "bc", "cd", "de")], "redo": []}
        with mock.patch.object(history, "_load", return_value=h), mock.patch.object(history, "_save"):
            self.assertEqual(history.forget_bases("x", "e", ready=lambda name: name not in "de"), {"b", "c", "d", "e"})
            self.assertEqual(len(h["undo"]), 3)


class NoModsYet(unittest.TestCase):
    def test_a_work_folder_without_mods(self):
        with tempfile.TemporaryDirectory() as d:
            none = Path(d) / "work" / "mods"
            self.assertEqual(placement.list_projects(none), [])
            with mock.patch.object(placement, "MODS_DIR", none):
                self.assertTrue(bigmap.estimate(2560))
            self.assertFalse(none.exists())  # looking makes nothing


class ProjectFile(unittest.TestCase):
    def test_never_half_written(self):
        """Readers see the old project or the new one, never an empty file; nothing is left beside it."""
        import json
        import tempfile
        import threading
        from pathlib import Path

        from pzwe import placement
        with tempfile.TemporaryDirectory() as d:
            f, bad, stop = Path(d) / placement.PROJECT_FILE, [], threading.Event()
            placement.write_project_file(f, json.dumps({"n": 0}))

            def read():
                while not stop.is_set():
                    try:
                        json.loads(placement.read_project_file(f))
                    except (OSError, ValueError) as e:
                        bad.append(repr(e))
                    stop.wait(.002)
            readers = [threading.Thread(target=read) for _ in range(4)]
            [t.start() for t in readers]
            try:
                for n in range(150):
                    placement.write_project_file(f, json.dumps({"n": n, "fill": "x" * 200000}))
            finally:
                stop.set()
                [t.join() for t in readers]
            self.assertEqual(bad, [])
            self.assertEqual(json.loads(f.read_text(encoding="utf-8"))["n"], 149)
            self.assertEqual([q.name for q in Path(d).iterdir()], [f.name])


if __name__ == "__main__":
    unittest.main()
