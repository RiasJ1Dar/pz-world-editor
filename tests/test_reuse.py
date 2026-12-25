"""A big map made again takes the parts that have not changed from the earlier one."""
import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import bigmap  # noqa: E402
from pzwe.dice import Dice, Used  # noqa: E402


class Reuse(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)

    def base(self, name, signs, ready):
        d = self.root / name
        d.mkdir()
        (d / "base.json").write_text(json.dumps({"parts": list(signs), "signs": signs}), encoding="utf-8")
        for i, k in enumerate(signs):
            x = 40 + i
            if ready:
                for n in (f"{x}_7.lotheader", f"world_{x}_7.lotpack", f"chunkdata_{x}_7.bin"):
                    (d / n).write_text(f"{name} {k}", encoding="utf-8")
            else:
                (d / f"part-{k}.json").write_text(json.dumps({"cells": [[x, 7]]}), encoding="utf-8")
        if ready:
            (d / bigmap.FEATURES).write_bytes(gzip.compress(json.dumps({"40-7": [["house"], []]}).encode()))
        return d

    def test_only_what_changed_is_made(self):
        self.base("a", {"0-0": "same", "4-0": "old"}, True)
        d = self.base("b", {"0-0": "same", "4-0": "new"}, False)
        self.assertEqual(bigmap.reuse(d), 1)
        self.assertEqual(bigmap.left(d), ["4-0"])
        self.assertEqual((d / "40_7.lotheader").read_text(encoding="utf-8"), "a 0-0")
        self.assertFalse((d / "41_7.lotheader").exists())
        self.assertEqual(json.loads((d / "map-40-7.json").read_text(encoding="utf-8")), [["house"], []])

    def test_an_unfinished_map_gives_nothing(self):
        a = self.base("a", {"0-0": "same"}, True)
        (a / "world_40_7.lotpack").unlink()
        d = self.base("b", {"0-0": "same"}, False)
        self.assertEqual((bigmap.reuse(d), bigmap.left(d)), (0, ["0-0"]))

    def test_another_version_of_the_game_map_is_another_part(self):
        about = {"m": {"cells": [1, 1, 1, 1]}, "mod_id": "A", "map": "M"}
        f = self.root / "1_1.lotheader"
        f.write_bytes(b"1")
        with mock.patch.object(bigmap.basecell, "game_dir", return_value=self.root):
            was = bigmap._same(about)
            self.assertEqual(bigmap._same(about), was)
            f.write_bytes(b"22")
            self.assertNotEqual(bigmap._same(about), was)

    def test_luck_belongs_to_the_place(self):
        a, b = Dice(5), Dice(5)
        b.at(1, 2).random()  # one more house at the other end of the town
        self.assertEqual(a.at(300, 40).random(), b.at(300, 40).random())
        self.assertNotEqual(a.at(300, 41).random(), b.at(300, 40).random())
        self.assertEqual(a.of("shop").random(), b.of("shop").random())
        self.assertEqual(Used.cell(255.9, 256), (0, 1))


if __name__ == "__main__":
    unittest.main()
