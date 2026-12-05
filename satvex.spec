# PyInstaller build recipe for SATVEX.exe  -  used by build_app.bat
# Produces dist\SATVEX\ (a folder app; the installer packs it into SATVEX_Setup.exe).
from PyInstaller.utils.hooks import collect_all, copy_metadata
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                 VarFileInfo, VarStruct, VSVersionInfo)

APP_VERSION = (6, 1, 0, 0)

datas = [("assets", "assets")]
binaries = []
hiddenimports = ["pyttsx3.drivers", "pyttsx3.drivers.sapi5", "pythoncom", "pywintypes", "win32clipboard",
                 "plyer.platforms.win.notification", "PIL.ImageTk", "PIL.ImageGrab", "pyaudio",
                 "win32gui", "win32api", "win32con"]

OPTIONAL = ("faster_whisper", "ctranslate2", "onnxruntime", "av")  # offline speech: bundled only if installed
for package in ("ollama", "pyttsx3", "comtypes", "speech_recognition", "diffusers", "transformers", "tokenizers",
                "safetensors", "huggingface_hub", "accelerate", "kernels", "youtube_transcript_api") + OPTIONAL:
    try:
        d, b, h = collect_all(package)
    except Exception:
        if package in OPTIONAL:
            continue
        raise
    datas += d
    binaries += b
    hiddenimports += h

# transformers/diffusers check installed package versions at import time -> ship their metadata.
for dist in ("torch", "transformers", "diffusers", "tokenizers", "huggingface-hub", "safetensors", "accelerate",
             "numpy", "tqdm", "regex", "requests", "packaging", "filelock", "pyyaml", "pillow", "fsspec",
             "ollama", "httpx", "pydantic", "jinja2", "SpeechRecognition", "pyttsx3"):
    try:
        datas += copy_metadata(dist)
    except Exception:
        pass

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["matplotlib", "pandas", "IPython", "pytest", "tensorboard", "torchvision", "torchaudio",
              "tests", "notebook", "jupyter"],
    noarchive=False,
)
pyz = PYZ(a.pure)

version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=APP_VERSION, prodvers=APP_VERSION),
    kids=[StringFileInfo([StringTable("040904B0", [
        StringStruct("CompanyName", "SATVEX"),
        StringStruct("FileDescription", "SATVEX - offline productivity assistant"),
        StringStruct("FileVersion", ".".join(map(str, APP_VERSION))),
        StringStruct("InternalName", "SATVEX"),
        StringStruct("OriginalFilename", "SATVEX.exe"),
        StringStruct("ProductName", "SATVEX"),
        StringStruct("ProductVersion", ".".join(map(str, APP_VERSION[:3]))),
    ])]), VarFileInfo([VarStruct("Translation", [1033, 1200])])],
)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SATVEX",
    icon="assets\\satvex.ico",
    console=False,
    upx=False,
    version=version_info,
)
coll = COLLECT(exe, a.binaries, a.datas, name="SATVEX", upx=False)
