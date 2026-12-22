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

from .config import ZOMBOID_ROOT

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
    "zone_remove": "Видалення зони",
}


def _file(mod_id: str) -> Path:
    from .placement import MODS_DIR, PROJECT_FILE
    return MODS_DIR / mod_id / PROJECT_FILE


def _read(mod_id: str) -> str | None:
    f = _file(mod_id)
    return f.read_text(encoding="utf-8") if f.exists() else None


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


def _save(mod_id: str, h: dict) -> None:
    f = _stack_file(mod_id)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(h, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def record(mod_id: str, label: str, before: str | None, after: str | None) -> None:
    if before == after:
        return
    with _lock:
        h = _load(mod_id)
        h["undo"].append({"label": label, "time": time.time(), "before": before, "after": after})
        h["undo"] = h["undo"][-KEEP:]
        h["redo"] = []
        _save(mod_id, h)


def undoable(fn):
    """Wrap an editing function whose first argument is mod_id: what it does becomes one step."""
    label = LABELS.get(fn.__name__, fn.__name__)

    @functools.wraps(fn)
    def wrapper(mod_id, *a, **kw):
        outer = not getattr(_depth, "n", 0)
        before = _read(mod_id) if outer else None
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
    p = json.loads(text) if text else {}
    out: dict = {}
    for kind in ("moved", "demolished"):
        for r in p.get(kind, []):
            out.setdefault(tuple(r["cell"]), []).append([kind, r])
    for r in p.get("cleared", []):
        for c in r["cells"]:
            out.setdefault(tuple(c), []).append(["cleared", r])
    return out


def _switch(mod_id: str, frm: str | None, to: str | None, label: str) -> dict:
    """Write `to` over the project file (which must still be `frm`) and rebuild the cells that changed."""
    now = _read(mod_id)
    if now != frm:
        raise ValueError("Проєкт змінено поза редактором після цього кроку: скасувати його вже не можна")
    from .placement import check_writable
    f = check_writable(_file(mod_id))
    if to is None:  # the step created the project
        f.unlink(missing_ok=True)
    else:
        f.write_text(to, encoding="utf-8")
    a, b = _cells(frm), _cells(to)
    changed = sorted(c for c in set(a) | set(b) if a.get(c) != b.get(c))
    built = []
    if changed:
        from . import house_copy
        for c in changed:
            built.append(house_copy.rebuild_cell(mod_id, *c)["cell"])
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
