"""Own tiles from pictures, tiles of other mods, the .pack and .tiles files (pzwe/owntiles.py)."""
import base64
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from pzwe import decor, editor_api, house_copy, i18n_en, modimport, plans, planstore, objects as O, owntiles as W, placement, render, tileprops as T, tilesheets  # noqa: E402
from pzwe.config import GAME_DIR  # noqa: E402

GAME = (GAME_DIR / "media" / "tile_definitions").is_dir()


def frame(color=(200, 40, 40, 255), at=(40, 150), size=(40, 80)) -> bytes:
    im = Image.new("RGBA", W.FRAME, (0, 0, 0, 0))
    im.paste(Image.new("RGBA", size, color), at)
    return W.png(im)


class Files(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.root = Path(self.d.name)

    def test_pack(self):
        two = [("my_01_0", W.open_picture(frame())), ("my_01_1", W.open_picture(frame((40, 200, 40, 255))))]
        f = self.root / "my_01.pack"
        f.write_bytes(W.pack_bytes("my_01", two))
        self.assertEqual(f.read_bytes(), W.pack_bytes("my_01", two))
        page = tilesheets.index_pack(f)[0]
        self.assertEqual([s[:2] + s[4:] for s in page.sprites], [("my_01", 0, 40, 80, 40, 150, 128, 256), ("my_01", 1, 40, 80, 40, 150, 128, 256)])
        im = W._sheet(page.pack, page.png_offset, page.png_length)
        x, y = page.sprites[0][2:4]
        self.assertEqual(im.getpixel((x + 10, y + 10)), (200, 40, 40, 255))
        self.assertEqual([s[2:4] for s in page.sprites], [(0, 0), (41, 0)])

    def test_tiles(self):
        f = self.root / "demo.tiles"
        f.write_bytes(W.tiles_bytes("demo", [{}, {"Foo": "Bar"}]))
        self.assertEqual(len(f.read_bytes()), 58)
        s = T.sheets(f)["demo"]
        self.assertEqual((s["columns"], s["rows"], s["number"], s["count"], s["tiles"]), (8, 1, 1, 2, [{}, {"Foo": "Bar"}]))
        W.tiles_bytes("demo", [{}] * 512)
        for bad in ([{}] * 513, [], [{"a": "b\nc"}], [{"a": "кирилиця"}]):
            with self.assertRaises(ValueError):
                W.tiles_bytes("demo", bad)

    def test_fit(self):
        im = W.fit(frame())
        self.assertEqual(W.png(im), frame())
        b = io.BytesIO()
        Image.new("RGB", (300, 300), (10, 20, 30)).save(b, "JPEG")
        im = W.fit(b.getvalue(), 50, 10)
        self.assertEqual((im.size, im.getchannel("A").getbbox()), (W.FRAME, (32, 172, 96, 236)))
        for bad in (b"abc", W.png(Image.new("RGBA", (50, 50), (0, 0, 0, 0)))):
            with self.assertRaises(ValueError):
                W.fit(bad)

    @unittest.skipUnless(GAME, "the game is not installed")
    def test_build_mod(self):
        (self.root / "a.png").write_bytes(frame())
        spec = {"format": "SimplePZTileset", "version": 1, "modId": "WETestTiles", "name": "Tiles", "tileset": "we_fence_01",
                "fileNumber": 300, "tiles": [{"png": "a.png", "copyFrom": "carpentry_01_16", "properties": {"CustomName": "Box"}},
                                             {"png": "a.png", "properties": {"WallN": ""}}]}

        def build(**k):
            (self.root / "t.json").write_text(json.dumps({**spec, **k}), encoding="utf-8")
            with mock.patch.object(placement, "check_writable", lambda f: Path(f)):
                return W.build_mod(str(self.root / "t.json"), str(self.root / "out"))
        for bad in ({"fileNumber": 42}, {"fileNumber": 8190}, {"tileset": "bad name"}, {"tileset": "bad_"},
                    {"tiles": spec["tiles"] * 257}, {"modId": "../x"}, {"tiles": [{"png": "t.json"}]}):
            with self.assertRaises(ValueError, msg=str(bad)[:60]):
                build(**bad)
        self.assertFalse((self.root / "out").exists())
        r = Path(build()["mod"])
        self.assertIn("pack=we_fence_01\ntiledef=we_fence_01 300\n", (r / "42/mod.info").read_text(encoding="utf-8"))
        t = T.sheets(r / "42/media/we_fence_01.tiles")["we_fence_01"]["tiles"]
        self.assertEqual((t[0]["CustomName"], t[0]["container"], t[1]), ("Box", "crate", {"WallN": ""}))
        with self.assertRaises(ValueError):
            build()


@unittest.skipUnless(GAME, "the game is not installed")
class Project(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.mods = Path(self.d.name)
        for m in (mock.patch.object(placement, "MODS_DIR", self.mods), mock.patch.object(placement, "check_writable", lambda f: Path(f)),
                  mock.patch.dict(T.EXTRA, clear=True), mock.patch.dict(W._USED, clear=True)):
            m.start()
            self.addCleanup(m.stop)
        self.p = {"mod_id": "WETest-Own", "name": "x", "map": "Muldraugh, KY", "placements": []}

    def test_life(self):
        p = self.p
        W.add(p, "Моя скриня", "container", "carpentry_01_16", [frame(), frame((1, 2, 3, 255))])
        o = p["own_tiles"]
        self.assertEqual((o["set"], o["count"]), ("wetest_own_tiles_01", 2))
        self.assertTrue(100 <= o["number"] <= 8189)
        self.assertNotIn(o["number"], [n for m in W.tile_mods().values() for n in m["numbers"].values()])
        first = f"{o['set']}_0"
        self.assertTrue(T.exists(first) and T.blocks(first))
        self.assertEqual(T.props(first)["container"], "crate")
        self.assertEqual(W.picture(first).size, W.FRAME)
        door = W.add(p, "Мої двері", "door", "fixtures_doors_01_0", [frame()] * 4)
        self.assertEqual(door["at"], 4)
        self.assertIn("doorN", T.props(f"{o['set']}_5"))
        self.assertEqual({k: len(v) for k, v in W.groups(p).items()}, {"container": 1, "obstacle": 0, "lamp": 0, "door": 1})

        O.add(p, "container", 10600, 10441, tile=first, fill="empty")
        O.add(p, "door", 10604, 10444, dir="N", tile=f"{o['set']}_4")
        with self.assertRaises(ValueError):
            W.remove(p, 0)
        with self.assertRaises(ValueError):
            O.make("container", 10600, 10441, tile=f"{o['set']}_4", fill="empty")
        placement.save_project(p, self.mods)
        root = self.mods / p["mod_id"]
        self.assertIn(f"pack={o['set']}\ntiledef={o['set']} {o['number']}\n", (root / "42/mod.info").read_text(encoding="utf-8"))
        s = T.sheets(root / f"42/media/{o['set']}.tiles")[o["set"]]
        self.assertEqual((s["count"], s["tiles"][2], s["tiles"][3]), (8, {}, {}))
        names = json.loads((root / "42/media/lua/shared/Translate/UA/Moveables.json").read_text(encoding="utf-8"))
        self.assertEqual(names[s["tiles"][0]["CustomName"].replace(" ", "_")], "Моя скриня")
        self.assertEqual(len(tilesheets.index_pack(root / f"42/media/texturepacks/{o['set']}.pack")[0].sprites), 6)

        depth = Image.open(root / f"common/media/depthmaps/DEPTH_{o['set']}.png").convert("RGBA")
        cells = [depth.crop((i * 128, 0, i * 128 + 128, 256)).getchannel("A").getbbox() for i in range(8)]
        self.assertEqual(cells, [None] * 4 + [(40, 150, 80, 230)] * 4)  # the game draws the whole picture of a door
        self.assertIn("VERSION = 2", (root / "common/media/tileGeometry.txt").read_text(encoding="utf-8"))
        things = {}
        render.project_things(things, 10600, 10440, 8, 8, None, p["mod_id"])
        self.assertEqual(things[10604, 10444, 0], [f"{o['set']}_5"])
        with mock.patch.object(render.Tiles, "__init__", lambda s: setattr(s, "_frames", {})):
            self.assertEqual(render.Tiles().frame(f"{o['set']}_5", .5).size, (64, 128))  # on the picture of the map too

        p.pop("objects")
        W.edit(p, 0, name="Скриня", frames=[frame((9, 9, 9, 255)), frame()])
        with self.assertRaises(ValueError):
            W.edit(p, 0, frames=[frame()])
        W.remove(p, 0)
        self.assertFalse(T.exists(first))
        self.assertEqual(W.add(p, "Нова", "obstacle", "industry_01_22", [frame()])["at"], 8)  # old numbers are not used again
        W.remove(p, 1), W.remove(p, 0)
        self.assertEqual(W.write(root, p), [])
        self.assertFalse((root / f"42/media/{o['set']}.tiles").exists())
        self.assertFalse((root / "common/media/tileGeometry.txt").exists())

    def test_refused(self):
        for a in (("", "container", "carpentry_01_16", [frame()]), ("x", "wall", "carpentry_01_16", [frame()]),
                  ("x", "container", "industry_01_22", [frame()]), ("x", "door", "fixtures_doors_01_0", [frame()]),
                  ("x", "container", "carpentry_01_16", []), ("x", "container", "carpentry_01_16", [b"no"])):
            with self.assertRaises(ValueError):
                W.add(self.p, *a)
        self.assertNotIn("own_tiles", self.p)
        with self.assertRaises(ValueError):
            W.decode("%%%")
        self.assertEqual(W.decode("data:image/png;base64," + base64.b64encode(b"abc").decode()), b"abc")

    def test_other_mod(self):
        root = self.mods / "workshop" / "Other"
        media = root / "42" / "media"
        (media / "texturepacks").mkdir(parents=True)
        (root / "42" / "mod.info").write_text("id=OtherTiles\nname=Other\npack=oth\ntiledef=oth 555\n", encoding="utf-8")
        (media / "oth.tiles").write_bytes(W.tiles_bytes("oth_01", [T.props("carpentry_01_16")]))
        (media / "texturepacks/oth.pack").write_bytes(W.pack_bytes("oth_01", [("oth_01_0", W.open_picture(frame()))]))
        for c in (W.tile_mods, W.mod_tiles, W._mod_sprites):
            c.cache_clear()
            self.addCleanup(c.cache_clear)
        with mock.patch.object(O, "_mod_roots", lambda: [root]):
            self.assertEqual(W.mod_tiles("OtherTiles")["tiles"]["container"][0]["tiles"], ["oth_01_0"])
            self.assertEqual((W.picture("oth_01_0").size, W.picture("oth_01_0").getbbox()), (W.FRAME, (40, 150, 80, 230)))
            O.add(self.p, "container", 10600, 10441, tile="oth_01_0", fill="empty")
            self.assertEqual(O.requires(self.p), ["OtherTiles"])
            self.assertIn("require=\\OtherTiles\n", W.info_lines(self.p))
            self.assertEqual(O.edit(self.p, 0, x=10601)["object"]["tile_mod"], "OtherTiles")
            T.EXTRA.clear()
            W.mod_tiles.cache_clear()
            W.use(self.p)
            self.assertTrue(T.exists("oth_01_0"))


    def test_furniture_of_another_mod(self):
        """In the lists of decor and floors, on the ground and in a drawn building: the project needs that mod as long as its things are there."""
        root = self.mods / "workshop" / "Other"
        media = root / "42" / "media"
        (media / "texturepacks").mkdir(parents=True)
        (root / "42" / "mod.info").write_text("id=OtherTiles\nname=Other\npack=oth\ntiledef=oth 555\n", encoding="utf-8")
        shelf = {**T.props("carpentry_01_16"), "CustomName": "Shelf"}
        (media / "oth.tiles").write_bytes(W.tiles_bytes("oth_01", [shelf, {"solidfloor": ""}, shelf]))  # the last one has no picture
        (media / "texturepacks/oth.pack").write_bytes(W.pack_bytes("oth_01", [(f"oth_01_{i}", W.open_picture(frame())) for i in (0, 1)]))
        for c in (W.tile_mods, W.mod_tiles, W._mod_sprites):
            c.cache_clear()
            self.addCleanup(c.cache_clear)
        with mock.patch.object(O, "_mod_roots", lambda: [root]), mock.patch.object(planstore, "check_writable", lambda f: Path(f)):
            self.assertEqual([q["tiles"] for q in editor_api.decor_catalog(source="OtherTiles", cat="trees")["items"]], [["oth_01_0"]])  # a floor is not an object
            self.assertEqual([q["tile"] for q in editor_api.floors_catalog(source="OtherTiles")["items"]], ["oth_01_1"])
            self.assertFalse([q for q in editor_api.decor_catalog("shelf")["items"] if q["tiles"][0].startswith("oth_")])  # the game's list stays
            p = self.p
            decor.add(p, [{"tile": "oth_01_0", "x": 10600, "y": 10441}])
            placement.save_draft(p, self.mods)
            self.assertEqual((p["tile_mods"], O.requires(p)), ({"oth_01": "OtherTiles"}, ["OtherTiles"]))
            T.EXTRA.clear()  # the program is started again
            W.mod_tiles.cache_clear()
            W.use(p)
            self.assertTrue(T.exists("oth_01_0"))
            p["decor"] = []
            self.assertEqual(O.requires(p), [])
            plan = plans.new("Хата", 8, 8)
            plan["things"] = [{"tile": "oth_01_0", "x": 2, "y": 2, "z": 0}]
            p["plans"] = [{"id": "b1", "file": planstore._write(p["mod_id"], plan)}]
            self.assertEqual(O.requires(p), [])  # only drawn, not on the map
            p["moved"] = [{"source": {"plan": "b1"}}]
            self.assertEqual(O.requires(p), ["OtherTiles"])
            p["moved"] = []
            placement.save_draft(p, self.mods)
            T.EXTRA.clear()  # a helper that writes the map has not seen this mod yet
            W.mod_tiles.cache_clear()
            planstore.load(p["mod_id"], p["plans"][0]["file"])
            self.assertTrue(T.exists("oth_01_0"))

    def test_tiles_in_the_workshop(self):
        from pzwe import modimport, workshop
        own = self.mods / "dl"
        root = own / "777" / "mods" / "Other"
        media = root / "42" / "media"
        (media / "texturepacks").mkdir(parents=True)
        (root / "42" / "mod.info").write_text("id=OtherTiles\nname=Other\npack=oth\ntiledef=oth 555\n", encoding="utf-8")
        (media / "oth.tiles").write_bytes(W.tiles_bytes("oth_01", [T.props("carpentry_01_16")]))
        (media / "texturepacks/oth.pack").write_bytes(W.pack_bytes("oth_01", [("oth_01_0", W.open_picture(frame()))]))
        found = {"1": ("Big Tile Pack", 5), "2": ("Bandits", 9), "3": ("Cosy furniture", 7), "777": ("Other tiles", 1)}
        info = {i: {"id": i, "title": a, "subs": n, "size": 1, "updated": 1} for i, (a, n) in found.items()}
        O.forget_mods()
        self.addCleanup(O.forget_mods)
        with mock.patch.object(modimport, "DOWNLOADED", own), mock.patch.object(modimport, "IMPORTS", self.mods), \
                mock.patch.object(workshop, "TILES_FILE", self.mods / "t.json"), mock.patch.object(workshop, "details", lambda ids: info), \
                mock.patch.object(workshop, "_page", lambda p, find="": (list(found) if find and p == 1 else [], 4)) as page:
            self.assertEqual([x["id"] for x in workshop.tiles()["items"]], ["3", "1", "777"])
            workshop._page = None  # the list of today is kept
            self.assertEqual(workshop.tiles()["total"], 3)
            workshop._page = page
            self.assertEqual((workshop._things("777"), workshop._things("1")), (1, 0))
            self.assertEqual((O.only_here("OtherTiles"), O.only_here("Unknown")), ("777", ""))

    def test_pack_of_older_builds(self):
        new = W.pack_bytes("old_01", [("old_01_0", W.open_picture(frame()))])
        f = self.mods / "a.pack"
        f.write_bytes(new)
        page = tilesheets.index_pack(f)[0]
        raw = new[8:page.png_offset - 4] + new[page.png_offset:page.png_offset + page.png_length] + b"\xef\xbe\xad\xde"
        g = self.mods / "b.pack"
        g.write_bytes(raw)
        q = tilesheets.index_pack(g)[0]
        self.assertEqual((q.sprites, q.png_length), (page.sprites, page.png_length))
        for bad in (raw[:-4], b"JUNKJUNK"):
            g.write_bytes(bad)
            with self.assertRaises(ValueError):
                tilesheets.index_pack(g)


class HousesOfOtherMaps(unittest.TestCase):
    """A house of someone's map made of tiles that are not the game's: it can be moved when a mod with them is here."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        for c in (W.tile_mods, W.sheet_homes, W.mod_tiles, W._mod_sprites):
            c.cache_clear()
            self.addCleanup(c.cache_clear)

    def mod(self, name, sheet, number, require=""):
        d = self.root / name
        (d / "42/media").mkdir(parents=True)
        (d / "42/mod.info").write_text(f"id={name}\nname={name}\ntiledef={name} {number}\n" + (f"require={require}\n" if require else ""), encoding="utf-8")
        (d / f"42/media/{name}.tiles").write_bytes(W.tiles_bytes(sheet, [T.props("carpentry_01_16")]))
        return d

    def test_whose_tiles(self):
        a, b, c = self.mod("ATiles", "oth_01", 555), self.mod("BTiles", "oth_01", 556), self.mod("TheMap", "map_01", 557, "\\BTiles")
        with mock.patch.object(O, "_mod_roots", lambda: [a, b, c]):
            self.assertEqual(W.sheet_homes(), {"oth_01": ("ATiles", "BTiles"), "map_01": ("TheMap",)})
            with mock.patch.object(modimport, "catalog", lambda slug: {"id": "TheMap", "root": str(c)}):
                # the mod that the map requires goes before another one with a sheet of the same name
                self.assertEqual(modimport.homes("x", {"oth_01", "map_01", "none_01"}), ({"map_01": "TheMap", "oth_01": "BTiles"}, ["none_01"]))
                self.assertEqual(modimport.brings("x"), {"map_01"})
            with mock.patch.object(modimport, "catalog", lambda slug: {"id": None, "root": str(self.root)}):
                self.assertEqual(modimport.homes("x", {"oth_01"}), ({"oth_01": "ATiles"}, []))
                self.assertEqual(modimport.brings("x"), {"map_01", "oth_01"})

    def test_the_list_says_whose(self):
        """The window lets a building be placed when a mod here has its tiles."""
        c = {"id": None, "root": str(self.root), "buildings": [{"key": "a", "missing_tilesets": []}, {"key": "b", "missing_tilesets": ["oth_01"]},
                                                              {"key": "c", "missing_tilesets": ["none_01", "oth_01"]}]}
        a = self.mod("ATiles", "oth_01", 555)
        with mock.patch.object(O, "_mod_roots", lambda: [a]), mock.patch.object(modimport, "catalog", lambda slug: c):
            r = editor_api.mod_buildings("x")["buildings"]
        self.assertEqual([(b.get("tiles_from"), b.get("no_tiles")) for b in r], [(None, None), (["ATiles"], []), (["ATiles"], ["none_01"])])
        self.assertNotIn("tiles_from", c["buildings"][1])

    def test_which_tiles(self):
        ext = {"squares": {(0, 0, 0): (0, ["carpentry_01_16", "oth_01_0", "jumbo_tree_01_0"]), (1, 0, 0): (-1, ["yard_01_3"])}}
        self.assertEqual(modimport.foreign(ext), {"oth_01", "yard_01"})  # an old tree becomes one of the game's

    def test_the_project_needs_the_mod(self):
        p = {"mod_id": "WETestNone", "moved": [{"tile_mods": {"oth_01": "ATiles"}}]}
        self.assertEqual(W.requires(p), ["ATiles"])
        p["moved"].clear()
        self.assertEqual(W.requires(p), [])

    def test_check(self):
        b = {"key": "m:0_0:0", "bbox": [0, 0, 5, 5], "rooms": {"bedroom": 1}, "levels": [0], "floors": 1, "type": "house", "missing_tilesets": ["oth_01"], "format": "b42", "cell": [0, 0]}
        said = lambda found, lost, own, around={"oth_01"}: self.plan(b, found, lost, own, around)
        r = said({"oth_01": "ATiles"}, [], set())
        self.assertFalse([q for q in r["problems"] if "плиток" in q])
        self.assertTrue([w for w in r["warnings"] if "ATiles" in w])
        self.assertTrue([q for q in said({}, ["oth_01"], {"oth_01"})["problems"] if "перенесіть на B42" in q])
        self.assertTrue([q for q in said({}, ["oth_01"], set())["problems"] if "Встановіть мод із ними" in q])
        r = said({"oth_01": "ATiles"}, ["yard_01"], set(), {"oth_01", "yard_01"})
        self.assertTrue([w for w in r["warnings"] if "yard_01" in w])
        self.assertFalse([q for q in r["problems"] if "плиток" in q])

    def plan(self, b, found, lost, own, around):
        with mock.patch.object(house_copy, "_source_building", lambda *a: b), mock.patch.object(modimport, "extract", lambda *a: {}), \
                mock.patch.object(modimport, "foreign", lambda e: around), mock.patch.object(modimport, "homes", lambda *a: (found, lost)), \
                mock.patch.object(modimport, "brings", lambda s: own):
            return house_copy.plan(0, 0, 10700, 9100, source={"import": "x", "key": "m:0_0:0"})


class English(unittest.TestCase):
    def test_words(self):
        for s in re.findall(r'"([^"\n]*[а-яіїєґ][^"\n]*[.!:0-9}])"', Path(W.__file__).read_text(encoding="utf-8")):
            s = re.sub(r"\{[^}]*\}", "7", s)
            self.assertNotRegex(i18n_en.tr(s), "[а-яіїєґ]", s)


if __name__ == "__main__":
    unittest.main()
