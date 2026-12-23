"""3D models of the installed game and of the mods on this computer: a list to choose from, their points for the viewer in
the window and pictures of them as the game would show them on the map.

The files are read by the game's own library (jvm.py, data/java/WorldEdMesh.java), so FBX, X and GLB come out exactly as
in the game. Nothing of the game is copied into a project: a mod only names the model.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import struct
from functools import lru_cache
from pathlib import Path

from PIL import Image

from . import jvm
from .config import GAME_DIR, RUNS_DIR

CACHE = RUNS_DIR.parent / "worlded-models"
KINDS = (".fbx", ".glb", ".x")  # the order the game looks for them in
PAGE = 60
PX = 64 * math.sqrt(2)   # pixels of a unit (a square's side) in the game's large tiles
FLOOR = 2.44949          # units of a floor's height
DROP = 0.0               # units the game's camera shifts a model by
_NOT_THINGS = re.compile(r"vehicle|animal", re.I)  # shaders whose models are drawn in another way
_TOKEN = re.compile(r"[{}]|[^{},]+|,")
_NOTE = re.compile(r"/\*.*?\*/", re.S)


# ------------------------------------------------------------------ scripts

def blocks(text: str) -> list:
    """The game's script text as [kind, name, {key: value}, [blocks inside]]."""
    top: list = ["", "", {}, []]
    stack, word = [top], ""

    def value():
        k, eq, v = word.partition("=")
        if eq:
            stack[-1][2].setdefault(k.strip().lower(), v.strip())
    for m in _TOKEN.finditer(_NOTE.sub("", text)):
        t = m[0]
        if t == "{":
            kind, _, name = word.strip().partition(" ")
            b = [kind.strip().lower(), name.strip(), {}, []]
            stack[-1][3].append(b)
            stack.append(b)
            word = ""
        elif t == "}":
            value()
            word = ""
            if len(stack) > 1:
                stack.pop()
        elif t == ",":
            value()
            word = ""
        else:
            word += t
    return top[3]


def _number(s: str | None, default: float = 1.0) -> float:
    try:
        return float(s)
    except (TypeError, ValueError):
        return default


def _roots(mod: str) -> list[Path]:
    """The media folders of a source, the one that wins first."""
    if not mod:
        return [GAME_DIR / "media"]
    from . import objects
    root = objects.mods_here().get(mod)
    if root is None:
        raise ValueError(f"Мода «{mod}» немає на цьому комп'ютері")
    return [f / "media" for f in (*sorted(root.glob("42*"), key=lambda q: q.name, reverse=True), root / "common") if (f / "media").is_dir()]


