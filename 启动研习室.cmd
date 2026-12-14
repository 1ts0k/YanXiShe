@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto missing
if not exist "Frontend\dist\index.html" goto missing
".venv\Scripts\python.exe" -X utf8 -m Scripts.launch
if errorlevel 1 pause
exit /b
:missing
echo Please run setup.cmd first.
pause
