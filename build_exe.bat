@echo off
setlocal
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
  echo Run SATVEX_Setup.bat first.
  pause
  exit /b 1
)
echo Installing PyInstaller...
"venv\Scripts\python.exe" -m pip install --upgrade pyinstaller
if errorlevel 1 goto failed
echo Building SATVEX Windows application...
"venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --onedir --name SATVEX --icon "assets\satvex.ico" --add-data "assets;assets" --collect-all ollama --collect-all pyttsx3 --collect-all comtypes --collect-all speech_recognition --hidden-import pyttsx3.drivers.sapi5 --hidden-import pythoncom --hidden-import pywintypes main.py
if errorlevel 1 goto failed
if not exist "dist\SATVEX\data" mkdir "dist\SATVEX\data"
if exist "data\satvex.db" copy /Y "data\satvex.db" "dist\SATVEX\data\satvex.db" >nul
copy /Y "Launch_SATVEX.bat" "dist\SATVEX\Launch_SATVEX.bat" >nul
echo.
echo Build complete: dist\SATVEX\SATVEX.exe
echo Keep the complete dist\SATVEX folder together when moving the app.
echo Ollama and the llama3.2 model are still installed separately.
echo.
pause
exit /b 0
:failed
echo.
echo Build failed. Check the error above.
pause
exit /b 1
