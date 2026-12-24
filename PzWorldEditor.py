"""PzWorldEditor.exe entry point (also runs from source: python PzWorldEditor.py).

  PzWorldEditor.exe                     not installed yet: the installer window (one button does everything);
                                        installed: the editor window
  PzWorldEditor.exe --installer         the installer window (install again / remove)
  PzWorldEditor.exe --installer --cli install|uninstall|status [--work DIR] [--game DIR]
  PzWorldEditor.exe --open "mod=..&x=..&y=.."   open a project / a place
  PzWorldEditor.exe --no-window         only the local server, http://127.0.0.1:48790
  PzWorldEditor.exe --mcp               MCP server "worlded" for Claude (stdio)
  PzWorldEditor.exe do ACTION name=value ...   one action of the window as a command (pzwe/cli.py); "do" alone lists them
  PzWorldEditor.exe --setup             first-run preparation in the console, then exit
"""
import os
import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("PYTHONUTF8", "1")


def _log_file():
    from pzwe.config import FROZEN, MARKER, ZOMBOID_ROOT
    if FROZEN and not (Path(sys.executable).resolve().parent / MARKER).exists():
        import tempfile  # not installed yet (a downloaded exe): create nothing in the user's folders
        return open(Path(tempfile.gettempdir()) / "PzWorldEditor.log", "a", encoding="utf-8", buffering=1)
    d = ZOMBOID_ROOT / "temp"
    d.mkdir(parents=True, exist_ok=True)
    return open(d / "worldeditor.log", "a", encoding="utf-8", buffering=1)


def main() -> int:
    args = sys.argv[1:]
    if args == ["--worker"]:
        from pzwe import workers
        return workers.main()
    if "--mcp" in args:
        if sys.stderr is None:
            sys.stderr = _log_file()
        import server  # noqa: F401  (registers the tools)
        server.mcp.run()
        return 0
    if args[:1] == ["do"]:
        from pzwe import cli
        for st in (sys.stdout, sys.stderr):
            if st is not None:
                st.reconfigure(encoding="utf-8", errors="replace")
        return cli.main(args[1:])
    if sys.stdout is None or sys.stderr is None:  # windowed exe: no console, keep a log instead
        log = _log_file()
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    for st in (sys.stdout, sys.stderr):  # Ukrainian text in a cp1251/cp866 console or pipe
        try:
            st.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if "--setup" in args:
        from pzwe import firstrun
        return firstrun.main()
    if "--installer" in args:
        from pzwe import installer
        rest = [a for a in args if a != "--installer"]
        if rest[:1] == ["--cli"]:
            return installer.main(rest[1:])
        return installer.run_gui()
    from pzwe import config
    if config.FROZEN and not any(a.startswith("--") for a in args):
        from pzwe import installer
        here = Path(sys.executable).resolve().parent
        if not installer.ready(here):  # a downloaded exe, or an unfinished install: show the installer
            return installer.run_gui()
    from pzwe.app import main as app_main
    return app_main(args) or 0


def _crash() -> int:
    """No raw Python traceback window for the user: the details go to the log, a short message to the screen."""
    import traceback
    text = traceback.format_exc()
    where = "temp\\worldeditor.log"
    try:
        with _log_file() as f:
            f.write(text)
            where = f.name
    except Exception:
        pass
    if "--mcp" not in sys.argv and "--cli" not in sys.argv:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, "Щось пішло не так, і Редактор світу зупинився.\n\n"
                                             f"{text.strip().splitlines()[-1]}\n\nПодробиці: {where}",
                                             "Редактор світу", 0x10)
        except Exception:
            pass
    else:
        print(text, file=sys.stderr)
    return 1


if __name__ == "__main__":
    try:
        code = main()
    except SystemExit:
        raise
    except BaseException:
        code = _crash()
    raise SystemExit(code)
