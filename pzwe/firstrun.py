"""First run: everything the editor needs, prepared by the editor itself.

Steps (each is skipped when already done):
1. game        - Project Zomboid in a Steam library (config.GAME_DIR / find_game);
2. tools       - PZ Mapping Tools (WorldEd/TileZed/BuildingEd, GPL-2.0) from their official GitHub releases
                 (Unjammer/PZ_Mapping_Tools) into <work>\\tools\\PZ_Mapping_Tools;
3. tiles       - tile sheets built from the game's texture packs (pzwe.tilesheets) into <work>\\tools\\PZ_Tiles;
4. ini         - PZTools.ini [Paths]: ProjectZomboidDirectory and TilesDirectory.
The window asks for `status()` and starts `start()`; progress comes back through `status()`.
"""
from __future__ import annotations

import json
import shutil
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from . import config

RELEASES = "https://api.github.com/repos/Unjammer/PZ_Mapping_Tools/releases/latest"
_state = {"running": False, "step": "", "progress": "", "error": None, "log": [], "done_at": None}
_lock = threading.Lock()


def _tiles_ready(d: str | Path | None) -> bool:
    return bool(d) and (Path(d) / "2x").is_dir() and any((Path(d) / "2x").glob("*.png"))


def _ini_paths() -> dict:
    out = {}
    if config.SHARED_INI.exists():
        for line in config.SHARED_INI.read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def checks() -> dict:
    ini = _ini_paths()
    game_ok = (config.GAME_DIR / "projectzomboid.jar").exists()
    return {
        "game": {"ok": game_ok, "path": str(config.GAME_DIR)},
        "tools": {"ok": config.WORLDED_EXE.exists(), "path": str(config.EDITOR_ROOT)},
        "tiles": {"ok": _tiles_ready(config.shared_tiles_dir()), "path": config.shared_tiles_dir() or str(config.TILES_DIR)},
        "ini": {"ok": config.WORLDED_EXE.exists() and _tiles_ready(ini.get("TilesDirectory"))
                and Path(ini.get("ProjectZomboidDirectory", "-")).is_dir(), "path": str(config.SHARED_INI)},
    }


def status() -> dict:
    c = checks()
    with _lock:
        st = dict(_state, log=_state["log"][-12:])
    return {"ready": all(v["ok"] for v in c.values()), "checks": c, "work": str(config.ZOMBOID_ROOT), **st}


ECHO = False  # console run: print every step too


def _say(step: str, progress: str = "") -> None:
    if ECHO:
        print(f"{step}: {progress}" if progress else step, flush=True)
    with _lock:
        _state["step"], _state["progress"] = step, progress
        _state["log"].append(f"{time.strftime('%H:%M:%S')} {step}: {progress}" if progress else f"{time.strftime('%H:%M:%S')} {step}")


