@echo off
rem Редактор світу (Project Zomboid): відкриває вікно програми.
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
start "" "%~dp0.venv\Scripts\pythonw.exe" -I "%~dp0worldeditor.py" %*
