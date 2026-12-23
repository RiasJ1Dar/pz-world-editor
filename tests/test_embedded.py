"""The embedded mode contract (docs/INTEGRATION.md): what a host program such as the server configurator relies on.

Starts the real editor server in a child process, like the host does, and checks:
the ready line, the API version, the token, Host and Origin checks, shutdown and the parent watch.
Run: .venv\\Scripts\\python.exe -I -X utf8 -m unittest discover -s tests -p test_embedded.py -v
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "test-token-0123456789"


def _req(port: int, path: str, token: str | None = TOKEN, host: str | None = None, origin: str | None = None,
         body: dict | None = None) -> tuple[int, bytes]:
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                               data=None if body is None else json.dumps(body).encode(),
                               method="GET" if body is None else "POST")
    if token:
        r.add_header("X-PZWE-Token", token)
    if host:
        r.add_header("Host", host)
    if origin:
        r.add_header("Origin", origin)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def start(parent_pid: int = 0, ready_file: str = "", token: str | None = TOKEN, exe: str | None = None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("PZWE_")}
    env["PZWE_NO_UPDATE_CHECK"] = "1"
    if token:
        env["PZWE_TOKEN"] = token
    cmd = [exe or sys.executable, "-I", "-X", "utf8", str(ROOT / "worldeditor.py"), "--embedded", "--port", "0"]
    if parent_pid:
        cmd += ["--parent-pid", str(parent_pid)]
    if ready_file:
        cmd += ["--ready-file", ready_file]
    p = subprocess.Popen(cmd, env=env, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         creationflags=0x08000000 if sys.platform == "win32" else 0)  # CREATE_NO_WINDOW
    deadline = time.time() + 60
    while time.time() < deadline:
        line = p.stdout.readline().decode("utf-8", "replace")
        if line.startswith("PZWE_READY "):
            return p, json.loads(line[len("PZWE_READY "):])
        if not line and p.poll() is not None:
            break
    p.kill()
    raise AssertionError("no PZWE_READY line")


class Embedded(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc, cls.ready = start()
        cls.port = cls.ready["port"]

    @classmethod
    def tearDownClass(cls):
        if cls.proc.poll() is None:
            cls.proc.kill()
        cls.proc.wait(10)
        cls.proc.stdout.close()

    def test_ready_line(self):
        r = self.ready
        self.assertEqual(r["api"], 1)
        self.assertTrue(r["embedded"])
        self.assertNotEqual(r["port"], 48790)
        self.assertNotIn("token", r)  # the host chose the token: it is not echoed

    def test_version(self):
        code, body = _req(self.port, "/api/version")
        self.assertEqual(code, 200)
        v = json.loads(body)
        self.assertEqual((v["api"], v["embedded"], v["app"]), (1, True, "PzWorldEditor"))

    def _raw(self, path: str, data: bytes, lang: str = "en") -> tuple[int, dict]:
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request("POST", path, data, {"X-PZWE-Token": TOKEN, "X-PZWE-Lang": lang,
                                           "Content-Type": "application/json"})
            r = c.getresponse()
            return r.status, json.loads(r.read() or b"{}")
        except (ConnectionError, OSError):
            return -1, {}  # the editor may close the socket while a refused body is still being sent
        finally:
            c.close()

    def test_bad_bodies(self):
        code, j = self._raw("/api/goto", b"{not json")
        self.assertEqual(code, 400)
        self.assertTrue(j["error"].startswith("The request body is not JSON"), j)
        self.assertEqual(self._raw("/api/goto", b"[1, 2]")[0], 400)
        code, j = self._raw("/api/goto", b'{"x": "' + b"a" * (32 << 20) + b'"}')
        self.assertEqual((code, j.get("error")), (413, "The request is too big (over 32 MB)"))

    def test_check_mods(self):
        code, j = self._raw("/api/check_mods", json.dumps({"dirs": []}).encode())
        self.assertEqual((code, j), (200, {"mods": [], "conflicts": []}))
        code, j = self._raw("/api/check_mods", json.dumps({"dirs": [str(Path(__file__).parent)]}).encode())
        self.assertEqual((code, j["mods"][0]["source"], j["conflicts"]), (200, "none", []))

    def test_goto_unknown_mod(self):
        code, j = self._raw("/api/goto", json.dumps({"mod": "NoSuchProject_xyz"}).encode(), lang="uk")
        self.assertEqual((code, j.get("error")), (404, "Немає проєкту NoSuchProject_xyz"))
        self.assertEqual(self._raw("/api/goto", b'{"x": 10600, "y": 9700}')[0], 200)

    def test_token_required(self):
        self.assertEqual(_req(self.port, "/api/version", token=None)[0], 403)
        self.assertEqual(_req(self.port, "/api/version", token="wrong")[0], 403)
        self.assertEqual(_req(self.port, "/", token=None)[0], 403)

    def test_host_checked(self):
        self.assertEqual(_req(self.port, "/api/version", host="evil.example")[0], 403)
        self.assertEqual(_req(self.port, "/api/version", host=f"localhost:{self.port}")[0], 200)

    def test_page_and_static(self):
        code, body = _req(self.port, "/")
        self.assertEqual(code, 200)
        self.assertIn(b"static/app.js", body)
        self.assertNotIn(b'"/static/', body)  # relative: works under the host's /worlded/ prefix
        self.assertEqual(_req(self.port, "/static/app.js")[0], 200)

    def test_many_requests_at_once(self):
        """The page asks for its scripts and pictures together: none may be dropped."""
        from concurrent.futures import ThreadPoolExecutor
        gate = threading.Barrier(100)

        def one(_):
            gate.wait(20)
            try:
                return _req(self.port, "/static/inside.js")[0]
            except OSError as e:
                return repr(e)
        with ThreadPoolExecutor(100) as pool:
            got = list(pool.map(one, range(100)))
        self.assertEqual(set(got), {200})

    def test_update_disabled(self):
        self.assertEqual(json.loads(_req(self.port, "/api/update")[1]).get("disabled"), "embedded")


class Lifecycle(unittest.TestCase):
    def test_generated_token_and_ready_file(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "ready.json"
            p, ready = start(ready_file=str(f), token=None)
            try:
                self.assertIn("token", ready)
                self.assertEqual(json.loads(f.read_text(encoding="utf-8"))["port"], ready["port"])
                self.assertEqual(_req(ready["port"], "/api/version", token=ready["token"])[0], 200)
                self.assertEqual(_req(ready["port"], "/api/shutdown", token=ready["token"], body={})[0], 200)
                p.wait(10)
            finally:
                if p.poll() is None:
                    p.kill()
                p.stdout.close()

    def test_exits_with_parent(self):
        parent = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(120)"])
        p, ready = start(parent_pid=parent.pid)
        try:
            self.assertEqual(_req(ready["port"], "/api/ping")[0], 200)
            parent.kill()
            p.wait(15)  # raises TimeoutExpired if the editor outlives its host
        finally:
            for x in (parent, p):
                if x.poll() is None:
                    x.kill()
            p.stdout.close()


class Standalone(unittest.TestCase):
    """The ordinary window mode keeps working without a token, but refuses other sites."""

    def test_origin_checked(self):
        sys.path.insert(0, str(ROOT))
        from pzwe import app
        srv = app.serve(0)
        try:
            port = srv.server_address[1]
            self.assertEqual(_req(port, "/api/ping", token=None)[0], 200)
            self.assertEqual(_req(port, "/api/ping", token=None, origin=f"http://127.0.0.1:{port}")[0], 200)
            self.assertEqual(_req(port, "/api/goto", token=None, origin="https://evil.example", body={})[0], 403)
            self.assertEqual(_req(port, "/api/ping", token=None, host="evil.example")[0], 403)
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
