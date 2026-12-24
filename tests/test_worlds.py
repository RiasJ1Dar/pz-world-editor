"""worlds: what a mod's changes mean for a world that already exists, and what the two buttons do to it (in a copy of a profile)."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import config, savefix, worlds  # noqa: E402

PROJECT = {"placements": [], "new_map": {"alone": True, "base": "b1", "city": "c1", "cells": [10, 10, 1, 1], "shape": ["1"]}}


class Worlds(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(dir=config.RUNS_DIR, prefix="test-")
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.mod = self.root / "mods" / "M"
        self.src = self.root / "src" / "M"
        (self.src / "42").mkdir(parents=True)

    def world(self, at):
        d = self.root / "Saves" / "Sandbox" / "w"
        (d / "map" / "325").mkdir(parents=True)
        (d / "map" / "325" / "330.bin").write_bytes(b"x")
        (d / "mods.txt").write_text("mods\n{\n    mod = \\M,\n}\n", encoding="utf-8")
        (d / "map_basements.bin").write_bytes(savefix.write_basements({"head": [253, 1], "placements": [], "buildings": []}))
        os.utime(d / "map_basements.bin", (at, at))
        return d

    def put(self, p):
        savefix.write_plan(self.src, p)
        worlds.stamp(self.src, "M", self.root)
        shutil.copytree(self.src, self.mod, dirs_exist_ok=True)
        return savefix.plan(p)

    def test_a_world_older_than_the_map_must_be_new(self):
        self.world(time.time() - 1000)
        q = worlds.look("M", self.put(PROJECT), self.root)[0]
        self.assertEqual((q["level"], q["visited"]), ("new", 1))

    def test_a_world_made_with_the_map_is_fine(self):
        pl = self.put(PROJECT)
        f = self.mod / "42" / savefix.RESET_FILE
        d = json.loads(f.read_text(encoding="utf-8"))
        for s in d["seen"].values():
            s["at"] -= 5000
        f.write_text(json.dumps(d), encoding="utf-8")
        self.world(time.time() - 1000)
        self.assertEqual(worlds.look("M", pl, self.root)[0]["level"], "free")
        self.put(PROJECT)  # put into the game once more, the same map
        self.assertEqual(worlds.look("M", pl, self.root)[0]["level"], "free")
        more = {**PROJECT, "cleared": [{"rect": [2600, 2640, 4, 4]}]}  # a change on the map itself: only that place again
        q = worlds.look("M", self.put(more), self.root)[0]
        self.assertEqual((q["level"], q["visited"]), ("old", 1))
        other = {**PROJECT, "new_map": {**PROJECT["new_map"], "base": "b2"}}
        self.assertEqual(worlds.look("M", self.put(other), self.root)[0]["level"], "new")

    def test_a_mod_copied_by_hand(self):
        """No note of when it came into the game: the time of its file counts, so places built on this map are not made again."""
        savefix.write_plan(self.src, PROJECT)
        shutil.copytree(self.src, self.mod)
        pl = savefix.plan(PROJECT)
        self.assertNotIn("seen", json.loads((self.mod / "42" / savefix.RESET_FILE).read_text(encoding="utf-8")))
        d = self.world(time.time() - 1000)
        self.assertEqual(worlds.look("M", pl, self.root)[0]["level"], "new")
        shutil.rmtree(d)
        time.sleep(1.1)
        self.world(time.time())
        self.assertEqual(worlds.look("M", pl, self.root)[0]["level"], "free")

    def test_the_buttons(self):
        d, pl = self.world(time.time() - 1000), self.put(PROJECT)
        with self.assertRaises(ValueError):
            worlds.renew("Sandbox", "w", "M", "", self.root)
        r = worlds.refresh("Sandbox", "w", "M", pl, self.root)
        self.assertEqual(r["chunks"], 1)
        self.assertFalse((d / "map" / "325" / "330.bin").exists())
        self.assertTrue(list(Path(r["backup"]).rglob("330.bin")))
        r = worlds.renew("Sandbox", "w", "M", "w", self.root)
        self.assertFalse(d.exists())
        self.assertTrue((Path(r["moved"]) / "mods.txt").exists())


if __name__ == "__main__":
    unittest.main()
