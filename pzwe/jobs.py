"""One long piece of work at a time, in the background: what it is doing now, how far it is, how long is left, and a way to stop it."""
from __future__ import annotations

import contextlib
import os
import threading
import time

_lock = threading.Lock()
BEAT = 5  # seconds between two marks that a project is being built
_now: dict = {}


class Stopped(ValueError):
    pass


def start(name: str, fn, **about) -> dict:
    """Run fn() in a thread; it reports with tell()."""
    with _lock:
        if _now.get("running") and (busy := _now.get("place") or _now.get("mod_id")):
            raise ValueError(f"Програма ще будує «{busy}»: дочекайтеся кінця або відкрийте той проєкт і зупиніть роботу")
        if _now.get("running") or _elsewhere(about.get("mod_id", "")):
            raise ValueError("Програма ще зайнята попереднім завданням: дочекайтеся кінця або зупиніть його")
        _now.clear()
        _now.update({"name": name, "running": True, "stage": "", "done": 0, "all": 0, "began": time.time(), "at": time.time(), "stop": False, "failed": "", "result": None, **about})

    def work():
        _now["thread"] = threading.get_ident()
        _mark(about.get("mod_id", ""))
        try:
            r = fn()
            _now["result"] = r
        except Stopped:
            _now["failed"] = "Зупинено"
            _now["stopped"] = True
        except MemoryError:
            _now["failed"] = "Бракує пам'яті. Закрийте інші програми й натисніть «Продовжити»: зроблене збережено"
        except Exception as e:  # noqa: BLE001  (shown to the person)
            _now["failed"] = str(e) or repr(e)
            if not isinstance(e, ValueError):
                import traceback
                traceback.print_exc()
        finally:
            _now["running"], _now["ended"] = False, time.time()
            _unmark(about.get("mod_id", ""))
    threading.Thread(target=work, daemon=True, name=f"job-{name}").start()
    return status()


def tell(stage: str, done: int = 0, all_: int = 0) -> None:
    """Called by the work: the stage and how much of it is ready. Raises Stopped when the person asked to stop."""
    if _now.get("thread") != threading.get_ident() or not _now.get("running"):
        return
    if _now["stage"] != stage:
        _now["at"] = time.time()
    _now.update(stage=stage, done=int(done), all=int(all_))
    if _now["stop"] and not _now.get("quiet"):
        raise Stopped("Зупинено")


@contextlib.contextmanager
def quiet():
    """Inside it the work can not be stopped: it puts back what there was."""
    was, _now["quiet"] = _now.get("quiet"), True
    try:
        yield
    finally:
        _now["quiet"] = was


def _file(mod_id: str):
    from .config import RUNS_DIR
    return RUNS_DIR.parent / "worlded-jobs" / f"{mod_id}.json"


def _mark(mod_id: str) -> None:
    """Tell the other copies of the program (the window and the MCP server are two) that this project is being built, and keep telling it."""
    if not mod_id:
        return
    f = _file(mod_id)

    def beat():
        while _now.get("running") and _now.get("mod_id") == mod_id:
            try:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(str(os.getpid()), encoding="utf-8")
            except OSError:
                pass
            time.sleep(BEAT)
    threading.Thread(target=beat, daemon=True, name="job-beat").start()


def _unmark(mod_id: str) -> None:
    if mod_id:
        _file(mod_id).unlink(missing_ok=True)


def _elsewhere(mod_id: str) -> bool:
    """Is another copy of the program building this project now? A mark that is not renewed is one of a copy that has ended."""
    if not mod_id:
        return False
    f = _file(mod_id)
    try:
        return time.time() - f.stat().st_mtime < 4 * BEAT and f.read_text(encoding="utf-8") != str(os.getpid())
    except OSError:
        return False


def holds(mod_id: str) -> bool:
    """Is this project being built by the job (and the asking thread is not the job itself)?"""
    return _now.get("thread") != threading.get_ident() and _elsewhere(mod_id) or bool(_now.get("running") and mod_id and _now.get("mod_id") == mod_id and _now.get("thread") != threading.get_ident())


def stop() -> dict:
    if _now.get("running"):
        _now["stop"] = True
    return status()


def status() -> dict:
    if "running" not in _now:
        return {"running": False}
    q = {k: v for k, v in _now.items() if k not in ("thread", "began", "at", "ended", "quiet")}
    end = time.time() if q["running"] else _now.get("ended", time.time())
    q["seconds"] = round(end - _now["began"])
    part = time.time() - _now["at"]
    q["left"] = round(part * (q["all"] - q["done"]) / q["done"]) if q["running"] and q["all"] and q["done"] >= max(1, q["all"] // 50) and part > 3 else None
    return q