def _download_tools() -> None:
    _say("Завантаження PZ Mapping Tools", "шукаю останній випуск на GitHub")
    req = urllib.request.Request(RELEASES, headers={"User-Agent": "PZWorldEditor", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        rel = json.load(r)
    assets = [a for a in rel.get("assets", []) if a["name"].lower().endswith(".zip") and "linux" not in a["name"].lower()]
    if not assets:
        raise RuntimeError(f"у випуску {rel.get('tag_name')} немає zip для Windows")
    a = assets[0]
    tmp = config.ZOMBOID_ROOT / "temp" / "downloads"
    tmp.mkdir(parents=True, exist_ok=True)
    zpath = tmp / a["name"]
    total = a.get("size") or 0
    with urllib.request.urlopen(urllib.request.Request(a["browser_download_url"], headers={"User-Agent": "PZWorldEditor"}),
                                timeout=60) as r, open(zpath, "wb") as f:
        got = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            got += len(chunk)
            _say("Завантаження PZ Mapping Tools", f"{rel.get('tag_name')}: {got >> 20} з {total >> 20} МБ")
    _say("Розпакування PZ Mapping Tools")
    dest = config.EDITOR_ROOT
    stage = dest.parent / (dest.name + ".part")
    shutil.rmtree(stage, ignore_errors=True)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(stage)
    exe = next(stage.rglob("PZWorldEd.exe"), None)
    if not exe:
        raise RuntimeError("в архіві немає PZWorldEd.exe")
    top = exe.parent.parent  # <top>\bin\PZWorldEd.exe
    if dest.exists():
        shutil.rmtree(dest)
    shutil.move(str(top), str(dest))
    shutil.rmtree(stage, ignore_errors=True)
    zpath.unlink(missing_ok=True)


def _build_tiles() -> None:
    from . import tilesheets
    out = config.TILES_DIR
    _say("Збирання тайлів", f"з пакетів гри в {out} (1–3 хв)")
    import re
    total = {"n": 0}
    done = threading.Event()

    def log(m):
        m = str(m)
        hit = re.search(r"(\d+) sheets to write", m)
        if hit:
            total["n"] = int(hit.group(1))
        elif not m.startswith("{"):
            _say("Збирання тайлів", m[:160])

    def count():
        last = -1
        while not done.wait(2):
            n = len(list((out / "2x").glob("*.png"))) if (out / "2x").is_dir() else 0
            if total["n"] and n != last:
                last = n
                _say("Збирання тайлів", f"{n} з {total['n']} аркушів")
    threading.Thread(target=count, daemon=True).start()
    try:
        tilesheets.build(out, config.GAME_DIR, log=log)
    finally:
        done.set()


def _write_ini() -> None:
    _say("Налаштування PZTools.ini")
    ini = config.SHARED_INI
    ini.parent.mkdir(parents=True, exist_ok=True)
    lines = ini.read_text(encoding="utf-8", errors="replace").splitlines() if ini.exists() else []
    want = {"ProjectZomboidDirectory": str(config.GAME_DIR).replace("\\", "/"),
            "TilesDirectory": str(config.TILES_DIR).replace("\\", "/")}
    if "ConfigDirectory" not in _ini_paths():
        want["ConfigDirectory"] = str(config.EDITOR_ROOT / "config").replace("\\", "/")
    if not any(l.strip() == "[Paths]" for l in lines):
        lines += ["", "[Paths]"]
    out, section, seen = [], "", set()
    for l in lines:
        s = l.strip()
        if s.startswith("[") and s.endswith("]"):
            if section == "[Paths]":
                out += [f"{k}={v}" for k, v in want.items() if k not in seen]
                seen.update(want)
            section = s
        elif section == "[Paths]" and "=" in l and l.split("=", 1)[0].strip() in want:
            k = l.split("=", 1)[0].strip()
            if k == "TilesDirectory" and _tiles_ready(l.split("=", 1)[1].strip()):
                want[k] = l.split("=", 1)[1].strip()  # keep a working Tiles folder of the user's own
            l = f"{k}={want[k]}"
            seen.add(k)
        out.append(l)
    if section == "[Paths]":
        out += [f"{k}={v}" for k, v in want.items() if k not in seen]
    if ini.exists():
        shutil.copyfile(ini, ini.with_suffix(".ini.bak"))
    ini.write_text("\n".join(out).strip("\n") + "\n", encoding="utf-8")


def game_folder(path: str) -> dict:
    """Remember where the game is when Steam does not tell it: its folder or the one above it. It counts from the next start."""
    d = Path(str(path).strip().strip('"'))
    for q in (d, d.parent, d / "ProjectZomboid", d / "steamapps" / "common" / "ProjectZomboid", d / "common" / "ProjectZomboid"):
        if str(path).strip() and q.is_absolute() and config.is_game(q):
            config.GAME_FILE.parent.mkdir(parents=True, exist_ok=True)
            config.GAME_FILE.write_text(str(q), encoding="utf-8")
            return {"game": str(q)}
    raise ValueError(f"У цій теці немає гри Project Zomboid (файлу projectzomboid.jar): {path}")


def run_setup() -> dict:
    c = checks()
    if not c["game"]["ok"]:
        raise FileNotFoundError(f"Project Zomboid не знайдено ({config.GAME_DIR}). Вкажіть теку гри у вікні програми.")
    for d in ("mods", "projects", r"temp\runs", r"temp\worlded-imports", "tools"):
        (config.ZOMBOID_ROOT / d).mkdir(parents=True, exist_ok=True)
    if not c["tools"]["ok"]:
        _download_tools()
    if not _tiles_ready(config.shared_tiles_dir()):
        _build_tiles()
    if not checks()["ini"]["ok"]:
        _write_ini()
    _say("Готово")
    return status()


def start() -> dict:
    with _lock:
        if _state["running"]:
            return dict(_state, log=_state["log"][-12:])
        _state.update(running=True, error=None, log=[])

    def work():
        try:
            run_setup()
        except Exception as ex:
            with _lock:
                _state["error"] = f"{type(ex).__name__}: {ex}"
        finally:
            with _lock:
                _state["running"] = False
                _state["done_at"] = time.time()
    threading.Thread(target=work, daemon=True).start()
    return status()


def main(argv=None) -> int:
    """Console run: python -m pzwe.firstrun"""
    global ECHO
    ECHO = True
    try:
        r = run_setup()
    except Exception as ex:
        print("ПОМИЛКА:", ex)
        return 1
    return 0 if r["ready"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
