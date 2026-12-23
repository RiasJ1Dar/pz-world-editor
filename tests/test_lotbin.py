"""The own reader and writer of the game's compiled cells (lotbin.py)."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pzwe import lotbin, lotsrc  # noqa: E402
from pzwe.config import GAME_MAPS  # noqa: E402

MAP = GAME_MAPS / "Muldraugh, KY"
# a town with basements, a police station, water at the edge of the world, rooms over the edge of a cell
CELLS = [(31, 44), (41, 38), (0, 18), (10, 53)]


def empty(mn=0, mx=1):
    h = lotsrc.Header(1, mn, mx, [], [], [], lotsrc.density_text([0] * 1024))
    return h, lotsrc.Pack(1, mn, mx, [{} for _ in range(1024)])


class Cells(unittest.TestCase):
    def test_same_bytes(self):
        for x, y in CELLS:
            n = lotsrc.names(x, y)
            hb, pb, nb = ((MAP / n[k]).read_bytes() for k in ("header", "pack", "chunkdata"))
            h = lotbin.parse_header(hb)
            p = lotbin.parse_pack(pb, h, raw=True)
            self.assertEqual(lotbin.header_bytes(h), hb)
            self.assertEqual(lotbin.pack_bytes(p, h.tiles), pb)
            self.assertEqual(lotbin.used_tiles(p), h.tiles)
            self.assertEqual(lotbin.nav_bytes(lotbin.parse_nav(nb)), nb)

    def test_flags_like_the_game(self):
        h, p = lotbin.load(MAP, 41, 38)
        mine, game = lotbin.nav_flags(h, p), lotbin.parse_nav((MAP / "chunkdata_41_38.bin").read_bytes())
        other = sum(a != b for c, d in zip(mine, game) for a, b in zip(c, d))
        self.assertLess(other, 65536 * 0.01)

    def test_empty_cell(self):
        h, p = empty()
        b = lotbin.pack_bytes(p, [])
        self.assertEqual(len(b), 16396)
        self.assertEqual(lotbin.parse_pack(b, h).chunks, p.chunks)
        self.assertEqual(lotbin.nav_bytes(lotbin.nav_flags(h, p)), b"\0\1" + b"\5" * 1024)

    def test_save_and_text(self):
        h, p = empty()
        h.rooms = [lotsrc.Room("kitchen", 0, [(250, 0, 10, 4)], [(7, 251, 1)])]  # goes over the edge
        h.buildings = [[0]]
        for x in range(250, 256):
            p.chunks[(x // 8) * 32][lotsrc._pos(0, x % 8, 1, 0)] = (-1, ["floors_interior_tilesandwood_01_18"])
        p.chunks[31 * 32][lotsrc._pos(0, 7, 1, 0)] = (-1, ["floors_interior_tilesandwood_01_18", "walls_interior_house_01_85"])
        with tempfile.TemporaryDirectory() as t:
            lotbin.save(t, 5, 6, h, p)
            h2, p2 = lotbin.load(t, 5, 6)
            self.assertEqual((h2.rooms, h2.buildings), (h.rooms, h.buildings))
            self.assertEqual(p2.chunks[31 * 32][lotsrc._pos(0, 7, 1, 0)][0], 0)  # the room comes from the outline
            nav = lotbin.parse_nav(Path(t, "chunkdata_5_6.bin").read_bytes())
            self.assertEqual(nav[31][1 * 8 + 7], lotbin.ROOM | lotbin.NORTH)
            self.assertEqual(nav[31][3 * 8 + 7], lotbin.ROOM)  # a room without a floor tile
            self.assertEqual(lotsrc.parse_header(lotsrc.header_text(h2)), h2)
            self.assertEqual(lotsrc.parse_pack(lotsrc.pack_text(p2)).chunks, p2.chunks)

    def test_refusals(self):
        n = lotsrc.names(41, 38)
        hb, pb = (MAP / n["header"]).read_bytes(), (MAP / n["pack"]).read_bytes()
        h = lotbin.parse_header(hb)
        for bad in (hb[:-1], hb[:400], b"LOTH\2\0\0\0" + hb[8:]):
            with self.assertRaises(lotbin.LotError):
                lotbin.parse_header(bad)
        with self.assertRaises(lotbin.LotError):
            lotbin.parse_pack(pb[:len(pb) // 2], h)
        e, _ = empty()
        e.density_text = lotsrc.density_text([256] + [0] * 1023)
        with self.assertRaises(lotbin.LotError):
            lotbin.header_bytes(e)
        for nav in (b"\0\1" + b"\6" * 1024, b"\0\1" + b"\0" * 1025, b"\1\1" + b"\0" * 1024):
            with self.assertRaises(lotbin.LotError):
                lotbin.parse_nav(nav)


class OldCells(unittest.TestCase):
    def test_rule_of_the_game(self):
        self.assertEqual(lotbin.old_cells_of({(41, 40)}), set())
        self.assertEqual(lotbin.old_cells_of({(41, 39), (42, 40)}), {(35, 34)})
        self.assertEqual(lotbin.complete({(41, 40)}), {(41, 40)})  # a lone cell takes nothing over: no neighbours needed
        for old in ((35, 34), (34, 34), (0, 0), (7, 11)):
            have = lotbin.complete(set(), {old})
            self.assertIn(old, lotbin.old_cells_of(have))
            for a, b in lotbin.old_cells_of(have):
                self.assertLessEqual(lotbin.cells_under(a, b), have)
            self.assertLessEqual(len(have), 36)


if __name__ == "__main__":
    unittest.main()
