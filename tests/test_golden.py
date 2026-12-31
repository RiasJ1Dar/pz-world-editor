"""Regression checks against fixed results on the real game (tests/golden/*.json).

The same files were the reference for PZ Server Studio's basement code (pz-server-studio, commit 2d2f1f1), so
both programs agree: catalog sizes, spot checks, bunker lift stops and the mod files for one and two basements.
Skipped without the game.
"""
import os
import json
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pzwe import basements, placement  # noqa: E402
from pzwe.config import GAME_DIR, RUNS_DIR  # noqa: E402

GOLD = Path(__file__).resolve().parent / "golden"
HAVE_GAME = (GAME_DIR / "media" / "maps" / "Muldraugh, KY").is_dir()


def gold(name):
    return json.loads((GOLD / name).read_text(encoding="utf-8"))


@unittest.skipUnless(HAVE_GAME, "the game is not installed")
class Golden(unittest.TestCase):
    def test_catalog_sizes(self):
        g = gold("basement-catalog.json")
        for it in g["items"]:
            d = placement.definition(it["name"])
            self.assertIsNotNone(d, it["name"])
            for k in ("width", "height", "stairx", "stairy", "stairDir"):
                self.assertEqual(d[k], it[k], f"{it['name']} {k}")

    def test_spot_checks(self):
        for c in gold("basement-checks.json")["cases"]:
            i, want = c["input"], c["output"]
            got = placement.check(i["basement"], i["x"], i["y"], i["project"])
            with self.subTest(c["case"]):
                self.assertEqual(got["status"], want["status"])
                self.assertEqual(got["problems"], want["problems"])
                self.assertEqual(got["warnings"], want["warnings"])
                self.assertEqual(got["footprint"], want["footprint"])

    def test_lift_stops(self):
        vanilla = basements._parse_vanilla()["basements"]
        for c in gold("basement-lifts.json"):
            r = {"choices": [c["basement"]], "x": c["x"], "y": c["y"], "z": c["z"]}
            with self.subTest(c["basement"]):
                self.assertEqual(basements.lift_data(r, vanilla.get(c["basement"])), c.get("lift"))

    def test_mod_files(self):
        tmp = RUNS_DIR / f"_golden-test{os.getpid()}"
        for name in ("basement-mod-one.json", "basement-mod-two.json"):
            g = gold(name)
            i = g["input"]
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            try:
                r = basements.write_mod(str(tmp), i["mod_id"], i["placements"], name=i["name"], overwrite=True)
                root = Path(r["mod"])
                files = {str(Path(f).relative_to(root)).replace("\\", "/"): Path(f).read_text(encoding="utf-8")
                         for f in r["files"]}
                with self.subTest(name):
                    for path, text in g["files"].items():  # + BunkerLiftData.lua for deep bunkers (lift test)
                        self.assertEqual(files.get(path), text, path)
                    self.assertEqual(r["definitions_added"], g["definitions_added"])
            finally:
                shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
