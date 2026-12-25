"""The command line: every action of the window as a command.

  PzWorldEditor.exe do                                    the list of the actions
  PzWorldEditor.exe do help district_put                  one action with its parameters
  PzWorldEditor.exe do projects
  PzWorldEditor.exe do district_put mod_id=MyMap "rect=[10500, 16900, 110, 95]" use=camp
  PzWorldEditor.exe do line_add @line.json                all parameters from a file ({"mod_id": ..., ...})
  PzWorldEditor.exe do plan_save mod_id=MyMap plan=@house.json    one parameter from a file
  PzWorldEditor.exe do … --lang en

The answer goes to stdout as JSON. Long work is waited for, its progress goes to stderr, Ctrl+C stops it.
The exit code is 0, 1 (the action failed, the reason is in stderr) or 2 (a wrong command).
The actions are the tables GET and POST of app.py, so a new action of the window is a command at once.
"""
from __future__ import annotations

import inspect
import json
import sys
import time
from pathlib import Path

# these make sense only in an open window, or ask there twice before something is lost
WINDOW = {"ping", "goto", "goto_poll", "shutdown", "i18n_missing", "world_renew", "world_restore", "job", "job_stop", "setup_start", "game_folder", "test_now",
          "workshop_status", "mod_convert_status"}
EVERY = 1.0  # seconds between two looks at a long work


class Wrong(Exception):
    """The command itself is wrong."""


def actions() -> dict:
    """name -> (function, {parameter: type} of a GET or None, words about it)."""
    from . import app
    out = {n: (f, t, _about(f)) for n, (f, t) in app.GET.items() if n not in WINDOW}
    for n, f in app.POST.items():
        if n not in WINDOW and (n not in out or n == "test"):  # "test" starts a check in the game; _wait asks how it goes
            out[n] = (f, None, _about(f))
    return dict(sorted(out.items()))


def _about(f) -> str:
    return " ".join((inspect.getdoc(f) or "").split()) if getattr(f, "__name__", "") != "<lambda>" else ""


def usage(name: str, f, types) -> str:
    parts = []
    for p in inspect.signature(f).parameters.values():
        if p.kind is p.VAR_KEYWORD:
            parts.append("[…=…]")
        elif p.kind is not p.VAR_POSITIONAL and (types is None or p.name in types):
            parts.append(f"{p.name}=…" if p.default is p.empty else f"[{p.name}={json.dumps(p.default, ensure_ascii=False, default=str)}]")
    return " ".join([name, *parts])


def _from_file(name: str):
    try:
        return json.loads(Path(name).read_text(encoding="utf-8-sig"))
    except OSError as e:
        raise Wrong(f"Не вдалося прочитати файл {name}: {e.strerror or e}") from None
    except ValueError as e:
        raise Wrong(f"У файлі {name} не JSON: {e}") from None


def _value(text: str, kind: str, cast):
    """A parameter as the function wants it: text stays text, the rest is JSON (1, true, [1, 2], {"a": 1})."""
    if text.startswith("@"):
        return _from_file(text[1:])
    if cast:
        return cast(text)
    if kind.replace(" ", "") in ("str", "str|None"):
        return None if kind != "str" and text == "null" else text
    try:
        return json.loads(text)
    except ValueError:
        return text


def arguments(f, types, words: list[str]) -> dict:
    sig = inspect.signature(f).parameters
    free = types is None and any(p.kind is p.VAR_KEYWORD for p in sig.values())
    out = {}
    for w in words:
        if w.startswith("@"):
            got = _from_file(w[1:])
            if not isinstance(got, dict):
                raise Wrong(f"У файлі {w[1:]} має бути об'єкт JSON із параметрами")
            out.update(got)
            continue
        k, eq, v = w.partition("=")
        if not eq:
            raise Wrong(f"Параметр пишіть як назва=значення, а не «{w}»")
        ann = sig[k].annotation if k in sig else ""
        try:
            out[k] = _value(v, ann if isinstance(ann, str) else getattr(ann, "__name__", ""), (types or {}).get(k))
        except ValueError:
            raise Wrong(f"Неправильне значення параметра «{k}»: {v}") from None
    known = set(types) if types is not None else {k for k, p in sig.items() if p.kind not in (p.VAR_KEYWORD, p.VAR_POSITIONAL)}
    for k in out:
        if k not in known and not free:
            raise Wrong(f"Немає параметра «{k}»")
    for k, p in sig.items():
        if p.default is p.empty and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY) and k not in out:
            raise Wrong(f"Бракує параметра «{k}»")
    return out


def _wait(name: str, answer, say):
    """The end of a work that goes on after the action has answered."""
    from . import editor_api as E
    if name == "place_start":
        look, going = E.job_status, lambda s: s.get("running")
    elif name == "test":
        look, going = lambda: E.test_status(answer["id"]), lambda s: s.get("state") == "running"
    elif name in ("workshop_download", "mod_convert_start"):
        look = E.workshop_status if name == "workshop_download" else E.mod_convert_status
        going = lambda s: s.get("state") == "running"  # noqa: E731
    else:
        return answer
    last = None
    try:
        while going(s := look()):
            now = " ".join(str(v) for v in (s.get("stage"), f"{s['done']}/{s.get('all') or s.get('total')}" if s.get("all") or s.get("total") else "") if v)
            if now and now != last:
                say(now)
                last = now
            time.sleep(EVERY)
    except KeyboardInterrupt:
        if name == "place_start":
            E.job_stop()
            while going(E.job_status()):
                time.sleep(.2)
        raise
    if s.get("failed") and isinstance(s["failed"], str) or s.get("state") == "error":
        raise RuntimeError(s.get("failed") or s.get("error") or "Не вдалося")
    return s


def _console() -> None:
    """The exe has no console of its own: write into the one it was started from."""
    try:
        import ctypes
        if ctypes.windll.kernel32.AttachConsole(-1):
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", buffering=1)
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)
    except (AttributeError, OSError):
        pass


def main(argv: list[str]) -> int:
    if sys.stdout is None:
        _console()
    words, lang = list(argv), "uk"
    if "--lang" in words:
        i = words.index("--lang")
        lang = words[i + 1] if i + 1 < len(words) else ""
        del words[i:i + 2]
    from .i18n_en import tr, translate
    text = tr if lang == "en" else str
    say = lambda s: print(text(str(s)), file=sys.stderr, flush=True)  # noqa: E731
    try:
        if lang not in ("uk", "en"):
            raise Wrong("Мова: uk або en")
        every = actions()
        if not words or words == ["help"]:
            for n, (f, t, _) in every.items():
                print(usage(n, f, t))
            return 0
        help_ = words[0] == "help"
        name = words[help_]
        if name not in every:
            raise Wrong(f"Немає дії «{name}». Список дій: do")
        f, types, about = every[name]
        if help_:
            print(usage(name, f, types) + (f"\n\n{about}" if about else ""))
            return 0
        answer = _wait(name, f(**arguments(f, types, words[1:])), say)
    except Wrong as e:
        say(e)
        return 2
    except KeyboardInterrupt:
        say("Зупинено")
        return 1
    except Exception as e:  # noqa: BLE001  the same words the window would show
        say(str(e) or repr(e))
        return 1
    print(json.dumps(translate(answer) if lang == "en" else answer, ensure_ascii=False, indent=1, default=str), flush=True)
    return 0
