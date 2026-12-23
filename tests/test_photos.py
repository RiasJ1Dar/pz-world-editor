"""Photos to look at while drawing: what is kept, what is refused, what goes to Mapillary. No internet is used here."""
import base64
import io
import json
import sys
import tempfile
import unittest
import urllib.parse
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PIL import Image  # noqa: E402

from pzwe import photos as P  # noqa: E402
from pzwe import placement, realmap  # noqa: E402
from pzwe.i18n_en import translate  # noqa: E402

KEY = "MLY|1|secret"
SHOT = {"id": "123", "computed_geometry": {"coordinates": [30.5, 50.4]}, "captured_at": 1700000000000, "computed_compass_angle": 370.5,
        "creator": {"username": "someone"}, "thumb_1024_url": "https://scontent-waw1-1.xx.fbcdn.net/m1/v/p.jpg?x=1"}


def picture(kind="JPEG", size=(60, 40), exif=None, mode="RGB"):
    im, buf = Image.new(mode, size, (200, 30, 30, 90)[:len(mode)]), io.BytesIO()
    im.save(buf, kind, **({"exif": exif} if exif else {}))
    return buf.getvalue()


def camera():
    e = Image.Exif()
    e[0x0112] = 6  # lies on its side
    e[0x0132] = "2024:05:06 10:11:12"
    e[0x8825] = {1: "N", 2: (50.0, 30.0, 0.0), 3: "W", 4: (20.0, 0.0, 36.0), 17: 271.5}
    return e


