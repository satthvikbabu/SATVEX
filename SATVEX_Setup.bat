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
  echo Python was not found. Install Python 3.10 or newer from python.org
  echo and tick "Add Python to PATH" during installation.
  pause
  exit /b 1
)
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
  echo SATVEX needs Python 3.10 or newer. Your version:
  python --version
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
echo Installing microphone support (PyAudio)...
"venv\Scripts\python.exe" -m pip install PyAudio
if errorlevel 1 (
  echo PyAudio could not be installed. Text chat and spoken replies still work.
  echo Voice input will be unavailable until Install_Voice_Input.bat succeeds.
)
if not exist "data" mkdir "data"
echo.
where ollama >nul 2>nul
if errorlevel 1 (
  echo NOTE: Ollama was not found. Install it from https://ollama.com then run:
  echo        ollama pull qwen3:4b-instruct
) else (
  echo Ollama found. If you have not done so yet, run:  ollama pull qwen3:4b-instruct
)
echo.
echo Setup completed successfully.
echo Optional: run Install_Voice_Input.bat for OFFLINE speech recognition.
echo Then double-click Launch_SATVEX.bat.
pause
exit /b 0
:failed
echo.
echo SETUP FAILED. Keep this window open and share the error above.
pause
exit /b 1
