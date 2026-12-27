# Changelog

## 6.1.3 - Up-to-date answers without extra clicks
- Questions about present-day facts (news, prices, scores, who holds a post now, new releases, years from 2026)
  are looked up online automatically when Internet is on, even if the Web button is off.
- SATVEX starts Ollama (the program that runs the Qwen models) hidden in the background if it isn't running.
- 1 new test (61 in total).

## 6.1.2 - Knows which model it is
- SATVEX now tells the AI which model it runs on, so "which model are you?" answers
  "qwen3:4b-instruct" (or your chosen model) instead of wrongly saying "Ollama".
- 1 new test (60 in total).

## 6.1.1 - More accurate web answers
- Chatty questions are rewritten into a proper search, using the conversation for context
  ("what movies release in dec?" after talking about Telugu films -> "Telugu movies released December 2026").
- Unrelated results are thrown away instead of being given to the AI.
- If nothing relevant is found for a recent-events question, SATVEX says so instead of letting the model guess.
- Wikipedia tables are read row by row with their dates (e.g. film release lists), and footnotes are skipped.
- Sources are shown even when you stop a reply.
- 4 new tests (59 in total).

## 6.1 - Internet features (only when you ask)
- **Web lookups**: `search the web for ...`, `look up ...`, or the **🌐 Web** button. Answers use Wikipedia,
  DuckDuckGo Instant Answers and Google News, with numbered sources.
- **News**: `news about ISRO` gives the latest headlines with dates and sources.
- **Link summaries**: paste any web page or online PDF link to get a summary, or ask a question about it.
- **YouTube summaries**: paste a video link to get an overview and key points with timestamps (from the captions).
- **Error search**: `/error <message>` finds similar Stack Overflow questions and explains the fix.
- **Weather**: `weather`, `weather in Chennai`, `will it rain today`; also in the daily briefing (set your city
  in Settings → Internet).
- Web addresses in replies are clickable. The master **Allow internet features** switch is in Settings.
- SATVEX identifies itself honestly to web services, uses only free sources that allow apps, and treats
  web text as information only (it never acts on instructions found in pages).
- 11 new tests (55 in total).

## 6.0 - Agent, documents, recorder and more
- **Agent mode**: describe a goal ("plan my exam week") and SATVEX proposes tasks, calendar blocks and reminders.
  You tick what you want before anything is created. Page *Agent*, or `/plan ...` in chat.
- **My Documents**: index folders of PDF/Word/text files and ask questions across all of them. Answers cite the
  file and page. Keyword (BM25) + meaning-based search with `nomic-embed-text`. `📚 Docs` button in chat.
- **Meeting & lecture recorder**: record the mic, transcribe offline with Whisper, get Markdown notes and
  turn action items into tasks.
- **Natural memory**: "my name is ...", "I study ...", "what's my name?" work, and the model no longer
  pretends to remember things it hasn't saved.
- **System tray + Quick Ask**: closing the window keeps SATVEX running (reminders keep working);
  **Ctrl+Shift+Space** opens a Quick Ask box from any program.
- **Screenshot / photo understanding**: paste a screenshot (Ctrl+V) or attach an image; read by `qwen2.5vl:3b`.
- **Study Cards**: AI-generated flashcards from a topic, notes or a file, reviewed with SM-2 spaced repetition.
- **Recurring reminders** (daily / weekdays / weekly / monthly) and a **Habits** page with streaks.
- **Fast / Smart model switch** per chat (Qwen3 4B or Qwen3 8B).
- **Daily briefing**: schedule, priorities, habits, flashcards and a suggested plan. Automatic on the first
  start of the day, from the Dashboard, the tray menu, or by saying "good morning".
- Database migration 4. 17 new tests (44 in total). Self-test checks the new models and modules.

## 5.1 - Image generation + Windows app
- **Windows installer** (`SATVEX_Setup_5.1.exe`, built with `build_app.bat`): Start menu/desktop shortcuts,
  optional start-with-Windows, uninstaller, per-user install without admin rights. The installed app keeps
  data in %LOCALAPPDATA%\SATVEX\data. Image generation is bundled. `--selftest` checks a build.
