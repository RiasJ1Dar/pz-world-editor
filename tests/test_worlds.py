"""worlds: what a mod's changes mean for a world that already exists, and what the two buttons do to it (in a copy of a profile)."""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock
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

    def test_a_mod_carried_to_a_server(self):
        """The note in the mod is about its maker's game, not about this one."""
        savefix.write_plan(self.src, PROJECT)
        worlds.stamp(self.src, "M", self.root / "maker")
        f = self.src / "42" / savefix.RESET_FILE
        d = json.loads(f.read_text(encoding="utf-8"))
        for s in d["seen"].values():
            s["at"] -= 5000
        f.write_text(json.dumps(d), encoding="utf-8")
        shutil.copytree(self.src, self.mod)
        self.world(time.time() - 1000)
        self.assertEqual(worlds.look("M", savefix.plan(PROJECT), self.root)[0]["level"], "new")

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

    def maps(self, d, line):
        (d / "map_ver.bin").write_bytes((253).to_bytes(4, "big") + len(line).to_bytes(4, "big") + line.encode("utf-16-be"))

    def test_a_town_beside_the_game_map_in_a_played_world(self):
        """The world remembers its maps from the day it was made: without its folder in the list the game does not read the town at all."""
        d = self.world(time.time() - 1000)
        (d / "mods.txt").write_text("VERSION = 1,\n\nmods\n{\n    mod = \\Other,\n}\n\nmaps\n{\n}\n", encoding="utf-8")
        self.maps(d, "Muldraugh, KY")
        p = {"placements": [], "new_map": {"alone": False, "base": "b1", "cells": [10, 10, 1, 1], "shape": ["1"]}}
        (self.src / "42/media/maps/M").mkdir(parents=True)
        (self.src / "42/media/maps/M/map.info").write_text("title=M\nlots=Muldraugh, KY\n", encoding="utf-8")
        pl = self.put(p)
        self.assertEqual(worlds.look("M", pl, self.root), [])
        q = worlds.look("M", pl, self.root, every=True)[0]
        self.assertEqual((q["has"], q["maps"], q["level"], q["visited"]), (False, ["M"], "old", 1))
        with self.assertRaises(ValueError):
            worlds.refresh("Sandbox", "w", "M", pl, self.root)  # not asked to switch the mod on
        r = worlds.refresh("Sandbox", "w", "M", pl, self.root, add=True)
        self.assertEqual((r["maps"], r["chunks"]), (["M"], 1))
        self.assertEqual(worlds._list(d), ["M", "Muldraugh, KY"])
        self.assertEqual((d / "map_ver.bin").read_bytes()[:4], (253).to_bytes(4, "big"))
        self.assertEqual(worlds._mods(d), {"Other", "M"})
        self.assertIn("    mod = \\M,\n}", (d / "mods.txt").read_text(encoding="utf-8"))
        for n in ("map_ver.bin", "mods.txt", "map/325/330.bin"):
            self.assertTrue((Path(r["backup"]) / n).exists(), n)
        (d / "map/325/330.bin").write_bytes(b"y")  # played on: what is built in the new town now is not to be made again
        q = worlds.look("M", pl, self.root)[0]
        self.assertEqual((q["level"], q["visited"], q["maps"]), ("free", 0, []))
        other = self.put({**p, "new_map": {**p["new_map"], "base": "b2"}})
        self.assertEqual(worlds.look("M", other, self.root)[0]["level"], "old")

    def test_a_second_refresh_touches_only_what_changed(self):
        d = self.world(time.time() - 1000)
        lot, other = {"rect": [2600, 2640, 4, 4]}, {"rect": [2700, 2640, 4, 4]}
        for x in (325, 337):
            (d / "map" / str(x)).mkdir(exist_ok=True)
            (d / "map" / str(x) / "330.bin").write_bytes(b"x")
        pl = self.put({"placements": [], "cleared": [lot]})
        self.assertEqual(worlds.refresh("Sandbox", "w", "M", pl, self.root)["chunks"], 1)
        (d / "map/325/330.bin").write_bytes(b"a base on the empty lot")
        self.assertEqual(worlds.look("M", pl, self.root)[0]["level"], "free")
        pl = self.put({"placements": [], "cleared": [lot, other]})
        self.assertEqual(worlds.look("M", pl, self.root)[0]["visited"], 1)
        worlds.refresh("Sandbox", "w", "M", pl, self.root)
        self.assertEqual((d / "map/325/330.bin").read_bytes(), b"a base on the empty lot")
        self.assertFalse((d / "map/337/330.bin").exists())
        pl = self.put({"placements": [], "cleared": [other]})  # the first one is taken back: the old house has to come again
        self.assertEqual(worlds.look("M", pl, self.root)[0]["visited"], 1)

    def test_a_refresh_that_fails_changes_nothing(self):
        d = self.world(time.time() - 1000)
        pl = self.put({"placements": [], "cleared": [{"rect": [2600, 2640, 4, 4]}]})
        (d / "map/325").mkdir(exist_ok=True)
        (d / "map/325/330.bin").write_bytes(b"kept")
        before = {f.relative_to(d): f.read_bytes() for f in d.rglob("*") if f.is_file()}
        with mock.patch.object(Path, "replace", side_effect=OSError("disk")), self.assertRaises(ValueError):
            worlds.refresh("Sandbox", "w", "M", pl, self.root)
        after = {f.relative_to(d): f.read_bytes() for f in d.rglob("*") if f.is_file()}
        self.assertEqual({k: v for k, v in after.items() if k.name != worlds.NOTE}, before)
        self.assertEqual(worlds.look("M", pl, self.root)[0]["visited"], 1)
        (d / "mods.txt").write_text("mod = M,\n", encoding="utf-8")  # not to be read as a list: told before anything is touched
        (self.root / "mods/M/42/mod.info").write_text("name=M\nrequire=\\Tiles\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            worlds.refresh("Sandbox", "w", "M", pl, self.root)
        self.assertEqual((d / "map/325/330.bin").read_bytes(), b"kept")

    def test_the_mods_it_needs_are_switched_on_too(self):
        d = self.world(time.time() - 1000)
        (d / "mods.txt").write_text("VERSION = 1,\n\nmods\n{\n}\n\nmaps\n{\n}\n", encoding="utf-8")
        pl = self.put({"placements": [], "cleared": [{"rect": [2600, 2640, 4, 4]}]})
        root = self.root / "mods/M/42"
        (root / "mod.info").write_text("name=M\nrequire=\\Tiles\n", encoding="utf-8")
        (root / "media/lua/shared/M").mkdir(parents=True)
        (root / "media/lua/shared/M/BunkerLiftData.lua").write_text("", encoding="utf-8")
        (self.root / "mods/BunkerLift").mkdir()
        r = worlds.refresh("Sandbox", "w", "M", pl, self.root, add=True)
        self.assertEqual(r["mods"], ["Tiles", "BunkerLift", "M"])
        self.assertEqual(worlds._mods(d), {"Tiles", "BunkerLift", "M"})

    def test_worlds_on_other_maps(self):
        d = self.world(time.time() - 1000)
        self.maps(d, "Elsewhere")
        (self.src / "42/media/maps/M").mkdir(parents=True)
        (self.src / "42/media/maps/M/map.info").write_text("title=M\nlots=Muldraugh, KY\n", encoding="utf-8")
        pl = self.put({"placements": [], "cleared": [{"rect": [2600, 2640, 4, 4]}]})
        q = worlds.look("M", pl, self.root)[0]
        self.assertEqual((q["level"], q["why"][0]["id"]), ("new", "other"))
        with self.assertRaises(ValueError):
            worlds.refresh("Sandbox", "w", "M", pl, self.root)
        self.maps(d, "DEFAULT")  # all the maps there are
        self.assertEqual(worlds.look("M", pl, self.root)[0]["maps"], [])

    def test_a_server_has_its_maps_in_the_ini(self):
        d = self.root / "Saves" / "Multiplayer" / "s"
        (d / "map").mkdir(parents=True)
        (self.root / "Server").mkdir()
        (self.src / "42/media/maps/M").mkdir(parents=True)
        (self.src / "42/media/maps/M/map.info").write_text("title=M\nlots=Muldraugh, KY\n", encoding="utf-8")
        pl = self.put({"placements": [], "cleared": [{"rect": [2600, 2640, 4, 4]}]})
        ini = self.root / "Server" / "s.ini"
        ini.write_text("Mods=\\M\nMap=Muldraugh, KY\n", encoding="utf-8")
        self.assertEqual(worlds.look("M", pl, self.root)[0]["maps"], ["M"])
        with self.assertRaises(ValueError):
            worlds.refresh("Multiplayer", "s", "M", pl, self.root)
        ini.write_text("Mods=\\M\nMap=M;Muldraugh, KY\n", encoding="utf-8")
        self.assertEqual(worlds.look("M", pl, self.root)[0]["level"], "free")

    def test_the_game_lists_the_map(self):
        """common/media/maps must be there, or the game does not look into 42/media/maps (MapGroups)."""
        from pzwe import newmap
        own = self.src / "42/media/maps/M"
        own.mkdir(parents=True)
        (own / "map.info").write_text("title=M\n", encoding="utf-8")
        self.assertEqual(newmap.show_maps(self.src), ["M"])
        there = self.src / "common/media/maps/M"
        self.assertEqual(newmap.NOTE, "worlded.txt")  # the server configurator knows our maps by it (docs/INTEGRATION.md)
        self.assertEqual([f.name for f in there.iterdir()], [newmap.NOTE])  # no map.info: the game would name the map twice
        (own / "map.info").unlink()
        self.assertEqual(newmap.show_maps(self.src), [])
        self.assertFalse(there.exists())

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
