@echo off
setlocal
cd /d "%~dp0"
title SATVEX
if not exist "venv\Scripts\pythonw.exe" (
  echo SATVEX environment not found. Run SATVEX_Setup.bat first.
  pause
  exit /b 1
)
start "SATVEX" "venv\Scripts\pythonw.exe" "main.py"
