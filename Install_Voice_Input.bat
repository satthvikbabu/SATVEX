@echo off
setlocal
cd /d "%~dp0"
title SATVEX voice setup
if not exist "venv\Scripts\python.exe" (
  echo Run SATVEX_Setup.bat first.
  pause
  exit /b 1
)
echo Installing microphone support (PyAudio)...
"venv\Scripts\python.exe" -m pip install --upgrade PyAudio
if errorlevel 1 (
  echo.
  echo PyAudio could not be installed for this Python version.
  echo Voice input will remain unavailable, but text chat and spoken replies still work.
  pause
  exit /b 1
)
echo.
echo Offline speech recognition (faster-whisper) keeps your voice on this PC.
echo It downloads about 200 MB now, plus a 75-250 MB model the first time you use the Mic.
choice /c YN /m "Install offline speech recognition"
if errorlevel 2 goto done
"venv\Scripts\python.exe" -m pip install --upgrade faster-whisper
if errorlevel 1 (
  echo faster-whisper could not be installed. SATVEX will use Google online recognition instead.
)
:done
echo.
echo Voice setup finished. Restart SATVEX, then click Mic (or press Ctrl+M).
echo Choose your microphone and recognition engine in Settings.
pause
