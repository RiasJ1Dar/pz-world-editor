"""Photos to look at while drawing: the person's own ones and street pictures of Mapillary.

They are kept beside the projects (temp/worlded-photos/<mod>), never in the mod: nothing that is built, installed or exported holds
them, and undo does not touch them. A photo belongs to a place of the map (at), to a drawn building (plan), or to the whole project.
Own photos are made smaller and lose their hidden data (camera, place); the date, direction and place are first read out for the card.

Mapillary is asked only when the person said yes (agree=True), and gets the coordinates of a square around the place, nothing else.
It needs a free key in the environment (PZWE_MAPILLARY_TOKEN); the key is sent in a header to graph.mapillary.com alone.
Other street views are only opened in the browser."""
from __future__ import annotations

import base64
import binascii
import io
import ipaddress
import json
import math
import os
import re
import socket
import threading
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageOps

from . import placement
from .config import ZOMBOID_ROOT, swap

PHOTOS = ZOMBOID_ROOT / "temp" / "worlded-photos"
KEY = "PZWE_MAPILLARY_TOKEN"
PER_PROJECT, NOTES_MAX = 200, 20
SIDE, FILE_MAX, PIXELS_MAX = 2560, 24 << 20, 120_000_000
FEATURES = ("floors", "wall_material", "roof", "doors", "fences", "landscaping")
SEEN = ("visible", "partial", "hidden", "unknown")
FIELDS = "id,geometry,computed_geometry,captured_at,compass_angle,computed_compass_angle,creator,thumb_1024_url"
BY_SA = ("CC BY-SA 4.0", "https://creativecommons.org/licenses/by-sa/4.0/")
_lock = threading.RLock()
_shown: set[tuple[str, str]] = set()  # what a model has really been given to look at


# ---------------------------------------------------------------- the store

def _dir(mod_id: str) -> Path:
    if not re.fullmatch(r"[\w\-. ]{1,80}", mod_id or "") or set(mod_id) <= {".", " "}:
        raise ValueError("Спершу створіть або відкрийте свій мод")
    if not (placement.MODS_DIR / mod_id / placement.PROJECT_FILE).exists():
        raise ValueError("Спершу створіть або відкрийте свій мод")
    return PHOTOS / mod_id


