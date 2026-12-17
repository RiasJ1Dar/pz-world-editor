"""The game's own world map data (what the in-game map draws), for the whole world at once.

- media/maps/<map>/pyramid.zip: the map picture, 1 px per square, 256 px tiles (level 0 tile = one cell),
  levels 1..4 halve the size each time.
- media/maps/<map>/worldmap.xml: vector features in 300-square cells: buildings (with `building` and
  `RoomTone`), roads, water. Buildings get a type from their RoomTone (Police, Hospital, Barn, ...).
Parsed once and cached in temp\\runs\\_worlded-cache.
"""
from __future__ import annotations

import json
import re
import threading
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from .config import GAME_MAPS, RUNS_DIR

CACHE = RUNS_DIR / "_worlded-cache"
VEC_CELL = 300          # worldmap.xml cell size
BUCKET = 256            # buildings are indexed by game cell

# RoomTone / building -> type id (same ids as worldmap.TYPES), checked in order, lower-case substrings
_TONE_RULES = [
    ("outbuilding", ("shed", "garagestorage", "outhouse", "shack", "housegarage", "housesuburbgarage", "garageburnt",
                     "taxigarage", "scrapyardgarage", "paybooth", "photobooth", "busshelter", "tollbooth")),
    ("home", ("militaryhouse", "militarytownhouse", "militaryapartments", "farmhouse", "farmhousing", "boathouse",
              "lakehouse", "mansion", "apartment", "townhouse", "house", "trailer", "cabin", "singleapartment",
              "civiliantent")),
    ("services", ("police", "prison", "detention", "military", "firestation", "security", "gatehouse", "guardbooth",
                  "rangerstation", "tornadoshelter", "shelter", "waterpurification")),
    ("medical", ("hospital", "medical", "pharmacy", "nursinghome", "optometrist", "vetrenarian", "sanatorium",
                 "animalshelter", "animalsanctuary")),
    ("education", ("school", "library", "church", "gallery", "theatre", "mausoleum", "funeral", "communitycentre",
                   "government", "reccenter", "conventionhall", "post", "radiostation", "tvstudio", "civilianmedia",
                   "recordingstudio", "arena", "speedway", "bowling", "rollerrink", "lasertag", "summercamp")),
    ("motel", ("motel", "hotel", "bedandbreakfast", "resort")),
    ("food", ("restaurant", "diner", "pizza", "pizaa", "bar", "coffee", "bakery", "brewery", "distillery", "snackbar",
              "spiffo", "donut")),
    ("farm", ("barn", "farm", "stables", "cattle", "hay", "greenhouse", "slaughterhouse", "horseriding")),
    ("industry", ("factory", "warehouse", "industr", "refinery", "freight", "train", "mechanic", "weld", "truck",
                  "transportcompany", "dock", "hanger", "airport", "airstrip", "groundskeeper", "cleaningservices")),
    ("office", ("office",)),
    ("shop", ("store", "grocery", "mall", "gas", "plaza", "storefront", "bank", "laundromat", "hairdresser", "pawn",
              "zippee", "cardealership", "spa", "gym", "fitness", "gunclub", "shootingrange", "fishbait", "shop",
              "movierental", "kicthenshowroom", "countryclub", "boatclub")),
]
_BUILDING_FALLBACK = {"Residential": "home", "RetailAndCommercial": "shop", "RestaurantsAndEntertainment": "food",
                      "CommunityServices": "education", "Industrial": "industry", "Medical": "medical",
                      "Hospitality": "motel"}


def tone_type(building: str | None, tone: str | None) -> str:
    t = (tone or "").lower()
    if t and t != "none":
        for typ, words in _TONE_RULES:
            if any(w in t for w in words):
                return typ
    return _BUILDING_FALLBACK.get(building or "", "other")


