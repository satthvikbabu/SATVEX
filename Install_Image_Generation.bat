@echo off
setlocal
cd /d "%~dp0"
title SATVEX image generation setup
if not exist "venv\Scripts\python.exe" (
  echo Run SATVEX_Setup.bat first.
  pause
  exit /b 1
)
echo ==============================================
echo        SATVEX IMAGE GENERATION SETUP
echo ==============================================
echo This installs PyTorch for processors without a GPU plus Hugging Face Diffusers,
echo about 1 GB in total. The image model, Stable Diffusion Turbo, about 2.6 GB,
echo downloads into data\models the first time you generate an image.
echo Everything runs on this PC; no graphics card is needed.
echo.
choice /c YN /m "Continue"
if errorlevel 2 exit /b 0
echo.
echo Installing PyTorch - CPU version...
"venv\Scripts\python.exe" -m pip install --upgrade torch --index-url https://download.pytorch.org/whl/cpu
if errorlevel 1 goto failed
echo Installing Diffusers and helpers...
"venv\Scripts\python.exe" -m pip install --upgrade "diffusers<1.0" transformers accelerate safetensors pillow
if errorlevel 1 goto failed
echo.
choice /c YN /m "Download the image model now (about 2.6 GB) so the first image is quick"
if errorlevel 2 goto done
"venv\Scripts\python.exe" -c "from features import imagegen; imagegen._load(print); print('Model ready.')"
if errorlevel 1 echo Model download failed. It will be retried when you generate your first image.
:done
echo.
echo Image generation installed. Start SATVEX and open Image Studio,
echo or type "draw a ..." in chat.
pause
exit /b 0
:failed
echo.
echo INSTALL FAILED. Keep this window open and share the error above.
pause
exit /b 1
