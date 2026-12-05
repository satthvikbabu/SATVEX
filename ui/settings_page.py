"""Settings & Backup page."""
import logging
import os
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import database
from ai import assistant
from features import voice
from features.settings import get_setting, set_setting
from ui.theme import BG, CARD, ERR, FONT, GREEN, GREY, MUTED, OK, RED, SLATE, WHITE
from ui.widgets import alive, button

log = logging.getLogger("satvex.settings")

ENGINES = [("auto", "Auto - offline Whisper if installed, otherwise Google"),
           ("whisper", "Offline - Whisper (private, no internet)"),
           ("google", "Online - Google (audio is sent to Google)")]


class SettingsMixin:
    def _settings_card(self, title, subtitle=None):
        box = tk.Frame(self.body, bg=CARD)
        box.pack(fill="x", padx=36, pady=6)
        tk.Label(box, text=title, fg=WHITE, bg=CARD, font=(FONT, 13, "bold")).pack(anchor="w", padx=16, pady=(14, 2))
        if subtitle:
            tk.Label(box, text=subtitle, fg=MUTED, bg=CARD, font=(FONT, 9), justify="left", wraplength=720).pack(anchor="w", padx=16, pady=(0, 6))
        return box

    def _settings_row(self, box, label):
        row = tk.Frame(box, bg=CARD)
        row.pack(fill="x", padx=16, pady=5)
        tk.Label(row, text=label, fg=WHITE, bg=CARD, font=(FONT, 10), width=22, anchor="w").pack(side="left")
        return row

    def show_settings(self):
        self.clear(page="settings")
        self.heading("Settings & Backup", "Make SATVEX work the way you do. Click Save settings when you're done.")
        values = {}

        # ---------------------------------------------------------------- AI
        box = self._settings_card("AI engine", "SATVEX chats through Ollama on this computer. Smaller models are faster; "
                                               "larger context lets it read longer documents but uses more RAM.")
        row = self._settings_row(box, "Model")
        model = ttk.Combobox(row, values=[get_setting("model")], width=30)
        model.set(get_setting("model"))
        model.pack(side="left")
        status = tk.Label(box, text="", fg=MUTED, bg=CARD, font=(FONT, 9), anchor="w")

        def refresh_models():
            status.configure(text="Checking Ollama...", fg=MUTED)

            def run():
                try:
                    names = assistant.list_models()
                    msg, color = (f"Ollama is running - {len(names)} model(s) installed.", OK) if names else \
                        ("Ollama is running but no models are installed. Run: ollama pull qwen3:4b-instruct", ERR)
                except Exception:
                    names, msg, color = [], "Ollama is not running. Start the Ollama app.", ERR
                # Tk must only be touched from the main thread: hand the update to the UI queue.
                def apply():
                    if alive(model):
                        model.configure(values=names or [model.get()])
                        status.configure(text=msg, fg=color)
                    for key in ("smart_model", "vision_model", "embed_model"):
                        if key in values and alive(values[key]):
                            values[key].configure(values=names or [values[key].get()])
                self.ui_queue.put(("call", apply))
            threading.Thread(target=run, daemon=True).start()
        button(row, "Refresh list", refresh_models, GREY, small=True).pack(side="left", padx=8)
        status.pack(fill="x", padx=16)
        values["model"] = model

        row = self._settings_row(box, "Context size (tokens)")
        ctx = ttk.Combobox(row, values=["4096", "8192", "16384"], state="readonly", width=10)
        ctx.set(get_setting("num_ctx"))
        ctx.pack(side="left")
        tk.Label(row, text="8192 recommended for 16 GB RAM", fg=MUTED, bg=CARD, font=(FONT, 9)).pack(side="left", padx=8)
        values["num_ctx"] = ctx

        row = self._settings_row(box, "Creativity (temperature)")
        temp = ttk.Combobox(row, values=["0.2", "0.4", "0.6", "0.8", "1.0"], state="readonly", width=10)
        temp.set(get_setting("temperature"))
        temp.pack(side="left")
        tk.Label(row, text="lower = more focused, higher = more creative", fg=MUTED, bg=CARD, font=(FONT, 9)).pack(side="left", padx=8)
        values["temperature"] = temp
        for key, label, hint in (("smart_model", "Smart model", "used when a chat is set to 🧠 Smart"),
                                 ("vision_model", "Vision model", "reads screenshots and photos"),
                                 ("embed_model", "Document search model", "meaning-based search in My Documents")):
            row = self._settings_row(box, label)
            combo = ttk.Combobox(row, values=[get_setting(key)], width=30)
            combo.set(get_setting(key))
            combo.pack(side="left")
            tk.Label(row, text=hint, fg=MUTED, bg=CARD, font=(FONT, 9)).pack(side="left", padx=8)
            values[key] = combo
        tk.Frame(box, bg=CARD, height=8).pack()

        # ---------------------------------------------------------------- internet
        box = self._settings_card("Internet", "Used only when you ask: web lookups (Wikipedia, news, instant answers), "
                                              "reading links and YouTube videos, /error search on Stack Overflow, and "
                                              "weather. Everything else in SATVEX stays offline.")
        net = tk.IntVar(value=0 if get_setting("internet") == "0" else 1)
        tk.Checkbutton(box, text="Allow internet features", variable=net, bg=CARD, fg=WHITE, selectcolor=CARD,
                       activebackground=CARD, activeforeground=WHITE).pack(anchor="w", padx=12)
        values["internet"] = net
        row = self._settings_row(box, "Weather city")
        city = tk.Entry(row, width=30, font=(FONT, 10), bg=BG, fg=WHITE, insertbackground=WHITE, relief="flat",
                        highlightthickness=1, highlightbackground="#2a3242")
        city.insert(0, get_setting("weather_city") or "")
        city.pack(side="left", ipady=3)
        tk.Label(row, text="e.g. Hyderabad - shown in your daily briefing", fg=MUTED, bg=CARD,
                 font=(FONT, 9)).pack(side="left", padx=8)
        values["weather_city"] = city
        tk.Frame(box, bg=CARD, height=10).pack()

        # ---------------------------------------------------------------- background
        box = self._settings_card("Background & briefing", "Changes to the tray icon and hotkey apply after restarting SATVEX.")
        for key, text in (("close_to_tray", "Closing the window keeps SATVEX running in the system tray (reminders keep working)"),
                          ("quick_hotkey", "Ctrl+Shift+Space opens Quick Ask from any program"),
                          ("briefing_auto", "Show my daily briefing the first time I open SATVEX each day")):
            var = tk.IntVar(value=1 if get_setting(key) == "1" else 0)
            tk.Checkbutton(box, text=text, variable=var, bg=CARD, fg=WHITE, selectcolor=CARD, activebackground=CARD,
                           activeforeground=WHITE).pack(anchor="w", padx=12)
            values[key] = var
        tk.Frame(box, bg=CARD, height=10).pack()

        # ---------------------------------------------------------------- voice
        box = self._settings_card("Voice", "Speech input uses your microphone; replies can be read aloud with Windows voices.")
        row = self._settings_row(box, "Microphone")
        devices = voice.list_input_devices()
        mic_names = ["System default"] + [f"{i}: {name}" for i, name in devices]
        mic = ttk.Combobox(row, values=mic_names, state="readonly", width=48)
        saved = get_setting("mic_device")
        mic.set(next((n for n in mic_names if saved and n.startswith(f"{saved}:")), "System default"))
        mic.pack(side="left")
        values["mic_device"] = mic
        if not devices:
            tk.Label(box, text="No microphones listed - run Install_Voice_Input.bat if PyAudio isn't installed.",
                     fg=ERR, bg=CARD, font=(FONT, 9)).pack(anchor="w", padx=16)

        row = self._settings_row(box, "Speech recognition")
        engine = ttk.Combobox(row, values=[label for _k, label in ENGINES], state="readonly", width=48)
        current = get_setting("stt_engine")
        engine.set(next((label for k, label in ENGINES if k == current), ENGINES[0][1]))
        engine.pack(side="left")
        values["stt_engine"] = engine
        installed = voice.whisper_available()
        tk.Label(box, text=("Offline recognition is installed." if installed else
                            "Offline recognition is not installed yet - run Install_Voice_Input.bat and answer Y."),
                 fg=OK if installed else MUTED, bg=CARD, font=(FONT, 9)).pack(anchor="w", padx=16)

        row = self._settings_row(box, "Whisper model size")
        wm = ttk.Combobox(row, values=["tiny", "base", "small"], state="readonly", width=10)
        wm.set(get_setting("whisper_model"))
        wm.pack(side="left")
        tk.Label(row, text="tiny = fastest, small = most accurate", fg=MUTED, bg=CARD, font=(FONT, 9)).pack(side="left", padx=8)
        values["whisper_model"] = wm

        row = self._settings_row(box, "Speech rate")
        rate = tk.Scale(row, from_=110, to=260, orient="horizontal", length=220, bg=CARD, fg=WHITE,
                        troughcolor="#262d3b", highlightthickness=0, bd=0)
        rate.set(int(get_setting("voice_rate") or 175))
        rate.pack(side="left")
        button(row, "Test voice", lambda: (set_setting("voice_rate", rate.get()),
                                           self.speaker.say("Hello! This is SATVEX, your local productivity assistant.")),
               GREY, small=True).pack(side="left", padx=10)
        values["voice_rate"] = rate

        autosend = tk.IntVar(value=1 if get_setting("voice_autosend") == "1" else 0)
        tk.Checkbutton(box, text="Send automatically after I finish speaking", variable=autosend, bg=CARD, fg=WHITE,
                       selectcolor=CARD, activebackground=CARD, activeforeground=WHITE).pack(anchor="w", padx=12, pady=(2, 12))
        values["voice_autosend"] = autosend

        # ---------------------------------------------------------------- startup
        box = self._settings_card("Windows startup", "Open SATVEX automatically when you sign in to Windows.")
        row = tk.Frame(box, bg=CARD)
        row.pack(anchor="w", padx=16, pady=(4, 14))
        state = "enabled" if self._startup_file().exists() else "disabled"
        button(row, "Enable launch at startup", self.enable_startup, GREEN).pack(side="left", padx=(0, 8))
        button(row, "Disable", self.disable_startup, RED).pack(side="left")
        tk.Label(row, text=f"Currently {state}", fg=MUTED, bg=CARD, font=(FONT, 9)).pack(side="left", padx=10)

        # ---------------------------------------------------------------- data
        box = self._settings_card("Data & backup",
                                  f"Database: {database.DATABASE_PATH}\nBack up regularly, and never overwrite your "
                                  "latest database with an older one when updating SATVEX.")
        auto = tk.IntVar(value=1 if get_setting("auto_backup") == "1" else 0)
        tk.Checkbutton(box, text="Automatic daily backup (keeps the last 7 in data\\backups)", variable=auto, bg=CARD,
                       fg=WHITE, selectcolor=CARD, activebackground=CARD, activeforeground=WHITE).pack(anchor="w", padx=12)
        values["auto_backup"] = auto
        row = tk.Frame(box, bg=CARD)
        row.pack(anchor="w", padx=16, pady=(8, 14))
        button(row, "Create backup now...", self.create_database_backup, SLATE).pack(side="left", padx=(0, 8))
        button(row, "Open data folder", lambda: self._open_path(database.DATA_DIR), GREY).pack(side="left", padx=(0, 8))
        button(row, "Open log file", lambda: self._open_path(database.LOG_PATH), GREY).pack(side="left")

        save_row = tk.Frame(self.body, bg=BG)
        save_row.pack(anchor="w", padx=36, pady=(10, 30))
        button(save_row, "Save settings", lambda: self._save_settings(values)).pack(side="left")
        tk.Label(save_row, text="Keyboard: Ctrl+N new chat  ·  Ctrl+K search chats  ·  Ctrl+M talk  ·  Esc stop",
                 fg=MUTED, bg=BG, font=(FONT, 9)).pack(side="left", padx=14)
        refresh_models()

    def _save_settings(self, values):
        set_setting("model", values["model"].get().strip() or "qwen3:4b-instruct")
        set_setting("num_ctx", values["num_ctx"].get())
        set_setting("temperature", values["temperature"].get())
        mic = values["mic_device"].get()
        set_setting("mic_device", mic.split(":", 1)[0] if mic and mic != "System default" else "")
        label = values["stt_engine"].get()
        set_setting("stt_engine", next((k for k, lbl in ENGINES if lbl == label), "auto"))
        set_setting("whisper_model", values["whisper_model"].get())
        set_setting("voice_rate", values["voice_rate"].get())
        set_setting("voice_autosend", "1" if values["voice_autosend"].get() else "0")
        set_setting("auto_backup", "1" if values["auto_backup"].get() else "0")
        for key in ("smart_model", "vision_model", "embed_model"):
            if values[key].get().strip():
                set_setting(key, values[key].get().strip())
        for key in ("close_to_tray", "quick_hotkey", "briefing_auto", "internet"):
            set_setting(key, "1" if values[key].get() else "0")
        set_setting("weather_city", values["weather_city"].get().strip())
        self.ollama_state = (None, "Checking local AI...")
        self.check_ollama_async()
        messagebox.showinfo("SATVEX", "Settings saved.", parent=self.root)

    def _open_path(self, path):
        path = Path(path)
        if not path.exists():
            messagebox.showinfo("SATVEX", f"{path} doesn't exist yet.", parent=self.root)
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(path))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as exc:
            messagebox.showerror("SATVEX", str(exc), parent=self.root)

    def create_database_backup(self):
        target = filedialog.asksaveasfilename(defaultextension=".db", parent=self.root,
                                              initialfile=f"satvex_backup_{datetime.now():%Y-%m-%d_%H%M}.db",
                                              filetypes=[("SQLite database", "*.db")])
        if not target:
            return
        try:
            database.backup_database(target)
            messagebox.showinfo("SATVEX Backup", f"Backup created successfully:\n{target}", parent=self.root)
        except Exception as exc:
            log.exception("Backup failed")
            messagebox.showerror("Backup failed", str(exc), parent=self.root)

    # ---------------------------------------------------------------- startup launcher
    def _startup_file(self):
        appdata = os.environ.get("APPDATA", str(Path.home()))
        return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "SATVEX.bat"

    def _startup_command(self):
        if getattr(sys, "frozen", False):
            return f'"{sys.executable}"'  # SATVEX.exe (no script argument)
        exe = Path(sys.executable)
        pythonw = exe.with_name("pythonw.exe")
        return f'"{pythonw if pythonw.exists() else exe}" "{database.BASE_DIR / "main.py"}"'

    def enable_startup(self):
        launcher = self._startup_file()
        try:
            launcher.parent.mkdir(parents=True, exist_ok=True)
            launcher.write_text(f'@echo off\r\ncd /d "{database.BASE_DIR}"\r\nstart "" {self._startup_command()}\r\n',
                                encoding="utf-8")
            messagebox.showinfo("SATVEX", "Startup launch enabled. SATVEX will open when you sign in to Windows.", parent=self.root)
        except Exception as exc:
            messagebox.showerror("SATVEX", f"Couldn't enable startup launch:\n{exc}", parent=self.root)
        self.show_settings()

    def disable_startup(self):
        launcher = self._startup_file()
        if launcher.exists():
            launcher.unlink()
            messagebox.showinfo("SATVEX", "Startup launch disabled.", parent=self.root)
        else:
            messagebox.showinfo("SATVEX", "Startup launch was not enabled.", parent=self.root)
        self.show_settings()


