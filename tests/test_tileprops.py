"""The reader of the game's .tiles files (pzwe/tileprops.py)."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import tileprops as T  # noqa: E402
from pzwe.config import GAME_DIR  # noqa: E402


class Reader(unittest.TestCase):
    def test_small_file(self):
        i = lambda *n: struct.pack(f"<{len(n)}i", *n)  # noqa: E731
        b = b"tdef" + i(1, 1) + b"set_01\nset_01.png\n" + i(8, 16, 1, 2) + i(0) + i(2) + b"solid\n\ncontainer\ncrate\n"
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.tiles"
            f.write_bytes(b)
            self.assertEqual(T.read(f), {"set_01_1": {"solid": "", "container": "crate"}})
            f.write_bytes(b"nope" + b[4:])
            with self.assertRaises(ValueError):
                T.read(f)

    @unittest.skipUnless((GAME_DIR / "media" / "tile_definitions").is_dir(), "the game is not installed")
    def test_game(self):
        self.assertGreater(len(T.game()), 30000)
        self.assertTrue(T.is_floor("floor_carpet_motif_11") and not T.blocks("floor_carpet_motif_11"))
        self.assertTrue(T.is_water("blends_natural_02_0") and T.blocks("vegetation_trees_01_8"))
        self.assertFalse(T.blocks("walls_interior_house_01_1"))
        self.assertEqual(T.props("furniture_shelving_01_3")["container"], "shelves")


if __name__ == "__main__":
    unittest.main()
