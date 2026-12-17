@echo off
rem Builds dist\PzWorldEditor.exe (needs setup.cmd first).
cd /d "%~dp0.."
.venv\Scripts\python.exe -m pip install -q -r build_exe\requirements-build.txt || exit /b 1
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --distpath dist --workpath build_exe\work build_exe\PzWorldEditor.spec
