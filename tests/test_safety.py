"""What goes wrong must leave things as they were and be said in words: the converter, the folder of the game, the check in the game."""
import ast
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pzwe import config, convert, editor_api, firstrun, gamerun, i18n_en  # noqa: E402


class Convert(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.mods = Path(t.name)
        self.out = self.mods / "x_B42"
        self.out.mkdir()
        (self.out / "a.txt").write_text("old")
        opened = {"root": t.name, "id": "x", "slug": "x", "maps": [{"format": "b41", "name": "m", "dir": t.name}]}
        for q in (mock.patch.object(convert, "MODS_DIR", self.mods), mock.patch.object(convert, "check_readable", Path), mock.patch.object(convert, "check_writable", lambda p: p),
                  mock.patch.object(convert.modimport, "open_mod", return_value=opened)):
            q.start()
            self.addCleanup(q.stop)

    def test_a_second_time_asks_first(self):
        with self.assertRaises(FileExistsError):
            convert.convert_map_mod("x")
        self.assertEqual((self.out / "a.txt").read_text(), "old")

    def test_a_failure_brings_the_old_mod_back(self):
        def bad(root, c, b41, out, *a):
            out.mkdir()
            (out / "half").touch()
            raise OSError("full")
        with mock.patch.object(convert, "_convert", bad), self.assertRaises(OSError):
            convert.convert_map_mod("x", overwrite=True)
        self.assertEqual([f.name for f in self.out.iterdir()], ["a.txt"])
        self.assertEqual([f.name for f in self.mods.iterdir()], ["x_B42"])

    def test_a_program_closed_in_the_middle_loses_nothing(self):
        half, old = self.mods / "x_B42.new", self.mods / "x_B42.old"
        half.mkdir()
        with mock.patch.object(convert, "_convert", side_effect=OSError("full")):
            with self.assertRaises(OSError):
                convert.convert_map_mod("x", overwrite=True)
            self.out.rename(old)  # between the two renames
            with self.assertRaises(FileExistsError):
                convert.convert_map_mod("x")
        self.assertEqual((self.out / "a.txt").read_text(), "old")
        self.assertEqual([f.name for f in self.mods.iterdir()], ["x_B42"])

    def _again(self):
        """Convert once more: b.txt is new, sub/c.txt is changed, sub/gone.txt and a.txt are no more."""
        def good(root, c, b41, out, *a):
            (out / "sub").mkdir(parents=True)
            (out / "b.txt").write_text("new")
            (out / "sub" / "c.txt").write_text("new")
            return {"ok": True}
        with mock.patch.object(convert, "_convert", side_effect=good) as did:
            try:
                return convert.convert_map_mod("x", overwrite=True)
            finally:
                self.converted = did.called

    def _tree(self):
        return {f.relative_to(self.mods).as_posix(): f.read_text() for f in self.mods.rglob("*") if f.is_file()}

    @unittest.skipUnless(sys.platform == "win32", "Windows keeps a folder that is in use")
    def test_a_folder_in_use_is_no_obstacle(self):
        (self.out / "sub").mkdir()
        (self.out / "sub" / "c.txt").write_text("old")
        (self.out / "sub" / "gone.txt").write_text("old")
        (self.out / "only" / "deep").mkdir(parents=True)
        (self.out / "only" / "deep" / "d.txt").write_text("old")
        for held in ("sub", "only/deep"):  # the current folder of another program
            p = subprocess.Popen([sys.executable, "-I", "-c", "print(1, flush=True); input()"], cwd=self.out / held,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            p.stdout.readline()
            try:
                self._again()
            finally:
                p.communicate(b"\n")
            self.assertEqual(self._tree(), {"x_B42/b.txt": "new", "x_B42/sub/c.txt": "new"})
            self.assertEqual([f.name for f in self.mods.iterdir()], ["x_B42"])
            (self.out / "only" / "deep").mkdir(parents=True, exist_ok=True)

    @unittest.skipUnless(sys.platform == "win32", "Windows keeps a file that is open")
    def test_an_open_file_is_named_before_the_work(self):
        (self.out / "sub").mkdir()
        (self.out / "sub" / "c.txt").write_text("old")
        with open(self.out / "sub" / "c.txt"), self.assertRaisesRegex(PermissionError, r"sub.c\.txt"):
            self._again()
        self.assertFalse(self.converted)
        self.assertEqual(self._tree(), {"x_B42/a.txt": "old", "x_B42/sub/c.txt": "old"})

    @unittest.skipUnless(sys.platform == "win32", "Windows keeps a file that is open")
    def test_a_file_opened_during_the_work_puts_all_back(self):
        (self.out / "sub").mkdir()
        (self.out / "sub" / "c.txt").write_text("old")
        new, old = self.mods / "n", self.mods / "o"
        (new / "sub").mkdir(parents=True)
        (new / "a.txt").write_text("new")
        (new / "sub" / "c.txt").write_text("new")
        before = self._tree()
        with open(self.out / "sub" / "c.txt"), self.assertRaises(OSError):
            convert._swap(new, self.out, old)
        self.assertEqual(self._tree(), before)
        self.assertFalse(old.exists())

    def test_success_takes_the_old_one_away(self):
        def good(root, c, b41, out, *a):
            out.mkdir()
            return {"ok": True}
        with mock.patch.object(convert, "_convert", good):
            convert.convert_map_mod("x", overwrite=True)
        self.assertEqual([f.name for f in self.mods.iterdir()], ["x_B42"])
        self.assertFalse((self.out / "a.txt").exists())


class GameFolder(unittest.TestCase):
    def test_it_is_found_and_remembered(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(config, "GAME_FILE", Path(t) / "work" / "game.txt"):
            game = Path(t) / "Lib" / "steamapps" / "common" / "ProjectZomboid"
            (game / "media").mkdir(parents=True)
            (game / "projectzomboid.jar").touch()
            for said in (str(game), f'"{game}"', str(game / "media"), str(Path(t) / "Lib"), str(game.parent)):
                self.assertEqual(firstrun.game_folder(said), {"game": str(game)})
                self.assertEqual(config._chosen(), game)
            for bad in ("", "  ", "relative", str(Path(t) / "nothing")):
                with self.assertRaises(ValueError):
                    firstrun.game_folder(bad)
            (game / "projectzomboid.jar").unlink()
            self.assertIsNone(config._chosen())


    def test_the_chosen_folder_is_used_at_the_next_start(self):
        import os
        import subprocess
        with tempfile.TemporaryDirectory() as t:
            game = Path(t) / "MyGame"
            game.mkdir()
            (game / "projectzomboid.jar").touch()
            (Path(t) / config.GAME_FILE.name).write_text(str(game), encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k != "PZWE_GAME_DIR"} | {"PZWE_ZOMBOID_ROOT": t}
            r = subprocess.run([sys.executable, "-X", "utf8", "-c", "from pzwe import config; print(config.GAME_DIR)"], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
            self.assertEqual(r.stdout.strip(), str(game), r.stderr)


class Check(unittest.TestCase):
    def test_a_stopped_check_is_no_result(self):
        import time
        from pzwe import placement
        p = {"mod_id": "a", "placements": [], "demolished": [{"bbox": [1, 1, 5, 5], "x": 1, "y": 1}]}
        with mock.patch.dict(editor_api._tests, {}, clear=True), mock.patch.object(editor_api, "project_build", return_value={"mod": "m"}), mock.patch.object(editor_api, "project_open", return_value=p), \
                mock.patch.object(editor_api, "_test_mods", return_value=[]), mock.patch.object(gamerun, "run", side_effect=gamerun.Halted("Перевірку в грі зупинено")), mock.patch.object(placement, "open_project", return_value=p):
            i = editor_api.test_start("a")["id"]
            end = time.time() + 20
            while editor_api.test_status(i)["state"] == "running" and time.time() < end:
                time.sleep(.05)
            self.assertEqual(editor_api.test_status(i)["state"], "stopped", editor_api.test_status(i))

    def test_the_check_going_on_is_known_and_stops(self):
        with mock.patch.dict(editor_api._tests, {}, clear=True):
            self.assertEqual((editor_api.test_now(), editor_api.test_stop()), ({}, {"stopping": None}))
            self.assertFalse(gamerun.HALT.is_set())
            editor_api._tests["a-1"] = {"state": "running", "started": 0, "mod_id": "a"}
            self.assertEqual(editor_api.test_now()["mod_id"], "a")
            self.addCleanup(gamerun.HALT.clear)
            self.assertEqual(editor_api.test_stop(), {"stopping": "a-1"})
            self.assertTrue(gamerun.HALT.is_set())

    def test_a_stopped_run_closes_only_its_game(self):
        gone = []
        proc = mock.Mock(pid=1)
        self.addCleanup(gamerun.HALT.clear)
        gamerun.HALT.set()
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            (root / "projectzomboid.jar").touch()

            def prepare(profile, *a):
                profile.mkdir(parents=True)
                return []
            with mock.patch.multiple(gamerun, GAME=root, RUNS_DIR=root / "runs", find_mods=lambda m: [], prepare=prepare, command=lambda *a: ["x"], stop=gone.append), \
                    mock.patch.object(gamerun.subprocess, "Popen", return_value=proc), self.assertRaises(gamerun.Halted):
                gamerun.run([])
        self.assertEqual(gone, [proc])


class Words(unittest.TestCase):
    """Everything the program says when it refuses has an English text."""
    ALONE = {"cli.py", "installer.py", "doctor.py", "i18n_en.py"}  # their own texts or not shown in the window

    @staticmethod
    def texts(node) -> list[str]:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [node.value]
        if isinstance(node, ast.JoinedStr):
            return ["".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)]
        if isinstance(node, ast.IfExp):
            return Words.texts(node.body) + Words.texts(node.orelse)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            a, b = Words.texts(node.left) or ["{}"], Words.texts(node.right) or ["{}"]
            return [x + y for x in a for y in b]
        return []

    def test_every_refusal_is_translated(self):
        bad = []
        for f in sorted((ROOT / "pzwe").glob("*.py")):
            if f.name in self.ALONE:
                continue
            for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) and n.exc.args:
                    for s in self.texts(n.exc.args[0]):
                        if re.search("[а-яіїєґ]", s, re.I) and re.search("[а-яіїєґ]", i18n_en.translate(s.replace("{}", "7")), re.I):
                            bad.append(f"{f.name}:{n.lineno} {s}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
