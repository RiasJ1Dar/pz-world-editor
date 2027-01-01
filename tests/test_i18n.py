"""The window's two languages: the same keys and placeholders in uk.json and en.json, English for server messages."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pzwe import i18n_en  # noqa: E402
from pzwe.houses_en import title_en  # noqa: E402


def texts(lang):
    return json.loads((ROOT / "app" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))["worldEditor"]


class Files(unittest.TestCase):
    def test_same_keys_and_placeholders(self):
        uk, en = texts("uk"), texts("en")
        self.assertEqual(set(uk), set(en))
        for k in uk:
            self.assertEqual(sorted(set(re.findall(r"\{\d+\}", uk[k]))), sorted(set(re.findall(r"\{\d+\}", en[k]))), k)

    def test_english_has_no_cyrillic(self):
        bad = {k: v for k, v in texts("en").items() if i18n_en.CYR.search(v) and not k.startswith("lang.")}  # language names stay in their own language
        self.assertEqual(bad, {})

    def test_js_keys_exist(self):
        js = "".join((ROOT / "app" / f).read_text(encoding="utf-8") for f in ("app.js", "build.js", "lines.js", "map.js", "district.js", "truth.js", "place.js", "models.js", "photos.js", "guide.js", "tip.js"))
        html = (ROOT / "app" / "index.html").read_text(encoding="utf-8")
        used = set(re.findall(r"\bt\('([\w.]+)'", js)) | set(re.findall(r'data-i18n(?:-\w+)?="([\w.]+)"', html))
        have = set(texts("en"))
        used = {k for k in used if not (k.endswith((".", "_")) and any(h.startswith(k) for h in have))}  # t('job.' + stage)
        self.assertEqual(used - have, set())

    def test_every_hint_has_its_words(self):
        """The balloon hints: a heading and a text in both languages, and nothing left over."""
        table = re.search(r"const TIPS = \{(.*?)\n\};", (ROOT / "app" / "tip.js").read_text(encoding="utf-8"), re.S)[1]
        want = {q for k in re.findall(r"(\w+): '", table) for q in (f"tip.{k}", f"tip.{k}Text")}
        for lang in ("uk", "en"):
            self.assertEqual({k for k in texts(lang) if k.startswith("tip.")}, want, lang)

    def test_label_belongs_to_its_field(self):
        """An <output> inside a <label> takes the label away from the slider after it."""
        texts = [p.read_text(encoding="utf-8") for p in (*(ROOT / "app").glob("*.js"), *(ROOT / "app" / "i18n").glob("*.json"))]
        for s in texts:
            for label in re.findall(r"<label.*?</label>", s, re.S):
                self.assertNotIn("<output", label)


class Messages(unittest.TestCase):
    def test_templates(self):
        tr = i18n_en.tr
        self.assertEqual(tr("Сюди не можна: Вода на вході (5,6). На вході (5,6) стоїть: wall."),
                         "Not possible here: Water at the entrance (5,6). At the entrance (5,6) there is: wall.")
        self.assertEqual(tr("У грі: «Моди» → увімкніть «MyMod» і «Bunker Lift»."),
                         "In the game: “Mods” → enable “MyMod” and “Bunker Lift”.")
        self.assertEqual(tr("5575, 9363 (найближче місто — Фаллас-Лейк); 100, 200 (найближче місто — Малдро)"),
                         "5575, 9363 (nearest town: Fallas Lake); 100, 200 (nearest town: Muldraugh)")
        self.assertIn("food, water", tr("Що ще є в моді: Схованка на 1,2: їжа, вода; Пікап на 3,4 (ключ у бардачку, повний бак)."))

    def test_no_tiles(self):
        from unittest import mock

        from pzwe import render
        with mock.patch.object(render, "shared_tiles_dir", return_value=None), self.assertRaises(FileNotFoundError) as e:
            render.Tiles()
        self.assertIn("Підготувати", str(e.exception))
        self.assertIn("Prepare", i18n_en.tr(str(e.exception)))

    def test_no_tiles_is_said_before_the_work(self):
        import tempfile
        from unittest import mock

        from pzwe import editor_api, jobs, placement, render
        with tempfile.TemporaryDirectory() as empty, mock.patch.object(placement, "open_project"), mock.patch.object(jobs, "start") as start:
            for there in (None, empty):
                with mock.patch.object(render, "shared_tiles_dir", return_value=there):
                    for what in ("new", "continue", "again", "view"):
                        with self.assertRaises(FileNotFoundError):
                            editor_api.place_start(what, "x")
                    start.assert_not_called()
                    editor_api.place_start("preview")
                    start.assert_called_once()
                    start.reset_mock()

    def test_ids_and_unknown_text_stay(self):
        r = i18n_en.translate({"error": "Тут немає будинку", "group": "Інше", "name": "Малдро", "x_en": "keep",
                               "problems": ["Тут вода.", "щось нове"]})
        self.assertEqual(r, {"error": "There is no house here", "group": "Інше", "name": "Малдро", "x_en": "keep",
                             "problems": ["Water here.", "щось нове"]})
        self.assertIn("щось нове", i18n_en.missing())

    def test_house_title(self):
        d = {"kind": "Будинок", "rooms": {"bedroom": 2, "kitchen": 1, "bathroom": 1}, "type": "home", "floors": 2,
             "area": 100, "w": 10, "h": 10, "basement": True, "variant": 3}
        self.assertEqual(title_en(d, 1), "House · 2 floors · small · square · 2 bedrooms · 4 rooms · "
                                         "with a garage for 1 car · with a basement · type 3")


if __name__ == "__main__":
    unittest.main()
