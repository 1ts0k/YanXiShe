@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -m ensurepip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto fail
if not exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" ".venv\Scripts\python.exe" -m playwright install chromium
if errorlevel 1 goto fail
call npm.cmd --prefix Frontend ci
if errorlevel 1 goto fail
call npm.cmd --prefix Frontend run build
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -X utf8 -m Scripts.study status
if errorlevel 1 goto fail
echo Ready.
pause
exit /b
:fail
echo Setup failed.
pause
exit /b 1
