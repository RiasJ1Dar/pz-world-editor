"""Small Java programs of ours (pzwe/data/java) that ask the installed game's own libraries. The game is not started and
nothing of it is copied: its Java, its jar and its dll are used where they are."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from .config import GAME_DIR

CLASSES = Path(__file__).parent / "data" / "java"


def run(name: str, dll: str, data: bytes, timeout: float, memory: int = 256) -> bytes:
    """Class `name` with the library `dll` of the game: data goes in through a file, the answer comes back the same way."""
    java, jar, lib = GAME_DIR / "jre64" / "bin" / "java.exe", GAME_DIR / "projectzomboid.jar", GAME_DIR / dll
    for f in (java, jar, lib):
        if not f.is_file():
            raise ValueError(f"У грі немає файлу {f.name}: перевірте файли гри у Steam")
    with tempfile.TemporaryDirectory(prefix="pzwe-") as d:
        i, o = Path(d) / "in", Path(d) / "out"
        i.write_bytes(data)
        try:
            p = subprocess.run([str(java), f"-Xmx{memory}m", "--enable-native-access=ALL-UNNAMED", "-cp",
                                f"{CLASSES};{jar}", name, str(lib), str(i), str(o)], capture_output=True, timeout=timeout,
                               cwd=d, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise ValueError("Бібліотека гри не відповіла вчасно") from None
        if p.returncode or not o.is_file():
            last = p.stderr.decode("utf-8", "replace").strip().splitlines()[-1:]
            raise ValueError(f"Бібліотека гри не спрацювала (можливо, гра оновилася): {' '.join(last)[:200]}")
        return o.read_bytes()
