"""Undo and redo of project changes (Ctrl+Z / Ctrl+Shift+Z in the window, editor_undo / editor_redo over MCP).

One step = one call of an editing function of editor_api (placing a basement, moving or demolishing a house,
clearing an area, a stash…), whatever it saves on the way. A step keeps the project file before and after it;
undo writes the file back and builds again the map cells whose edits changed, so the mod's files follow.
The steps live outside the mod (temp\\worlded-history\\<mod id>), so they are never shipped with it.
"""
from __future__ import annotations

import functools
import json
import threading
import time
from pathlib import Path

from . import jobs
from .config import ZOMBOID_ROOT, swap

HISTORY_DIR = ZOMBOID_ROOT / "temp" / "worlded-history"
KEEP = 100
_lock = threading.RLock()
_depth = threading.local()

LABELS = {  # editor_api function -> what the step did, for the window's tooltips
    "project_set": "Перейменування", "project_add": "Підвал", "project_move": "Переміщення підвалу",
    "project_remove": "Видалення підвалу", "house_move": "Перенесення будинку",
    "house_move_remove": "Скасування перенесення", "house_demolish": "Знесення будинку",
    "house_demolish_remove": "Повернення будинку", "area_clear": "Розчищення ділянки",
    "area_clear_remove": "Повернення рослин", "extra_add": "Додано на карту", "extra_remove": "Прибрано з карти",
    "bunker_furnish": "Облаштування бункера", "zone_add": "Зона гри", "zone_edit": "Зміна зони",
    "zone_remove": "Видалення зони", "spawn_add": "Точка появи", "spawn_edit": "Зміна точки появи",
    "spawn_remove": "Видалення точки появи", "object_add": "Новий предмет", "object_edit": "Зміна предмета",
    "object_remove": "Видалення предмета", "own_tile_add": "Нова плитка", "own_tile_edit": "Зміна плитки",
    "own_tile_remove": "Видалення плитки", "density_add": "Густина зомбі", "density_edit": "Зміна густини зомбі",
    "line_add": "Дорога чи паркан", "line_edit": "Зміна лінії", "line_remove": "Видалення лінії", "line_template": "Заготовка доріг",
    "ground_paint": "Земля: пензель", "decor_add": "Предмет на карті", "decor_move": "Перенесення предметів",
    "plan_save": "Будівля", "plan_draw": "Будівля", "plan_replace": "Заміна будинку", "plan_remove": "Видалення будівлі",
    "decor_remove": "Видалення предметів",
    "density_paint": "Пензель густини зомбі", "density_remove": "Видалення густини зомбі",
    "district_put": "Район", "district_remove": "Видалення району", "map_new": "Нова карта", "place_new": "Карта справжнього місця", "place_continue": "Продовження карти міста", "map_change": "Зміна нової карти",
    "map_link": "Траса до світу гри", "place_again": "Перебудова справжнього місця", "place_quarter": "Перебудова частини міста", "town_fix": "Правка будинку міста",
    "room_rename": "Назви кімнат", "room_rename_remove": "Повернення назв кімнат",
}


def _file(mod_id: str) -> Path:
    from .placement import MODS_DIR, PROJECT_FILE
    return MODS_DIR / mod_id / PROJECT_FILE


def _read(mod_id: str) -> str | None:
    from .placement import read_project_file
    f = _file(mod_id)
    return read_project_file(f) if f.exists() else None


def _stack_file(mod_id: str) -> Path:
    return HISTORY_DIR / mod_id / "history.json"


def _load(mod_id: str) -> dict:
    f = _stack_file(mod_id)
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {"undo": [], "redo": []}


def _base(text: str | None) -> str | None:
    try:
        return (json.loads(text or "{}").get("new_map") or {}).get("city")
    except ValueError:
        return None


def clean_bases(mod_id: str, old, now: str) -> None:
    """Take away the bases of big maps (beside the folder old) that neither the present map nor "undo" needs."""
    import shutil

    from . import bigmap
    keep = {now, *forget_bases(mod_id, old.name, ready=lambda name: (old.parent / name / "base.json").exists() and not bigmap.waits(old.parent / name))}
    for f in old.parent.iterdir():
        if f.is_dir() and f.name not in keep and (f / "base.json").exists():
            shutil.rmtree(f, ignore_errors=True)


def forget_bases(mod_id: str, now: str, most: int = 2, ready=lambda name: True) -> set[str]:
    """A big map is gigabytes: only the present one and the ones before it (most in all) stay for "undo"; the steps that need
    older ones go. A map whose building was stopped (ready says no) does not count, or two of them would push out the last whole one.
    -> the big maps that stay"""
    with _lock:
        h, keep, cut = _load(mod_id), {now}, 0
        for i in range(len(h["undo"]) - 1, -1, -1):
            need = {_base(h["undo"][i].get(k)) for k in ("after", "before")} - {None}
            if sum(1 for name in keep | need if ready(name)) > most:
                cut = i + 1
                break
            keep |= need
        if cut:
            h["undo"] = h["undo"][cut:]
            _save(mod_id, h)
        return keep


