"""Core tests on copies in temp\\runs (never on the game or the editor's own files).

Run: .venv\\Scripts\\python.exe -I -m unittest discover -s tests -v
Set PZWE_SKIP_CLI=1 to skip the tests that start PZWorldEd.exe.
"""
from __future__ import annotations

import os
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from pzwe import backup, config, lotsrc, projects, pzw, tbx, tmx  # noqa: E402

EXAMPLE = config.EDITOR_ROOT / "tools" / "DirectMapPreview" / "example"
RUN = config.RUNS_DIR / "worlded-mcp-tests"
SKIP_CLI = os.environ.get("PZWE_SKIP_CLI") == "1"
CELL = "31_44"  # Rosewood


def fresh(name: str) -> Path:
    d = RUN / name
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    return d


class Safety(unittest.TestCase):
    def test_game_and_profile_are_read_only(self):
        for p in (config.GAME_MAPS / "Muldraugh, KY" / f"{CELL}.lotheader",
                  config.PLAYER_PROFILE / "x.txt",
                  config.ZOMBOID_ROOT / "projects" / "translation-ua" / "x.txt",
                  config.EDITOR_ROOT / "config" / "Tilesets.txt"):
            with self.assertRaises(config.SafetyError):
                config.check_writable(p)

    def test_runs_is_writable(self):
        self.assertTrue(str(config.check_writable(RUN / "a.txt")).startswith(str(config.RUNS_DIR)))

    def test_junction_into_protected_folder(self):
        link = config.ZOMBOID_ROOT / "mods" / "UACompletionB42"
        if not link.exists():
            self.skipTest("no junction mods\\UACompletionB42")
        with self.assertRaises(config.SafetyError):
            config.check_writable(link / "42" / "mod.info")


class Coordinates(unittest.TestCase):
    def test_roundtrip(self):
        a = projects.world_coords(7976, 11402)
        self.assertEqual(a["cell"], [31, 44])
        self.assertEqual(a["local"], [40, 138])
        b = projects.world_coords(cell_x=31, cell_y=44, local_x=40, local_y=138)
        self.assertEqual(b["world"], [7976, 11402])

    def test_game_maps(self):
        maps = {m["folder"]: m for m in projects.list_game_maps()["maps"]}
        self.assertIn("Rosewood, KY", maps)
        self.assertGreater(maps["Muldraugh, KY"]["cells"], 500)


class ProjectFiles(unittest.TestCase):
    def setUp(self):
        self.d = fresh("example")
        for f in EXAMPLE.iterdir():
            shutil.copy2(f, self.d / f.name)
        self.pzw, self.tbx, self.tmx = (self.d / n for n in ("DirectPreview.pzw", "ShoreHouse.tbx", "PreviewCell.tmx"))

    def test_list(self):
        kinds = sorted(i["kind"] for i in projects.list_projects([str(self.d)])["items"])
        self.assertEqual(kinds, ["building", "cell_map", "world"])

    def test_world_edits_and_restore(self):
        before = self.pzw.read_bytes()
        c = pzw.describe_cell(self.pzw, 0, 0)
        self.assertEqual(c["lots"][0]["map"], "ShoreHouse.tbx")
        r = pzw.edit_lot(self.pzw, 0, 0, "move", index=0, x=100, y=90)
        self.assertEqual((r["lot"]["x"], r["lot"]["y"]), ("100", "90"))
        r2 = pzw.edit_object(self.pzw, 0, 0, "add", type="SpawnPoint", name="Test", x=101, y=89,
                             properties={"Professions": "unemployed"})
        self.assertEqual(r2["object"]["name"], "Test")
        self.assertEqual(len(pzw.describe_cell(self.pzw, 0, 0)["objects"]), 2)
        with self.assertRaises(ValueError):
            pzw.edit_object(self.pzw, 0, 0, "add", type="NoSuchType", x=1, y=1)
        stamps = backup.list_backups(self.pzw)
        self.assertEqual(len(stamps), 2)
        backup.restore_backup(self.pzw, stamps[-1]["stamp"])  # oldest = before the first edit
        self.assertEqual(self.pzw.read_bytes(), before)

    def test_building(self):
        b = tbx.describe_building(self.tbx)
        self.assertEqual([r["internal_name"] for r in b["rooms"]], ["livingroom", "kitchen", "hall"])
        tbx.edit_room(self.tbx, "kitchen", name="Bunker kitchen", internal_name="bunkerkitchen")
        r = tbx.paint_rooms(self.tbx, 0, 0, 0, 2, 2, "bunkerkitchen")
        self.assertEqual(r["room"], 2)
        b2 = tbx.describe_building(self.tbx)
        self.assertEqual(b2["rooms"][1]["internal_name"], "bunkerkitchen")

    def test_cellmap(self):
        r = tmx.set_tile(self.tmx, 10, 12, 0, "Floor", "floors_exterior_street_01_16")
        self.assertEqual(r["after"], "floors_exterior_street_01_16")
        at = tmx.tiles_at(self.tmx, 10, 12, 0)["tiles"]
        self.assertEqual(at[0]["tile"], "floors_exterior_street_01_16")
        # a tileset the map does not have yet gets added (columns from the Tiles sheet)
        tmx.set_tile(self.tmx, 11, 12, 0, "Floor", "floors_interior_tilesandwood_01_42")
        self.assertEqual(tmx.tiles_at(self.tmx, 11, 12, 0)["tiles"][0]["tile"], "floors_interior_tilesandwood_01_42")


