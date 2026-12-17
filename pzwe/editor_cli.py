"""Running the editor's own command-line modes (no window)."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .config import WORLDED_EXE, TILEZED_EXE, EDITOR_ROOT


def run_worlded(args: list[str], timeout: int = 900) -> dict:
    if not WORLDED_EXE.exists():
        raise FileNotFoundError(f"PZWorldEd.exe not found at {WORLDED_EXE}")
    proc = subprocess.run(
        [str(WORLDED_EXE), *args], cwd=str(WORLDED_EXE.parent),
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    lines = [l for l in (proc.stdout + proc.stderr).splitlines() if l.strip()]
    interesting = [l for l in lines if "[INFO]" not in l or "LOT source" in l or "Logging to" in l
                   or "completed" in l.lower() or "failed" in l.lower()]
    return {"exit_code": proc.returncode, "ok": proc.returncode == 0, "log": interesting[-40:]}


def lot_sources(directory, mode: str, tiledefs: list[str] | None = None,
                overrides: list[str] | None = None) -> dict:
    """mode: export | import | rebuild (import with navigation recalculation)."""
    d = str(Path(directory).resolve())
    if mode == "export":
        args = [f"--export-lot-sources={d}"]
    elif mode == "import":
        args = [f"--import-lot-sources={d}"]
    elif mode == "rebuild":
        args = [f"--rebuild-lot-source-navigation={d}"]
        args += [f"--source-tiledef={t}" for t in (tiledefs or [])]
        args += [f"--source-override={o}" for o in (overrides or [])]
    else:
        raise ValueError("mode must be export, import or rebuild")
    return run_worlded(args)


def versions() -> dict:
    out = {"editor_root": str(EDITOR_ROOT), "worlded": str(WORLDED_EXE), "exists": WORLDED_EXE.exists()}
    build = EDITOR_ROOT / "RELEASE_CHANGELOG.md"
    if TILEZED_EXE.exists():
        try:
            p = subprocess.run([str(TILEZED_EXE), "--version"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=60,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            for l in (p.stdout + p.stderr).splitlines():
                if "Application Build" in l or "Map Editor" in l:
                    out.setdefault("version_lines", []).append(l.split("] ", 2)[-1])
        except Exception as ex:  # noqa: BLE001
            out["version_error"] = str(ex)
    out["changelog"] = str(build) if build.exists() else None
    return out
