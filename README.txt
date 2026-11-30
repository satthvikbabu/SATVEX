SATVEX — OFFLINE PRODUCTIVITY ASSISTANT
======================================

This edition is designed for a Windows laptop with 16 GB RAM and no dedicated GPU.
It uses one local Ollama model (default: llama3.2). It is not a copy of ChatGPT and
will not match the capabilities of large cloud models. Its strength is combining
local chat with your local productivity workspace.

WHAT IS INCLUDED
----------------
- ChatGPT-inspired, SATVEX-branded chat screen, shown at startup
- Persistent conversations, recent chats, rename/delete, conversation search
- Chat transcript export
- Scrollbar, mouse-wheel scrolling and auto-scroll in long conversations
- Local Ollama chat with workspace context
- Local tasks, notes, reminders, calendar/events, daily planner and analytics
- Local memory that can be explicitly saved and deleted
- PDF, DOCX, TXT, Markdown and CSV document extraction
- CSV and XLSX data preview/analysis (first 100 rows; XLSX uses openpyxl)
- Study and coding prompt shortcuts
- Offline text-to-speech with pyttsx3 (when supported by Windows voices)
- Allow-listed application and website shortcuts
- Local SQLite database and database backup

IMPORTANT LIMITATIONS
---------------------
- AI chat requires Ollama and the selected model to be installed locally.
- Web search and live information require internet and open in your browser; this
  edition does not automatically browse/read web pages.
- Microphone speech recognition currently uses Google's online recognition service
  when the microphone feature is selected. Audio is sent to that service. It is
  not offline speech-to-text. Spoken replies use local pyttsx3.
- PDF/DOCX/CSV content is extracted locally and then sent to your local Ollama model.
- Image understanding, OCR, autonomous multi-agent workflows, Google Calendar sync,
  mobile sync and cloud sync are not included as working features in this edition.
- The local model's quality and speed depend on its size, quantization and your CPU.

INSTALLATION (ONE TIME)
-----------------------
1. Install Ollama for Windows.
2. Open Command Prompt and run: ollama pull llama3.2
3. Double-click SATVEX_Setup.bat and wait for completion.
4. Double-click Launch_SATVEX.bat.

UPGRADING WITHOUT LOSING YOUR DATA
----------------------------------
- Close SATVEX before copying files.
- Keep a backup of the whole data folder, especially data\satvex.db.
- When moving to a new SATVEX folder, copy your latest data\satvex.db into the
  new folder's data folder. Do not overwrite your latest database with an older one.
- Normal code-only updates do not require recreating the Python environment.

SUPPORTED LOCAL DATA
--------------------
Tasks, notes, reminders, memories, events and chat history are stored in
SATVEX\data\satvex.db on this computer.