@unittest.skipIf(SKIP_CLI, "PZWE_SKIP_CLI=1")
class CompiledLots(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = fresh("lots")
        lotsrc.copy_game_cells([CELL], cls.d)

    def test_1_describe(self):
        c = lotsrc.describe_cell(self.d, 31, 44, rooms_limit=5)
        self.assertGreater(c["rooms_total"], 100)
        self.assertTrue(any(r["name"] == "kitchen" for r in lotsrc.find_rooms(self.d, "kitchen", 5)))

    def test_2_edit_and_rebuild(self):
        sq = lotsrc.get_square(self.d, 31, 44, 40, 146, 0)
        new = sq["tiles"] + ["floors_exterior_street_01_16"]
        r = lotsrc.set_square(self.d, 31, 44, 40, 146, 0, new)
        self.assertEqual(r["after"]["tiles"], new)
        hdr = self.d / f"world_{CELL}.lotpack"  # the tile name may already be in the header
        old = hdr.read_bytes()
        imp = lotsrc.import_sources(self.d)
        self.assertTrue(imp["ok"], imp)
        self.assertNotEqual(hdr.read_bytes(), old)
        # export again from the rebuilt binaries and read the square back
        for f in self.d.glob("*.source"):
            f.unlink()
        self.assertEqual(lotsrc.get_square(self.d, 31, 44, 40, 146, 0)["tiles"], new)


class BasementMods(unittest.TestCase):
    def test_catalog(self):
        from pzwe import basements
        c = basements.catalog("coldwar")
        b = c["basements"][0]
        self.assertEqual((b["width"], b["height"], b["stairx"], b["stairy"], b["stairDir"]),
                         (61, 52, 0, 24, "N"))
        self.assertEqual(b["levels"], 4)
        self.assertTrue(b["pzby"])

    def test_write_mod(self):
        from pzwe import basements
        out = RUN / "basement-mods"
        shutil.rmtree(out, ignore_errors=True)
        r = basements.write_mod(str(out), "TestBunker",
                                [{"x": 5997, "y": 5414, "stairDir": "N", "basement": "lot_basement_coldwar_bunker_01"}])
        self.assertFalse([w for w in r["warnings"] if "emptyoutside" not in w and "Bunker Lift" not in w])
        data = out / "TestBunker" / "42" / "media" / "lua" / "shared" / "TestBunker" / "BunkerLiftData.lua"
        self.assertIn('key = "TestBunker:0"', data.read_text(encoding="utf-8"))
        self.assertFalse((out / "TestBunker" / "42" / "media" / "lua" / "client").exists())
        self.assertEqual(r["placements"][0]["footprints"][0]["z_range"], [-4, -1])
        lua = (out / "TestBunker" / "42" / "media" / "lua" / "shared" / "TestBunker" / "Basements.lua").read_text(encoding="utf-8")
        self.assertIn("api:addSpawnLocations(MAP, spawnLocations)", lua)
        self.assertIn("lot_basement_coldwar_bunker_01 = { width=61", lua)
        with self.assertRaises(FileExistsError):
            basements.write_mod(str(out), "TestBunker", [{"x": 1, "y": 1, "stairDir": "N", "basement": "x"}])
        bad = basements.write_mod(str(out), "TestBunker2",
                                  [{"x": 5997, "y": 5414, "stairDir": "W", "basement": "lot_basement_coldwar_bunker_01"}])
        self.assertTrue(any("stairDir" in w for w in bad["warnings"]))
        # rewriting three times: each backup holds only the mod's own files, never an older backup
        one = [{"x": 5997, "y": 5414, "stairDir": "N", "basement": "lot_basement_coldwar_bunker_01"}]
        for _ in range(3):
            basements.write_mod(str(out), "TestBunker", one, overwrite=True)
        nested = [d for d in (out / "TestBunker").rglob(config.BACKUP_DIR_NAME)
                  if config.BACKUP_DIR_NAME in d.parent.parts]
        self.assertEqual(nested, [])

    def test_mod_backups_live_outside_the_mod(self):
        """The game runs every .lua under media/lua, sub-folders too: a mod file's backup must not be in the mod."""
        d = backup.backup_dir(config.ZOMBOID_ROOT / "mods" / "SomeMod" / "42" / "media" / "lua" / "shared" / "SomeMod")
        self.assertEqual(d, (config.ZOMBOID_ROOT / "temp" / "worlded-backups" / "SomeMod" / "42" / "media" / "lua"
                             / "shared" / "SomeMod").resolve())
        other = RUN / "x"
        self.assertEqual(backup.backup_dir(other), other.resolve() / config.BACKUP_DIR_NAME)

    def test_demolish_in_memory(self):
        """The Rosewood house (bbox 8166,12391 16x11, cell 31,48): its 13 rooms and building leave the header,
        no square of its box keeps a room or an upper level, and room numbers of the other squares still point
        at rooms with the same names."""
        import copy
        from pzwe import house_copy, placement
        hdr0, pack0 = placement._cell(31, 48, "Muldraugh, KY")
        hdr, pack = copy.deepcopy(hdr0), copy.deepcopy(pack0)
        r = house_copy._demolish(hdr, pack, 31, 48, [{"at": [8175, 12399], "margin": 2}], "Muldraugh, KY")
        self.assertEqual(r["rooms"], 13)
        self.assertEqual(len(hdr.rooms), len(hdr0.rooms) - 13)
        self.assertEqual(len(hdr.buildings), len(hdr0.buildings) - 1)
        C = 256
        for X in range(8166, 8182):
            for Y in range(12391, 12402):
                for z in range(pack.min_level, pack.max_level + 1):
                    e = house_copy._get(pack, X - 31 * C, Y - 48 * C, z)
                    if z == 0:
                        self.assertIsNotNone(e)
                        self.assertEqual(e[0], -1)
                        self.assertFalse([t for t in e[1] if t.startswith(("walls_", "roofs_", "floors_interior"))])
                    elif z > 0:
                        self.assertIsNone(e)
        # a square of another building keeps a room with the same name
        for ch0, ch in zip(pack0.chunks, pack.chunks):
            for pos, (room, _) in ch0.items():
                if room >= 0 and room not in hdr0.buildings[5]:
                    self.assertEqual(hdr0.rooms[room].name, hdr.rooms[ch[pos][0]].name)
                    break

    def test_clear_in_memory(self):
        """Woods north of Riverside (6032,5576 40x40, cell 23,21): "trees" takes only trees, "all" also bushes and
        undergrowth; the ground stays on every square; squares outside the area keep their trees."""
        import copy
        from pzwe import house_copy, placement
        _, pack0 = placement._cell(23, 21, "Muldraugh, KY")
        rect = [6032, 5576, 40, 40]
        plan = house_copy.clear_plan(*rect, what="all")
        self.assertEqual(plan["status"], "ok")
        self.assertGreater(plan["counts"]["trees"], 100)
        for what, gone in (("trees", ("vegetation_trees", "e_")), ("all", house_copy.CLEAR_KINDS["all"])):
            pack = copy.deepcopy(pack0)
            r = house_copy._clear(pack, 23, 21, [{"rect": rect, "what": what}])
            want = plan["counts"]["trees"] + (plan["counts"]["bushes"] + plan["counts"]["undergrowth"] if what == "all" else 0)
            self.assertEqual(r["removed"], want)
            for X in range(6032, 6072):
                for Y in range(5576, 5616):
                    e = house_copy._get(pack, X - 23 * 256, Y - 21 * 256, 0)
                    if e and e[0] < 0:
                        self.assertFalse([t for t in e[1] if t.startswith(gone)])
                        self.assertTrue(e[1] and e[1][0].startswith(("blends_", "floors_")), e[1])
        e0 = house_copy._get(pack0, 6031 - 23 * 256, 5590 - 21 * 256, 0)
        e1 = house_copy._get(pack, 6031 - 23 * 256, 5590 - 21 * 256, 0)
        self.assertEqual(e0, e1)
        self.assertEqual(house_copy.clear_plan(6032, 5576, house_copy.CLEAR_MAX + 1, 10)["status"], "block")


ROSEWOOD_VHS = config.GAME_DIR.parent.parent / "workshop" / "content" / "108600" / "2922087098"


@unittest.skipUnless(ROSEWOOD_VHS.exists(), "the B41 sample mod (Rosewood VHS & Gun Stores) is not installed")
class B41Mods(unittest.TestCase):
    """A B41 map mod: read its lots, then cut its 300x300 cell into B42 256x256 cells in memory."""

    def setUp(self):
        from pzwe import modimport
        self.dir = next(p.parent for p in ROSEWOOD_VHS.rglob("*.lotheader"))
        self.cell = modimport.B41Cell(self.dir, 27, 40)

    def test_read_b41(self):
        from pzwe import modimport
        self.assertEqual(modimport.lot_format(next(self.dir.glob("*.lotheader"))), "b41")
        self.assertEqual(len(self.cell.buildings), 9)
        self.assertEqual(len(self.cell.density), 900)
        squares = sum(len(self.cell.chunk(wx, wy)) for wx in range(30) for wy in range(30))
        self.assertGreater(squares, 80000)

    def test_convert_cells(self):
        from pzwe import convert
        old = {(27, 40): self.cell}
        targets = sorted(convert._b42_cells_of(27, 40))
        self.assertEqual(targets, [(31, 46), (31, 47), (31, 48), (32, 46), (32, 47), (32, 48)])
        tot = {"squares": 0, "rooms": 0}
        old_rooms = sum(1 for _ in self.cell.rooms)
        for tx, ty in targets:
            hdr, pack, st = convert.convert_cell(old, tx, ty)
            tot["squares"] += st["squares"]
            tot["rooms"] += st["rooms"]
            self.assertTrue(hdr.density_text.startswith("zombieDensity = 1024"))
            self.assertFalse(st["dropped"], st["dropped"])   # every tile B42 lacks has a stand-in here
            for r in hdr.rooms:                               # rooms stay inside their cell
                for x, y, w, h in r.rects:
                    self.assertTrue(0 <= x and x + w <= 256 and 0 <= y and y + h <= 256)
        squares = sum(len(self.cell.chunk(wx, wy)) for wx in range(30) for wy in range(30))
        self.assertEqual(tot["squares"], squares)            # every square lands in exactly one B42 cell
        self.assertGreaterEqual(tot["rooms"], old_rooms)      # rooms across a border become two

    def test_tiles_without_a_picture(self):
        """B42 still lists some B41 tiles but has no picture for them: the game would draw a "missing tile" sign."""
        from pzwe import modimport, tileprops, tilesheets
        pics = tilesheets.pictures(modimport.GAME_DIR)
        for n, made_of in ((12, "Gravel"), (18, "Dirt"), (24, "Sand"), (48, "Gravel")):
            t = f"floors_exterior_natural_01_{n}"
            new = modimport.b42_tile(t, old=True)
            self.assertNotIn(t, pics)
            self.assertIn(new, pics)
            self.assertTrue(tileprops.is_floor(new))
            self.assertEqual(tileprops.props(new).get("FootstepMaterial"), made_of)
        self.assertIsNone(modimport.b42_tile("industry_bunker_01_32", old=True))
        self.assertIsNone(modimport.b42_tile("vegetation_groundcover_01_8", old=True))
        self.assertEqual(modimport.b42_tile("vegetation_trees_01_1", old=True), "vegetation_trees_01_9")
        for same in ("vegetation_groundcover_01_18", "vegetation_trees_01_8"):
            self.assertEqual(modimport.b42_tile(same, old=True), same)  # the game grows plants on these
        # old names the game changes itself, but not on a map with fixed2x=true
        self.assertEqual(modimport.b42_tile("floors_exterior_natural_01_0", old=True), "blends_natural_01_16")
        self.assertIsNone(modimport.b42_tile("vegetation_groundcover_01_44", old=True))
        for old in ("floors_exterior_natural_01_0", "vegetation_groundcover_01_44"):
            self.assertEqual(modimport.b42_tile(old, old=True, renames=True), old)
        self.assertEqual(modimport.b42_tile("floors_exterior_natural_01_12"), "floors_exterior_natural_01_12")

    def test_long_desks_keep_their_middles(self):
        from pzwe import modimport, tilesheets
        from pzwe.config import GAME_DIR
        pics = tilesheets.pictures(GAME_DIR)
        if not pics:
            self.skipTest("no game")
        for ts, m in modimport._MOVED.items():
            for old, now in m.items():
                self.assertIn(f"{ts}_{now}", pics)
                self.assertEqual(modimport.b42_tile(f"{ts}_{old}", old=True), f"{ts}_{now}")
                self.assertEqual(modimport.b42_tile(f"{ts}_{old}"), f"{ts}_{old}")  # a B42 map means what it says

    def test_result_names_rooms(self):
        from pzwe import editor_api
        editor_api._tests["t-rooms"] = {"state": "done", "rooms": ["elevator@-13", "hall@-1"]}
        try:
            uk = editor_api.test_status("t-rooms")["rooms_uk"]
        finally:
            del editor_api._tests["t-rooms"]
        self.assertEqual(uk["elevator"], "ліфт")
        self.assertIn("hall", uk)

    def test_map_info_keeps_fixed2x(self):
        from pathlib import Path
        import tempfile
        from pzwe import convert
        with tempfile.TemporaryDirectory() as tmp:
            for line, fixed in (("fixed2x=true", True), ("", False)):
                a, b = Path(tmp, "a" + str(fixed)), Path(tmp, "b" + str(fixed))
                a.mkdir()
                (a / "map.info").write_text(f"title=Old\n{line}\n", encoding="utf-8")
                convert._map_files(a, b)
                self.assertEqual(convert._fixed2x(a), fixed)
                self.assertEqual(convert._fixed2x(b), fixed)

    def test_spawnpoints(self):
        from pzwe import convert
        t = convert._spawnpoints("{ worldX = 22, worldY = 28, posX = 41, posY = 16, posZ = 0 }")
        self.assertIn("posX = 6641, posY = 8416", t)


if __name__ == "__main__":
    unittest.main(verbosity=2)