- New **Image Studio**: local text-to-image with Stable Diffusion Turbo on the CPU (no GPU needed),
  offline after a one-time ~2.6 GB model download. Styles, sizes, quality steps, seeds, progress bar,
  Stop, "Improve prompt with AI", variations, save as PNG/JPG, copy to clipboard, gallery with delete.
- Chat command: `draw ...`, `generate an image of ...`, `/image ...` - the image appears inline in the chat.
- Optional installer `Install_Image_Generation.bat` (PyTorch CPU + Diffusers). Without it SATVEX
  explains how to install and everything else works as before.
- Database migration 3 adds the images gallery table. Esc now also stops image generation.

## 5.0 — Stability, voice and workspace upgrade

### Bug fixes
- **Voice input never reached the chat box** (and Study/Coding/Data/File assistants crashed):
  `Text.insert(0, ...)` is invalid for multi-line Text widgets — now `"1.0"`.
- **Chat could delete tasks/notes by accident**: an empty title matched every row
  (`LIKE '%%'`), and questions such as "how do I delete a file?" could be classified as
  commands. Searches now ignore empty titles, use literal matching, commands are only
  recognised when phrased as commands, and **all deletes from chat ask for confirmation**.
- File Assistant joined PDF/DOCX pages with a literal `\n` (backslash-n) — fixed.
- Replies were saved to the wrong conversation if you switched chats while streaming — each
  request now remembers its own conversation.
- Speech-output errors were injected into the AI queue and could end the next reply early;
  overlapping speech threads crashed pyttsx3. Speech now runs on one dedicated thread with a queue
  and can be stopped.
- Long documents silently overflowed Ollama's default context and pushed out the system prompt —
  context size is now 8192 (configurable).
- Microphone was hard-coded to device index 1 — now uses the system default or the one you pick.
- PyAudio was never installed by setup — setup now installs it.
- An empty "New chat" was created on every launch/visit — conversations are created on the first message
  and leftover empty ones are cleaned up.
- Only the chat page could scroll — every page (and the sidebar) now scrolls with the mouse wheel.
- Reminders from chat couldn't resolve "tomorrow" (the model didn't know today's date) and past/invalid
  times raised raw errors — natural-language times are parsed locally and validated.
- "Remember ..." was checked after a model call and caught questions like "remember when..." — fixed.
- Start-with-Windows wrote a broken command for the .exe build — fixed (and uses pythonw for source runs).
- Reminder fallback created a second Tk root — replaced by an in-app reminder popup with Snooze.
- Big CSV/XLSX files were fully loaded before trimming — files are streamed.
- Database connections were never closed (file locks on Windows) — fixed with a closing context manager.
- Calendar events couldn't be deleted — fixed.
- Inconsistent button labels ("Speak" vs "Mic", "Send ↑" vs "Send") — fixed.
- `build_exe.bat` copied a launcher that cannot work inside the build — fixed.

### New features
- Markdown rendering of replies (headings, lists, bold, inline code, code blocks).
- Stop (Esc), Regenerate, Copy and Read-aloud for replies; Ollama status indicator.
- Files attached to conversations (PDF, DOCX, TXT, MD, CSV, XLSX, PY, JSON) with follow-up questions.
- Data Analyst computes exact statistics over the whole file.
- Offline speech recognition with faster-whisper (optional), microphone picker, speech rate.
- Natural-language dates everywhere: "tomorrow 9am", "friday at 5pm", "in 20 minutes".
- Task editing, filters, deadlines quick-pick, overdue highlighting; note editing, live search, "Ask AI".
- Reminder popup with Snooze 10 min / 1 hour.
- Dashboard "Today" agenda, calendar grouped by day, smarter planner with breaks, analytics bars.
- Settings: model picker, context size, temperature, voice options, auto daily backups.
- Keyboard shortcuts, high-DPI support, window sized to fit the screen.
- Logging to `data\satvex.log`, error dialogs instead of silent failures.

### Internal
- `main.py` split into `ui/` modules; schema migrations via `PRAGMA user_version`;
  unused pandas/matplotlib dependencies removed; unit tests added (`Run_Tests.bat`).
