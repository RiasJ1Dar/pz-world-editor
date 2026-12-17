@echo off
rem World Editor (Project Zomboid): creates .venv and installs the Python packages.
rem Needs Python 3.11+ (py launcher or python on PATH).
chcp 65001 >nul
cd /d "%~dp0"
set PY=py -3
%PY% --version >nul 2>&1 || set PY=python
%PY% -m venv .venv || goto :fail
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :fail
echo.
echo Done. Start the editor with WorldEditor.cmd
exit /b 0
:fail
echo Setup failed.
exit /b 1