def _load(mod_id: str) -> list[dict]:
    try:
        return json.loads((_dir(mod_id) / "photos.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


def _save(mod_id: str, rows: list[dict]) -> None:
    d = _dir(mod_id)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / "photos.tmp"
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    swap(tmp, d / "photos.json")


def _get(rows: list[dict], id: str) -> dict:  # noqa: A002
    for r in rows:
        if r["id"] == id:
            return r
    raise ValueError("Такої фотографії вже немає")


def photos(mod_id: str) -> dict:
    """The photos of a project, new ones first; mapillary: is there a key for it."""
    return {"items": _load(mod_id)[::-1], "mapillary": bool(os.environ.get(KEY, "").strip()), "key": KEY}


def image(mod_id: str, id: str) -> Path:  # noqa: A002
    f = _dir(mod_id) / _get(_load(mod_id), id)["file"]
    if not f.exists():
        raise ValueError("Файлу цієї фотографії вже немає")
    return f


# ---------------------------------------------------------------- what a photo says about itself

def _text(v, name: str, most: int) -> str:
    v = " ".join(str(v or "").split())
    if len(v) > most:
        raise ValueError(f"{name}: щонайбільше {most} знаків")
    return v


def _number(v, name: str, lo: float, hi: float) -> float | None:
    if v is None or v == "":
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        v = math.nan
    if not lo <= v <= hi:
        raise ValueError(f"{name}: число від {lo:g} до {hi:g}")
    return v


def _facts(f: dict) -> dict:
    """What the person may write about a photo; what is not known stays empty."""
    out = {"author": _text(f.get("author"), "Автор", 200), "license": _text(f.get("license"), "Дозвіл", 200), "note": _text(f.get("note"), "Нотатка", 1000)}
    day = str(f.get("date") or "").strip()[:10]
    if day:
        try:
            when = datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Дата: рік-місяць-день") from None
        if when > datetime.now() + timedelta(days=1):
            raise ValueError("Дата знімка ще не настала")
    out["date"] = day
    h = _number(f.get("heading"), "Напрям", 0, 360)
    out["heading"] = None if h is None else h % 360
    out["lat"], out["lon"] = _number(f.get("lat"), "Широта", -90, 90), _number(f.get("lon"), "Довгота", -180, 180)
    if (out["lat"] is None) != (out["lon"] is None):
        raise ValueError("Вкажіть широту й довготу разом або залиште обидві порожніми")
    return out


def _tie(mod_id: str, at, plan) -> dict:
    """The place or the drawn building a photo belongs to."""
    if plan and plan not in {q["id"] for q in placement.open_project(mod_id).get("plans") or []}:
        raise ValueError("Такого будинку в проєкті немає")
    if at is not None:
        if not isinstance(at, (list, tuple)) or len(at) != 2 or not all(isinstance(v, int) and not isinstance(v, bool) and abs(v) < 1 << 20 for v in at):
            raise ValueError("Місце фотографії: два цілі числа x, y")
        at = list(at)
    return {"at": at, "plan": plan or None}


def _hidden(im: Image.Image) -> dict:
    """Date, direction and place a phone or a camera wrote into the picture."""
    out: dict = {}
    try:
        e = im.getexif()
        day = str(e.get_ifd(0x8769).get(0x9003) or e.get(0x0132) or "")
        if m := re.match(r"(\d{4})[:-](\d\d)[:-](\d\d)", day):
            out["date"] = "-".join(m.groups())
        g = e.get_ifd(0x8825)
        for k, ref, val, minus in (("lat", 1, 2, "S"), ("lon", 3, 4, "W")):
            if g.get(val):
                a, b, c = (float(v) for v in g[val])
                out[k] = round((a + b / 60 + c / 3600) * (-1 if str(g.get(ref)).upper().startswith(minus) else 1), 7)
        if g.get(17) is not None:
            out["heading"] = round(float(g[17]) % 360, 1)
        _facts(out)
    except Exception:  # a broken note of the camera is not a reason to refuse the picture
        return {}
    return out if ("lat" in out) == ("lon" in out) else {k: v for k, v in out.items() if k not in ("lat", "lon")}


def _picture(raw: bytes) -> tuple[bytes, str, int, int, dict]:
    if not 24 <= len(raw) <= FILE_MAX:
        raise ValueError(f"Фотографія: щонайбільше {FILE_MAX >> 20} МБ")
    try:
        im = Image.open(io.BytesIO(raw), formats=("PNG", "JPEG", "WEBP"))
        if im.width * im.height > PIXELS_MAX:
            raise ValueError("Фотографія завелика: зменште її")
        im.load()
    except (OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("Це не фотографія: потрібен цілий файл PNG, JPEG або WebP") from None
    told, flat = _hidden(im), im.format == "PNG" or "A" in im.getbands() or "transparency" in im.info
    im = ImageOps.exif_transpose(im)
    im.thumbnail((SIDE, SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    clean = Image.new("RGBA" if flat else "RGB", im.size)
    clean.paste(im.convert(clean.mode))
    clean.save(buf, "PNG") if flat else clean.save(buf, "JPEG", quality=88)
    return buf.getvalue(), "png" if flat else "jpg", clean.width, clean.height, told


def _keep(mod_id: str, raw: bytes, about: dict, tie: dict) -> dict:
    data, kind, w, h, told = _picture(raw)
    if about["source"] == "own":
        about |= {k: v for k, v in told.items() if about.get(k) in (None, "")}
    with _lock:
        rows = _load(mod_id)
        if len(rows) >= PER_PROJECT:
            raise ValueError(f"У проєкті вже {PER_PROJECT} фотографій: приберіть зайві")
        r = {"id": uuid.uuid4().hex, **about, **tie, "w": w, "h": h, "added": datetime.now(timezone.utc).isoformat(timespec="seconds"), "notes": []}
        r["file"] = f"{r['id']}.{kind}"
        d = _dir(mod_id)
        d.mkdir(parents=True, exist_ok=True)
        (d / r["file"]).write_bytes(data)
        try:
            _save(mod_id, rows + [r])
        except OSError:
            (d / r["file"]).unlink(missing_ok=True)
            raise
    return r


def photo_add(mod_id: str, data: str = "", path: str = "", at: list[int] | None = None, plan: str | None = None, **about) -> dict:
    """Keep an own photo (data: base64, or path: a file of this computer); about: author, license, note, date, heading, lat, lon."""
    _dir(mod_id)
    if extra := set(about) - {"author", "license", "note", "date", "heading", "lat", "lon"}:
        raise ValueError(f"Зайві поля: {', '.join(sorted(extra))}")
    if path:
        f = Path(path)
        if not f.is_file():
            raise ValueError(f"Файлу немає: {path}")
        if f.stat().st_size > FILE_MAX:
            raise ValueError(f"Фотографія: щонайбільше {FILE_MAX >> 20} МБ")
        raw = f.read_bytes()
    else:
        try:
            raw = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            raise ValueError("Це не фотографія: потрібен цілий файл PNG, JPEG або WebP") from None
    return _keep(mod_id, raw, {"source": "own", "page": "", "license_url": "", **_facts(about)}, _tie(mod_id, at, plan))


def photo_edit(mod_id: str, id: str, tie: dict | None = None, **about) -> dict:  # noqa: A002
    """Change what is written about a photo, or tie it to another place: tie {at, plan}."""
    with _lock:
        rows = _load(mod_id)
        r = _get(rows, id)
        if tie is not None:
            r |= _tie(mod_id, tie.get("at"), tie.get("plan"))
        if about:
            if extra := set(about) - {"author", "license", "note", "date", "heading", "lat", "lon"}:
                raise ValueError(f"Зайві поля: {', '.join(sorted(extra))}")
            if r["source"] != "own" and set(about) - {"note"}:
                raise ValueError("Автора, дату й місце знімка Mapillary змінити не можна")
            r |= _facts({**r, **about})
        _save(mod_id, rows)
    return r


def photo_remove(mod_id: str, id: str) -> dict:  # noqa: A002
    """Delete a photo of the project for good (the copy of the editor; the person's own file stays)."""
    with _lock:
        rows = _load(mod_id)
        r = _get(rows, id)
        _save(mod_id, [q for q in rows if q is not r])
        (_dir(mod_id) / r["file"]).unlink(missing_ok=True)
    return photos(mod_id)


# ---------------------------------------------------------------- what can be seen on it

def shown(mod_id: str, id: str) -> dict:  # noqa: A002
    """The photo is being given to a model to look at: only then it may write down what it saw."""
    r = _get(_load(mod_id), id)
    _shown.add((mod_id, id))
    return r


def photo_note(mod_id: str, id: str, seen: dict) -> dict:  # noqa: A002
    """Write down what is seen on a photo: {floors, wall_material, roof, doors, fences, landscaping: {value, confidence 0…1,
    visibility: visible|partial|hidden|unknown, uncertainty}, hidden_facades: […], uncertainty}. Nothing in the project changes."""
    if (mod_id, id) not in _shown:
        raise ValueError("Спершу подивіться на саму фотографію (editor_photo_view)")
    if extra := set(seen) - {*FEATURES, "hidden_facades", "uncertainty"}:
        raise ValueError(f"Зайві поля: {', '.join(sorted(extra))}")
    out: dict = {}
    for k in FEATURES:
        q = seen.get(k, {})
        if not isinstance(q, dict) or set(q) - {"value", "confidence", "visibility", "uncertainty"}:
            raise ValueError(f"{k}: потрібні value, confidence, visibility, uncertainty")
        see, value, sure = q.get("visibility", "unknown"), _text(q.get("value"), k, 1000) or None, _number(q.get("confidence"), "confidence", 0, 1)
        if see not in SEEN:
            raise ValueError(f"visibility: {', '.join(SEEN)}")
        if see in ("hidden", "unknown") and (value or sure is not None):
            raise ValueError(f"{k}: про те, чого не видно, value і confidence не пишуть")
        if sure is not None and value is None:
            raise ValueError(f"{k}: confidence без value не має змісту")
        out[k] = {"value": value, "confidence": sure, "visibility": see, "uncertainty": _text(q.get("uncertainty"), k, 1000) or None}
    walls = seen.get("hidden_facades") or []
    if not isinstance(walls, list) or len(walls) > 8:
        raise ValueError("hidden_facades: щонайбільше 8 назв")
    out["hidden_facades"] = [s for s in (_text(v, "hidden_facades", 100) for v in walls) if s]
    out["uncertainty"] = _text(seen.get("uncertainty"), "uncertainty", 2000) or None
    out |= {"interiors": "unobserved", "written": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with _lock:
        rows = _load(mod_id)
        r = _get(rows, id)
        r["notes"] = (r["notes"] + [out])[-NOTES_MAX:]
        _save(mod_id, rows)
    return r


# ---------------------------------------------------------------- the place on the Earth

def links(lat: float, lon: float) -> dict:
    """Street views and maps to open in the browser; nothing is taken from them."""
    lat, lon = _number(lat, "Широта", -90, 90), _number(lon, "Довгота", -180, 180)
    a, b = f"{lat:.6f}".rstrip("0").rstrip("."), f"{lon:.6f}".rstrip("0").rstrip(".")
    both = urllib.parse.quote(f"{a},{b}", safe="")
    return {"google": f"https://www.google.com/maps/search/?api=1&query={both}",
            "street": f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={both}",
            "mapillary": f"https://www.mapillary.com/app/?lat={a}&lng={b}&z=18",
            "osm": f"https://www.openstreetmap.org/?mlat={a}&mlon={b}#map=19/{a}/{b}"}


def where(mod_id: str, x: int, y: int) -> dict:
    """What place of the Earth a square of the project's map is: {lat, lon, links}, or {} when the map is not of a real place."""
    _dir(mod_id)
    m = placement.open_project(mod_id).get("new_map") or {}
    r = m.get("real")
    if not r:
        return {}
    from .realmap import Frame
    i, j = x + .5 - m["cells"][0] * 256, y + .5 - m["cells"][1] * 256
    if not (0 <= i < m["size"] and 0 <= j < m["size"]):
        return {}
    lon, lat = Frame(r["lat"], r["lon"], m["size"], r["scale"], r["turn"] or 0).back(i, j)
    return {"lat": round(lat, 6), "lon": round(lon, 6), "links": links(lat, lon)}


# ---------------------------------------------------------------- Mapillary

class _Straight(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _host(url: str) -> str:
    """The host of an address the editor may read: Mapillary itself or the store of its pictures."""
    u = urllib.parse.urlsplit(url)
    host = u.hostname or ""
    ok = host == "graph.mapillary.com" or re.fullmatch(r"scontent[a-z0-9-]{0,54}(\.[a-z0-9-]{1,40}){1,3}\.fbcdn\.net", host)  # scontent-waw1-1.xx, scontent.fiev25-1.fna
    if not ok or u.scheme != "https" or u.port not in (None, 443) or u.username or u.password or u.fragment or len(url) > 8192 \
            or "access_token" in urllib.parse.parse_qs(u.query):
        raise ValueError("Mapillary дав непідтримувану адресу")
    return host


def _net(url: str, limit: int) -> bytes:
    host = _host(url)
    head = {"User-Agent": "PZWorldEditor/1.0 (map editor for a game; manual use)"}
    if host == "graph.mapillary.com":
        head["Authorization"] = "OAuth " + _key()
    try:
        if not all(ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)):
            raise ValueError("Mapillary дав непідтримувану адресу")
        opener = urllib.request.build_opener(_Straight, urllib.request.ProxyHandler({}))
        with opener.open(urllib.request.Request(url, headers=head), timeout=30) as r:
            raw = r.read(limit + 1)
    except OSError:  # neither the address nor the answer is told: they may hold the key
        raise ValueError("Mapillary не відповів: перевірте інтернет і ключ") from None
    if len(raw) > limit:
        raise ValueError("Mapillary не відповів: перевірте інтернет і ключ")
    return raw


def _key() -> str:
    k = os.environ.get(KEY, "").strip()
    if not k:
        raise ValueError(f"Для пошуку в Mapillary потрібен ключ у змінній {KEY}. Свої фото працюють без нього.")
    if len(k) > 4096 or not re.fullmatch(r"[!-~]+", k):
        raise ValueError(f"Ключ Mapillary у змінній {KEY} записано з помилкою")
    return k


def _graph(path: str) -> dict:
    try:
        d = json.loads(_net("https://graph.mapillary.com/" + path, 1 << 20))
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
        d = None
    if not isinstance(d, dict) or "error" in d:
        raise ValueError("Mapillary не відповів: перевірте інтернет і ключ")
    return d


def _shot(q: dict) -> dict:
    """One picture of Mapillary as the editor writes it down."""
    try:
        lon, lat = (float(v) for v in (q.get("computed_geometry") or q["geometry"])["coordinates"][:2])
        turn = q.get("computed_compass_angle")
        turn = q.get("compass_angle") if turn is None else turn
        when = q.get("captured_at")
        day = datetime.fromtimestamp(when / 1000, timezone.utc).strftime("%Y-%m-%d") if isinstance(when, (int, float)) else str(when or "")[:10]
        id, who = str(q["id"]), str(q["creator"]["username"])  # noqa: A001
        if not re.fullmatch(r"\d{1,32}", id) or not who.strip() or "://" in who:
            raise ValueError
        f = _facts({"author": who, "date": day, "heading": None if turn is None else float(turn) % 360, "lat": lat, "lon": lon, "license": BY_SA[0]})
    except (KeyError, TypeError, ValueError, IndexError, OverflowError, OSError):
        raise ValueError("Mapillary прислав незрозумілі дані про знімок") from None
    return {"source": "mapillary", "source_id": id, "page": f"https://www.mapillary.com/app/?pKey={id}", "license_url": BY_SA[1], **f}


def _metres(a: float, b: float, c: float, d: float) -> float:
    p, q = math.radians(a), math.radians(c)
    h = math.sin((q - p) / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(math.radians(d - b) / 2) ** 2
    return 2 * 6371008.8 * math.asin(min(1, math.sqrt(h)))


def _agreed(agree: bool) -> None:
    if not agree:
        raise ValueError("Без вашої згоди редактор не звертається до Mapillary")


def search(lat: float, lon: float, radius: int = 150, agree: bool = False) -> dict:
    """Street pictures within radius metres (10…1000), the nearest first: {items, complete}."""
    lat, lon = _number(lat, "Широта", -90, 90), _number(lon, "Довгота", -180, 180)
    if lat is None or lon is None:
        raise ValueError("Вкажіть широту й довготу разом або залиште обидві порожніми")
    radius = _number(radius, "Відстань у метрах", 10, 1000) or 150
    _agreed(agree)
    _key()
    a = radius / 111000
    b = min(180, a / max(.001, math.cos(math.radians(lat))))
    south, north, w, e = max(-90, lat - a), min(90, lat + a), lon - b, lon + b
    spans = [(w, 180), (-180, e - 360)] if e > 180 else [(w + 360, 180), (-180, e)] if w < -180 else [(w, e)]
    found, complete, closed = {}, True, set()
    for w, e in spans:
        d = _graph("images?" + urllib.parse.urlencode({"fields": FIELDS, "limit": 50, "bbox": f"{w:.7f},{south:.7f},{e:.7f},{north:.7f}"}))
        rows = d.get("data")
        if not isinstance(rows, list) or len(rows) > 50:
            raise ValueError("Mapillary прислав незрозумілі дані про знімок")
        complete &= not (d.get("paging") or {}).get("next") and len(rows) < 50
        for q in rows:
            s = _shot(q)
            s["metres"] = round(_metres(lat, lon, s["lat"], s["lon"]))
            if s["metres"] > radius:
                continue
            if not q.get("thumb_1024_url"):  # it is on the list, but Mapillary shows it to nobody (most of Ukraine now)
                closed.add(s["source_id"])
            else:
                found[s["source_id"]] = s
    return {"items": sorted(found.values(), key=lambda s: s["metres"]), "complete": complete, "closed": len(closed)}


def photo_import(mod_id: str, source_id: str, at: list[int] | None = None, plan: str | None = None, agree: bool = False) -> dict:
    """Keep a street picture found by search() in the project, with its author and licence."""
    _dir(mod_id)
    if not re.fullmatch(r"\d{1,32}", str(source_id)):
        raise ValueError("Виберіть знімок зі знайдених")
    _agreed(agree)
    tie = _tie(mod_id, at, plan)
    q = _graph(f"{source_id}?" + urllib.parse.urlencode({"fields": FIELDS}))
    about, url = _shot(q), q.get("thumb_1024_url")
    if not url:
        raise ValueError("Цей знімок закритий: Mapillary не дає самої картинки. Виберіть інший")
    if about["source_id"] != str(source_id) or not isinstance(url, str) or _host(url) == "graph.mapillary.com" or _key() in urllib.parse.unquote(url):
        raise ValueError("Mapillary прислав незрозумілі дані про знімок")
    return _keep(mod_id, _net(url, 8 << 20), about, tie)
