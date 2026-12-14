@echo off
cd /d "%~dp0"
echo This starts cloud Codex using your ChatGPT account and quota.
echo Each new job must also be approved on the local dashboard.
choice /C YN /N /M "Continue? [Y/N] "
if errorlevel 2 exit /b
".venv\Scripts\python.exe" -X utf8 -m Workers.runner --allow-cloud --require-approval
pause
