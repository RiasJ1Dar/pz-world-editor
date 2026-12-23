"""Buildings to files and back (exchange.py)."""
import base64
import json
import shutil
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pzwe import config, exchange as X, plan_api, plans  # noqa: E402
from pzwe.config import GAME_DIR  # noqa: E402

HAVE_GAME = (GAME_DIR / "media" / "binmap").is_dir()
WALLS = ('<tile_entry category="exterior_walls"><tile enum="West" tile="walls_exterior_house_01_000"/><tile enum="North" tile="walls_exterior_house_01_001"/>'
         '<tile enum="WestDoor" tile="walls_exterior_house_01_010"/><tile enum="NorthDoor" tile="walls_exterior_house_01_011"/></tile_entry>'
         '<tile_entry category="doors"><tile enum="West" tile="fixtures_doors_01_000"/><tile enum="North" tile="fixtures_doors_01_001"/></tile_entry>'
         '<tile_entry category="floors"><tile enum="Floor" tile="floors_interior_tilesandwood_01_040"/></tile_entry>')
FURN = '<furniture><entry orient="W"><tile x="0" y="0" name="location_shop_generic_01_000"/></entry></furniture>'


def tbx(rooms="1,1,1,1", more="", tiles="", version=4, w=2, h=2, head=""):
    return (f'<building version="{version}" width="{w}" height="{h}" ExteriorWall="1" Door="2">{head}{WALLS}{FURN}<user_tiles><tile tile="furniture_storage_02_0"/></user_tiles>'
            f'<room Name="Big hall" InternalName="hall" InteriorWall="0" Floor="3"/><floor>{more}<rooms>{rooms}</rooms>{tiles}</floor></building>').encode()


def tmx(layers, sets='<tileset firstgid="1" name="floors_interior_tilesandwood_01" tilewidth="64" tileheight="128"/>', head='version="2.0" orientation="levelisometric" width="3" height="3"',
        rooms='<objectgroup name="RoomDefs" level="0"><object name="hall#1" type="room" x="0" y="0" width="128" height="64"/></objectgroup>'):
    return f'<map {head} tilewidth="64" tileheight="32">{sets}{layers}{rooms}</map>'.encode()


FLOOR = "41,41,0,41,41,0,0,0,0"


def squares(p):
    return {k: (r >= 0, ts) for k, (r, ts) in plans.build(p)["squares"].items() if ts}


