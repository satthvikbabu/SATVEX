<div align="center">

<img src="assets/satvex_logo.png" alt="SATVEX logo" width="110">

# SATVEX

**Your work. Your intelligence.**
An offline, privacy-first AI productivity assistant for Windows: an agent that plans your work, chat over your own documents, a lecture recorder, study cards, voice and image generation, all running on your own computer.

![Version](https://img.shields.io/badge/version-6.1.2-315efb)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6?logo=windows&logoColor=white)
![AI](https://img.shields.io/badge/AI-Ollama%20%C2%B7%20Qwen3%204B-black)
![Images](https://img.shields.io/badge/images-Stable%20Diffusion%20Turbo-8A2BE2)
![Tests](https://img.shields.io/badge/tests-60%20passing-238636)

</div>

---

## Why SATVEX?

Most AI assistants send everything you type to a server. **SATVEX doesn't.** The language model runs locally
through [Ollama](https://ollama.com), images are generated on your CPU, and your tasks, notes and chats live in a
single SQLite file on your PC. No account, no subscription, no GPU required.
The internet is used only when you ask for it (a web lookup, a link, a YouTube video, the weather), and one
switch in Settings turns it off completely.

## Features

| Area | What you get |
|---|---|
| 🤖 **Agent mode** | "Plan my exam week" → proposed tasks, calendar blocks and reminders that you review and approve with one click (`/plan ...` in chat) |
| 📚 **My Documents** | Index folders of PDFs, Word and text files, ask questions across all of them, and get answers with file and page sources (keyword + meaning-based search) |
| 🎙️ **Lecture & meeting recorder** | Record, transcribe offline with Whisper, get Markdown notes and turn action items into tasks |
| 🖼️ **Screenshot understanding** | Paste a screenshot (Ctrl+V) or a photo and ask "what's this error?". Read locally by a vision model |
| ⚡ **Quick Ask + tray** | **Ctrl+Shift+Space** from any app opens a quick-ask box; SATVEX lives in the system tray so reminders always fire |
| ☀️ **Daily briefing** | Every morning: schedule, priorities, habits, cards due and a suggested time-blocked plan |
| 🗂️ **Study Cards** | AI-made flashcards from any topic, notes or file, with spaced repetition (SM-2) |
| 🔥 **Habits & recurring reminders** | Daily habit streaks; reminders every day, weekday, week or month |
| 🧠 **Fast / Smart models** | Switch each chat between Qwen3 4B (fast) and Qwen3 8B (smarter) |
| 🌐 **Internet, when you ask** | Web lookups with sources (Wikipedia, news, instant answers), summaries of any link or YouTube video, `/error` search on Stack Overflow, and weather. Off with one switch |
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
1. Install [Ollama](https://ollama.com) and download the models:
   ```powershell
   ollama pull qwen3:4b-instruct     # required: chat (2.5 GB)
   ollama pull nomic-embed-text      # optional: document search by meaning (274 MB)
   ollama pull qwen2.5vl:3b          # optional: screenshots and photos (3.2 GB)
   ollama pull qwen3:8b              # optional: Smart mode (5.2 GB)
   ```
2. Run `SATVEX_Setup_6.1.2.exe` from the [Releases](../../releases) page. No admin rights are needed.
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
| RAM | 8 GB | 16 GB (Smart mode, vision or image generation) |
| Disk | 4 GB | 20 GB with all optional models |
| GPU | Not required | Not required |
| Python (source only) | 3.10 | 3.12 / 3.13 |

Measured on an Intel i7-13620H laptop (CPU only): first chat token ≈ 3.5 s, ~16 tokens/s.
Agent plan ≈ 30-50 s · screenshot question ≈ 45 s · 5 flashcards ≈ 15 s · indexing ≈ 1-2 s per file.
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
├── ai/                  assistant (Ollama), agent planner, commands, context, natural-language time parser
├── features/            tasks, notes, reminders, events, habits, memory, chats, files, document library,
│                        recorder, study cards, voice, image generation, tray icon, settings
├── ui/                  chat, pages, agent/documents/recorder/study/habits, tools, settings, Image Studio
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
| `Ctrl+Shift+Space` | Quick Ask from any program |
| `Ctrl+V` (in chat) | Paste a screenshot to ask about it |
| `/web`, `/news`, `/error`, `/weather` | Internet commands in chat (or just paste a link) |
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
.\build_app.bat                      # build dist\SATVEX\SATVEX.exe and installer\SATVEX_Setup_6.1.2.exe
dist\SATVEX\SATVEX.exe --selftest    # verify a build (results in data\selftest.txt)
```
Building the installer needs [Inno Setup 6](https://jrsoftware.org/isinfo.php).

📘 **New to the code?** [`docs/SATVEX_Complete_Guide.pdf`](docs/SATVEX_Complete_Guide.pdf) explains every
file line by line, with beginner lessons on Python, SQL, Tkinter and threads and a step-by-step rebuild plan.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Ollama is not running" | Start the Ollama app (system tray) |
| "Model not installed" | `ollama pull <model name shown in the message>` |
| Ctrl+Shift+Space does nothing | Another program uses it; check Settings → Background, then restart SATVEX |
| Mic button reports PyAudio missing | Run `Install_Voice_Input.bat` |
| Image Studio asks to install | Run `Install_Image_Generation.bat` (source) or use the installer build |
| Anything else | See `data\satvex.log` or run `Launch_SATVEX_Debug.bat` |

## Roadmap
- [x] Agent mode, My Documents, recorder, tray + Quick Ask, vision, study cards, habits (6.0)
- [x] Web lookups, link and YouTube summaries, error search, weather (6.1)
- [ ] Agent that can also edit and reschedule existing items
- [ ] Phone access over the local network
- [ ] Calendar import/export (.ics)

See [CHANGELOG.md](CHANGELOG.md) for the full history.

## Built with
Python · Tkinter · SQLite · [Ollama](https://ollama.com) · [Qwen3](https://github.com/QwenLM/Qwen3) ·
[Diffusers](https://github.com/huggingface/diffusers) · [SD-Turbo](https://huggingface.co/stabilityai/sd-turbo) ·
pyttsx3 · SpeechRecognition · faster-whisper · PyInstaller · Inno Setup

## Author
[@satthvikbabu](https://github.com/satthvikbabu) · built with Python and a lot of curiosity.