def _names(roots: list[Path]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {"uk": {}, "en": {}}
    for lang, code in (("uk", "UA"), ("en", "EN")):
        for r in reversed(roots):
            f = r / "lua" / "shared" / "Translate" / code / "ItemName.json"
            try:
                out[lang].update(json.loads(f.read_text(encoding="utf-8-sig")))
            except (OSError, ValueError):
                continue
    return out


@lru_cache(maxsize=16)
def _files(mod: str) -> tuple[dict[str, Path], dict[str, Path]]:
    """Meshes and textures of a source by their lower-case names without the ending."""
    mesh: dict[str, Path] = {}
    tex: dict[str, Path] = {}
    for r in _roots(mod):
        found: dict[str, dict[str, Path]] = {k: {} for k in KINDS}
        base = r / "models_X"
        for f in base.rglob("*") if base.is_dir() else ():
            if f.suffix.lower() in found:
                found[f.suffix.lower()][f.relative_to(base).with_suffix("").as_posix().lower()] = f
        for k in KINDS:
            for n, f in found[k].items():
                mesh.setdefault(n, f)
        base = r / "textures"
        for f in base.rglob("*.png") if base.is_dir() else ():
            tex.setdefault(f.relative_to(base).with_suffix("").as_posix().lower(), f)
    return mesh, tex


def _find(which: int, mod: str, name: str) -> Path | None:
    n = re.sub(r"^x:", "", name.strip()).replace("\\", "/").lower()
    n = re.sub(r"^media/(models_x|textures)/", "", n)
    n = re.sub(r"\.(fbx|glb|x|png)$", "", n)
    return (_files(mod)[which].get(n) if mod else None) or _files("")[which].get(n)


@lru_cache(maxsize=16)
def registry(mod: str = "") -> dict[str, dict]:
    """All the still models of the game ("") or of a mod: {id: {id, mesh, part, texture, scale, …}}; error: why not usable."""
    roots, out, items, seen = _roots(mod), {}, {}, set()
    for r in roots:
        base = r / "scripts"
        for f in sorted(base.rglob("*.txt")) if base.is_dir() else ():
            rel = f.relative_to(base).as_posix().lower()
            if rel in seen or rel.startswith(("generated/vehicles", "vehicles")):
                continue
            seen.add(rel)
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "model" not in text.lower():
                continue
            for kind, module, _, inside in blocks(text):
                if kind != "module":
                    continue
                for what, name, v, parts in inside:
                    if what == "item" and v.get("worldstaticmodel"):
                        m = v["worldstaticmodel"]
                        items.setdefault(m if "." in m else f"{module}.{m}", []).append((f"{module}.{name}", v.get("displayname")))
                    if what != "model" or v.get("static", "").lower() == "false" or _NOT_THINGS.search(v.get("shader", "")) \
                            or not v.get("mesh") or v["mesh"].lower().startswith("skinned/"):
                        continue
                    mesh, _, part = v["mesh"].partition("|")
                    q = {"id": f"{module}.{name}", "mod": mod or None, "mesh": mesh.strip(), "part": part.strip(),
                         "texture": v.get("texture") or mesh.strip(), "scale": _number(v.get("scale")), "flags": v.get("postprocess", "")}
                    if v.get("undocorescale", "").lower() == "true":
                        q["scale"] *= 2 / 3
                    world = next((p[2] for p in parts if p[0] == "attachment" and p[1] == "world"), None)
                    if world:
                        q["world"] = world
                    out[q["id"]] = q
    names = _names(roots)
    for i, q in out.items():
        own = items.get(i) or []
        if own:
            q["item"] = own[0][0]
        plain = re.sub(r"(?<=[a-z])(?=[A-Z0-9])|_", " ", i.partition(".")[2]).strip()
        q["en"] = names["en"].get(own[0][0]) or own[0][1] or plain if own else plain
        q["uk"] = names["uk"].get(own[0][0]) or q["en"] if own else plain
        if _find(0, mod, q["mesh"]) is None:
            q["error"] = "немає файлу моделі"
        elif _find(1, mod, q["texture"]) is None:
            q["error"] = "немає текстури"
    return out


def get(model: str, mod: str | None = None) -> dict:
    q = registry(mod or "").get(model)
    if q is None:
        raise ValueError(f"Немає такої моделі: {model}")
    return q


@lru_cache(maxsize=1)
def sources() -> list[dict]:
    """The mods on this computer that bring models of their own."""
    from . import objects
    return sorted(({"id": m, "name": r.name} for m, r in objects.mods_here().items()
                   if any((v / "media" / "models_X").is_dir() for v in (*r.glob("42*"), r / "common"))), key=lambda q: q["name"].lower())


def catalog(search: str = "", source: str = "", offset: int = 0, limit: int = PAGE) -> dict:
    """A page of the models of the game or of one mod; search: words of the name or the id, all of them."""
    words = search.lower().split()
    hit = [q for q in registry(source).values() if all(w in f"{q['id']} {q['uk']} {q['en']}".lower() for w in words)]
    hit.sort(key=lambda q: ("error" in q, "item" not in q, q["uk"].lower(), q["id"]))
    limit, offset = max(1, min(120, limit)), max(0, offset)
    keep = ("id", "mod", "uk", "en", "item", "scale", "error")
    return {"total": len(hit), "offset": offset, "source": source, "sources": sources(),
            "items": [{k: q[k] for k in keep if q.get(k) is not None} for q in hit[offset:offset + limit]]}


# ------------------------------------------------------------------ points

def _line(q: dict) -> tuple[str, str]:
    f = _find(0, q["mod"] or "", q["mesh"])
    if f is None:
        raise ValueError(f"Модель {q['id']}: немає файлу {q['mesh']}")
    st = f.stat()
    line = f"{f}\t{q['part']}\t{q['flags']}"
    return line, hashlib.sha1(f"1\t{line}\t{st.st_size}\t{st.st_mtime_ns}".encode()).hexdigest()


def _read(qs: list[dict]) -> None:
    """Brings the points of these models into the cache, all in one go."""
    lines = {}
    for q in qs:
        try:
            line, key = _line(q)
        except ValueError:
            continue
        if not (CACHE / f"{key}.mesh").is_file():
            lines[key] = line
    if not lines:
        return
    CACHE.mkdir(parents=True, exist_ok=True)
    d, at = jvm.run("WorldEdMesh", "jassimp64.dll", "\n".join(lines.values()).encode("utf-8"), 60, 512), 0
    for key in lines:
        n, = struct.unpack_from("<i", d, at)
        size = 4 if n < 0 else 8 + n * 20 + struct.unpack_from("<i", d, at + 4)[0] * 12
        (CACHE / f"{key}.mesh").write_bytes(d[at:at + size] if n >= 0 else b"")
        at += size


def mesh(model: str, mod: str | None = None) -> bytes:
    """Points and triangles, little endian: int points, int triangles, points x (x, y, z, u, v floats), triangles x 3 ints."""
    q = get(model, mod)
    _read([q])
    d = (CACHE / f"{_line(q)[1]}.mesh").read_bytes()
    if not d:
        raise ValueError(f"Гра не може прочитати модель {model}")
    return d


def texture(model: str, mod: str | None = None) -> bytes:
    """The texture as a PNG not larger than 1024."""
    q = get(model, mod)
    f = _find(1, q["mod"] or "", q["texture"])
    if f is None:
        raise ValueError(f"Модель {model}: немає текстури {q['texture']}")
    with Image.open(f) as im:
        im = im.convert("RGBA")
    im.thumbnail((1024, 1024))
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


# ------------------------------------------------------------------ how the game shows it

def _mul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def _turn(axis: int, degrees: float):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return [[[1, 0, 0], [0, c, -s], [0, s, c]], [[c, 0, s], [0, 1, 0], [-s, 0, c]], [[c, -s, 0], [s, c, 0], [0, 0, 1]]][axis]


def matrix(rot=(0, 0, 0), scale: float = 1.0) -> list[list[float]]:
    """Points of a model -> units on the screen: x to the right, y down, depth away from the eye. The same steps as in the
    game: turned about x, y (the other way) and z, made larger 1.5 times, looked at from above by 30°, half a side on."""
    m = _mul(_mul(_turn(0, rot[0]), _turn(1, -rot[1])), _turn(2, rot[2]))
    m = [[1.5 * scale * v for v in m[0]], [1.5 * scale * v for v in m[1]], [-1.5 * scale * v for v in m[2]]]
    m = _mul(_mul(_turn(0, 30), _turn(1, 135)), m)
    return [m[0], [-v for v in m[1]], [-v for v in m[2]]]


def lying(q: dict) -> tuple[list[list[float]], list[float]] | None:
    """How the game lays a thing that can be taken: about the point "world" of its model. (turn, move) of points already in
    their size; None: nothing special."""
    at = q.get("world")
    if not at:
        return None
    three = lambda k: ([float(v) for v in re.findall(r"-?[\d.]+", at.get(k, ""))] + [0, 0, 0])[:3]  # noqa: E731
    k, r = _number(at.get("scale")) or 1, three("rotate")
    m = _mul(_mul(_turn(0, r[0]), _turn(1, r[1])), _turn(2, r[2]))
    back = [[m[j][i] / k for j in range(3)] for i in range(3)]
    o = three("offset")
    return back, [-sum(back[i][j] * o[j] for j in range(3)) for i in range(3)]


def shift(dx: float = 0, dy: float = 0, dz: float = 0) -> tuple[float, float]:
    """Units on the screen of a move by squares (dx, dy) and floors (dz)."""
    r = math.sqrt(.5)
    return (dx - dy) * r, (dx + dy) * r / 2 - (dz * FLOOR + DROP) * math.sqrt(.75)


def points(model: str, mod: str | None = None) -> list[tuple[float, float, float]]:
    d = mesh(model, mod)
    n, = struct.unpack_from("<i", d)
    return [struct.unpack_from("<3f", d, 8 + i * 20) for i in range(n)]


def size(model: str, mod: str | None = None) -> list[float]:
    """Its size on the map with no turn: squares along x, squares along y, floors up."""
    q, p = get(model, mod), points(model, mod)
    k = 1.5 * q["scale"]
    w = [max(c) - min(c) for c in zip(*p)] if p else [0, 0, 0]
    return [round(w[0] * k, 2), round(w[2] * k, 2), round(w[1] * k / FLOOR, 2)]


def _pictures(jobs: list[tuple[dict, tuple, float, int]]) -> list[dict]:
    """jobs: (model, turn, scale, box): box > 0 makes a picture of that size with the whole model in the middle, 0 one in
    the game's own size. -> [{file, ax, ay}]: ax, ay the point of the square's middle in the picture."""
    _read([j[0] for j in jobs])
    out, todo = [], {}
    for q, rot, scale, box, *more in jobs:
        item, up = [*more, False, 0][:2] if more else (False, 0)
        try:
            line, key = _line(q)
            tex = _find(1, q["mod"] or "", q["texture"])
            stamp = f"3\t{key}\t{tex}\t{tex.stat().st_mtime_ns if tex else 0}\t{rot}\t{scale}\t{box}\t{q['scale']}"
            lies = lying(q) if item else None
            if lies or not box:
                stamp += f"\t{lies}\t{up}"
            f = CACHE / f"{hashlib.sha1(stamp.encode()).hexdigest()}.png"
            info = f.with_suffix(".json")
            if info.is_file() and f.is_file():
                out.append(json.loads(info.read_text(encoding="utf-8")) | {"file": str(f)})
                continue
            m, move = matrix(rot, q["scale"] * scale), [0, 0, 0]
            if lies:
                one = matrix(rot)
                m = [[v * q["scale"] * scale for v in row] for row in _mul(one, lies[0])]
                move = [sum(one[i][k] * lies[1][k] for k in range(3)) for i in range(3)]
            p = [[sum(m[i][k] * c[k] for k in range(3)) + move[i] for i in range(2)] for c in points(q["id"], q["mod"])]
            if not p:
                raise ValueError("порожня модель")
        except ValueError as e:
            out.append({"error": str(e)})
            continue
        x0, x1, y0, y1 = min(c[0] for c in p), max(c[0] for c in p), min(c[1] for c in p), max(c[1] for c in p)
        k = PX if not box else (box - 4) / max(x1 - x0, y1 - y0, 1e-6)
        if not box:
            k = min(k, 2000 / max(x1 - x0, y1 - y0, 1e-6))
            w, h, ax, ay = math.ceil((x1 - x0) * k) + 2, math.ceil((y1 - y0) * k) + 2, 1 - x0 * k, 1 - y0 * k
        else:
            w = h = box
            ax, ay = box / 2 - (x0 + x1) / 2 * k, box / 2 - (y0 + y1) / 2 * k
        nums = [v * k for v in m[0]] + [ax + move[0] * k] + [v * k for v in m[1]] + [ay + move[1] * k] + [v * k for v in m[2]] + [move[2] * k]
        if not box:
            c, s = math.sqrt(.75), .5  # height above the floor out of what is seen: the eye looks down by 30°
            nums += [-(c * a + s * b) * k for a, b in zip(m[1], m[2])] + [(up * FLOOR - c * move[1] - s * move[2]) * k]
        todo[len(out)] = ("\t".join([line, str(tex or ""), str(w), str(h), *(f"{v:.6f}" for v in nums)]), f,
                          {"ax": round(ax, 2), "ay": round(ay, 2), "w": w, "h": h})
        out.append(None)
    if todo:
        d, at = jvm.run("WorldEdMesh", "jassimp64.dll", "\n".join(t[0] for t in todo.values()).encode("utf-8"), 60, 512), 0
        for i, (_, f, info) in todo.items():
            w, = struct.unpack_from("<i", d, at)
            if w < 0:
                out[i], at = {"error": "Гра не може прочитати модель"}, at + 4
                continue
            h, = struct.unpack_from("<i", d, at + 4)
            Image.frombytes("RGBA", (w, h), d[at + 8:at + 8 + w * h * 4]).save(f)
            f.with_suffix(".json").write_text(json.dumps(info), encoding="utf-8")
            out[i], at = info | {"file": str(f)}, at + 8 + w * h * 4
    return out


def picture(model: str, mod: str | None = None, rot=(0, 0, 0), scale: float = 1.0, item: bool = False, up: float = 0) -> dict:
    """The model as it looks on the map: {file, ax, ay, w, h}, in the pixels of the game's large tiles. item: as a thing that
    lies there and can be taken; up: floors above the ground (what is below the ground is not seen)."""
    r = _pictures([(get(model, mod), tuple(rot), scale, 0, item, up)])[0]
    if "error" in r:
        raise ValueError(f"Модель {model}: {r['error']}")
    return r


def thumbs(models: list[str], mod: str | None = None, box: int = 112) -> dict[str, str]:
    """Small pictures for the list: {id: file}; those that cannot be drawn are left out."""
    known = registry(mod or "")
    qs = [known[m] for m in models if m in known and "error" not in known[m]]
    return {q["id"]: r["file"] for q, r in zip(qs, _pictures([(q, (0, 0, 0), 1.0, box) for q in qs])) if "error" not in r}
