"""The booths of a market: wall to wall they are trading rows, one house each, and none of them is lost."""
import math
import random
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_realmap as t  # noqa: E402
from pzwe import house_copy, needs, osm, outline, plangen, plans, realmap  # noqa: E402

setUpModule, tearDownModule = t.setUpModule, t.tearDownModule


def booth(x, y, w=2.0, h=2.0, a=0.0, c=(0, 0)):
    return outline._turned([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)], a, c)


def rows(rings):
    return sorted((sorted(some) for _, some in outline.market(rings)), key=lambda q: q[0])


class Market(unittest.TestCase):
    def test_two_lines_back_to_back_are_one_row(self):
        for a in (0, .1, .6):
            ((ring, some), ) = outline.market([booth(100 + 2 * i, 100 + 2 * j, a=a, c=(100, 100)) for i in range(15) for j in (0, 1)])
            self.assertEqual(len(some), 30)
            self.assertAlmostEqual(outline._area(ring), 120, delta=3)
            self.assertLess(math.dist(outline._centre(ring), outline._centre(booth(100, 100, 30, 4, a, (100, 100)))), .3)

    def test_an_aisle_keeps_rows_apart(self):
        self.assertEqual(rows([booth(2 * i, y) for y in (0, 3) for i in range(6)]), [list(range(6)), list(range(6, 12))])

    def test_a_corner_is_cut(self):
        some = rows([booth(2 * i, 0) for i in range(12)] + [booth(0, 2 + 2 * i) for i in range(12)])
        self.assertEqual(sorted(i for q in some for i in q), list(range(24)))
        self.assertEqual(len(some), 2)

    def test_a_long_row_in_parts_of_one_length(self):
        some = rows([booth(2 * i, 0) for i in range(45)])
        self.assertEqual([len(q) for q in some], [22, 23] if len(some[0]) == 22 else [23, 22])

    def test_booths_askew_in_a_line(self):
        ((ring, some), ) = outline.market([booth(2.1 * i, .9 * i) for i in range(8)])
        self.assertEqual(len(some), 8)
        self.assertLess(outline._area(ring), 45)

    def test_a_ring_of_booths_leaves_its_yard_free(self):
        rings = [booth(2 * i, y) for i in range(10) for y in (0, 18)] + [booth(x, 2 + 2 * i) for i in range(8) for x in (0, 18)]
        for ring, _ in outline.market(rings):
            self.assertFalse(outline.inside((10, 10), ring))

    def test_a_booth_alone_stays(self):
        self.assertEqual(outline.market([booth(0, 0), booth(9, 0)]), [])
        self.assertEqual(outline.market([]), [])

    def test_only_booths(self):
        homes = [(booth(0, 0), {"building": "retail"}), (booth(2, 0), {"building": "house"}), (booth(4, 0, 9, 9), {"building": "retail"})]
        self.assertEqual(realmap._market(homes, 1), homes)
        homes = [(booth(2 * i, 0), {"building": "kiosk", "shop": "shoes" if i else "fuel", realmap.WHOSE: f"w/{i}"}) for i in range(3)]
        ((_, tags), ) = realmap._market(homes, 1)
        self.assertEqual(tags[realmap.BOOTHS][1], ["shoes"])  # no petrol station in a booth
        self.assertEqual(sorted(v for v, _ in tags[realmap.BOOTHS][0]), ["w/0", "w/1", "w/2"])

    def test_stalls(self):
        for w, h, n in ((37, 4, 6), (26, 2, 4), (13, 3, 2), (5, 5, 1)):
            p = plangen.finish(plangen.row(w, h, [("grocery", "storage"), ("clothesstore", "storage")]), 3, True, {})
            self.assertEqual(plans.check(p)["warnings"], [])
            self.assertEqual(len(p["rooms"]), n)
            self.assertEqual((p["w"], p["h"]), (w, h))
            self.assertEqual({r["name"] for r in p["rooms"]}, {"grocery", "clothesstore"} if n > 1 else {"grocery"})

    def test_none_is_lost_and_there_is_what_to_find(self):
        p = lambda *q: [t.at(x, y) for x, y in q]  # noqa: E731
        box = lambda x, y, w, h: p((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))  # noqa: E731
        some = [t.way(1, {"highway": "residential"}, p((-120, 60), (120, 60)))]
        some += [t.way(10 + k, {"building": "retail"}, box(-40 + 2 * i, y + 2 * j, 2, 2)) for k, (i, j, y) in enumerate((i, j, y) for y in (10, 18, 26) for i in range(15) for j in (0, 1))]
        d, q = {"items": osm.overpass({"elements": some}), "date": "2026-12-01", "credit": osm.CREDIT, "requests": 1}, {"mod_id": "x", "name": "x"}
        with mock.patch.object(osm, "fetch", return_value=d):
            out = realmap.make(q, True, lat=t.LAT, lon=t.LON, size=512, at=[90, 90], place="Тест", sky=False, form="map")
        count = next(v for v in (q.get("new_map", {}).get("real", {}).get("count"), (out or {}).get("count") if isinstance(out, dict) else None) if v)
        self.assertEqual((count["given"], count["lost"]), (90, 0))
        self.assertEqual(len(q["moved"]), 3)
        self.assertEqual(count["truth"]["place"], 100)
        shops = {r for v in needs.NEEDS.values() for r in (v["main"], *v["rooms"])}
        for m in q["moved"]:
            self.assertGreaterEqual(max(m["bbox"][2:]), 28)
            x, y = m["to"]
            head, _, _ = house_copy.compose(q, x // 256, y // 256)
            self.assertTrue(shops & {r.name for r in head.rooms}, {r.name for r in head.rooms})

    def test_what_stands_on_the_ground_of_a_market_trades(self):
        ground = [([booth(0, 0, 100, 100)], [], {"amenity": "marketplace"})]
        kinds = [({"building": "yes"}, 1), ({"building": "garages"}, 1), ({"building": "commercial", "building:levels": "2"}, 1), ({"building": "yes", "building:levels": "5"}, 0),
                 ({"building": "apartments"}, 0), ({"building": "yes", "amenity": "toilets"}, 0), ({"building": "yes", "shop": "car_repair"}, 0), ({"building": "retail", "shop": "mall"}, 1)]
        out = realmap._traders([(booth(10 * i, 5, 6, 6), q) for i, (q, _) in enumerate(kinds)] + [(booth(150, 5, 6, 6), {"building": "yes"})], ground, 1)
        self.assertEqual([int(realmap.STALLS in q) for _, q in out], [v for _, v in kinds] + [0])
        self.assertEqual(out[1][1]["building"], "retail")

    def test_a_market_of_long_buildings(self):
        p = lambda *q: [t.at(x, y) for x, y in q]  # noqa: E731
        box = lambda x, y, w, h: p((x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y))  # noqa: E731
        some = [t.way(1, {"highway": "residential"}, p((-120, 60), (120, 60))), t.way(2, {"amenity": "marketplace"}, box(-60, -40, 110, 90))]
        some += [t.way(10 + k, {"building": "garages" if k else "yes"}, box(-50, y, 60, 4)) for k, y in enumerate((-20, -10, 0))] + [t.way(20, {"building": "commercial"}, box(-50, 15, 60, 14))]
        d, q = {"items": osm.overpass({"elements": some}), "date": "2026-12-01", "credit": osm.CREDIT, "requests": 1}, {"mod_id": "x", "name": "x"}
        with mock.patch.object(osm, "fetch", return_value=d):
            realmap.make(q, True, lat=t.LAT, lon=t.LON, size=512, at=[90, 90], place="Тест", sky=False, form="map")
        self.assertEqual(len(q["moved"]), 4)
        self.assertEqual(sorted((m["source"]["name"], m["rooms"]) for m in q["moved"]), [("Крамниці 60×14", 18)] + [("Торговий ряд 60×4", 10)] * 3)
        shops = {v["main"] for v in needs.NEEDS.values()}
        for m in q["moved"]:
            x, y = m["to"]
            head, _, _ = house_copy.compose(q, x // 256, y // 256)
            self.assertGreaterEqual(len(shops & {r.name for r in head.rooms}), 6)

    def test_the_doors_of_a_row_are_on_its_long_side(self):
        n = 120
        for street in ("end", "side"):
            taken, out = [bytearray(n) for _ in range(n)], {"houses": [], "lots": [], "yard": []}
            for v in range(n):
                taken[v if street == "side" else 30][20 if street == "side" else v] = 1
            self.assertTrue(realmap._own(out, {}, "shop+food+clothes+tools", 1, (40, 40, 4, 36), taken, n, 0, 0, None, random.Random(1), False, 1))
            (h, ) = out["houses"]
            self.assertEqual(h["own"][1:3], (36, 4))
            self.assertIn(h["side"], "ew")


if __name__ == "__main__":
    unittest.main()