class Photos(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        d = self.root / "mods" / "WETestPhotos"
        d.mkdir(parents=True)
        self.project = {"mod_id": "WETestPhotos", "name": "x", "placements": []}
        self.file = d / placement.PROJECT_FILE
        self.file.write_text(json.dumps(self.project), encoding="utf-8")
        for q in (mock.patch.object(P, "PHOTOS", self.root / "photos"), mock.patch.object(placement, "MODS_DIR", self.root / "mods"),
                  mock.patch.object(P.placement, "open_project", lambda m: json.loads(self.file.read_text(encoding="utf-8"))),
                  mock.patch.dict("os.environ", {P.KEY: KEY})):
            q.start()
            self.addCleanup(q.stop)

    def add(self, raw=None, **k):
        return P.photo_add("WETestPhotos", base64.b64encode(raw or picture()).decode(), **k)

    def test_kept_beside_the_mod(self):
        before = self.file.read_bytes()
        r = self.add(at=[10, 20], author="  A  B ", license="my own")
        self.assertEqual((r["author"], r["at"], r["w"], r["h"], r["source"]), ("A B", [10, 20], 60, 40, "own"))
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual([f.name for f in self.file.parent.iterdir()], [placement.PROJECT_FILE])
        self.assertTrue(P.image("WETestPhotos", r["id"]).is_file())
        self.assertEqual(len(P.photos("WETestPhotos")["items"]), 1)
        self.assertNotIn(KEY, json.dumps(P.photos("WETestPhotos")))
        P.photo_remove("WETestPhotos", r["id"])
        self.assertEqual([f.name for f in (self.root / "photos" / "WETestPhotos").iterdir()], ["photos.json"])

    def test_camera_notes(self):
        r = self.add(picture(exif=camera()))
        self.assertEqual((r["w"], r["h"], r["date"], r["heading"], r["lat"], r["lon"]), (40, 60, "2024-05-06", 271.5, 50.5, -20.01))
        with Image.open(P.image("WETestPhotos", r["id"])) as im:
            self.assertEqual(dict(im.getexif()), {})
        self.assertEqual(self.add(picture(exif=camera()), date="2020-01-02")["date"], "2020-01-02")

    def test_kinds_and_sizes(self):
        for kind, mode, ext in (("PNG", "RGBA", "png"), ("JPEG", "RGB", "jpg"), ("WEBP", "RGB", "jpg")):
            self.assertTrue(self.add(picture(kind, mode=mode))["file"].endswith(ext))
        self.assertEqual(self.add(picture(size=(5200, 100)))["w"], P.SIDE)

    def test_refused(self):
        soon = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d")
        bad = [dict(raw=b"x" * 50), dict(raw=picture("GIF")), dict(raw=picture()[:300]), dict(at=[1]), dict(at=[1.5, 2]), dict(at=[True, 2]), dict(plan="no"),
               dict(date="1.2.2020"), dict(date=soon), dict(heading=400), dict(heading="nan"), dict(lat=5), dict(lat=91, lon=0), dict(author="a" * 201), dict(who="x")]
        for k in bad:
            with self.subTest(k=str(k)[:60]), self.assertRaises(ValueError) as e:
                self.add(**k)
            self.assertNotRegex(translate(str(e.exception)), "[а-яіїє]")
        for m in ("", "..", "../x", "WETestNone", "a/b"):
            with self.subTest(m=m), self.assertRaises(ValueError):
                P.photos(m)
        self.assertEqual(P.photos("WETestPhotos")["items"], [])
        with mock.patch.object(P, "PER_PROJECT", 1), self.assertRaises(ValueError):
            self.add()
            self.add()

    def test_edit(self):
        self.project["plans"] = [{"id": "h1"}]
        self.file.write_text(json.dumps(self.project), encoding="utf-8")
        self.assertEqual(self.add(plan="h1")["plan"], "h1")
        r = self.add(at=[1, 2], author="a")
        self.assertEqual(P.photo_edit("WETestPhotos", r["id"], note="roof")["author"], "a")
        self.assertIsNone(P.photo_edit("WETestPhotos", r["id"], {"at": None, "plan": None})["at"])
        for k in ({"id": "x"}, {"file": "../x"}, {"lat": 4}):
            with self.assertRaises((ValueError, TypeError)):
                P.photo_edit(*("WETestPhotos", r["id"]), **k)
        self.assertEqual(P.photos("WETestPhotos")["items"][0]["note"], "roof")

    def test_notes_only_after_looking(self):
        r = self.add()
        good = {"floors": {"value": "2", "confidence": .9, "visibility": "visible"}, "hidden_facades": ["north"], "uncertainty": "trees"}
        with self.assertRaises(ValueError):
            P.photo_note("WETestPhotos", r["id"], good)
        P.shown("WETestPhotos", r["id"])
        n = P.photo_note("WETestPhotos", r["id"], good)["notes"][-1]
        self.assertEqual((n["floors"]["value"], n["roof"]["visibility"], n["interiors"]), ("2", "unknown", "unobserved"))
        for bad in ({"rooms": {}}, {"roof": {"value": "x"}}, {"roof": {"visibility": "hidden", "confidence": .5}}, {"roof": {"visibility": "visible", "confidence": .5}},
                    {"roof": {"visibility": "clear"}}, {"roof": {"value": "x", "visibility": "visible", "confidence": 2}}, {"hidden_facades": ["a"] * 9}, {"roof": "flat"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                P.photo_note("WETestPhotos", r["id"], bad)

    def test_where(self):
        self.assertEqual(P.where("WETestPhotos", 5, 5), {})
        self.project["new_map"] = {"cells": [10, 20], "size": 512, "real": {"lat": 50.0, "lon": 30.0, "scale": 2.0, "turn": 15.0}}
        self.file.write_text(json.dumps(self.project), encoding="utf-8")
        w = P.where("WETestPhotos", 2560 + 100, 5120 + 400)
        x, y = realmap.Frame(50, 30, 512, 2, 15).put((w["lon"], w["lat"]))
        self.assertAlmostEqual(x, 100.5, delta=.1)
        self.assertAlmostEqual(y, 400.5, delta=.1)
        self.assertEqual(P.where("WETestPhotos", 5, 5), {})
        for u in P.links(-5.5, 30).values():
            self.assertEqual(urllib.parse.urlsplit(u).scheme, "https")
            self.assertIn("-5.5", u)

    def test_mapillary(self):
        asked = []

        def net(url, limit):
            asked.append(url)
            P._host(url)
            if "/images?" in url:
                return json.dumps({"data": [SHOT, {**SHOT, "id": "124", "computed_geometry": {"coordinates": [30.6, 50.4]}}]}).encode()
            return json.dumps(SHOT).encode() if "graph." in url else picture()
        with mock.patch.object(P, "_net", net):
            with self.assertRaises(ValueError):
                P.search(50.4, 30.5)
            with self.assertRaises(ValueError):
                P.photo_import("WETestPhotos", "123")
            self.assertEqual(asked, [])
            d = P.search(50.4, 30.5005, 150, True)
            self.assertEqual([q["source_id"] for q in d["items"]], ["123"])
            self.assertAlmostEqual(d["items"][0]["heading"], 10.5)
            r = P.photo_import("WETestPhotos", "123", [1, 2], agree=True)
            self.assertEqual((r["author"], r["license"], r["date"], r["source"]), ("someone", "CC BY-SA 4.0", "2023-11-14", "mapillary"))
            with self.assertRaises(ValueError):
                P.photo_edit("WETestPhotos", r["id"], author="me")
            with self.assertRaises(ValueError):
                P.photo_import("WETestPhotos", "../me", agree=True)
        self.assertNotIn("secret", "".join(asked) + (self.root / "photos/WETestPhotos/photos.json").read_text(encoding="utf-8"))
        with mock.patch.dict("os.environ", {P.KEY: ""}), self.assertRaises(ValueError):
            P.search(50, 30, 150, True)

    def test_closed_pictures(self):
        shut = {k: v for k, v in SHOT.items() if k != "thumb_1024_url"} | {"computed_compass_angle": None}
        with mock.patch.object(P, "_net", lambda url, limit: json.dumps({"data": [shut]} if "/images?" in url else shut).encode()):
            d = P.search(50.4, 30.5005, 150, True)
            self.assertEqual((d["items"], d["closed"]), ([], 1))
            with self.assertRaisesRegex(ValueError, "закритий"):
                P.photo_import("WETestPhotos", "123", agree=True)

    def test_only_mapillary_addresses(self):
        for u in ("https://graph.mapillary.com/1?fields=id", SHOT["thumb_1024_url"], "https://scontent.fiev25-1.fna.fbcdn.net/m1/v/p.jpg?x=1",
                  "https://scontent.xx.fbcdn.net/m1/p.jpg"):
            P._host(u)
        for u in ("http://graph.mapillary.com/1", "https://graph.mapillary.com.evil.com/", "https://fbcdn.net/", "https://a.xx.fbcdn.net/", "https://scontent.fna.fbcdn.net.evil.com/", "https://scontent.evil.com/", "https://x@graph.mapillary.com/",
                  "https://graph.mapillary.com:444/", "https://127.0.0.1/", "https://graph.mapillary.com/?access_token=1", "file:///c:/x"):
            with self.subTest(u=u), self.assertRaises(ValueError):
                P._host(u)

    def test_key_only_to_the_api(self):
        seen = []

        class Opener:
            def open(self, req, timeout):
                seen.append((req.host, req.get_header("Authorization")))
                raise OSError(KEY)
        with mock.patch.object(P.urllib.request, "build_opener", lambda *a: Opener()), \
                mock.patch.object(P.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("8.8.8.8", 443))]):
            for u in ("https://graph.mapillary.com/1", SHOT["thumb_1024_url"]):
                with self.assertRaises(ValueError) as e:
                    P._net(u, 10)
                self.assertNotIn("secret", str(e.exception))
        self.assertEqual([a for _, a in seen], ["OAuth " + KEY, None])
        with mock.patch.object(P.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("192.168.0.1", 443))]), self.assertRaises(ValueError):
            P._net("https://graph.mapillary.com/1", 10)


if __name__ == "__main__":
    unittest.main()
