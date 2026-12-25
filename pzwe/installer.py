"""Installer window of PzWorldEditor.exe: one button does everything.

«Встановити» (no admin rights needed):
  1. copies PzWorldEditor.exe into the chosen work folder (default %USERPROFILE%\\PZWorldEditor) and marks it
     (PzWorldEditor.json: that folder is the work folder: mods\\, projects\\, tools\\, temp\\);
  2. runs `PzWorldEditor.exe --setup` there: finds the game, downloads PZ Mapping Tools from their GitHub
     releases, builds the tiles from the game's packs, writes PZTools.ini (pzwe.firstrun);
  3. makes shortcuts: Desktop and Start menu (the editor, and this window for removing it).
«Видалити» removes the program, PZ Mapping Tools, tiles, temp files and shortcuts; mods\\ and projects\\ stay.
Run: PzWorldEditor.exe --installer (a downloaded exe that is not installed yet opens this window by itself).
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from . import __version__
from . import config

TITLE = "Редактор світу — встановлення"
EXE_NAME = "PzWorldEditor.exe"
SHORTCUT = "Редактор світу"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def default_work() -> Path:
    here = Path(sys.executable).resolve().parent
    if config.FROZEN and (here / config.MARKER).exists():
        return here
    return Path(os.environ.get("PZWE_INSTALL_DIR") or Path.home() / "PZWorldEditor")


def installed(work: Path) -> bool:
    return (work / config.MARKER).exists() and (work / EXE_NAME).exists()


def ready(work: Path) -> bool:
    tiles = work / "tools" / "PZ_Tiles" / "2x"
    return (installed(work) and (work / "tools" / "PZ_Mapping_Tools" / "bin" / "PZWorldEd.exe").exists()
            and tiles.is_dir() and any(tiles.glob("*.png")))


def is_game_dir(d) -> bool:
    return d is not None and (Path(d) / "projectzomboid.jar").exists()


def editor_running() -> bool:
    from .editor_api import app_running
    return app_running()


# ------------------------------------------------------------------ shortcuts

def _folders() -> tuple[Path, Path]:
    from win32com.shell import shell, shellcon
    desk = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_DESKTOPDIRECTORY, None, 0))
    progs = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_PROGRAMS, None, 0)) / SHORTCUT
    return desk, progs


def _link(path: Path, target: Path, args: str = "", desc: str = "") -> None:
    import win32com.client
    sh = win32com.client.Dispatch("WScript.Shell")
    lnk = sh.CreateShortCut(str(path))
    lnk.TargetPath = str(target)
    lnk.Arguments = args
    lnk.WorkingDirectory = str(target.parent)
    lnk.IconLocation = f"{target},0"
    lnk.Description = desc
    lnk.save()


def make_shortcuts(work: Path) -> list[str]:
    if os.environ.get("PZWE_NO_SHORTCUTS"):
        return []
    exe = work / EXE_NAME
    desk, progs = _folders()
    progs.mkdir(parents=True, exist_ok=True)
    made = [desk / f"{SHORTCUT}.lnk", progs / f"{SHORTCUT}.lnk", progs / "Встановлення й видалення.lnk"]
    _link(made[0], exe, desc="Редактор світу Project Zomboid")
    _link(made[1], exe, desc="Редактор світу Project Zomboid")
    _link(made[2], exe, "--installer", "Оновити або видалити Редактор світу")
    return [str(m) for m in made]


def remove_shortcuts() -> None:
    if os.environ.get("PZWE_NO_SHORTCUTS"):
        return
    desk, progs = _folders()
    (desk / f"{SHORTCUT}.lnk").unlink(missing_ok=True)
    shutil.rmtree(progs, ignore_errors=True)


# ------------------------------------------------------------------ install / remove

def do_install(work: Path, game: Path) -> None:
    if not is_game_dir(game):
        raise RuntimeError("Project Zomboid не знайдено. Вкажіть теку гри (де лежить projectzomboid.jar).")
    work = Path(work)
    dst = work / EXE_NAME
    src = Path(sys.executable).resolve()
    if editor_running() and (not config.FROZEN or src != dst.resolve()):
        raise RuntimeError("Редактор світу зараз відкритий. Закрийте його вікно й повторіть.")
    print(f"Тека: {work}")
    print(f"Гра: {game}")
    for d in ("mods", "projects", "tools", "temp"):
        (work / d).mkdir(parents=True, exist_ok=True)
    print("1/3. Програма…")
    if config.FROZEN and src != dst.resolve():
        try:
            shutil.copy2(src, dst)
        except PermissionError:
            raise RuntimeError(f"Не вдалося записати {dst}: файл зайнятий (закрийте редактор) або немає прав.")
    (work / config.MARKER).write_text(json.dumps({"version": __version__, "game_dir": str(game),
                                                  "installed": time.strftime("%Y-%m-%d %H:%M")},
                                                 ensure_ascii=False, indent=1), encoding="utf-8")
    print("2/3. PZ Mapping Tools, тайли, налаштування (2–5 хв)…")
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    if config.FROZEN:
        cmd = [str(dst), "--setup"]
    else:  # from source: same steps for this work folder
        env["PZWE_ZOMBOID_ROOT"], env["PZWE_GAME_DIR"] = str(work), str(game)
        cmd = [sys.executable, "-X", "utf8", str(Path(__file__).resolve().parent.parent / "PzWorldEditor.py"), "--setup"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                         errors="replace", env=env, cwd=str(work), creationflags=NO_WINDOW)
    for line in p.stdout:
        print("   " + line.rstrip())
    if p.wait() != 0 or not ready(work):
        raise RuntimeError("Підготовка не завершилася (див. журнал). Перевірте інтернет і натисніть «Встановити» ще раз.")
    print("3/3. Ярлики…")
    for s in make_shortcuts(work):
        print("   " + s)
    print("Готово. Редактор світу відкривається.")


KEPT = ("worlded-backups", "worlded-history")  # of temp: old versions of the user's mods and the steps to undo


def _temp(work: Path) -> list[str]:
    """What of temp goes away with the program."""
    d = work / "temp"
    return [rf"temp\{f.name}" for f in d.iterdir() if f.name not in KEPT] if d.is_dir() else []


def do_uninstall(work: Path) -> None:
    work = Path(work)
    if not (work / config.MARKER).exists():
        raise RuntimeError(f"Це не тека Редактора світу, нічого не видалено: {work}")
    if editor_running():
        raise RuntimeError("Редактор світу зараз відкритий. Закрийте його вікно й повторіть.")
    print("Ярлики…")
    remove_shortcuts()
    for sub in (r"tools\PZ_Mapping_Tools", r"tools\PZ_Mapping_Tools.part", r"tools\PZ_Tiles", *_temp(work)):
        d = work / sub
        if d.exists():
            print(f"Видаляю {d}…")
            shutil.rmtree(d, ignore_errors=True) if d.is_dir() else d.unlink(missing_ok=True)
    (work / config.MARKER).unlink(missing_ok=True)
    exe = work / EXE_NAME
    if exe.exists():
        if config.FROZEN and Path(sys.executable).resolve() == exe.resolve():
            # the running exe cannot delete itself: a short helper does it after this window closes
            subprocess.Popen(f'cmd /c ping -n 4 127.0.0.1 >nul & del /f /q "{exe}"', creationflags=NO_WINDOW)
        else:
            exe.unlink(missing_ok=True)
    for d in ("tools", "mods", "projects", "temp"):
        try:
            (work / d).rmdir()  # only if empty
        except OSError:
            pass
    left = [d.name for d in work.iterdir()] if work.exists() else []
    if not left:
        work.rmdir()
        print("Теку видалено повністю.")
    else:
        print(f"Залишено ваші файли: {', '.join(left)} у {work}")
    print("Готово.")


# ------------------------------------------------------------------ the window (same look as the UA installers)

class QueueWriter:
    def __init__(self, q):
        self.q = q

    def write(self, s):
        if s:
            self.q.put(s)

    def flush(self):
        pass


C = {"bg": "#0b1110", "card": "#121b19", "line": "#22312d", "text": "#e6f2ee", "muted": "#8aa39b",
     "accent": "#2ed3a6", "accent_hover": "#5fe3bf", "on_accent": "#04110d", "ghost_hover": "#1a2724",
     "ok": "#2ed3a6", "warn": "#f0a43a", "err": "#ef6b6b", "focus": "#7ff0d0"}
F = {"title": ("Segoe UI Semibold", 17), "sub": ("Segoe UI", 10), "status": ("Segoe UI Semibold", 12),
     "body": ("Segoe UI", 10), "btn": ("Segoe UI Semibold", 11), "link": ("Segoe UI", 10), "mono": ("Consolas", 9)}


def _dark_titlebar(root):
    try:
        import ctypes
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        v = ctypes.c_int(1)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), 4) == 0:
                break
    except Exception:
        pass


def _button(parent, text, command, kind="primary"):
    import tkinter as tk
    base, hover, fg = ((C["accent"], C["accent_hover"], C["on_accent"]) if kind == "primary" else
                       (C["card"], C["ghost_hover"], C["text"]))
    wrap = tk.Frame(parent, bg=C["line"] if kind != "primary" else base, padx=1, pady=1)
    b = tk.Label(wrap, text=text, font=F["btn"], bg=base, fg=fg, cursor="hand2", takefocus=1,
                 padx=18, pady=9 if kind == "primary" else 7)
    b.pack(fill="both", expand=True)
    b.enabled = True

    def paint(h=False):
        if not b.enabled:
            b.configure(bg=C["line"] if kind == "primary" else C["card"], fg=C["muted"], cursor="arrow")
        else:
            b.configure(bg=hover if h else base, fg=fg, cursor="hand2")

    def fire(_=None):
        if b.enabled:
            command()

    def set_enabled(on):
        b.enabled = on
        paint()

    b.bind("<Enter>", lambda e: paint(True))
    b.bind("<Leave>", lambda e: paint(False))
    b.bind("<Button-1>", fire)
    b.bind("<Return>", fire)
    b.bind("<space>", fire)
    b.bind("<FocusIn>", lambda e: wrap.configure(bg=C["focus"]))
    b.bind("<FocusOut>", lambda e: wrap.configure(bg=C["line"] if kind != "primary" else base))
    wrap.set_enabled = set_enabled
    wrap.set_text = lambda t: b.configure(text=t)
    return wrap


def _linklabel(parent, text, command, bg):
    import tkinter as tk
    lb = tk.Label(parent, text=text, font=F["link"], bg=bg, fg=C["muted"], cursor="hand2", takefocus=1)
    lb.bind("<Enter>", lambda e: lb.configure(fg=C["accent"]))
    lb.bind("<Leave>", lambda e: lb.configure(fg=C["muted"]))
    lb.bind("<FocusIn>", lambda e: lb.configure(fg=C["accent"]))
    lb.bind("<FocusOut>", lambda e: lb.configure(fg=C["muted"]))
    for ev in ("<Button-1>", "<Return>", "<space>"):
        lb.bind(ev, lambda e: command())
    return lb


def _short(p) -> str:
    p = Path(p)
    s = str(p)
    return s if len(s) <= 44 else f"{p.drive}\\…\\{p.parent.name}\\{p.name}"


def run_gui() -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title(TITLE)
    root.configure(bg=C["bg"])
    root.resizable(False, False)
    try:
        ico = config.RES / "app" / "favicon.ico"
        if ico.exists():
            root.iconbitmap(str(ico))
    except Exception:
        pass
    _dark_titlebar(root)
    st = ttk.Style()
    st.theme_use("clam")
    st.configure("PZ.Horizontal.TProgressbar", troughcolor=C["line"], background=C["accent"],
                 bordercolor=C["line"], lightcolor=C["accent"], darkcolor=C["accent"], thickness=4)
    q: queue.Queue = queue.Queue()
    busy = tk.BooleanVar(value=False)
    where = {"work": default_work(), "game": config.GAME_DIR if is_game_dir(config.GAME_DIR) else config.find_game()}

    outer = tk.Frame(root, bg=C["bg"], padx=24, pady=20)
    outer.pack(fill="both", expand=True)
    head = tk.Frame(outer, bg=C["bg"])
    head.pack(fill="x")
    tk.Label(head, text="Редактор світу", font=F["title"], bg=C["bg"], fg=C["text"]).pack(side="left")
    tk.Label(head, text=f"v{__version__}", font=F["sub"], bg=C["bg"], fg=C["muted"]).pack(side="right", anchor="s", pady=(0, 4))
    tk.Label(outer, text="Project Zomboid · Build 42 · підвали, бункери, будинки", font=F["sub"], bg=C["bg"],
             fg=C["muted"]).pack(anchor="w")

    card = tk.Frame(outer, bg=C["card"], highlightthickness=1, highlightbackground=C["line"], padx=16, pady=14)
    card.pack(fill="x", pady=(16, 16))
    top = tk.Frame(card, bg=C["card"])
    top.pack(fill="x")
    dot = tk.Canvas(top, width=10, height=10, bg=C["card"], highlightthickness=0)
    dot.pack(side="left", padx=(0, 10))
    dot_id = dot.create_oval(1, 1, 9, 9, fill=C["muted"], outline="")
    status_var = tk.StringVar(value="Перевіряю…")
    tk.Label(top, textvariable=status_var, font=F["status"], bg=C["card"], fg=C["text"]).pack(side="left")

    def row(label_var, pick):
        r = tk.Frame(card, bg=C["card"])
        r.pack(fill="x", pady=(6, 0))
        tk.Label(r, textvariable=label_var, font=F["body"], bg=C["card"], fg=C["muted"], anchor="w").pack(
            side="left", fill="x", expand=True, padx=(20, 12))
        link = _linklabel(r, "Змінити" if pick is pick_work else "Вказати", pick, C["card"])
        link.pack(side="right")
        return link

    work_var, game_var = tk.StringVar(), tk.StringVar()

    def pick_work():
        if busy.get():
            return
        d = filedialog.askdirectory(parent=root, title="Куди встановити Редактор світу")
        if d:
            d = Path(d)
            if any(d.iterdir()) and not (d / config.MARKER).exists() and d.name != "PZWorldEditor":
                d = d / "PZWorldEditor"
            where["work"] = d
            refresh()

    def pick_game():
        if busy.get():
            return
        d = filedialog.askdirectory(parent=root, title="Тека гри Project Zomboid (де лежить projectzomboid.jar)")
        if d:
            if not is_game_dir(d):
                messagebox.showerror(TITLE, "Тут немає projectzomboid.jar. Вкажіть теку гри.", parent=root)
                return
            where["game"] = Path(d)
            refresh()

    row(work_var, pick_work)
    game_link = row(game_var, pick_game)  # shown only when the game was not found by itself
    progress = ttk.Progressbar(card, mode="indeterminate", style="PZ.Horizontal.TProgressbar")
    step_var = tk.StringVar()
    step = tk.Label(card, textvariable=step_var, font=F["body"], bg=C["card"], fg=C["muted"], anchor="w", width=46)

    actions = tk.Frame(outer, bg=C["bg"])
    actions.pack(fill="x")
    links = tk.Frame(outer, bg=C["bg"])
    links.pack(fill="x", pady=(14, 0))
    log_frame = tk.Frame(outer, bg=C["bg"])
    log = tk.Text(log_frame, height=11, width=62, wrap="word", font=F["mono"], bg=C["card"], fg=C["muted"],
                  insertbackground=C["text"], relief="flat", highlightthickness=1, highlightbackground=C["line"],
                  padx=10, pady=8, state="disabled")
    log.pack(fill="both", expand=True)

    def log_write(s):
        log.configure(state="normal")
        log.insert("end", s)
        log.see("end")
        log.configure(state="disabled")
        last = [x.strip() for x in s.splitlines() if x.strip()]
        if last and busy.get():
            step_var.set(last[-1] if len(last[-1]) <= 56 else last[-1][:55] + "…")

    def set_status(text, color):
        status_var.set(text)
        dot.itemconfigure(dot_id, fill=color)

    def refresh():
        w, g = where["work"], where["game"]
        work_var.set("Тека: " + _short(w))
        game_var.set(("Гру знайдено: " + _short(g)) if is_game_dir(g) else "Гру не знайдено автоматично")
        if is_game_dir(g):
            game_link.pack_forget()
        else:
            game_link.pack(side="right")
        if not is_game_dir(g):
            set_status("Вкажіть теку гри", C["warn"])
            main_btn.set_text("Встановити")
            main_btn.set_enabled(False)
            remove_btn.set_enabled(installed(w))
            return
        if ready(w):
            set_status("Встановлено, усе готово", C["ok"])
            main_btn.set_text("Запустити редактор")
        elif installed(w):
            set_status("Встановлено не повністю", C["warn"])
            main_btn.set_text("Доставити")
        else:
            set_status("Редактор світу не встановлено", C["muted"])
            main_btn.set_text("Встановити")
        main_btn.set_enabled(True)
        remove_btn.set_enabled(installed(w))

    def set_busy(on, text=""):
        busy.set(on)
        main_btn.set_enabled(not on)
        remove_btn.set_enabled(not on)
        if on:
            set_status(text, C["accent"])
            progress.pack(fill="x", pady=(14, 6))
            step.pack(fill="x")
            progress.start(10)
        else:
            progress.stop()
            progress.pack_forget()
            step.pack_forget()
            step_var.set("")

    def worker(fn, *args):
        import contextlib
        w = QueueWriter(q)
        try:
            with contextlib.redirect_stdout(w), contextlib.redirect_stderr(w):
                fn(*args)
        except RuntimeError as e:
            q.put(("error", str(e)))
        except Exception as e:
            q.put(f"\n{traceback.format_exc()}")
            q.put(("error", f"Несподівана помилка: {e}"))
        q.put(("after", fn.__name__))

    def start(fn, text, *args):
        if busy.get():
            return
        set_busy(True, text)
        log_write(f"\n— {text} —\n")
        threading.Thread(target=worker, args=(fn, *args), daemon=True).start()

    def launch():
        exe = where["work"] / EXE_NAME
        subprocess.Popen([str(exe)], cwd=str(where["work"]), close_fds=True,
                         creationflags=0x00000008 | 0x00000200)  # DETACHED_PROCESS | NEW_PROCESS_GROUP
        root.after(600, root.destroy)

    def pump():
        try:
            while True:
                x = q.get_nowait()
                if isinstance(x, tuple):
                    kind, val = x
                    if kind == "error":
                        log_write(f"Помилка: {val}\n")
                        messagebox.showerror(TITLE, val, parent=root)
                    elif kind == "after":
                        set_busy(False)
                        refresh()
                        if val == "do_install" and ready(where["work"]):
                            set_status("Готово! Відкриваю редактор…", C["ok"])
                            root.after(1200, launch)
                else:
                    log_write(x)
        except queue.Empty:
            pass
        root.after(100, pump)

    def main_action():
        if ready(where["work"]):
            launch()
        else:
            if not log_frame.winfo_ismapped():
                toggle_log()
            start(do_install, "Встановлення… (2–5 хвилин, один раз)", where["work"], where["game"])

    def uninstall():
        if messagebox.askokcancel(TITLE, "Видалити Редактор світу, PZ Mapping Tools і тайли?\n"
                                         "Ваші моди й проєкти (mods, projects) залишаться, а також\n"
                                         "резервні копії модів та історія змін (temp).", parent=root):
            start(do_uninstall, "Видалення…", where["work"])

    def toggle_log():
        if log_frame.winfo_ismapped():
            log_frame.pack_forget()
            log_link.configure(text="Журнал ▸")
        else:
            log_frame.pack(fill="both", expand=True, pady=(12, 0))
            log_link.configure(text="Журнал ▾")

    main_btn = _button(actions, "Встановити", main_action, "primary")
    main_btn.pack(side="left")
    remove_btn = _button(actions, "Видалити", uninstall, "ghost")
    remove_btn.pack(side="left", padx=(10, 0))
    log_link = _linklabel(links, "Журнал ▸", toggle_log, C["bg"])
    log_link.pack(side="left")
    tk.Label(links, text="Гру й файли програма знайде сама", font=F["link"], bg=C["bg"],
             fg=C["muted"]).pack(side="right")

    root.after(30, refresh)
    if os.environ.get("PZWE_AUTOINSTALL"):  # tests: press the button from inside
        root.after(1500, main_action)
    root.after(100, pump)
    root.mainloop()
    return 0


def main(argv=None) -> int:
    """--cli install|uninstall|status [--work DIR] [--game DIR]: the same without the window (for checks)."""
    import argparse
    ap = argparse.ArgumentParser(prog="PzWorldEditor.exe --installer --cli")
    ap.add_argument("cmd", choices=["install", "uninstall", "status"])
    ap.add_argument("--work", type=Path, default=None)
    ap.add_argument("--game", type=Path, default=None)
    a = ap.parse_args(argv)
    work = a.work or default_work()
    game = a.game or (config.GAME_DIR if is_game_dir(config.GAME_DIR) else config.find_game())
    try:
        if a.cmd == "install":
            do_install(work, game)
        elif a.cmd == "uninstall":
            do_uninstall(work)
        else:
            print(json.dumps({"work": str(work), "game": str(game), "installed": installed(work), "ready": ready(work)},
                             ensure_ascii=False))
    except RuntimeError as e:
        print(f"Помилка: {e}")
        return 1
    return 0
