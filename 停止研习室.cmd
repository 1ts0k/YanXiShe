@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -X utf8 -m Scripts.launch --stop
if errorlevel 1 pause
