@echo off
setlocal
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
  echo SATVEX environment not found. Run SATVEX_Setup.bat first.
  pause
  exit /b 1
)
echo Running SATVEX with a console so errors are visible. Log: data\satvex.log
"venv\Scripts\python.exe" main.py
pause
