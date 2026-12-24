@echo off
setlocal
cd /d "%~dp0"
title Build SATVEX app
if not exist "venv\Scripts\python.exe" (
  echo Run SATVEX_Setup.bat first.
  pause
  exit /b 1
)
echo [1/3] Installing PyInstaller...
"venv\Scripts\python.exe" -m pip install --upgrade pyinstaller
if errorlevel 1 goto failed
echo [2/3] Building dist\SATVEX\SATVEX.exe - this can take 10-20 minutes...
"venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean satvex.spec
if errorlevel 1 goto failed
echo [3/3] Building the installer...
set ISCC=
for %%P in ("%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe") do if exist %%P set ISCC=%%P
if not defined ISCC (
  echo Inno Setup 6 was not found, so only the app folder was built: dist\SATVEX\SATVEX.exe
  echo Install Inno Setup from https://jrsoftware.org/isinfo.php and run this again for the installer.
  pause
  exit /b 0
)
%ISCC% installer.iss
if errorlevel 1 goto failed
echo.
echo Done: installer\SATVEX_Setup_6.1.2.exe
pause
exit /b 0
:failed
echo.
echo BUILD FAILED. Check the messages above.
pause
exit /b 1