class WorldVec:
    """Buildings of one map from worldmap.xml, indexed by game cell."""

    def __init__(self, map_folder: str = "Muldraugh, KY"):
        self.map_folder = map_folder
        self.dir = GAME_MAPS / map_folder
        src = self.dir / "worldmap.xml"
        CACHE.mkdir(parents=True, exist_ok=True)
        key = f"{map_folder.replace(',', '').replace(' ', '_')}_{int(src.stat().st_mtime)}_v2"
        cache = CACHE / f"worldvec_{key}.json"
        if cache.exists():
            data = json.loads(cache.read_text(encoding="utf-8"))
        else:
            data = self._parse(src)
            cache.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        self.buildings = data["buildings"]          # [{t, tone, b, p: [x0,y0,x1,y1,...]}]
        self.bounds = data["bounds"]
        self.index: dict[tuple[int, int], list[int]] = {}
        for i, b in enumerate(self.buildings):
            xs, ys = b["p"][0::2], b["p"][1::2]
            for cx in range(min(xs) // BUCKET, max(xs) // BUCKET + 1):
                for cy in range(min(ys) // BUCKET, max(ys) // BUCKET + 1):
                    self.index.setdefault((cx, cy), []).append(i)

    @staticmethod
    def _parse(src: Path) -> dict:
        out = []
        x0 = y0 = 10 ** 9
        x1 = y1 = 0
        for _, cell in ET.iterparse(str(src), events=("end",)):
            if cell.tag != "cell":
                continue
            cx, cy = int(cell.get("x")) * VEC_CELL, int(cell.get("y")) * VEC_CELL
            for f in cell.iter("feature"):
                props = {p.get("name"): p.get("value") for p in f.iter("property")}
                if "building" not in props:
                    continue
                g = f.find("geometry")
                coords = g.find("coordinates") if g is not None else None
                if coords is None:
                    continue
                pts = []
                for pt in coords.iter("point"):
                    X, Y = cx + int(float(pt.get("x"))), cy + int(float(pt.get("y")))
                    pts += [X, Y]
                    x0, y0, x1, y1 = min(x0, X), min(y0, Y), max(x1, X), max(y1, Y)
                if len(pts) >= 6:
                    tone = props.get("RoomTone")
                    out.append({"t": tone_type(props.get("building"), tone), "tone": tone,
                                "b": props.get("building"), "p": pts})
            cell.clear()
        return {"buildings": out, "bounds": [x0, y0, x1, y1]}

    def in_box(self, x0: int, y0: int, x1: int, y1: int, limit: int = 20000) -> list[dict]:
        seen, res = set(), []
        for cx in range(x0 // BUCKET, x1 // BUCKET + 1):
            for cy in range(y0 // BUCKET, y1 // BUCKET + 1):
                for i in self.index.get((cx, cy), ()):
                    if i in seen:
                        continue
                    seen.add(i)
                    p = self.buildings[i]["p"]
                    xs, ys = p[0::2], p[1::2]
                    if max(xs) >= x0 and min(xs) <= x1 and max(ys) >= y0 and min(ys) <= y1:
                        res.append(self.buildings[i])
                        if len(res) >= limit:
                            return res
        return res

    def at(self, x: float, y: float) -> dict | None:
        for i in self.index.get((int(x) // BUCKET, int(y) // BUCKET), ()):
            if _inside(x, y, self.buildings[i]["p"]):
                return self.buildings[i]
        return None


def _inside(x: float, y: float, p: list[int]) -> bool:
    n = len(p) // 2
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi, xj, yj = p[2 * i], p[2 * i + 1], p[2 * j], p[2 * j + 1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-9) + xi:
            inside = not inside
        j = i
    return inside


class Pyramid:
    """Tiles of the game's map picture (pyramid.zip)."""

    def __init__(self, map_folder: str = "Muldraugh, KY", name: str = "pyramid.zip"):
        self.zip = zipfile.ZipFile(GAME_MAPS / map_folder / name)
        self.lock = threading.Lock()
        info = dict(l.split("=", 1) for l in self.zip.read("pyramid.txt").decode().splitlines() if "=" in l)
        self.bounds = [int(v) for v in info["bounds"].split()]
        self.size = [int(v) for v in info["imageSize"].split()]
        self.levels = sorted({int(n.split("/")[0]) for n in self.zip.namelist() if re.match(r"\d+/tile", n)})
        self.names = set(self.zip.namelist())

    def tile(self, level: int, x: int, y: int) -> bytes | None:
        n = f"{level}/tile{x}x{y}.png"
        if n not in self.names:
            return None
        with self.lock:
            return self.zip.read(n)


_vec: dict[str, WorldVec] = {}
_pyr: dict[str, Pyramid] = {}
_lock = threading.Lock()


def vec(map_folder: str = "Muldraugh, KY") -> WorldVec:
    with _lock:
        if map_folder not in _vec:
            _vec[map_folder] = WorldVec(map_folder)
        return _vec[map_folder]


def pyramid(map_folder: str = "Muldraugh, KY") -> Pyramid:
    with _lock:
        if map_folder not in _pyr:
            _pyr[map_folder] = Pyramid(map_folder)
        return _pyr[map_folder]
