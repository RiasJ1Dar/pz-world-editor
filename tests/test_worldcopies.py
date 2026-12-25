"""worldcopies: a change of a world either happens whole or not at all, and can be undone (in a copy of a profile)."""
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import config, savefix, worldcopies, worlds  # noqa: E402

CELLAR = {"name": "WE_c", "x": 2610, "y": 2650, "z": -1, "w": 6, "h": 6, "rooms": [{"name": "cellar", "level": -1, "rects": [[2611, 2651, 4, 4]]}]}
OTHER = {"name": "game", "x": 9000, "y": 9000, "z": -1, "w": 5, "h": 5}


class Copies(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(dir=config.RUNS_DIR, prefix="test-")
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        (self.root / "mods/M/42").mkdir(parents=True)
        self.d = self.world("Sandbox")
        self.pl = {"api": 1, "basements": [CELLAR], "chunks": [[325, 330], [326, 330], [327, 330]], "ids": {}}

    def world(self, mode, name="w"):
        d = self.root / "Saves" / mode / name
        (d / "map/325").mkdir(parents=True)
        (d / "map/326").mkdir()
        (d / "map/325/330.bin").write_bytes(b"old base")
        (d / "map/326/330.bin").write_bytes(b"old yard")
        (d / "map/326/900.bin").write_bytes(b"far away")
        (d / "mods.txt").write_text("VERSION = 1,\n\nmods\n{\n    mod = \\Else,\n}\n\nmaps\n{\n}\n", encoding="utf-8")
        (d / "map_basements.bin").write_bytes(savefix.write_basements({"head": [253, 1], "placements": [dict(OTHER)], "buildings": []}))
        return d

    def all(self, d=None):
        d = d or self.d
        return {f.relative_to(d).as_posix(): f.read_bytes() for f in d.rglob("*") if f.is_file()}

    def refresh(self, **kw):
        return worlds.refresh("Sandbox", "w", "M", self.pl, self.root, add=True, **kw)

    def copies(self):
        return worldcopies.copies(self.root)["copies"]

    def test_back_as_it_was(self):
        before = self.all()
        r = self.refresh()
        self.assertEqual((r["chunks"], r["basements"], r["mods"]), (2, 1, ["M"]))
        self.assertFalse((self.d / "map/325/330.bin").exists())
        q = self.copies()[0]
        self.assertEqual((q["name"], q["whole"], q["why"], q["mod"]), ("w", False, "", "M"))
        with self.assertRaises(ValueError):
            worldcopies.restore("Sandbox", "w", q["copy"], "", self.root)
        worldcopies.restore("Sandbox", "w", q["copy"], "w", self.root)
        after = self.all()
        self.assertEqual(json.loads(after.pop(worlds.NOTE)), {})
        self.assertEqual(after, before)
        self.assertEqual({c["why"] for c in self.copies()}, {"done"})
        with self.assertRaises(ValueError):
            worldcopies.restore("Sandbox", "w", q["copy"], "w", self.root)

    def test_back_after_more_play_keeps_the_rest(self):
        copy = Path(self.refresh()["backup"]).name
        (self.d / "map/326/330.bin").write_bytes(b"made anew")
        (self.d / "map/327").mkdir()
        (self.d / "map/327/330.bin").write_bytes(b"first seen with the mod")
        (self.d / "map/326/900.bin").write_bytes(b"a new base far away")
        f = self.d / "map_basements.bin"
        q = savefix.read_basements(f.read_bytes())
        q["placements"].append({**OTHER, "name": "later", "x": 7000})
        f.write_bytes(savefix.write_basements(q))
        (self.d / "mods.txt").write_text((self.d / "mods.txt").read_text(encoding="utf-8").replace("mod = \\M,\n", "mod = \\M,\n    mod = \\New,\n"), encoding="utf-8")
        r = worldcopies.restore("Sandbox", "w", copy, "w", self.root)
        self.assertEqual((self.d / "map/326/330.bin").read_bytes(), b"old yard")
        self.assertFalse((self.d / "map/327/330.bin").exists())
        self.assertEqual((self.d / "map/326/900.bin").read_bytes(), b"a new base far away")
        q = savefix.read_basements(f.read_bytes())
        self.assertEqual(([p["name"] for p in q["placements"]], q["buildings"]), (["game", "later"], []))
        self.assertEqual(worlds._mods(self.d), {"Else", "New"})
        self.assertEqual((Path(r["backup"]) / "map/327/330.bin").read_bytes(), b"first seen with the mod")

    def test_two_updates_go_back_one_by_one(self):
        first = Path(self.refresh()["backup"]).name
        self.pl = {**self.pl, "basements": [], "chunks": [[326, 900]]}
        second = Path(self.refresh()["backup"]).name  # in the same second: a folder of its own
        self.assertNotEqual(first, second)
        self.assertEqual({c["copy"]: c["why"] for c in self.copies()}, {first: "later", second: ""})
        with self.assertRaises(ValueError):
            worldcopies.restore("Sandbox", "w", first, "w", self.root)
        worldcopies.restore("Sandbox", "w", second, "w", self.root)
        worldcopies.restore("Sandbox", "w", first, "w", self.root)
        self.assertEqual((self.d / "map/326/900.bin").read_bytes(), b"far away")
        self.assertEqual((self.d / "map/325/330.bin").read_bytes(), b"old base")

    def test_a_world_put_away_comes_back(self):
        copy = Path(worlds.refresh("Sandbox", "w", "M", self.pl, self.root, add=True)["backup"]).name
        old = self.all()
        worlds.renew("Sandbox", "w", "M", "w", self.root)
        time.sleep(1.1)  # a world is known by the second of its birth
        shutil.copytree(self.world("Sandbox", "x"), self.d)
        why = {c["copy"]: (c["whole"], c["why"]) for c in self.copies()}
        self.assertEqual(why.pop(copy), (False, "other"))
        whole = next(iter(why))
        r = worldcopies.restore("Sandbox", "w", whole, "w", self.root)
        self.assertEqual(self.all(), old)
        self.assertTrue(Path(r["backup"]).is_dir())  # the new one is put away in its turn
        self.assertEqual({c["copy"]: c["why"] for c in self.copies()}[copy], "")

    def fails(self, what, says="Світ не змінено", **kw):
        before = self.all()
        with mock.patch(what, **kw), self.assertRaises(ValueError) as e:
            self.refresh()
        self.assertIn(says, str(e.exception))
        self.assertEqual(self.all(), before)
        self.assertEqual(self.copies(), [])

    def test_no_room_no_copy_no_write_no_swap_no_delete(self):
        self.fails("shutil.disk_usage", says="замало місця", return_value=mock.Mock(free=10))
        real, n = shutil.copy2, []

        def third(a, b, **kw):
            n.append(a)
            if len(n) == 3:
                raise OSError(28, "No space left on device")
            return real(a, b, **kw)
        self.fails("shutil.copy2", side_effect=third)
        self.fails("pzwe.worldcopies._put", side_effect=OSError(28, "No space left on device"))
        swap, s = config.swap, []

        def second(a, b):
            s.append(b)
            if len(s) == 2:
                raise PermissionError(13, "in use")
            swap(a, b)
        self.fails("pzwe.config.swap", side_effect=second)
        unlink, u = Path.unlink, []

        def held(self, missing_ok=False):
            if self.name == "330.bin":
                u.append(self)
                if len(u) == 2:
                    raise PermissionError(13, "in use")
            unlink(self, missing_ok=missing_ok)
        self.fails("pathlib.Path.unlink", autospec=True, side_effect=held)

    def test_what_can_not_go_back_is_told_and_the_rest_goes(self):
        swap = config.swap

        def held(a, b):
            if Path(b).name == "map_basements.bin" and held.n:
                raise PermissionError(13, "in use")
            held.n += Path(b).name == "map_basements.bin"
            swap(a, b)
        held.n = 0
        unlink = Path.unlink

        def last(self, missing_ok=False):
            if self.parent.name == "326" and self.name == "330.bin":
                raise PermissionError(13, "in use")
            unlink(self, missing_ok=missing_ok)
        before = self.all()
        with mock.patch("pzwe.config.swap", held), mock.patch("pathlib.Path.unlink", last), self.assertRaises(ValueError) as e:
            self.refresh()
        self.assertIn("лише частково", str(e.exception))
        after = self.all()
        self.assertEqual({k for k in before if after.get(k) != before[k]}, {"map_basements.bin"})
        copy = next((self.root / worldcopies.OLD / "Sandbox").iterdir())
        self.assertIn(str(copy), str(e.exception))
        self.assertEqual((copy / "map_basements.bin").read_bytes(), before["map_basements.bin"])

    def test_an_open_world_is_left_alone(self):
        (self.d / "players.db").write_bytes(b"p")
        before = self.all()
        with (self.d / "players.db").open("rb"), self.assertRaises(ValueError):
            self.refresh()
        self.assertEqual(self.all(), before)
        copy = Path(self.refresh()["backup"]).name
        now = self.all()
        with (self.d / "players.db").open("rb"), self.assertRaises(ValueError):
            worldcopies.restore("Sandbox", "w", copy, "w", self.root)
        self.assertEqual(self.all(), now)

    def test_a_server_world(self):
        d = self.world("Multiplayer", "s")
        (d / "mods.txt").unlink()  # it is in the .ini
        (self.root / "Server").mkdir()
        (self.root / "Server/s.ini").write_text("Mods=M\nMap=Muldraugh, KY\n", encoding="utf-8")
        before = self.all(d)
        r = worlds.refresh("Multiplayer", "s", "M", self.pl, self.root)
        self.assertEqual((r["chunks"], r["basements"], r["mods"]), (2, 1, []))
        worldcopies.restore("Multiplayer", "s", Path(r["backup"]).name, "s", self.root)
        after = self.all(d)
        after.pop(worlds.NOTE)
        self.assertEqual(after, before)

    def test_strange_names(self):
        for mode, name in (("..", "w"), ("Sandbox", ".."), ("Sandbox/w", "x"), ("", "w")):
            with self.assertRaises(ValueError):
                worldcopies.restore(mode, name, "w-20260101-000000", name, self.root)


if __name__ == "__main__":
    unittest.main()
