<div align="center">

<img src="assets/satvex_logo.png" alt="SATVEX logo" width="110">

# SATVEX

**Your work. Your intelligence.**
An offline, privacy-first AI productivity assistant for Windows: chat, tasks, notes, reminders, documents, voice and image generation, all running on your own computer.

![Version](https://img.shields.io/badge/version-5.1-315efb)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6?logo=windows&logoColor=white)
![AI](https://img.shields.io/badge/AI-Ollama%20%C2%B7%20Qwen3%204B-black)
![Images](https://img.shields.io/badge/images-Stable%20Diffusion%20Turbo-8A2BE2)
![Tests](https://img.shields.io/badge/tests-27%20passing-238636)

</div>

---

## Why SATVEX?

Most AI assistants send everything you type to a server. **SATVEX doesn't.** The language model runs locally
through [Ollama](https://ollama.com), images are generated on your CPU, and your tasks, notes and chats live in a
single SQLite file on your PC. No account, no subscription, no GPU required.

## Features

| Area | What you get |
|---|---|
| 💬 **AI Chat** | Streaming replies with Markdown, code blocks, Stop / Regenerate / Copy / Read aloud, searchable chat history, export to Markdown |
| ✅ **Natural-language commands** | `add task finish report by friday high priority` · `remind me to call mom tomorrow at 6pm` · `remember that I prefer Python examples`. Deletes always ask for confirmation |
| 🗂️ **Workspace** | Dashboard, Tasks (priorities, deadlines, filters), Notes (live search, "Ask AI"), Reminders with desktop alerts and snooze, Calendar, Daily Planner with time blocks, Analytics |
| 🧠 **AI Memory** | Facts you ask SATVEX to remember are used to personalise every answer |
| 📄 **File & Data Assistant** | Chat about PDF, Word, TXT, Markdown, Python, JSON, CSV and Excel files. Spreadsheet statistics are computed exactly by SATVEX, not guessed by the model |
| 🎨 **Image Studio** | Text-to-image with Stable Diffusion Turbo on the CPU: 9 styles, 4 sizes, quality steps, seeds, variations, gallery, save as PNG/JPG, copy to clipboard. Or just type `draw a fox in a library` in chat |
| 🎙️ **Voice** | Speak to SATVEX (offline Whisper or Google) and hear replies with Windows voices |
| 🔒 **Reliability** | Automatic daily backups (last 7 kept), schema migrations, logging, 27 unit tests, a self-test for the packaged app |

## Quick start

### Option A: install the app (recommended)
1. Install [Ollama](https://ollama.com) and download the model:
   ```powershell
   ollama pull qwen3:4b-instruct
   ```
2. Run `SATVEX_Setup_5.1.exe` from the [Releases](../../releases) page. No admin rights are needed.
3. Open **SATVEX** from the Start menu or desktop.

### Option B: run from source
```powershell
git clone https://github.com/satthvikbabu/SATVEX.git
cd SATVEX
.\SATVEX_Setup.bat            # creates venv\ and installs the packages
.\Launch_SATVEX.bat           # starts SATVEX
```
Optional extras:
```powershell
.\Install_Voice_Input.bat         # microphone + offline speech recognition
.\Install_Image_Generation.bat    # PyTorch (CPU) + Diffusers, ~1 GB; model ~2.6 GB on first use
```

## Requirements

| | Minimum | Recommended |
|---|---|---|
| OS | Windows 10 (64-bit) | Windows 11 |
| RAM | 8 GB | 16 GB (chat + image generation together) |
| Disk | 4 GB | 10 GB with image generation |
| GPU | Not required | Not required |
| Python (source only) | 3.10 | 3.12 / 3.13 |

Measured on an Intel i7-13620H laptop (CPU only): first chat token ≈ 3.5 s, ~16 tokens/s.
512×512 image: 8 s (1 step), 12 s (2 steps), 17 s (4 steps).

## How it works

```
 Tkinter UI (main.py, ui/)  ──►  AI layer (ai/)  ──►  Ollama · Qwen3 4B  (localhost:11434)
          │                           │
          └──────────►  Features (features/)  ──►  SQLite  (data/satvex.db)
                                      └──────────►  Stable Diffusion Turbo  (data/models)
```

- **Fast path first:** common commands are recognised instantly with local patterns. The model is only asked to
  classify messages that look like commands, using JSON mode at temperature 0, and the result is validated.
- **Responsive UI:** AI replies, image generation and voice run on worker threads and talk to the Tk main thread
  through a queue, so the window never freezes and everything can be stopped with **Esc**.
- **Safe by design:** parameterised SQL everywhere, no wildcard deletes, destructive actions need confirmation,
  and Quick Controls can only open a fixed list of apps and sites.

## Project structure

```
SATVEX/
├── main.py              app window, sidebar, event pump, reminders, self-test
├── database.py          data location, connections, migrations, backups
├── ai/                  assistant (Ollama), commands, context, natural-language time parser
├── features/            tasks, notes, reminders, events, memory, chats, files, voice, image generation, settings
├── ui/                  chat, pages, tools, settings, Image Studio, theme, widgets
├── tests/               unit tests (python -m unittest discover -s tests -v)
├── assets/              icons and logo
├── satvex.spec          PyInstaller recipe for SATVEX.exe
├── installer.iss        Inno Setup recipe for the Windows installer
└── *.bat                setup, launch, tests and build scripts
```

## Keyboard shortcuts

| Keys | Action |
|---|---|
| `Enter` / `Shift+Enter` | Send / new line |
| `Ctrl+N` | New chat |
| `Ctrl+K` | Search conversations |
| `Ctrl+M` | Talk (microphone) |
| `Ctrl+Enter` | Generate image (Image Studio) |
| `Esc` | Stop reply, speech or image generation |

## Your data

| What | Installed app | Running from source |
|---|---|---|
| Database, backups, images, log | `%LOCALAPPDATA%\SATVEX\data` | `data\` |
| Chat model | Managed by Ollama | Managed by Ollama |

Uninstalling SATVEX keeps your data. Back up anytime from **Settings & Backup**.

## Development

```powershell
.\Run_Tests.bat                      # run all unit tests
.\Launch_SATVEX_Debug.bat            # run with a console to see errors
.\build_app.bat                      # build dist\SATVEX\SATVEX.exe and installer\SATVEX_Setup_5.1.exe
dist\SATVEX\SATVEX.exe --selftest    # verify a build (results in data\selftest.txt)
```
Building the installer needs [Inno Setup 6](https://jrsoftware.org/isinfo.php).

📘 **New to the code?** [`docs/SATVEX_Complete_Guide.pdf`](docs/SATVEX_Complete_Guide.pdf) explains every
file line by line, with beginner lessons on Python, SQL, Tkinter and threads and a step-by-step rebuild plan.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Ollama is not running" | Start the Ollama app (system tray) |
| "Model not installed" | `ollama pull qwen3:4b-instruct` |
| Mic button reports PyAudio missing | Run `Install_Voice_Input.bat` |
| Image Studio asks to install | Run `Install_Image_Generation.bat` (source) or use the installer build |
| Anything else | See `data\satvex.log` or run `Launch_SATVEX_Debug.bat` |

## Roadmap
- [ ] Agent mode: turn "plan my exam week" into tasks, reminders and calendar blocks
- [ ] Meeting and lecture notes: record, transcribe offline, summarise into tasks
- [ ] System-tray icon and global quick-ask hotkey
- [ ] Recurring reminders

See [CHANGELOG.md](CHANGELOG.md) for the full history.

## Built with
Python · Tkinter · SQLite · [Ollama](https://ollama.com) · [Qwen3](https://github.com/QwenLM/Qwen3) ·
[Diffusers](https://github.com/huggingface/diffusers) · [SD-Turbo](https://huggingface.co/stabilityai/sd-turbo) ·
pyttsx3 · SpeechRecognition · faster-whisper · PyInstaller · Inno Setup

## Author
[@satthvikbabu](https://github.com/satthvikbabu) · built with Python and a lot of curiosity.
