"""Start «Редактор світу» (the window). Run: .venv\\Scripts\\python.exe -I worldeditor.py [--no-window]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pzwe.app import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
