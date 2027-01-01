"""Work in several processes at once: drawing buildings, reading map data, building cells. The helpers are the program itself started
with --worker; they take one job a line (JSON) and answer with one line. When they cannot start, the work is done here."""
from __future__ import annotations

import functools
import gc
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import config

FEW = 6  # fewer jobs than this are not worth starting the helpers for
MOST = 24
TIGHT = 700_000_000  # bytes: with less free memory than this the helpers go home one by one
ORDINARY = .024  # seconds the test of speed() takes on an ordinary processor
HIDDEN = 0x08000000  # no window
CALM = HIDDEN | 0x00004000  # below normal priority: the computer stays usable
SLOW = 90  # seconds of one job after which a helper is taken for a starved one


def cores() -> tuple[int, int]:
    """(real cores, threads) this program may use"""
    threads = (getattr(os, "process_cpu_count", os.cpu_count)() or os.cpu_count() or 1)
    if sys.platform != "win32":
        return threads, threads
    import ctypes
    size = ctypes.c_ulong(0)
    ask = ctypes.windll.kernel32.GetLogicalProcessorInformationEx
    ask(0, None, ctypes.byref(size))  # 0: one record for each core
    buf = ctypes.create_string_buffer(size.value or 1)
    n = at = 0
    if size.value and ask(0, buf, ctypes.byref(size)):
        while at + 8 <= size.value:
            n, at = n + 1, at + max(8, int.from_bytes(buf.raw[at + 4:at + 8], "little"))
    return min(n or threads, threads), threads


def idle(seconds: float = .25) -> float:
    """How much of the processor nobody uses now: 0..1."""
    if sys.platform != "win32":
        return 1.0
    import ctypes

    def times():
        q = [ctypes.c_ulonglong() for _ in range(3)]
        ctypes.windll.kernel32.GetSystemTimes(*map(ctypes.byref, q))
        return [v.value for v in q]
    a = times()
    time.sleep(seconds)
    b = times()
    whole = b[1] - a[1] + b[2] - a[2]  # the kernel's time holds the idle time too
    return min(1.0, max(0.0, (b[0] - a[0]) / whole)) if whole > 0 else 1.0


@functools.lru_cache(maxsize=1)
def speed() -> float:
    """How fast one core does the kind of work the editor does; 1 = an ordinary desktop processor (a Ryzen 5 3500X or so)."""
    best = 9.0
    for _ in range(3):
        t, d, n = time.perf_counter(), {}, 0
        for i in range(60_000):
            q = (i % 251, i % 257)
            d[q] = d.get(q, 0) + 1
            n += (q[0] + 1, q[1]) in d
        best = min(best, time.perf_counter() - t)
    return round(ORDINARY / best, 2)


