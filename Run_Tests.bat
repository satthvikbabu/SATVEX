@echo off
setlocal
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
  echo Run SATVEX_Setup.bat first.
  pause
  exit /b 1
)
echo Running tests...
"venv\Scripts\python.exe" -m unittest discover -s tests -v
pause