def _save(mod_id: str, h: dict) -> None:
    f = _stack_file(mod_id)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(h, ensure_ascii=False), encoding="utf-8")
    swap(tmp, f)


def record(mod_id: str, label: str, before: str | None, after: str | None) -> None:
    if before == after:
        return
    with _lock:
        h = _load(mod_id)
        h["undo"].append({"label": label, "time": time.time(), "before": before, "after": after})
        h["undo"] = h["undo"][-KEEP:]
        h["redo"] = []
        _save(mod_id, h)


# layers of a project that can be locked: {layer: beginnings of the names of the functions that change it}
LAYERS = {"houses": ("house_", "area_", "plan_", "district_"),
          "bunkers": ("project_add", "project_move", "project_remove", "bunker_"),
          "ground": ("ground_",), "lines": ("line_",), "decor": ("decor_",), "zones": ("zone_",), "density": ("density_",), "rooms": ("room_",),
          "spawns": ("spawn_",), "objects": ("object_",)}


def _open_layer(name: str, text: str | None) -> None:
    locked = json.loads(text).get("locked", []) if text else []
    if any(name.startswith(LAYERS.get(k, ())) for k in locked):
        raise ValueError("Цей шар замкнено: відімкніть його в списку шарів проєкту")


def undoable(fn):
    """Wrap an editing function whose first argument is mod_id: what it does becomes one step."""
    label = LABELS.get(fn.__name__, fn.__name__)

    @functools.wraps(fn)
    def wrapper(mod_id, *a, **kw):
        outer = not getattr(_depth, "n", 0)
        if outer and jobs.holds(mod_id):
            raise ValueError("Цей проєкт зараз будується. Дочекайтеся кінця або зупиніть роботу")
        before = _read(mod_id) if outer else None
        if outer:
            _open_layer(fn.__name__, before)
        _depth.n = getattr(_depth, "n", 0) + 1
        try:
            return fn(mod_id, *a, **kw)
        finally:
            _depth.n -= 1
            if outer:
                record(mod_id, label, before, _read(mod_id))
    return wrapper


def _cells(text: str | None) -> dict:
    """Map edits per cell: {(cx, cy): [records]} — a cell is built again when its records differ."""
    from . import house_copy
    p = json.loads(text) if text else {}
    out: dict = {}
    for kind in ("moved", "demolished"):
        for r in p.get(kind, []):
            for c in house_copy.cells_of(r):
                out.setdefault(c, []).append([kind, r])
    for r in p.get("cleared", []):
        for c in r["cells"]:
            out.setdefault(tuple(c), []).append(["cleared", r])
    from . import house_copy
    for c, rs in house_copy.drawn(p).items():
        out.setdefault(c, []).extend(rs)
    return out


def _switch(mod_id: str, frm: str | None, to: str | None, label: str) -> dict:
    """Write `to` over the project file (which must still be `frm`) and rebuild the cells that changed."""
    if jobs.holds(mod_id):
        raise ValueError("Цей проєкт зараз будується. Дочекайтеся кінця або зупиніть роботу")
    now = _read(mod_id)
    if now != frm:
        raise ValueError("Проєкт змінено поза редактором після цього кроку: скасувати його вже не можна")
    from .placement import check_writable, write_project_file
    f = check_writable(_file(mod_id))
    if to is None:  # the step created the project
        f.unlink(missing_ok=True)
    else:
        write_project_file(f, to)
    a, b = _cells(frm), _cells(to)
    changed = sorted(c for c in set(a) | set(b) if a.get(c) != b.get(c))
    built = []
    if changed:
        from . import house_copy
        try:
            built = [r["cell"] for r in house_copy.rebuild_cells(mod_id, changed)]
        except Exception:  # the project stays with the steps that belong to it
            if frm is None:
                f.unlink(missing_ok=True)
            else:
                write_project_file(f, frm)
                try:
                    house_copy.rebuild_cells(mod_id, changed)
                except Exception:  # noqa: BLE001  (the first failure is the one to show)
                    pass
            raise
    return {"label": label, "cells": built}


def undo(mod_id: str) -> dict:
    with _lock:
        h = _load(mod_id)
        if not h["undo"]:
            raise ValueError("Немає що скасовувати")
        step = h["undo"][-1]
        r = _switch(mod_id, step["after"], step["before"], step["label"])
        h["undo"].pop()
        h["redo"].append(step)
        _save(mod_id, h)
        return {**r, **state(mod_id)}


def redo(mod_id: str) -> dict:
    with _lock:
        h = _load(mod_id)
        if not h["redo"]:
            raise ValueError("Немає що повертати")
        step = h["redo"][-1]
        r = _switch(mod_id, step["before"], step["after"], step["label"])
        h["redo"].pop()
        h["undo"].append(step)
        _save(mod_id, h)
        return {**r, **state(mod_id)}


def state(mod_id: str) -> dict:
    """What undo and redo would do now: {undo: label|None, redo: label|None, undo_steps, redo_steps}."""
    h = _load(mod_id)
    return {"undo": h["undo"][-1]["label"] if h["undo"] else None,
            "redo": h["redo"][-1]["label"] if h["redo"] else None,
            "undo_steps": len(h["undo"]), "redo_steps": len(h["redo"])}