def power() -> dict:
    """What this computer can do now and how many helpers that makes: {cores, threads, speed, memory, idle, helpers}"""
    real, threads = cores()
    free, rest = free_memory(), idle()
    n = real - 1 + (threads - real) // 3  # the second thread of a core adds about a third; one core is left for the person
    n = min(n, max(round(threads * rest + .3), real // 2))  # what other programs do not use; the helpers are of low priority, so half of the cores always
    if free:
        n = min(n, int((free - 1.2e9) / 5e8))
    return {"cores": real, "threads": threads, "speed": speed(), "memory": free, "idle": round(rest, 2), "helpers": max(1, min(MOST, n))}


def count() -> int:
    return power()["helpers"]


def free_memory() -> int:
    """Bytes of memory nobody uses now; 0 when the system does not say."""
    if sys.platform != "win32":
        return 0
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in ("total", "free", "tp", "fp", "tv", "fv", "ev")]
    s = Status()
    s.size = ctypes.sizeof(s)
    return s.free if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else 0


# ---------------------------------------------------------------- the jobs

def _job(kind: str, a):
    if kind == "plan":
        from . import realmap
        for key in a:
            realmap.own_plan(tuple(key))
        return [v for key in a for v in realmap.own_news(tuple(key))]
    if kind == "cut":
        from . import house_copy
        for x, y, margin in a[1]:
            house_copy._cut(x, y, margin, a[0])
        return None
    if kind == "part":
        from . import bigmap
        return bigmap.build_part(*a)
    if kind == "bend":
        from . import bend
        return bend.tried_on(*a)
    if kind == "springs":
        from . import bend
        return bend.solved(*a)
    if kind == "view":
        from . import cityview
        return cityview.cell(*a)
    if kind == "nodes":
        from . import osm
        return osm.read_blobs(*a)
    if kind == "echo":
        if isinstance(a, dict) and a.get("fail") == "memory" and os.getpid() % 2:
            raise MemoryError
        if isinstance(a, dict) and a.get("fail") == "die" and "--worker" in sys.argv:
            os._exit(1)
        return a
    raise ValueError(f"Невідома робота: {kind}")


def _places() -> dict:
    from . import osm, placement, planstore
    return {"mods": str(placement.MODS_DIR), "plans": str(planstore.CACHE), "osm": str(osm.CACHE)}


def main() -> int:
    """A helper: the first line tells where things lie, then the jobs."""
    from . import house_copy, osm, placement, planstore, realmap
    realmap.any_size()
    out = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    sys.stdout = sys.stderr or open(os.devnull, "w")  # nothing but answers goes to the pipe
    src = os.fdopen(os.dup(0), "r", encoding="utf-8")
    where = json.loads(src.readline())
    placement.MODS_DIR = house_copy.MODS_DIR = Path(where["mods"])
    planstore.CACHE, osm.CACHE = Path(where["plans"]), Path(where["osm"])
    out.write(f"{os.getpid()}\n")  # python.exe of a venv and the exe start the real one as a child of their own
    out.flush()
    for line in src:
        i, kind, a = json.loads(line)
        try:
            text = json.dumps([i, _job(kind, a), None, False], ensure_ascii=False)
        except MemoryError:
            text = json.dumps([i, None, None, True])
        except Exception as e:  # noqa: BLE001  (goes to the one who asked)
            text = json.dumps([i, None, str(e) or repr(e), False], ensure_ascii=False)
        out.write(text + "\n")
        out.flush()
    return 0


def _command() -> list[str]:
    return [sys.executable, "--worker"] if config.FROZEN else [sys.executable, "-I", "-X", "utf8", str(Path(__file__).resolve().parent.parent / "PzWorldEditor.py"), "--worker"]


@functools.lru_cache(maxsize=1)
def _bond() -> int:
    """A Windows job that ends its processes when the last handle of it is closed, that is when this program ends in any way."""
    import ctypes
    from ctypes import wintypes as t

    class Basic(ctypes.Structure):
        _fields_ = [("a", t.LARGE_INTEGER), ("b", t.LARGE_INTEGER), ("flags", t.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", t.DWORD),
                    ("f", ctypes.c_size_t), ("g", t.DWORD), ("h", t.DWORD)]

    class Limits(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_ulonglong * 6), ("m", ctypes.c_size_t * 4)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype, k.CreateJobObjectW.argtypes = t.HANDLE, [ctypes.c_void_p, t.LPCWSTR]
    k.SetInformationJobObject.argtypes = [t.HANDLE, ctypes.c_int, ctypes.c_void_p, t.DWORD]
    job = k.CreateJobObjectW(None, None)
    q = Limits()
    q.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    return job if job and k.SetInformationJobObject(job, 9, ctypes.byref(q), ctypes.sizeof(q)) else 0


def _bind(p: subprocess.Popen) -> bool:
    """The helper ends with this program, in the middle of its work too. Only helpers are bound: a game started here goes on."""
    if sys.platform != "win32" or not (job := _bond()):
        return False
    import ctypes
    from ctypes import wintypes as t
    f = ctypes.WinDLL("kernel32").AssignProcessToJobObject
    f.argtypes = [t.HANDLE, t.HANDLE]
    return bool(f(job, int(p._handle)))


class _Helper(threading.Thread):
    """One process and the thread that talks to it."""

    def __init__(self, team: "_Team", front: bool = False):
        super().__init__(daemon=True)
        self.team, self.p, self.pid = team, None, 0
        self.front, self.since = front, 0.0  # front: of the usual priority; since when it does its present job

    def hurry(self) -> None:
        """The usual priority: when another program takes all the cores, a helper of low priority gets nothing at all."""
        if self.front or not self.p or sys.platform != "win32":
            return
        import ctypes
        from ctypes import wintypes as t
        k = ctypes.WinDLL("kernel32")
        k.OpenProcess.restype, k.OpenProcess.argtypes = t.HANDLE, [t.DWORD, t.BOOL, t.DWORD]
        k.SetPriorityClass.argtypes, k.CloseHandle.argtypes = [t.HANDLE, t.DWORD], [t.HANDLE]
        k.SetPriorityClass(int(self.p._handle), 0x20)
        h = k.OpenProcess(0x200, False, self.pid) if self.pid else None  # PROCESS_SET_INFORMATION; without the number: again later
        if h:
            self.front = bool(k.SetPriorityClass(h, 0x20))
            k.CloseHandle(h)

    def run(self):
        team, i = self.team, None
        try:
            self.p = subprocess.Popen(_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                                      creationflags=(HIDDEN if self.front else CALM) if sys.platform == "win32" else 0)
            _bind(self.p)
            self.since = time.monotonic()
            self.p.stdin.write(json.dumps(_places()) + "\n")
            self.p.stdin.flush()
            self.pid = int(self.p.stdout.readline())  # nothing: ValueError, the helper ended
            while not team.over:
                i = team.take(self)
                if i is None:
                    break
                self.since = time.monotonic()
                self.p.stdin.write(json.dumps([i, team.kind, team.jobs[i]], ensure_ascii=False) + "\n")
                self.p.stdin.flush()
                line = self.p.stdout.readline()
                if not line:
                    raise OSError("the helper ended")
                _, r, err, short = json.loads(line)
                if short:  # it had too little memory: another one does this later, this one goes and gives its memory back
                    raise MemoryError
                team.done.put((i, r, err))
                i = None
        except (OSError, ValueError, MemoryError):
            pass
        finally:
            team.leave(self, i)
            self.end()

    def end(self):
        p = self.p
        if not p:
            return
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(timeout=.5)
        except subprocess.TimeoutExpired:
            p.kill()


class _Team:
    def __init__(self, kind: str, jobs: list):
        self.kind, self.jobs, self.over = kind, jobs, False
        self.lock, self.done = threading.Lock(), queue.Queue()
        self.todo, self.tries = list(range(len(jobs)))[::-1], [0] * len(jobs)
        self.here, self.members = [], []

    def take(self, who) -> int | None:
        with self.lock:
            if not self.todo or len(self.members) > 1 and 0 < free_memory() < TIGHT:
                return None
            return self.todo.pop()

    def leave(self, who, i: int | None) -> None:
        with self.lock:
            if who in self.members:
                self.members.remove(who)
            if i is not None:
                self.tries[i] += 1
                (self.todo if self.tries[i] < 3 else self.here).append(i)

    def grow(self, most: int) -> None:
        """New helpers in place of those that went, while there is work and memory for them."""
        with self.lock:
            free = free_memory()
            room = most if not free else int((free - TIGHT) / 5e8)
            for _ in range(min(most - len(self.members), len(self.todo), max(room, 0 if self.members else 1))):
                h = _Helper(self, not any(q.front for q in self.members))  # one always has its share of the processor
                self.members.append(h)
                h.start()


def run(kind: str, jobs: list, progress=None, helpers: int | None = None, alone_too: bool = True) -> list:
    """The answers in the order of the jobs. progress(done, all) is called here and may raise to stop everything.
    alone_too: no: what the helpers could not do is left out (None), it is not done in this process.
    When memory runs short, helpers go home and what they had not finished is done later; they come back when there is memory."""
    out: list = [None] * len(jobs)
    n = min(helpers or count(), len(jobs)) if helpers or len(jobs) >= FEW else 1
    ready = 0

    def tell():
        if progress:
            progress(ready, len(jobs))

    def alone(i):
        nonlocal ready
        for wait in (0, 5, 20, 60):
            time.sleep(wait)
            try:
                out[i] = _job(kind, jobs[i])
                break
            except MemoryError:
                gc.collect()
        else:
            raise ValueError("Бракує пам'яті. Закрийте інші програми й натисніть «Продовжити»: зроблене збережено")
        ready += 1
        tell()

    if n < 2:
        for i in range(len(jobs)):
            alone(i)
        return out
    team, started, grown, asked = _Team(kind, jobs), 0, 0.0, time.monotonic()
    try:
        while ready + len(team.here) < len(jobs):
            if not helpers and time.monotonic() - asked > 20:  # the computer has become freer
                n, asked = max(n, count()), time.monotonic()
            if time.monotonic() - grown > 2 and team.todo and len(team.members) < n:
                if started > 4 * n + 8:  # they end as soon as they start: do it here
                    with team.lock:
                        team.here += team.todo
                        team.todo = []
                else:
                    before = len(team.members)
                    team.grow(n)
                    started += len(team.members) - before
                grown = time.monotonic()
            for h in list(team.members):
                if h.since and time.monotonic() - h.since > SLOW:
                    h.hurry()
            try:
                i, r, err = team.done.get(timeout=.5)
            except queue.Empty:
                tell()
                continue
            if err:
                team.tries[i] += 1
                if team.tries[i] > 2:
                    raise ValueError(err)
                with team.lock:  # a file held by another program, say: once more, later
                    team.todo.insert(0, i)
                continue
            out[i] = r
            ready += 1
            started = 0  # the helpers do work
            tell()
        for i in sorted(team.here) if alone_too else ():
            alone(i)
    finally:
        team.over = True
        for h in list(team.members):
            if h.p and h.p.poll() is None and ready < len(jobs):
                h.p.kill()
    return out


class Ahead(threading.Thread):
    """Work for the helpers that gets known little by little, while this process is busy with something one core does: they begin at once.
    It is only a start: what is not done, or went wrong, is for the usual run() after it, so the answers must be kept by the helpers."""

    class Over(Exception):
        pass

    def __init__(self, kind: str):
        super().__init__(daemon=True, name="ahead")
        self.kind, self.lock, self.seen, self.jobs = kind, threading.Lock(), set(), []
        self.closed = self.halted = False
        self.done = self.all = 0

    def feed(self, jobs: dict) -> None:
        """{what it is known by: the job}. Those that were here before are not done again."""
        fresh = [k for k in jobs if k not in self.seen]
        self.seen.update(fresh)
        with self.lock:
            self.jobs += [jobs[k] for k in fresh]
            self.all += len(fresh)

    def close(self) -> None:
        """Nothing more will come."""
        self.closed = True

    def halt(self) -> None:
        self.closed = self.halted = True

    def rest(self, tell=None) -> None:
        """Wait for what it has. tell(done, all) may raise: then it stops."""
        self.close()
        try:
            while self.is_alive():
                if tell:
                    tell(min(self.done, self.all), self.all)
                self.join(.5)
        except BaseException:
            self.halt()
            raise

    def _tell(self, before: int, n: int) -> None:
        self.done = before + n
        if self.halted:
            raise self.Over

    def run(self):
        while not self.halted:
            with self.lock:
                last = self.closed
                todo = self.jobs if len(self.jobs) >= (FEW if last else BATCH) else []
                if todo:
                    self.jobs = []
            if not todo:
                if last:
                    return
                time.sleep(.3)
                continue
            before = self.done
            try:
                run(self.kind, todo, lambda n, _: self._tell(before, n), alone_too=False)
            except self.Over:
                return
            except Exception:  # noqa: BLE001  (run() after this one says what is wrong, if it still is)
                pass
            self.done = before + len(todo)


BATCH = 60  # so much work at least for each start of the helpers, while more of it is coming
