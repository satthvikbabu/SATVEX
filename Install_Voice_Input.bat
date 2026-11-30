@echo off
setlocal
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
  echo Run SATVEX_Setup.bat first.
  pause
  exit /b 1
)
echo Installing optional microphone support (PyAudio)...
"venv\Scripts\python.exe" -m pip install PyAudio
if errorlevel 1 (
  echo.
  echo PyAudio could not be installed for this Python version.
  echo Voice input will remain unavailable, but text chat and voice replies still work.
  pause
  exit /b 1
)
echo Microphone support installed. Restart SATVEX before using Speak.
pause
