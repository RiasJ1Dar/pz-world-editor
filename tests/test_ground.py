"""Painted ground (ground.py), objects (decor.py) and their biome pictures."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image  # noqa: E402

from pzwe import biome, config, decor, ground, house_copy, lotbin  # noqa: E402

G = config.GAME_MAPS / "Muldraugh, KY"
X, Y = 41 * 256, 40 * 256


def at(pk, x, y, z=0):
    return (house_copy._get(pk, x % 256, y % 256, z) or (-1, []))[1]


class Brush(unittest.TestCase):
    def test_sizes_and_lines(self):
        self.assertEqual([len(ground.squares(points=[[50, 50]], radius=r)) for r in (1, 2, 3, 4, 5)], [1, 9, 25, 45, 77])
        self.assertEqual(len(ground.squares(points=[[0, 0], [6, 3]])), 7)
        self.assertEqual(len(ground.squares("area", rect=[3, 3, 10, 10])), 100)
        for bad in ({"radius": 0, "points": [[1, 1]]}, {"radius": 25, "points": [[1, 1]]}, {"points": []}, {"shape": "area", "rect": [0, 0, 1025, 1025]}):
            with self.assertRaises(ValueError):
                ground.squares(**bad)

    def test_paint_erase_and_tidy(self):
        p = {}
        self.assertEqual(ground.paint(p, "sand", "area", rect=[X + 250, Y + 5, 12, 2])["painted"], 24)
        self.assertEqual(sorted(p["ground"]["cells"]), ["41,40", "42,40"])
        ground.paint(p, "floors_exterior_street_01_16", points=[[X + 5, Y + 5]])
        ground.paint(p, "floors_exterior_street_01_17", points=[[X + 6, Y + 5]])
        ground.paint(p, "erase", points=[[X + 5, Y + 5]])
        self.assertEqual(p["ground"]["tiles"], ["floors_exterior_street_01_17"])
        self.assertEqual(ground.rasters(p)[41, 40][5 * 256 + 6], ground.OWN)
        ground.paint(p, "erase", "area", rect=[X, Y, 300, 20])
        self.assertNotIn("ground", p)
        with self.assertRaises(ValueError):
            ground.paint(p, "walls_exterior_house_01_0", points=[[X, Y]])
        with self.assertRaises(ValueError):
            ground.paint(p, "sand", points=[[5, 5]])

    def test_water_leaves_own_things_dry(self):
        p = {"spawn_points": [{"x": X + 11, "y": Y + 10, "z": 0}]}
        r = ground.paint(p, "water", points=[[X + 10, Y + 10]], radius=2)
        self.assertEqual((r["painted"], r["skipped"]), (8, 1))


class Cell(unittest.TestCase):
    def test_edges_agree_with_the_game(self):
        """Edges laid by our rules on the game's own ground: nearly always the ones the game has."""
        h, pk = lotbin.load(G, 39, 38)
        same = all_ = 0
        for x in range(1, 255):
            for y in range(1, 255):
                ts = at(pk, x, y)
                me = ts and ground.ground_of(ts[0])
                if not me or me[0] == ground.S:
                    continue
                side = {}
                for d, (i, j) in {"n": (0, -1), "w": (-1, 0), "e": (1, 0), "s": (0, 1)}.items():
                    v = at(pk, x + i, y + j)
                    side[d] = ground.ground_of(v[0]) if v else None
                if any(v and v[0] == ground.S for v in side.values()):
                    continue
                want = {self._norm(t) for t in ground.edges(me, side, x, y)}
                got = {self._norm(t) for t in ts[1:] if ground._is_edge(t)}
                if want or got:
                    all_ += 1
                    same += want == got
        self.assertGreater(all_, 1000)
        self.assertGreater(same / all_, .9)

    def test_pictures(self):
        """Every edge the editor can lay has a picture in the game (streets have one set of edges, not two)."""
        from pzwe import render
        got = set()
        order = sorted(ground.RANK, key=ground.RANK.get)
        for k in order[:-1]:
            for side in ({c: k for c in s} for s in ("n", "w", "e", "s", "nw", "se", "sw", "ne", "nwes")):
                for x in range(12):
                    got |= set(ground.edges(order[-1], side, x, 3))
        self.assertGreater(len(got), 80)
        self.assertEqual([t for t in sorted(got) if not (f := render._tiles().frame(t, 1.0)) or not f.getbbox()], [])

    @staticmethod
    def _norm(t):
        s, _, n = t.rpartition("_")
        n = int(n)
        return s, n // 16, n % 16 - 4 if n % 16 > 11 else n % 16

    def test_ground_lies_over_the_cell(self):
        h, pk = lotbin.load(G, 41, 40)
        house = ground.indoors(h)
        hx, hy = min(house)
        p = {}
        ground.paint(p, "forest", "area", rect=[X + 60, Y + 60, 40, 40])
        ground.paint(p, "asphalt", points=[[X + hx, Y + hy]], radius=3)
        ground.paint(p, "water", "area", rect=[X + 100, Y + 60, 8, 8])
        floor = list(at(pk, hx, hy))
        r = ground.apply(h, pk, p, 41, 40)
        self.assertGreater(r["squares"], 1500)
        self.assertEqual(at(pk, hx, hy), floor)
        trees = sum(any(t in ground.TREES for t in at(pk, x, y)) for x in range(60, 100) for y in range(60, 100))
        self.assertTrue(.15 < trees / 1600 < .25, trees)
        self.assertEqual(ground.ground_of(at(pk, 103, 63)[0]), (ground.W, 0))
        self.assertEqual(len(at(pk, 103, 63)), 1)
        self.assertTrue(any(t.startswith("blends_natural_02") for t in at(pk, 99, 63)[1:]))  # the shore on the grass beside
        again = lotbin.load(G, 41, 40)
        ground.apply(*again, p, 41, 40)
        self.assertEqual(pk.chunks, again[1].chunks)

    def test_ground_goes_up_to_the_walls(self):
        """The south and east walls stand on squares outside: no strip of the old grass is left along them."""
        h, pk = lotbin.load(G, 41, 40)
        rooms = {(i, j) for r in h.rooms if r.level == 0 and r.name != "emptyoutside" for x, y, w, d in r.rects for i in range(x, x + w) for j in range(y, y + d)}
        wall = [q for q in ground.indoors(h) - rooms if 0 <= min(q) and max(q) < 256 and (t := at(pk, *q)) and ground.ground_of(t[0]) and any(v.startswith("walls_") for v in t)]
        self.assertGreater(len(wall), 20)
        before = {q: [t for t in at(pk, *q) if t.startswith("walls_")] for q in wall}
        inside = {q: at(pk, *q) for q in rooms if 0 <= min(q) and max(q) < 256 and at(pk, *q)}
        p = {}
        ground.paint(p, "asphalt_light", "area", rect=[X, Y, 256, 256])
        ground.apply(h, pk, p, 41, 40)
        self.assertEqual({ground.ground_of(at(pk, *q)[0]) for q in wall}, {(ground.S, 32)})
        self.assertEqual({q: [t for t in at(pk, *q) if t.startswith("walls_")] for q in wall}, before)
        self.assertEqual({q: at(pk, *q) for q in inside}, inside)

    def test_water_does_not_wash_a_wall_away(self):
        h, pk = lotbin.load(G, 41, 40)
        rooms = {(i, j) for r in h.rooms if r.level == 0 and r.name != "emptyoutside" for x, y, w, d in r.rects for i in range(x, x + w) for j in range(y, y + d)}
        wall = [q for q in ground.indoors(h) - rooms if 0 <= min(q) and max(q) < 256 and (t := at(pk, *q)) and ground.ground_of(t[0]) and any(v.startswith("walls_") for v in t)]
        self.assertGreater(len(wall), 20)
        before = {q: [t for t in at(pk, *q) if t.startswith("walls_")] for q in wall}
        p = {}
        ground.paint(p, ground.WATER, "area", rect=[X, Y, 256, 256])
        self.assertGreater(ground.apply(h, pk, p, 41, 40)["water"], 1000)
        self.assertEqual({q: [t for t in at(pk, *q) if t.startswith("walls_")] for q in wall}, before)

    def test_border_reaches_the_next_cell(self):
        p = {}
        ground.paint(p, "water", "area", rect=[X + 250, Y + 100, 6, 6])
        self.assertEqual(sorted(ground.cells(p)), [(41, 40), (42, 40)])


