"""Tiles of B41 mods for buildings of other people's maps (pzwe/oldtiles.py)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import config, editor_api, modimport, objects as O, oldtiles as T, owntiles as W, placement, workshop, worlds  # noqa: E402


class OldTiles(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.mods = self.root / "made"
        self.mods.mkdir()
        self.old = []
        self.catalog = {"id": "TheMap", "root": str(self.root), "source": str(self.root / "content" / "108600" / "77"), "buildings": [
            {"key": "a", "missing_tilesets": ["one_01"]}, {"key": "b", "missing_tilesets": ["one_01", "two_01"]}, {"key": "c", "missing_tilesets": []}]}
        for p in (mock.patch.object(O, "_mod_roots", lambda: [*self.old, *T.made()]), mock.patch.object(placement, "MODS_DIR", self.mods),
                  mock.patch.object(placement, "check_writable", Path), mock.patch.object(modimport, "IMPORTS", self.root / "imports"), mock.patch.object(modimport, "catalog", lambda slug: self.catalog)):
            p.start()
            self.addCleanup(p.stop)
        O.forget_mods()
        self.addCleanup(O.forget_mods)

    def mod(self, name, sheet, number=555, item="11"):
        d = self.root / "content" / "108600" / item / "mods" / name
        (d / "media/texturepacks").mkdir(parents=True)
        (d / "media/lua").mkdir()
        (d / "media/lua/old.lua").write_text("x()", encoding="utf-8")
        (d / "mod.info").write_text(f"name={name}\nid={name}\npack=P{number}\ntiledef=T{number} {number}\n", encoding="utf-8")
        (d / f"media/T{number}.tiles").write_bytes(W.tiles_bytes(sheet, [{"IsoType": "wall"}]))
        (d / f"media/texturepacks/P{number}.pack").write_bytes(b"PZPK")
        self.old.append(d)
        return d

    def test_tiles_of_an_old_mod_become_a_mod(self):
        self.mod("My Tiles", "one_01")
        with mock.patch.object(T, "required", lambda item: []):
            n = T.needed("x")
            self.assertEqual((n["buildings"], n["sheets"], [(m["id"], m["sheets"]) for m in n["here"]]), (2, ["one_01", "two_01"], [("My Tiles", ["one_01"])]))
            r = T.ready("x")
            self.assertEqual((r["made"], r["buildings"], r["left"], r["sheets"]), (["My Tiles"], 1, 1, ["two_01"]))
            self.assertEqual(T.ready("x")["made"], [], "what has been made is not made again")
        d = self.mods / "My_Tiles_Tiles"
        self.assertEqual(sorted(f.relative_to(d).as_posix() for f in d.rglob("*") if f.is_file()),
                         ["42/media/T555.tiles", "42/media/texturepacks/P555.pack", "42/mod.info", T.MARK], "the tiles alone, without the Lua of B41")
        info = (d / "42/mod.info").read_text(encoding="utf-8")
        for line in ("id=My_Tiles_Tiles", "pack=P555", "tiledef=T555 555", "versionMin=42.0"):
            self.assertIn(line, info.splitlines())
        self.assertEqual(json.loads((d / T.MARK).read_text(encoding="utf-8")), {"mod": "My Tiles", "name": "My Tiles", "item": "11"})
        self.assertEqual(T.is_made("My_Tiles_Tiles"), d)
        self.assertIsNone(T.is_made("TheMap"))

    def test_the_workshop_page_names_what_is_needed(self):
        self.mod("Other", "one_01", 600, "12")
        self.mod("Right", "one_01", 601, "13")
        page = ('<a href="https://steamcommunity.com/sharedfiles/filedetails/?id=5">x</a><div class="requiredItemsContainer" id="RequiredItems">'
                '<a href="https://steamcommunity.com/workshop/filedetails/?id=13"></a><a href="https://steamcommunity.com/workshop/filedetails/?id=14"></a>'
                '<a href="https://steamcommunity.com/workshop/filedetails/?id=15"></a></div><div class="panel"><a href="/filedetails/?id=16"></a>')
        det = {"14": {"title": "Two", "size": 9, "builds": ["Build 41"]}, "15": {"id": "15", "gone": True}}
        with mock.patch.object(workshop, "_get", lambda url, data=None: page.encode()), mock.patch.object(workshop, "local", lambda: {"13": {}}), \
                mock.patch.object(workshop, "details", lambda ids: {i: det[i] for i in ids}):
            n = T.needed("x")
        self.assertEqual([m["id"] for m in n["here"]], ["Right"], "the mod the map requires goes before another one with the same sheet")
        self.assertEqual(n["download"], [{"id": "14", "title": "Two", "size": 9, "b42": False}])
        self.assertFalse(n["offline"])

    def test_without_the_internet(self):
        self.mod("Other", "one_01")

        def no(url, data=None):
            raise OSError("no net")
        with mock.patch.object(workshop, "_get", no):
            n = T.needed("x")
            self.assertEqual((len(n["here"]), n["download"], n["offline"]), (1, [], True))
            self.assertEqual(T.ready("x")["buildings"], 1)

    def test_a_mod_of_tiles_goes_before_a_map_with_a_copy(self):
        (self.mod("AMap", "one_01", 600) / "media/maps/AMap").mkdir(parents=True)
        self.mod("Tiles", "one_01", 601)
        with mock.patch.object(T, "required", lambda item: []):
            self.assertEqual([m["id"] for m in T.needed("x")["here"]], ["Tiles"])

    def test_two_mods_never_share_a_number(self):
        self.mod("One", "one_01", 700)
        self.mod("Two", "two_01", 700, "12")
        self.mod("Far", "three_01", 9000, "13")
        self.catalog["buildings"][0]["missing_tilesets"] = ["three_01"]
        with mock.patch.object(T, "required", lambda item: []):
            self.assertEqual(T.ready("x")["left"], 0)
        got = [k for m in W.tile_mods().values() for k in m["numbers"].values()]
        self.assertEqual((len(got), len(set(got))), (3, 3))
        self.assertIn(700, got)
        self.assertTrue(all(W.NUMBER[0] <= k <= W.NUMBER[1] for k in got), got)

    def test_the_page_is_asked_once(self):
        asked = []

        def page(url, data=None):
            asked.append(url)
            return b'<div class="requiredItemsContainer" id="RequiredItems"><a href="/filedetails/?id=13"></a></div>'
        with mock.patch.object(workshop, "_get", page):
            self.assertEqual((T.required("77"), T.required("77"), len(asked)), (["13"], ["13"], 1))

    def test_it_goes_into_the_game_with_the_map(self):
        made = T.adapt(self.mod("Tiles", "one_01"))
        O.forget_mods()
        profile, mod = self.root / "Zomboid", self.mods / "Town"
        (profile / "mods").mkdir(parents=True)
        (mod / "42").mkdir(parents=True)
        (mod / "42/mod.info").write_text("name=Town\nid=Town\nrequire=\\Tiles_Tiles\n", encoding="utf-8")
        with mock.patch.object(config, "PLAYER_PROFILE", profile), mock.patch.object(editor_api, "project_build", lambda m: {"mod": str(mod)}), \
                mock.patch.object(worlds, "stamp", lambda *a: None), mock.patch.object(editor_api, "project_open", lambda m: {"mod_id": m, "placements": []}), \
                mock.patch.object(O, "requires", lambda p: [made.name]):
            r = editor_api.install_to_game("Town")
        self.assertEqual(sorted(d.name for d in (profile / "mods").iterdir()), ["Tiles_Tiles", "Town"])
        self.assertTrue((profile / "mods/Tiles_Tiles/42/media/T555.tiles").is_file())
        self.assertTrue(any("Tiles (tiles for B42)" in x for x in r["steps"]), r["steps"])

    def test_things_without_a_picture_are_named(self):
        ext = {"squares": {(0, 0, 0): (0, ["one_01_1", "one_01_2", "walls_01_3"]), (1, 0, 0): (0, ["one_01_2", "two_01_5"])}}
        with mock.patch.object(W, "pictured", lambda m: {"A": {"one_01_1": 1}}.get(m, {})):
            self.assertEqual(modimport.blank(ext, {"one_01": "A", "two_01": "B"}), ["one_01_2"], "of B nothing is known: no false alarm")
        with mock.patch.object(W, "pictured", mock.Mock(side_effect=ValueError("not a PZPK v1 pack"))):
            self.assertEqual(modimport.blank(ext, {"one_01": "A"}), [], "a damaged pack of a mod stops nothing")

    def test_a_mod_of_the_user_is_not_touched(self):
        root = self.mod("Mine", "one_01")
        (self.mods / "Mine_Tiles").mkdir()
        with self.assertRaises(ValueError):
            T.adapt(root)
        self.assertTrue((self.mods / "Mine_Tiles").is_dir())


if __name__ == "__main__":
    unittest.main()
