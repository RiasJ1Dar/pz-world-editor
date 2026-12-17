"""A stand-in for the configurator, to try the embedded editor in a browser (the same contract as WorldEditorHost.cs
and WorldEditorProxy.cs): starts the editor with --embedded and a token, serves a host page with the editor in an
<iframe> at /worlded/ (each request passed on with the token), and answers the editor's «install» message.
Nothing is installed: the request is only logged.

    .venv\\Scripts\\python.exe -I -X utf8 tests\\host_demo.py [--port 48799] [--lang en]
then open http://127.0.0.1:48799/ . Ctrl+C ends both."""
from __future__ import annotations

import argparse
import http.client
import json
import os
import secrets
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST_JS = (ROOT / "integration" / "js" / "worlded-host.js").read_text(encoding="utf-8")
LOG: list[dict] = []

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Host demo</title>
<style>body{margin:0;font:13px sans-serif;background:#1d2126;color:#dde}#bar{padding:6px 10px;display:flex;gap:8px}
#box{position:absolute;top:40px;left:0;right:0;bottom:0}button{font:inherit}</style></head><body>
<div id="bar"><b>Host demo</b><button id="go">goto Muldraugh</button><span id="log"></span></div><div id="box"></div>
<script>
const t = (k, ...a) => k + ': ' + a.join(', ');
async function call(method, params) {   // the configurator's bridge; here a POST to this demo server
  const r = await fetch('/demo/' + method, {method: 'POST', body: JSON.stringify(params)});
  const j = await r.json(); if (j.error) throw new Error(j.error); return j;
}
%HOST_JS%
const seen = [];
const ed = worldedFrame(document.getElementById('box'), {server: 'demo', lang: '%LANG%', theme: 'dark',
  onReady: d => { seen.push('ready ' + d.version); show(); },
  onProject: p => { seen.push('project ' + (p.mod_id || '')); show(); },
  onInstall: async d => { const r = await call('worldInstallFrom', {server: 'demo', modId: d.mod_id, dir: d.dir});
                          seen.push('install ' + d.mod_id); show(); return r; }});
function show() { document.getElementById('log').textContent = seen.slice(-4).join(' | '); }
document.getElementById('go').onclick = () => ed.goto({x: 10600, y: 9700});
window.__demo = {ed, seen};
</script></body></html>"""


def start_editor() -> tuple[subprocess.Popen, dict, str]:
    token = secrets.token_hex(32)
    env = {**os.environ, "PZWE_TOKEN": token, "PZWE_NO_UPDATE_CHECK": "1"}
    p = subprocess.Popen([sys.executable, "-I", "-X", "utf8", str(ROOT / "worldeditor.py"), "--embedded",
                          "--parent-pid", str(os.getpid())], stdout=subprocess.PIPE, env=env, text=True, encoding="utf-8")
    for line in p.stdout:
        if line.startswith("PZWE_READY "):
            return p, json.loads(line[len("PZWE_READY "):]), token
    raise SystemExit("the editor ended before it was ready")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=48799)
    ap.add_argument("--lang", default="uk")
    a = ap.parse_args()
    proc, ready, token = start_editor()
    print("editor:", ready["version"], "port", ready["port"], "mods", ready.get("mods_dir"), flush=True)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _out(self, code, body: bytes, ctype, extra=()):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _proxy(self):
            if self.path == "/worlded":
                return self._out(308, b"", "text/plain", [("Location", "/worlded/")])
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else None
            c = http.client.HTTPConnection("127.0.0.1", ready["port"], timeout=600)
            hdr = {"X-PZWE-Token": token}
            for k in ("Content-Type", "X-PZWE-Lang"):
                if self.headers.get(k):
                    hdr[k] = self.headers[k]
            c.request(self.command, "/" + self.path[len("/worlded/"):], body, hdr)
            r = c.getresponse()
            data = r.read()
            extra = [(k, v) for k, v in r.getheaders() if k in ("Cache-Control", "ETag")]
            self._out(r.status, data, r.getheader("Content-Type") or "application/octet-stream", extra)

        def do_GET(self):
            if self.path.startswith("/worlded"):
                return self._proxy()
            if self.path in ("/", "/index.html"):
                page = PAGE.replace("%HOST_JS%", HOST_JS).replace("%LANG%", a.lang)
                return self._out(200, page.encode("utf-8"), "text/html; charset=utf-8")
            if self.path == "/demo/log":
                return self._out(200, json.dumps(LOG).encode(), "application/json")
            self._out(404, b"not found", "text/plain")

        def do_POST(self):
            if self.path.startswith("/worlded/"):
                return self._proxy()
            n = int(self.headers.get("Content-Length") or 0)
            p = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/demo/worldInstallFrom":
                mods = Path(ready.get("mods_dir", ""))
                ok = bool(p.get("modId")) and Path(p.get("dir") or "").resolve() == (mods / p["modId"]).resolve() \
                    and (mods / p["modId"]).is_dir()
                LOG.append({**p, "ok": ok})
                out = {"message": f"(demo) {p.get('modId')} would go onto server {p.get('server')}"} if ok \
                    else {"error": "(demo) not one of the editor's mods"}
                return self._out(200, json.dumps(out).encode(), "application/json")
            self._out(404, b"not found", "text/plain")

    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    print(f"host demo: http://127.0.0.1:{a.port}/", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        proc.terminate()


if __name__ == "__main__":
    main()