class Things(unittest.TestCase):
    def test_whole_groups(self):
        q = next(q for q in decor._all() if q["size"] == [2, 1, 1] and len(q["tiles"]) > 1)
        a = decor.make(q["tiles"][0], X + 5, Y + 5)
        self.assertEqual(len(a["parts"]), 2)
        self.assertEqual(decor.make(a["parts"][1][3], 0, 0)["tile"], q["tiles"][0])
        for t in decor._game_groups().values():
            self.assertEqual(len({tuple(v[:3]) for v in t}), len(t))

    def test_put_move_and_take_out(self):
        h, pk = lotbin.load(G, 41, 40)
        free = [(x, y) for x in range(30, 220) for y in range(30, 220)
                if all(len(at(pk, x + i, y + j)) == 1 and ground.ground_of(at(pk, x + i, y + j)[0]) for i in range(6) for j in range(3))]
        x, y = free[0]
        q = next(q for q in decor._all() if q["size"] == [2, 1, 1])
        p, t = {}, q["tiles"][0]
        self.assertEqual(decor.add(p, [{"tile": t, "x": X + x, "y": Y + y}]), 1)
        with self.assertRaises(ValueError):  # one of the two is on the first: none is put
            decor.add(p, [{"tile": t, "x": X + x + 3, "y": Y + y}, {"tile": t, "x": X + x + 1, "y": Y + y}])
        self.assertEqual(len(p["decor"]), 1)
        decor.move(p, 0, 1, 0)
        self.assertEqual(decor.inside(p, [X + x + 2, Y + y, 1, 1]), [0])
        self.assertEqual(decor.apply(pk, p, 41, 40), 2)
        self.assertEqual(at(pk, x + 1, y)[-1], t)
        decor.remove(p, 0)
        decor.tidy(p)
        self.assertEqual(p, {})


class Biome(unittest.TestCase):
    def test_values_of_painted_ground(self):
        p = {}
        ground.paint(p, "forest", "area", rect=[X + 20, Y + 20, 20, 20])
        ground.paint(p, "asphalt", "area", rect=[X + 40, Y + 20, 5, 20])
        ground.paint(p, "water", "area", rect=[X + 60, Y + 20, 5, 5])
        with tempfile.TemporaryDirectory() as d:
            biome.update(Path(d), p)
            with Image.open(Path(d) / "maps" / "biomemap_41_40.png") as im:
                px = im.convert("RGB").load()
                self.assertEqual(px[25, 25][:2], (biome.WOOD, biome.WOOD))
                self.assertEqual(px[42, 25][:2], (biome.BARE, biome.BARE))
                self.assertEqual(px[38, 25][:2], (biome.BARE, biome.WOOD))  # no big tree over the road
                self.assertEqual(px[62, 22][:2], (0, 0))


if __name__ == "__main__":
    unittest.main()
