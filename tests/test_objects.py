"""Objects of a mod (pzwe/objects.py): doors with keys, containers with loot, lights, obstacles."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pzwe import editor_api as E, i18n_en, objects as O, placement  # noqa: E402
from pzwe.config import GAME_DIR, ZOMBOID_ROOT  # noqa: E402

LUA = next((p for p in (ZOMBOID_ROOT / "tools" / "lua51" / "lua.exe",) if p.exists()), None)
GAME = (GAME_DIR / "media" / "tile_definitions").is_dir()
M = f"WETestObjects{os.getpid()}"
DOOR = (10634, 10418, 0)  # west edge, the Muldraugh police station

FAKE = r"""
local tick
SIDE = arg[2]
function isServer() return SIDE == "server" end
function isClient() return SIDE == "client" end
local log = {}
local function say(...) local t = {...}; for i = 1, #t do t[i] = tostring(t[i]) end; log[#log + 1] = table.concat(t, " ") end
Events = { OnTick = { Add = function(f) tick = f end },
           OnLoadedTileDefinitions = { Add = function(f) f({ getSprite = function(_, n) return { getProperties = function()
               return { set = function(_, v) say("sprite", n, v) end } end } end }) end } }
IsoFlagType = { solidtrans = "solidtrans" }
local store = {}
ModData = { getOrCreate = function(k) store[k] = store[k] or {}; return store[k] end }
local function list(t) return { size = function() return #t end, get = function(_, i) return t[i + 1] end } end
local function recorder(name, class)  -- answers any method; setters are written down
    local o = { class = class, values = {} }
    return setmetatable(o, { __index = function(_, m)
        return function(self, ...)
            local set, get = m:match("^set(%w+)$"), m:match("^get(%w+)$")
            if set then self.values[set] = (...); say(name, m, ...) elseif get then return self.values[get]
            else say(name, m, ...) end
        end
    end })
end
local function box(name)
    local c = recorder(name .. ".box")
    c.AddItem = function(_, it) say(name, "gets", type(it) == "table" and "key " .. it.values.KeyId or it) end
    return c
end
function instanceof(o, class) return o.class == class end
function instanceItem(t) return recorder(t) end
function sendAddItemToContainer() say("send item") end
function sendItemsInContainer() say("send items") end
local door = recorder("door", "IsoDoor")
door.values = { North = false, KeyId = -1 }
door.IsOpen = function() return true end
local squares = {}
local function square(x, y, z)
    local k = x .. "," .. y .. "," .. z
    if not squares[k] then
        local objs = k == "10634,10418,0" and { door } or {}
        local sq = recorder("sq" .. k)
        sq.getFloor = function() return {} end
        sq.getObjects = function() return list(objs) end
        sq.addTileObject = function(_, t)
            say("tile", t); local o = recorder(t); o.values.Container = box(t); objs[#objs + 1] = o; return o
        end
        sq.AddSpecialObject = function(_, o) say("special", o.name); objs[#objs + 1] = o end
        squares[k] = sq
    end
    return squares[k]
end
local cell = { getGridSquare = function(_, x, y, z) return square(x, y, z) end,
               addLamppost = function(_, l) say("lamp", l.at) end, removeLamppost = function() end }
function getCell() return cell end
IsoLightSource = { new = function(...) return { at = table.concat({...}, " "), isActive = function() return true end,
                                               setActive = function(_, v) say("lamp active", v) end } end }
IsoThumpable = { new = function(_, _, tile, ...)
    local o = recorder(tile, "IsoThumpable"); o.name = tile; o.values.Container = box(tile); o.values.North = select(2, ...)
    o.isDoor = function(self) return self.values.IsDoor end; o.IsOpen = function() return false end; return o
end }
ItemContainer = { new = function(_, sq, o) return box(o.name) end }
ItemPickerJava = { getItemContainer = function(_, list, name) say("loot", list, name); return {} end,
                   rollItem = function() say("roll") end }
dofile(arg[1])
for _ = 1, 400 do tick() end  -- many ticks: everything is made once
print(table.concat(log, "\n"))
"""


def fields(o):
    return {k: v for k, v in o.items() if k not in ("kind", "x", "y", "z")}


class Kept(unittest.TestCase):
    """What a person has written into the mod by hand stays, and a model that is gone is told about."""

    def test_names_written_by_hand(self):
        import json
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "42" / "media" / "lua" / "shared" / "Translate" / "EN" / "ItemName.json"
            f.parent.mkdir(parents=True)
            own = O._module("M") + ".Vase"
            f.write_text(json.dumps({"Base.Mine": "Mine", own: "old"}), encoding="utf-8")
            with mock.patch.object(O, "scripts", return_value=("", {"EN": {own: "Vase"}, "UA": {own: "Ваза"}})):
                O.write(Path(d), "M", {})
                self.assertEqual(json.loads(f.read_text(encoding="utf-8")), {"Base.Mine": "Mine", own: "Vase"})
            O.write(Path(d), "M", {})
            self.assertEqual(json.loads(f.read_text(encoding="utf-8")), {"Base.Mine": "Mine"})
            self.assertFalse((f.parent.parent / "UA" / "ItemName.json").exists())
            f.write_text("{", encoding="utf-8")
            with self.assertRaises(ValueError):
                O.write(Path(d), "M", {})
            self.assertEqual(f.read_text(encoding="utf-8"), "{")

    def test_model_that_is_gone(self):
        from unittest import mock
        from pzwe import doctor
        r = doctor._Report()
        look = {"model": "NoSuch.Thing", "mod": "GoneMod", "rot": 0, "scale": 1, "dx": 0, "dy": 0, "dz": 0}
        with mock.patch.object(O, "check", return_value={"problems": [], "warnings": []}):
            doctor._check_things(r, {"placements": [], "objects": [{"kind": "obstacle", "x": 1, "y": 2, "z": 0, "look": look}]})
        text = str(r.out())
        self.assertIn("NoSuch.Thing", text)
        self.assertIn("GoneMod", text)


class Names(unittest.TestCase):
    def test_loot_names(self):
        self.assertEqual(O.loot_names('''
            -- ProceduralDistributions.list = { Evil = {} }
            local s = [==[ ProceduralDistributions.list.Evil2 = {} ]==]
            local q = "ProceduralDistributions.list.Evil3 = {}"
            ProceduralDistributions.list = { Valid = { rolls = 1, junk = { rolls = 2 } }, Other = {}, Old = { rolls = 4, items = { -- DEPRECATED
            }, junk = { items = { "A", 1 } } }, Full = { items = { "A", 1 } }, ["Quoted"] = {}, [key] = {} }
            ProceduralDistributions.list.Late = {}
            ProceduralDistributions.list["Late2"] = {}
            if ProceduralDistributions.list.No == nil then ProceduralDistributions.list.Valid.rolls = 3 end
            --[[ ProceduralDistributions.list.Evil4 = {} ]]'''), ["Full", "Late", "Late2", "Other", "Quoted", "Valid"])

    @unittest.skipUnless(GAME, "the game is not installed")
    def test_catalog(self):
        c = O.catalog()
        ids = {q["id"] for q in c["loot"]}
        self.assertGreater(len(ids), 1000)
        self.assertEqual([i for i, _, _ in O.LOOT if i not in ids], [])
        for kind, tile in (("container", "carpentry_01_16"), ("obstacle", "industry_01_22"), ("door", "fixtures_doors_01_32")):
            self.assertTrue(any(tile in q["tiles"] for q in c["tiles"][kind]), (kind, tile))
        self.assertGreater(len(json.dumps(c)), 1000)


@unittest.skipUnless(GAME, "the game is not installed")
class One(unittest.TestCase):
    def test_make(self):
        d = O.make("door", 5, 6, 0, dir="W")
        self.assertEqual(d["key"], O.make("door", 5, 6, 0, dir="W")["key"])
        self.assertNotEqual(d["key"], O.make("door", 5, 6, 0, dir="N")["key"])
        self.assertTrue(d["locked"])
        self.assertEqual(O.make("container", 1, 1, loot="GunStoreGuns")["fill"], "loot")
        self.assertEqual(O.make("light", 1, 1)["radius"], 8)
        for kind, f in (("door", {"dir": "E"}), ("door", {"dir": "N", "key": 0}), ("door", {"dir": "N", "key": 2147483648}),
                        ("door", {"dir": "N", "color": [1, 1, 1]}), ("key", {}), ("container", {"fill": "loot", "loot": "Nope"}),
                        ("container", {"capacity": 1001}), ("container", {"tile": "industry_01_22"}), ("container", {"hp": 5}),
                        ("light", {"radius": 21}), ("light", {"radius": 8.5}), ("light", {"color": [1, 1.01, 0]}),
                        ("light", {"color": [1, float("nan"), 0]}), ("obstacle", {}), ("obstacle", {"tile": "industry_01_22", "hp": -1}),
                        ("ghost", {})):
            with self.assertRaises(ValueError, msg=(kind, f)):
                O.make(kind, 1, 1, 0, **f)

    def test_look(self):
        look = {"model": "Base.Wheel"}
        o = O.make("obstacle", 1, 1, look=look, cells=[[0, 0], [1, 0], [1, 1]])
        self.assertEqual((o["cells"], O.solid(o)), ([[1, 0], [1, 1]], True))
        self.assertEqual(O.squares(o), [(1, 1, 0), (2, 1, 0), (2, 2, 0)])
        self.assertFalse(O.solid(O.make("model", 1, 1, look=look)))
        for kind, f in (("model", {}), ("model", {"look": look, "use": "pet"}), ("model", {"look": {"model": "Base.Nope"}}),
                        ("model", {"look": {**look, "rot": 360}}), ("model", {"look": {**look, "scale": 0}}),
                        ("model", {"look": {**look, "dx": 2}}), ("model", {"look": {**look, "dz": -1}}), ("key", {"key": 1, "look": look}),
                        ("obstacle", {"look": look, "cells": [[2, 0]]}), ("obstacle", {"look": look, "tile": "industry_01_22"}),
                        ("obstacle", {"look": look, "cells": [[i, 0] for i in range(9)]}), ("obstacle", {"tile": "industry_01_22", "cells": [[1, 0]]}),
                        ("light", {"look": look, "cells": [[1, 0]]})):
            with self.assertRaises(ValueError, msg=(kind, f)):
                O.make(kind, 1, 1, 0, **f)
        d = O.make("door", 1, 1, 0, dir="W", look={**look, "dx": -.5})
        a = O.opened(d)
        self.assertEqual((a["dx"], a["dy"], a["rot"]), (0, -.5, 90))   # turned about the corner it hangs at

    def test_places(self):
        x, y, z = DOOR
        near = O.doors_near(x, y, z)
        self.assertIn((x, y, "W", "door"), [(q["x"], q["y"], q["dir"], q["what"]) for q in near])
        st = lambda kind, x, y, z=0, p=None, **f: O.check(O.make(kind, x, y, z, **f), p)["status"]  # noqa: E731
        self.assertEqual(st("door", x, y, dir="W"), "ok")
        self.assertEqual(st("door", x, y, dir="N"), "block")                                  # no door there
        self.assertEqual(st("door", x, y, dir="W", tile="fixtures_doors_01_32"), "block")     # one hangs there already
        self.assertEqual(st("obstacle", 10600, 10440, tile="industry_01_22"), "ok")
        self.assertEqual(st("obstacle", 10600, 10440, 5, tile="industry_01_22"), "block")     # in the air
        self.assertEqual(st("container", 10600, 10440), "block")                              # nothing to fill
        self.assertEqual(st("key", x, y, key=5), "warn")
        p = {"objects": [O.make("obstacle", 10600, 10440, tile="industry_01_22")]}
        self.assertEqual(st("container", 10600, 10440, p=p, tile="carpentry_01_16"), "block")
        self.assertEqual(st("light", 10600, 10440, p=p), "ok")
        look = {"model": "Base.Wheel"}
        self.assertEqual(st("model", 10600, 10440, p=p, look=look), "ok")
        self.assertEqual(st("obstacle", 10599, 10440, p=p, look=look), "ok")
        self.assertEqual(st("obstacle", 10599, 10440, p=p, look=look, cells=[[1, 0]]), "block")  # onto the other one


@unittest.skipUnless(LUA and GAME, "no Lua 5.1 or no game")
class InLua(unittest.TestCase):
    P = {"mod_id": "T", "objects": [
        O.make("key", 10600, 10440, key=55) if GAME else {}, O.make("door", *DOOR, dir="W", key=55) if GAME else {},
        O.make("container", 10600, 10440, tile="carpentry_01_16", loot="GunStoreGuns", capacity=75, hp=350) if GAME else {},
        O.make("container", 10602, 10440, tile="carpentry_01_16", kits=["light"]) if GAME else {},
        O.make("obstacle", 10604, 10440, tile="industry_01_22") if GAME else {},
        O.make("light", 10606, 10440, color=[1, .2, .1], radius=9) if GAME else {},
        O.make("door", 10608, 10440, dir="N", tile="fixtures_doors_01_32", key=7) if GAME else {}]}
    LOOK = {"model": "Base.Wheel", "rot": 90, "scale": 2}
    P3 = {"mod_id": "T-3", "objects": [
        O.make("model", 10600, 10440, look=LOOK) if GAME else {}, O.make("model", 10601, 10440, look={"model": "Base.Guitar_Acoustic"}, use="item") if GAME else {},
        O.make("model", 10602, 10440, look=LOOK, use="item") if GAME else {},
        O.make("obstacle", 10604, 10440, look=LOOK, cells=[[1, 0], [1, 1]], hp=30) if GAME else {},
        O.make("container", 10606, 10440, look=LOOK, kits=["light"]) if GAME else {},
        O.make("light", 10608, 10440, look=LOOK, radius=9) if GAME else {},
        O.make("door", 10610, 10440, dir="N", look=LOOK, key=7) if GAME else {}]}

    def run_side(self, d, f, side):
        fake = Path(d) / "fake.lua"
        fake.write_text(FAKE, encoding="utf-8")
        r = subprocess.run([str(LUA), str(fake), f, side], capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout.decode("utf-8").replace("\r", "")
        self.assertNotIn("could not make", out)
        return out.split("\n")

    def test_lua(self):
        with tempfile.TemporaryDirectory() as d:
            files = O.write(Path(d), "T", self.P)
            self.assertEqual(len(files), 2)
            self.assertIn('"GunStoreGuns"', Path(files[1]).read_text(encoding="utf-8"))
            one = self.run_side(d, files[0], "single")
            for line in ("door setKeyId 55", "door setLockedByKey true", "door ToggleDoorSilent", "special carpentry_01_16",
                         "carpentry_01_16 setMaxHealth 350", "carpentry_01_16.box setCapacity 75",
                         "loot WorldEd_GunStoreGuns GunStoreGuns", "roll", "carpentry_01_16 gets key 55",
                         "carpentry_01_16 gets Base.Torch", "tile industry_01_22", "lamp 10606 10440 0 1 0.2 0.1 9",
                         "special fixtures_doors_01_33", "fixtures_doors_01_33 setKeyId 7"):
                self.assertEqual(one.count(line), 2 if "Torch" in line else 1, line)
            server, client = self.run_side(d, files[0], "server"), self.run_side(d, files[0], "client")
            self.assertIn("door syncIsoObject false 0", server)
            self.assertFalse([s for s in server if s.startswith("lamp")])
            self.assertEqual(sorted(set(client) - {""}), ["door setKeyId 55", "lamp 10606 10440 0 1 0.2 0.1 9"])
            self.assertEqual(O.write(Path(d), "T", {}), [])
            self.assertFalse(any(Path(f).exists() for f in files))

    def test_models(self):
        with tempfile.TemporaryDirectory() as d:
            files = O.write(Path(d), "T-3", self.P3)
            self.assertEqual(len(files), 4)
            script = next(Path(f) for f in files if f.endswith("Models.txt")).read_text(encoding="utf-8")
            self.assertEqual(script.count("spriteModel m"), 2)  # one pose for five of them, another one for the open door
            self.assertEqual(script.count("{"), script.count("}"))
            self.assertIn("item Base_Guitar_Acoustic", script)
            self.assertIn("rotate = 0 90 0", script)
            names = json.loads(next(Path(f) for f in files if "UA" in f and f.endswith(".json")).read_text(encoding="utf-8"))
            self.assertEqual(list(names), ["WorldEd_T_3.Base_Guitar_Acoustic"])
            one = self.run_side(d, files[0], "single")
            pose = "WorldEd_T_3." + O.pose(self.P3["objects"][0]["look"])
            self.assertEqual(one.count("invisible_01_0 setSpriteModelName " + pose), 4)
            self.assertEqual(one.count("fixtures_doors_01_1 setSpriteModelName " + pose), 2)  # when made and when first looked at
            self.assertEqual(one.count("special invisible_01_0"), 4)
            self.assertEqual(one.count("special invisible_01_1"), 2 + 1)  # its two squares, and the container's own: it cannot be broken
            self.assertIn("sprite invisible_01_1 solidtrans", one)
            for line in ("invisible_01_0 setMaxHealth 30", "invisible_01_0 setIsContainer true", "Base.OldTire2 setWorldZRotation 90",
                         "WorldEd_T_3.Base_Guitar_Acoustic setWorldZRotation 180", "lamp 10608 10440 0 1 1 1 9"):
                if "OldTire2" in line:
                    line = line.replace("Base.OldTire2", O.item_of(self.P3["objects"][2]["look"]))
                self.assertIn(line, one)
            self.assertEqual(O.write(Path(d), "T-3", {}), [])
            self.assertFalse(any(Path(f).exists() for f in files))


@unittest.skipUnless(GAME, "the game is not installed")
class Project(unittest.TestCase):
    def tearDown(self):
        shutil.rmtree(placement.MODS_DIR / M, ignore_errors=True)
        shutil.rmtree(ZOMBOID_ROOT / "temp" / "worlded-history" / M, ignore_errors=True)

    def test_project(self):
        E.project_new(M, "Предмети")
        p = E.object_add(M, "door", *DOOR, {"dir": "W"})
        key = p["objects"][0]["key"]
        with self.assertRaises(ValueError):
            E.object_add(M, "door", *DOOR, {"dir": "W"})
        E.object_add(M, "key", 10600, 10440, 0, {"key": key})
        p = E.object_edit(M, 0, fields={"dir": "W", "locked": False})
        self.assertEqual((p["objects"][0]["key"], p["objects"][0]["locked"]), (key, False))
        p = E.object_edit(M, 1, x=10601)
        self.assertEqual((p["objects"][1]["x"], p["objects"][1]["key"]), (10601, key))
        self.assertEqual(len(E.project_undo(M)["objects"]), 2)
        E.project_redo(M)
        E.object_add(M, "container", 10603, 10440, 0, {"tile": "carpentry_01_16", "loot": "GunStoreGuns"})
        r = E.project_build(M)
        self.assertEqual(sum("WorldEdObjects.lua" in f or "WorldEdLoot.lua" in f for f in r["files"]), 2)
        self.assertEqual(next(q for q in E.projects_list() if q["mod_id"] == M)["placements"], 3)
        rows = E._object_rows(E.project_open(M))
        self.assertTrue(O.test_result(p, {f"object {q['id']}": "ok x" for q in rows})["ok"])
        self.assertFalse(O.test_result(p, {f"object {q['id']}": "missing" for q in rows})["ok"])
        for i in (2, 1, 0):
            p = E.object_remove(M, i)
        self.assertNotIn("objects", p)

    def test_english(self):
        src = (Path(O.__file__)).read_text(encoding="utf-8")
        for m in re.findall(r'(?:problems|warnings)\.append\("([^"]+)"\)|raise ValueError\("([^"]+)"\)', src):
            s = m[0] or m[1]
            self.assertNotRegex(i18n_en.tr(s), "[а-яіїєґ]", s)


if __name__ == "__main__":
    unittest.main()
