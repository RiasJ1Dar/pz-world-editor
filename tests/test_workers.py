"""workers: jobs done by several helper processes: the order, a helper that dies, a helper that gets no processor time."""
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import workers  # noqa: E402


class Workers(unittest.TestCase):
    def test_order_and_a_helper_that_dies(self):
        jobs = [{"n": i} for i in range(12)]
        self.assertEqual(workers.run("echo", jobs, helpers=2), jobs)
        jobs[5]["fail"] = "die"  # tried by the helpers, then done here
        self.assertEqual(workers.run("echo", jobs, helpers=2), jobs)

    def test_work_that_gets_known_little_by_little(self):
        got = []
        real = workers.run

        def run(kind, jobs, progress, alone_too):
            got.extend(jobs)
            return real(kind, jobs, progress, 2, alone_too)
        with mock.patch.object(workers, "run", run), mock.patch.object(workers, "BATCH", 8):
            a = workers.Ahead("echo")
            a.start()
            a.feed({i: {"n": i} for i in range(10)})
            a.feed({i: {"n": i} for i in range(5, 20)})
            told = []
            a.rest(lambda done, n: told.append((done, n)))
            self.assertEqual(sorted(v["n"] for v in got), list(range(20)))
            self.assertEqual((a.done, a.all), (20, 20))
            b = workers.Ahead("echo")
            b.start()
            b.feed({i: {"n": i} for i in range(3)})  # too few to start the helpers for: left to run()
            b.rest()
            self.assertEqual(len(got), 20)

    def test_what_is_done_ahead_can_be_stopped(self):
        a = workers.Ahead("echo")
        a.start()
        with self.assertRaises(KeyError):
            a.rest(mock.Mock(side_effect=KeyError))
        a.join(5)
        self.assertFalse(a.is_alive())

    @unittest.skipUnless(sys.platform == "win32", "priorities of Windows")
    def test_the_real_process_gets_the_priority(self):
        import ctypes
        import threading
        import time
        team = workers._Team("echo", [1])
        gate = threading.Event()
        team.take = lambda who: gate.wait(200) and None  # it waits for its first job
        h = workers._Helper(team)
        h.start()
        try:
            end = time.monotonic() + 150
            while not h.pid and time.monotonic() < end:
                time.sleep(.05)
            k = ctypes.WinDLL("kernel32")
            k.OpenProcess.restype = ctypes.c_void_p
            p = ctypes.c_void_p(k.OpenProcess(0x1000, False, h.pid))
            self.assertNotEqual(k.GetPriorityClass(p), 0x20)
            h.hurry()
            self.assertEqual(k.GetPriorityClass(p), 0x20)
            k.CloseHandle(p)
        finally:
            gate.set()
            h.join(10)

    @unittest.skipUnless(sys.platform == "win32", "priorities of Windows")
    def test_priorities(self):
        team = workers._Team("echo", [1] * 8)
        with mock.patch.object(workers._Helper, "start"), mock.patch.object(workers, "free_memory", return_value=8e9):
            team.grow(3)
        self.assertEqual([h.front for h in team.members], [True, False, False])
        h = team.members[1]
        h.p = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=workers.CALM)
        h.pid = h.p.pid
        try:
            h.hurry()
            self.assertTrue(h.front)
            import ctypes
            f = ctypes.WinDLL("kernel32").GetPriorityClass
            self.assertEqual(f(ctypes.c_void_p(int(h.p._handle))), 0x20)
        finally:
            h.p.stdin.close()
            h.p.wait(10)


if __name__ == "__main__":
    unittest.main()
