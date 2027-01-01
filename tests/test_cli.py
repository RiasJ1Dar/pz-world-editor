"""The command line: every action of the window, parameters of the right kind, answers and exit codes."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import app, cli  # noqa: E402
from pzwe import editor_api as E  # noqa: E402


def run(*words):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(words))
    return code, out.getvalue(), err.getvalue()


class Command(unittest.TestCase):
    def test_every_action(self):
        have = set(cli.actions())
        self.assertEqual(have, (set(app.GET) | set(app.POST)) - cli.WINDOW)
        code, out, _ = run()
        self.assertEqual((code, len(out.splitlines())), (0, len(have)))
        self.assertNotIn("world_renew", have)  # a world is put away only by the window, which asks twice

    def test_check_in_the_game_can_be_started(self):
        self.assertIs(cli.actions()["test"][0], app.POST["test"])

    def test_kinds_of_values(self):
        def f(mod_id: "str", rect: "list[int]", name: "str | None" = None, on: "bool" = True, **more):
            return None
        got = cli.arguments(f, None, ["mod_id=123", "rect=[1, 2]", "name=true", "on=false", "sure=yes"])
        self.assertEqual(got, {"mod_id": "123", "rect": [1, 2], "name": "true", "on": False, "sure": "yes"})
        self.assertEqual(cli.arguments(f, None, ["mod_id=a=b", "rect=[]", "name=null"]), {"mod_id": "a=b", "rect": [], "name": None})
        self.assertEqual(cli.arguments(lambda x, y: 0, {"x": int, "y": int}, ["x=5", "y=6"]), {"x": 5, "y": 6})

    def test_parameters_from_a_file(self):
        with tempfile.TemporaryDirectory() as d:
            a = Path(d) / "a.json"
            a.write_text('{"mod_id": "M", "lines": [{"kind": "road"}]}', encoding="utf-8")
            f = app.POST["line_add"]
            self.assertEqual(cli.arguments(f, None, [f"@{a}"]), {"mod_id": "M", "lines": [{"kind": "road"}]})
            a.write_text('[1]', encoding="utf-8")
            self.assertEqual(cli.arguments(f, None, ["mod_id=M", f"lines=@{a}"])["lines"], [1])
            for text in ("[1]", "{"):
                a.write_text(text, encoding="utf-8")
                self.assertEqual(run("line_add", f"@{a}")[0], 2)
            self.assertEqual(run("line_add", f"@{d}/none.json")[0], 2)

    def test_wrong_commands(self):
        for words, say in ((("nope",), "nope"), (("line_add", "mod_id=M"), "lines"), (("district_put", "x"), "x"), (("at", "x=a"), "x"),
                           (("projects", "zzz=1"), "zzz"), (("projects", "--lang", "fr"), "uk")):
            code, out, err = run(*words)
            self.assertEqual((code, out), (2, ""), words)
            self.assertIn(say, err)
        self.assertIn("There is no action", run("nope", "--lang", "en")[2])

    def test_answer_and_refusal(self):
        code, out, _ = run("projects")
        self.assertEqual(code, 0)
        self.assertIn("projects", json.loads(out))
        code, out, err = run("place_search", "text=x", "agree=false")
        self.assertEqual((code, out), (1, ""))
        self.assertTrue(err.strip())

    def test_long_work_is_waited_for(self):
        looks = [{"running": True, "stage": "A", "done": 1, "all": 2}, {"running": True, "stage": "A", "done": 1, "all": 2}, {"running": False, "result": {"n": 5}}]
        with mock.patch.object(cli, "EVERY", 0), mock.patch.object(E, "job_status", side_effect=lambda: looks.pop(0)):
            say = []
            self.assertEqual(cli._wait("place_start", {}, say.append)["result"], {"n": 5})
            self.assertEqual(say, ["A 1/2"])
        with mock.patch.object(E, "job_status", return_value={"running": False, "failed": "ні"}), self.assertRaises(RuntimeError):
            cli._wait("place_start", {}, print)


class Window(unittest.TestCase):
    def test_nothing_of_the_persons_edge_opens_beside_the_editor(self):
        import tempfile
        for running in (True, False):  # one more window on a running editor, and the window of a new one
            with tempfile.TemporaryDirectory() as d, mock.patch.object(app, "RUNS_DIR", Path(d)), mock.patch.object(app, "EDGE", Path(__file__)), \
                    mock.patch.object(app.E, "app_running", return_value=running), mock.patch.object(app, "serve"), \
                    mock.patch.object(app.leftovers, "later"), mock.patch.object(app.subprocess, "run") as run, mock.patch("builtins.print"):
                app.main([])
            (command,), _ = run.call_args
            self.assertLessEqual({"--disable-extensions", "--disable-sync", "--disable-background-mode"}, set(command))
            self.assertTrue(any(q.startswith("--user-data-dir=" + d) for q in command))


if __name__ == "__main__":
    unittest.main()
