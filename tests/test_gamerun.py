"""The throw-away profile of a game test: quick to make, and nothing in it is the only copy."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pzwe import gamerun  # noqa: E402


class Profile(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.mod = self.dir / "mods/Town"
        for name, text in {"42/mod.info": "name=Town\nid=Town\n", "42/media/maps/Town/1_1.lotheader": "head", "42/media/maps/Town/world_1_1.lotpack": "pack",
                           "42/media/maps/Town/map.info": "title=Town", "worlded-base/abc/1_1.lotheader": "old", "42/media/worlded-base/x.txt": "kept"}.items():
            (self.mod / name).parent.mkdir(parents=True, exist_ok=True)
            (self.mod / name).write_text(text, encoding="utf-8")

    def test_only_what_the_game_reads(self):
        out = self.dir / "run"
        self.assertEqual(gamerun.prepare(out, [self.mod], False, "EN"), ["Town"])
        there = {p.relative_to(out / "mods/Town").as_posix() for p in (out / "mods/Town").rglob("*") if p.is_file()}
        here = {p.relative_to(self.mod).as_posix() for p in self.mod.rglob("*") if p.is_file()}
        self.assertEqual(there, here - {"worlded-base/abc/1_1.lotheader"})
        self.assertEqual((out / "mods/Town/42/media/maps/Town/world_1_1.lotpack").read_text(encoding="utf-8"), "pack")

    def test_the_mod_outlives_the_profile(self):
        out = self.dir / "run"
        gamerun.prepare(out, [self.mod], False, "EN")
        (out / "mods/Town/42/media/maps/Town/map.info").write_text("changed", encoding="utf-8")
        shutil.rmtree(out)
        self.assertEqual((self.mod / "42/media/maps/Town/world_1_1.lotpack").read_text(encoding="utf-8"), "pack")
        self.assertEqual((self.mod / "42/media/maps/Town/map.info").read_text(encoding="utf-8"), "title=Town")


if __name__ == "__main__":
    unittest.main()