@unittest.skipUnless(HAVE_GAME, "the game is not installed")
class Exchange(unittest.TestCase):
    def test_nothing_is_lost(self):
        for p in (plans.from_game(10665, 10465), plans.from_basement("lot_basement_house_S2_03")):
            before = json.dumps(p, sort_keys=True)
            for write, read in ((X.write_tbx, X.read_tbx), (X.write_tmx, X.read_tmx)):
                text, notes = write(p)
                q, back = read(text.encode(), "x")
                self.assertEqual((notes, back, squares(q)), ([], [], squares(p)))
                self.assertEqual(write(q)[0], text)  # always the same text
            q = X.read_own(X.write_own(p).encode())
            self.assertEqual({k: v for k, v in p.items() if k not in ("from", "off")}, q)
            self.assertEqual(json.dumps(p, sort_keys=True), before)

    def test_own_file_says_nothing_of_the_project(self):
        p = plans.from_game(10665, 10465)
        self.assertIn("from", p)
        text = X.write_own(p)
        self.assertNotIn("10665", text.replace(p["name"], ""))
        self.assertNotIn(str(Path.home()), text)

    def test_buildinged_tools(self):
        p, notes = X.read_tbx(tbx(more='<object type="door" x="0" y="0" dir="N" Tile="0" FrameTile="0"/><object type="furniture" FurnitureTiles="0" orient="W" x="1" y="1"/>',
                                  tiles='<tiles layer="Furniture2">1,0,0,0,0,0,0,0,0</tiles>'), "дім")
        sq = squares(p)
        self.assertEqual(notes, [])
        self.assertEqual((p["name"], p["w"], p["h"], p["rooms"][0]["name"], p["rooms"][0]["floor"]), ("дім", 2, 2, "hall", "floors_interior_tilesandwood_01_40"))
        self.assertEqual(p["edges"].get("0,0,0,N", {}).get("kind"), "door")
        self.assertIn("furniture_storage_02_0", sq[0, 0, 0][1])
        self.assertIn("location_shop_generic_01_0", sq[1, 1, 0][1])
        self.assertIn("walls_exterior_house_01_1", sq[1, 0, 0][1])

    def test_wall_object_runs_along_its_direction(self):
        for d, side in (("W", "N"), ("N", "W")):
            p, _ = X.read_tbx(tbx(rooms=",".join("1" * 36), w=6, h=6, more=f'<object type="wall" dir="{d}" x="2" y="2" length="3" Tile="1"/>'), "x")
            got = {k for k, e in p["edges"].items() if e["kind"] == "wall"}
            self.assertEqual(got, {f"0,{2 + i if d == 'W' else 2},{2 if d == 'W' else 2 + i},{side}" for i in range(3)})

    def test_floors_under_the_ground(self):
        self.assertEqual(list(X.read_tbx(tbx(), "x")[0]["levels"]), ["0"])
        self.assertEqual(list(X.read_tbx(tbx(), "x", under=True)[0]["levels"]), ["-1"])
        head = f'<properties><property name="{X.GROUND}" value="1"/></properties>'
        self.assertEqual(list(X.read_tbx(tbx(head=head), "x")[0]["levels"]), ["-1"])

    def test_bad_tbx(self):
        doc = b'<!DOCTYPE b [<!ENTITY a SYSTEM "file:///c:/windows/win.ini">]>'
        for data in (tbx(rooms="1,1,1"), tbx(rooms="1,1,99,1"), tbx(version=99), tbx(w=900), doc + tbx(), b"<building", b"<map/>", b"\x00\x01",
                     tbx(rooms="0,0,0,0"), tbx(tiles='<tiles layer="Floor">1,2</tiles>'), tbx(tiles='<tiles layer="Floor">9,0,0,0,0,0,0,0,0</tiles>'),
                     tbx(more="<a>" * 20 + "</a>" * 20), tbx(more='<object type="furniture" FurnitureTiles="7" orient="W" x="0" y="0"/>'),
                     tbx(more='<object type="door" x="a" y="0" dir="N"/>'), tbx(head=f'<x a="{"q" * 9000}"/>')):
            with self.assertRaises(ValueError, msg=data[:80]):
                X.read_tbx(data, "x")
        with mock.patch.object(X, "MAX_FILE", 100), self.assertRaisesRegex(ValueError, "завеликий"):
            X.read_tbx(tbx(), "x")

    def test_tiles_of_a_mod_are_named(self):
        p, notes = X.read_tbx(tbx().replace(b"furniture_storage_02_0", b"nosuch_mod_01_3").replace(b"</rooms>", b'</rooms><tiles layer="Furniture">1,0,0,0,0,0,0,0,0</tiles>'), "x")
        self.assertEqual(notes, ["Плитки, яких немає в грі (nosuch_mod_01_3): 1"])

    def test_tmx_forms(self):
        raw = b"".join(int(v).to_bytes(4, "little") for v in FLOOR.split(","))
        forms = [f'<data encoding="csv">{FLOOR}</data>', "<data>" + "".join(f'<tile gid="{v}"/>' for v in FLOOR.split(",")) + "</data>",
                 f'<data encoding="base64">{base64.b64encode(raw).decode()}</data>', f'<data encoding="base64" compression="zlib">{base64.b64encode(zlib.compress(raw)).decode()}</data>']
        got = [squares(X.read_tmx(tmx(f'<layer name="Floor" level="0" width="3" height="3">{f}</layer>'), "x")[0]) for f in forms]
        self.assertTrue(all(q == got[0] for q in got))
        self.assertEqual(got[0][0, 0, 0], (True, ["floors_interior_tilesandwood_01_40"]))
        old = tmx(f'<layer name="0_Floor" width="3" height="3">{forms[0]}</layer>', head='version="1.0" orientation="levelisometric" width="3" height="3"').replace(b'"RoomDefs" level="0"', b'"0_RoomDefs"')
        self.assertEqual(squares(X.read_tmx(old, "x")[0]), got[0])
        out = tmx(f'<layer name="Floor" level="0" width="3" height="3">{forms[0]}</layer>', sets='<tileset firstgid="1" source="../../secret/floors_interior_tilesandwood_01.tsx"/>')
        self.assertEqual(squares(X.read_tmx(out, "x")[0]), got[0])  # by its name, the file itself is not touched

    def test_bad_tmx(self):
        lay = lambda d, a="": f'<layer name="Floor" level="0" width="3" height="3"{a}>{d}</layer>'  # noqa: E731
        ok = f'<data encoding="csv">{FLOOR}</data>'
        bomb = base64.b64encode(zlib.compress(b"\0" * 5_000_000)).decode()
        for data in (tmx(lay(ok), rooms=""), tmx(lay(ok.replace("41", "2147483689"))), tmx(lay(ok), sets=""), tmx(f"<group>{lay(ok)}</group>"),
                     tmx(lay('<data encoding="csv">1,2</data>')), tmx(lay(f'<data encoding="base64" compression="zlib">{bomb}</data>')),
                     tmx(lay('<data encoding="base64" compression="zstd">AAAA</data>')), tmx(lay("<data><chunk/></data>")),
                     tmx(lay(ok), head='version="2.0" orientation="hexagonal" width="3" height="3"'), tmx(lay(ok), head='version="2.0" orientation="orthogonal" infinite="1" width="3" height="3"')):
            with self.assertRaises(ValueError, msg=data[:200]):
                X.read_tmx(data, "x")

    def test_big_map_is_cut_to_its_rooms(self):
        n = 256
        v = ["0"] * (n * n)
        v[100 * n + 90] = "41"
        rooms = '<objectgroup name="RoomDefs" level="0"><object name="hall#1" type="room" x="5760" y="3200" width="128" height="64"/></objectgroup>'
        p, notes = X.read_tmx(tmx(f'<layer name="Floor" level="0" width="{n}" height="{n}"><data encoding="csv">{",".join(v)}</data></layer>',
                                  head=f'version="2.0" orientation="levelisometric" width="{n}" height="{n}"', rooms=rooms), "x")
        self.assertEqual((p["w"], p["h"], len(notes)), (4, 4, 1))
        self.assertEqual(squares(p)[1, 1, 0][1], ["floors_interior_tilesandwood_01_40"])

    def test_pzby_and_other_files(self):
        f = GAME_DIR / "media" / "binmap" / "lot_basement_house_S2_03.pzby"
        p, notes = X.read("lot_basement_house_S2_03.pzby", f.read_bytes())
        self.assertEqual((notes, squares(p)), ([], squares(plans.from_basement("lot_basement_house_S2_03"))))
        for name, data in (("a.pzby", b"PZBY\0\0"), ("a.pzby", b"xx"), ("a.json", b"{}"), ("a.json", b"[" * 100000), ("a.exe", b"MZ"),
                           ("a.json", json.dumps({"format": X.FORMAT, "version": 99, "plan": {}}).encode()), ("a.json", json.dumps({"format": X.FORMAT, "version": 1, "plan": []}).encode())):
            with self.assertRaises(ValueError, msg=name):
                X.read(name, data)

    def test_files_and_library(self):
        d = Path(tempfile.mkdtemp(dir=config.RUNS_DIR))
        self.addCleanup(shutil.rmtree, d, True)
        with mock.patch.object(X, "LIBRARY", d / "lib"), mock.patch.object(X, "EXPORTS", d / "out"):
            self.assertEqual(plan_api.plan_library()["items"], [])
            p = plans.from_basement("lot_basement_house_S2_03")
            p["name"] = 'Льох: "А/Б"'
            names = [Path(X.write(p, k)["file"]).name for k in (*X.KINDS, "tbx")]
            self.assertEqual(names, ["Льох_ _А_Б" + e for e in (".pzbuilding.json", ".tbx", ".tmx", ".pzby", " (2).tbx")])
            for n in names:
                self.assertEqual(squares(X.read(n, (d / "out" / n).read_bytes())[0]), squares(p), n)
            with self.assertRaises(ValueError):
                X.write(plans.from_game(10665, 10465), "pzby")
            plan_api.plan_library_add(p)
            plan_api.plan_library_add(plans.from_game(10665, 10465))
            self.assertEqual(len(X.library()), 2)
            q, = X.library("льох basement")
            self.assertEqual((q["kind"], q["name"]), ("basement", p["name"]))
            self.assertEqual(squares(plan_api.plan_library_open(q["file"])["plan"]), squares(p))
            gone = X.library_remove(q["file"])["file"]
            self.assertTrue(Path(gone).is_file())
            self.assertEqual(len(X.library()), 1)
            for bad in ("../x.pzbuilding.json", "removed/" + Path(gone).name, "nope.pzbuilding.json", "", ".."):
                with self.assertRaises(ValueError):
                    X.library_get(bad)


if __name__ == "__main__":
    unittest.main()
