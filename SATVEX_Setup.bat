@echo off
setlocal
cd /d "%~dp0"
title SATVEX Setup
 echo ==============================================
 echo                 SATVEX SETUP
 echo ==============================================
echo.
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found. Install Python 3.10+ and enable Add Python to PATH.
  pause
  exit /b 1
)
if not exist "venv\Scripts\python.exe" (
  echo Creating a private Python environment...
  python -m venv venv
  if errorlevel 1 goto failed
)
echo Installing required Python packages...
"venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed
"venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo.
echo Setup completed successfully.
echo Next: install Ollama, then run: ollama pull llama3.2
echo Finally double-click Launch_SATVEX.bat.
pause
exit /b 0
:failed
echo.
echo SETUP FAILED. Keep this window open and share the error above.
pause
exit /b 1
