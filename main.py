"""SATVEX - offline productivity assistant (Tkinter + local Ollama)."""
import logging
import queue
import sys
import tkinter as tk
from tkinter import messagebox

import database
from database import ASSETS_DIR, daily_backup, initialize_database, setup_logging
from features.chat_history import (delete_conversation, delete_empty_conversations, list_conversations,
                                   rename_conversation, search_conversations)
from features.notifications import due_reminders, show_desktop_notification
from features.reminders import snooze_reminder
from features.settings import get_setting
from ui.chat import ChatMixin
from ui.images import ImagesMixin
from ui.pages import PagesMixin
from ui.settings_page import SettingsMixin
from ui.smart_pages import SmartMixin
from ui.theme import (ACCENT, BG, BLUE, CARD, ERR, FONT, GREEN, GREY, HOVER, MUTED, SIDE, SLATE, WHITE,
                      apply_ttk_style)
from ui.tools import ToolsMixin
from ui.widgets import ScrollableFrame, alive, button, entry, find_scrollable

log = logging.getLogger("satvex")
APP_VERSION = "6.1.1"


class SatvexApp(ChatMixin, ImagesMixin, PagesMixin, ToolsMixin, SettingsMixin, SmartMixin):
    def __init__(self, root):
        self.root = root
        self.ui_queue = queue.Queue()  # worker threads -> Tk main thread
        self.current_page = None
        self.body = None
        self.page_scroll = None
        self.notes_area = None
        self.nav_buttons = {}

        root.title("SATVEX | Your Personal Productivity System")
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        width, height = min(1220, sw - 60), min(800, sh - 90)
        root.geometry(f"{width}x{height}+{max(0, (sw - width) // 2)}+{max(0, (sh - height) // 3)}")
        root.minsize(min(940, sw - 60), min(600, sh - 90))
        root.configure(bg=BG)
        apply_ttk_style(root)
        self._set_icon()
        root.report_callback_exception = self._report_exception
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.init_chat()
        self.init_images()
        self.init_smart()
        self.tray = None
        self.quitting = False
        self.build_sidebar()
        self.main = tk.Frame(root, bg=BG)
        self.main.pack(side="left", fill="both", expand=True)

        root.bind_all("<MouseWheel>", self._on_mousewheel)
        root.bind_all("<Button-4>", lambda e: self._scroll_under_pointer(e, -1))
        root.bind_all("<Button-5>", lambda e: self._scroll_under_pointer(e, 1))
        root.bind("<Control-n>", lambda e: self.new_chat())
        root.bind("<Control-k>", lambda e: self.search_conversations_dialog())
        root.bind("<Control-m>", lambda e: self.start_listening())
        root.bind("<Escape>", lambda e: self.stop_everything())

        self.show_ai()
        self.check_ollama_async()
        root.after(40, self._pump)
        root.after(3000, self.check_notifications)
        root.after(500, self.start_tray)
        root.after(1500, self.maybe_auto_briefing)

    def _set_icon(self):
        try:
            self.app_icon = tk.PhotoImage(file=str(ASSETS_DIR / "satvex_logo.png"))
            self.root.iconphoto(True, self.app_icon)
        except Exception as exc:
            log.warning("Icon not loaded: %s", exc)
        if sys.platform == "win32":
            try:
                self.root.iconbitmap(default=str(ASSETS_DIR / "satvex.ico"))
            except Exception:
                pass

    def _report_exception(self, exc_type, exc, tb):
        log.error("Unhandled UI error", exc_info=(exc_type, exc, tb))
        messagebox.showerror("SATVEX", f"Something went wrong: {exc}\n\nDetails were written to\n{database.LOG_PATH}",
                             parent=self.root)

    def stop_everything(self):
        self.stop_ai()
        if self.image_job is not None:
            self.image_job["cancel"].set()

    def on_close(self):
        """The window's X: hide to the tray (SATVEX keeps running for reminders and the hotkey) or quit."""
        if self.tray is not None and get_setting("close_to_tray") == "1" and not self.quitting:
            self.root.withdraw()
            if not getattr(self, "_tray_hint_shown", False):
                self._tray_hint_shown = True
                self.tray.notify("SATVEX is still running", "Reminders keep working. Press Ctrl+Shift+Space to ask "
                                 "anything, or right-click the tray icon to quit.")
            return
        self.quit_app()

    def quit_app(self):
        self.quitting = True
        self.show_main_window()
        if self.active_request is not None and not messagebox.askyesno(
                "Quit SATVEX", "SATVEX is still writing a reply. Quit anyway?", parent=self.root):
            self.quitting = False
            return
        if self.rec is not None:
            if not messagebox.askyesno("Quit SATVEX", "A recording is in progress. Stop and save it, then quit?",
                                       parent=self.root):
                self.quitting = False
                return
            self.rec.stop()
        if self.tray is not None:
            self.tray.stop()
        self.speaker.stop()
        if self.image_job is not None:
            self.image_job["cancel"].set()
        self.root.destroy()

    # ------------------------------------------------------------------ tray, hotkey, briefing
    def start_tray(self):
        if sys.platform != "win32" or not (get_setting("close_to_tray") == "1" or get_setting("quick_hotkey") == "1"):
            return
        from features.tray import TrayIcon
        post = lambda fn: (lambda: self.ui_queue.put(("call", fn)))  # tray thread -> Tk thread
        tray = TrayIcon(ASSETS_DIR / "satvex.ico", on_open=post(self.show_main_window), on_quick=post(self.quick_ask),
                        on_briefing=post(self.run_briefing), on_quit=post(self.quit_app),
                        hotkey=get_setting("quick_hotkey") == "1")
        if tray.start():
            self.tray = tray

    def show_main_window(self):
        self.root.deiconify()
        if self.root.state() == "iconic":
            self.root.state("normal")
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(200, lambda: self.root.attributes("-topmost", False))
        self.root.focus_force()

    def run_briefing(self):
        self.show_main_window()
        if self.active_request is not None:
            self.set_chat_status("Finish the current reply first, then ask for your briefing.")
            return
        self.new_chat()
        self._insert_prompt("Good morning", send=True)

    def maybe_auto_briefing(self):
        """Once a day, on the first start, if there is something to brief about."""
        from datetime import date
        from features import habits
        from features.events import get_events
        from features.reminders import get_reminders
        from features.settings import set_setting
        from features.tasks import get_tasks
        today = date.today().isoformat()
        if get_setting("briefing_auto") != "1" or get_setting("briefing_last") == today:
            return
        busy = (any(not t[5] for t in get_tasks()) or any(not r[3] for r in get_reminders())
                or any(e[2][:10] == today for e in get_events()) or habits.get_habits())
        if busy and self.ollama_state[0] is not False:
            set_setting("briefing_last", today)
            self.run_briefing()

    # ------------------------------------------------------------------ worker -> UI events
    def _pump(self):
        try:
            for _ in range(300):
                kind, payload = self.ui_queue.get_nowait()
                try:
                    self._dispatch(kind, payload)
                except Exception:
                    log.exception("UI event %s failed", kind)
        except queue.Empty:
            pass
        self.root.after(40, self._pump)

    def _dispatch(self, kind, payload):
        if kind == "ai":
            self.handle_ai_event(*payload)
        elif kind == "status":
            self.set_chat_status(payload)
        elif kind == "ollama":
            self.ollama_state = payload
            self._render_ollama_state()
        elif kind == "voice_text":
            self.on_voice_text(payload)
        elif kind == "voice_error":
            self.set_chat_status(payload, ERR)
        elif kind == "voice_end":
            self.listening = False
            self._update_mic_button()
        elif kind == "image_evt":
            self.handle_image_event(*payload)
        elif kind == "call":
            payload()

    # ------------------------------------------------------------------ sidebar
    def build_sidebar(self):
        side = tk.Frame(self.root, bg=SIDE, width=245)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Label(side, text="SATVEX", font=(FONT, 21, "bold"), fg=WHITE, bg=SIDE).pack(anchor="w", padx=18, pady=(16, 0))
        tk.Label(side, text="Your work. Your intelligence.", font=(FONT, 8), fg=MUTED, bg=SIDE).pack(anchor="w", padx=20, pady=(0, 10))
        button(side, "+  New chat", self.new_chat, BLUE).pack(fill="x", padx=12, pady=(0, 6))
        button(side, "⌕  Search conversations", self.search_conversations_dialog, GREY).pack(fill="x", padx=12, pady=(0, 6))
        tk.Label(side, text=f"v{APP_VERSION}  ·  data stays on this PC", font=(FONT, 7), fg="#5d6878",
                 bg=SIDE).pack(side="bottom", anchor="w", padx=18, pady=6)

        scroller = ScrollableFrame(side, bg=SIDE)
        scroller.pack(fill="both", expand=True, padx=(4, 0))
        nav = scroller.inner
        groups = [
            ("WORKSPACE", [("Dashboard", "dashboard", self.show_dashboard), ("Tasks", "tasks", self.show_tasks),
                           ("Daily Planner", "planner", self.show_planner), ("Calendar", "calendar", self.show_calendar),
                           ("Reminders", "reminders", self.show_reminders), ("Habits", "habits", self.show_habits),
                           ("Analytics", "analytics", self.show_analytics)]),
            ("KNOWLEDGE", [("Notes", "notes", self.show_notes), ("My Documents", "library", self.show_library),
                           ("Study Cards", "study cards", self.show_study), ("AI Memory", "memory", self.show_memory),
                           ("File Assistant", "file assistant", self.show_file_assistant)]),
            ("AI TOOLS", [("AI Chat", "chat", self.show_ai), ("Agent", "agent", self.show_agent),
                          ("Recorder", "recorder", self.show_recorder),
                          ("Study Assistant", "study", self.show_study_assistant),
                          ("Coding Assistant", "coding", self.show_coding_assistant),
                          ("Data Analyst", "data analyst", self.show_data_analyst),
                          ("Image Studio", "images", self.show_image_studio),
                          ("Voice Assistant", "voice", self.show_voice_assistant)]),
            ("SYSTEM", [("Search the web", "web", self.show_web_search), ("Quick Controls", "controls", self.show_system_control),
                        ("Settings & Backup", "settings", self.show_settings)]),
        ]
        self.nav_groups = {}
        for heading, items in groups:
            header = tk.Button(nav, text="▾  " + heading, anchor="w", command=lambda h=heading: self.toggle_nav_group(h),
                               font=(FONT, 8, "bold"), fg="#8e9aaa", bg=SIDE, activebackground=SIDE,
                               activeforeground=WHITE, relief="flat", bd=0, padx=10, pady=7, cursor="hand2")
            header.pack(fill="x")
            box = tk.Frame(nav, bg=SIDE)
            box.pack(fill="x")
            self.nav_groups[heading] = (box, True, header)
            for label, key, fn in items:
                b = tk.Button(box, text=label, command=fn, anchor="w", font=(FONT, 10), fg="#d7dbe3", bg=SIDE,
                              activebackground=HOVER, activeforeground=WHITE, relief="flat", bd=0, padx=24, pady=5,
                              cursor="hand2")
                b.pack(fill="x")
                self.nav_buttons[key] = b
        tk.Label(nav, text="RECENT CHATS", font=(FONT, 8, "bold"), fg="#8e9aaa", bg=SIDE).pack(anchor="w", padx=10, pady=(12, 2))
        tk.Label(nav, text="right-click to rename or delete", font=(FONT, 7), fg="#5d6878", bg=SIDE).pack(anchor="w", padx=10, pady=(0, 4))
        self.history_frame = tk.Frame(nav, bg=SIDE)
        self.history_frame.pack(fill="x", padx=2, pady=(0, 10))
        self.refresh_chat_list()

    def toggle_nav_group(self, heading):
        box, opened, header = self.nav_groups[heading]
        if opened:
            box.pack_forget()
        else:
            box.pack(fill="x", after=header)
        header.configure(text=("▸  " if opened else "▾  ") + heading)
        self.nav_groups[heading] = (box, not opened, header)

    def _highlight_nav(self, page):
        for key, b in self.nav_buttons.items():
            if alive(b):
                b.configure(bg="#232a38" if key == page else SIDE, fg=WHITE if key == page else "#d7dbe3")

    def refresh_chat_list(self):
        if not alive(getattr(self, "history_frame", None)):
            return
        for child in self.history_frame.winfo_children():
            child.destroy()
        rows = list_conversations(15)
        if not rows:
            tk.Label(self.history_frame, text="No chats yet", font=(FONT, 9), fg="#5d6878", bg=SIDE).pack(anchor="w", padx=10)
        for cid, title, _created, _updated in rows:
            current = cid == self.current_conversation_id
            item = tk.Button(self.history_frame, text=("  " + title)[:34], anchor="w",
                             command=lambda x=cid: self.load_conversation(x), font=(FONT, 9),
                             fg=WHITE if current else "#c6ced9", bg="#232a38" if current else SIDE,
                             activebackground=HOVER, activeforeground=WHITE, relief="flat", bd=0, padx=8, pady=4,
                             cursor="hand2")
            item.pack(fill="x")
            item.bind("<Button-3>", lambda event, x=cid, t=title: self.chat_context_menu(event, x, t))

    def chat_context_menu(self, event, cid, title):
        menu = tk.Menu(self.root, tearoff=0, bg=CARD, fg=WHITE, activebackground=BLUE)
        menu.add_command(label="Open", command=lambda: self.load_conversation(cid))
        menu.add_command(label="Rename...", command=lambda: self.rename_chat_dialog(cid, title))
        menu.add_separator()
        menu.add_command(label="Delete", command=lambda: self.delete_chat_confirm(cid, title))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def rename_chat_dialog(self, cid, title):
        d = self.dialog("Rename chat", 420, 170)
        self.form_label(d, "Conversation name")
        e = entry(d)
        e.pack(fill="x", padx=24)
        e.insert(0, title)
        e.select_range(0, "end")

        def save(_event=None):
            if e.get().strip():
                rename_conversation(cid, e.get().strip()[:80])
                d.destroy()
                self.refresh_chat_list()
                if self.current_page == "chat" and self.current_conversation_id == cid:
                    self.show_ai()
        button(d, "Save", save).pack(pady=14)
        e.bind("<Return>", save)
        e.focus_set()

    def delete_chat_confirm(self, cid, title):
        if not messagebox.askyesno("Delete conversation", f"Permanently delete \"{title}\"?", parent=self.root):
            return
        req = self.active_request
        if req is not None and req.conv == cid:
            req.cancel.set()
            self.active_request = None
        delete_conversation(cid)
        if self.current_conversation_id == cid:
            self.current_conversation_id = None
            if self.current_page == "chat":
                self.show_ai()
        self.refresh_chat_list()

    def search_conversations_dialog(self):
        d = self.dialog("Search conversations", 520, 480)
        self.form_label(d, "Search chat titles and messages")
        e = entry(d)
        e.pack(fill="x", padx=24)
        results = ScrollableFrame(d, bg=SIDE)
        results.pack(fill="both", expand=True, padx=16, pady=12)
        job = {"id": None}

        def run():
            for child in results.inner.winfo_children():
                child.destroy()
            q = e.get().strip()
            if not q:
                return
            matches = search_conversations(q)
            if not matches:
                tk.Label(results.inner, text="No matching conversations.", fg=MUTED, bg=SIDE).pack(anchor="w", padx=8)
            for cid, title, updated in matches:
                tk.Button(results.inner, text=f"{title}    ·  {updated[:10]}", anchor="w",
                          command=lambda x=cid: (d.destroy(), self.load_conversation(x)), fg=WHITE, bg=CARD,
                          activebackground=GREY, relief="flat", padx=10, pady=7, cursor="hand2").pack(fill="x", pady=2, padx=4)

        def on_key(_event=None):
            if job["id"]:
                d.after_cancel(job["id"])
            job["id"] = d.after(250, run)
        e.bind("<KeyRelease>", on_key)
        e.focus_set()

    # ------------------------------------------------------------------ page helpers
    def clear(self, scroll=True, page=None):
        y = None
        if page is not None and page == self.current_page and self.page_scroll is not None and alive(self.page_scroll):
            y = self.page_scroll.canvas.yview()[0]  # keep position when re-rendering the same page
        for w in self.main.winfo_children():
            w.destroy()
        self.reset_chat_widgets()
        self.notes_area = None
        self.current_page = page
        if scroll:
            self.page_scroll = ScrollableFrame(self.main, bg=BG)
            self.page_scroll.pack(fill="both", expand=True)
            self.body = self.page_scroll.inner
            if y:
                self.root.after(30, lambda: alive(self.page_scroll) and self.page_scroll.canvas.yview_moveto(y))
        else:
            self.page_scroll = None
            self.body = tk.Frame(self.main, bg=BG)
            self.body.pack(fill="both", expand=True)
        self._highlight_nav(page)

    def refresh_current_page(self):
        pages = {"dashboard": self.show_dashboard, "tasks": self.show_tasks, "notes": self.show_notes,
                 "reminders": self.show_reminders, "calendar": self.show_calendar, "analytics": self.show_analytics,
                 "planner": self.show_planner, "memory": self.show_memory, "images": self.show_image_studio,
                 "habits": self.show_habits, "library": self.show_library}
        fn = pages.get(self.current_page)
        if fn:
            fn()

    def heading(self, title, subtitle=None):
        tk.Label(self.body, text=title, font=(FONT, 25, "bold"), fg=WHITE, bg=BG).pack(anchor="w", padx=36, pady=(26, 2))
        if subtitle:
            tk.Label(self.body, text=subtitle, font=(FONT, 10), fg=MUTED, bg=BG, wraplength=780, justify="left").pack(anchor="w", padx=38, pady=(0, 14))

    def section(self, title):
        tk.Label(self.body, text=title, font=(FONT, 14, "bold"), fg=WHITE, bg=BG).pack(anchor="w", padx=36, pady=(16, 6))

    def empty(self, text):
        tk.Label(self.body, text=text, fg=MUTED, bg=BG, font=(FONT, 10), wraplength=760, justify="left").pack(anchor="w", padx=40, pady=8)

    def form_label(self, parent, text):
        tk.Label(parent, text=text, fg=WHITE, bg=SIDE, font=(FONT, 10)).pack(anchor="w", padx=24, pady=(14, 4))

    def dialog(self, title, width, height):
        d = tk.Toplevel(self.root)
        d.title(title)
        d.configure(bg=SIDE)
        d.transient(self.root)
        self.root.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - width) // 2)
        y = self.root.winfo_rooty() + max(0, (self.root.winfo_height() - height) // 3)
        d.geometry(f"{width}x{height}+{x}+{y}")
        d.minsize(min(width, 360), min(height, 160))
        d.bind("<Escape>", lambda e: d.destroy())

        def grab():
            try:
                d.grab_set()
            except tk.TclError:
                pass
        d.after(50, grab)
        return d

    # ------------------------------------------------------------------ scrolling
    def _on_mousewheel(self, event):
        if event.delta:
            steps = -int(event.delta / 120) or (-1 if event.delta > 0 else 1)
            self._scroll_under_pointer(event, steps)

    def _scroll_under_pointer(self, event, steps):
        try:
            widget = self.root.winfo_containing(event.x_root, event.y_root)
        except (tk.TclError, KeyError):
            return
        target = find_scrollable(widget)
        if target is not None:
            target.scroll(steps * 3)

    # ------------------------------------------------------------------ reminders
    def check_notifications(self):
        try:
            for rid, title, when in due_reminders():
                self._alert_reminder(rid, title, when)
        except Exception:
            log.exception("Reminder check failed")
        self.root.after(20000, self.check_notifications)

    def _alert_reminder(self, rid, title, when):
        show_desktop_notification("SATVEX Reminder", title)
        try:
            self.root.bell()
        except tk.TclError:
            pass
        if self.voice_enabled:
            self.speaker.say(f"Reminder: {title}")
        d = tk.Toplevel(self.root)
        d.title("SATVEX Reminder")
        d.configure(bg=SIDE)
        d.attributes("-topmost", True)
        sw = d.winfo_screenwidth()
        d.geometry(f"380x190+{sw - 410}+60")
        tk.Label(d, text="⏰  Reminder", font=(FONT, 10, "bold"), fg=ACCENT, bg=SIDE).pack(anchor="w", padx=20, pady=(16, 2))
        tk.Label(d, text=title, font=(FONT, 13, "bold"), fg=WHITE, bg=SIDE, wraplength=340, justify="left").pack(anchor="w", padx=20)
        tk.Label(d, text=f"Scheduled for {when}", font=(FONT, 9), fg=MUTED, bg=SIDE).pack(anchor="w", padx=20, pady=(2, 10))
        row = tk.Frame(d, bg=SIDE)
        row.pack(anchor="w", padx=20)

        def snooze(minutes):
            snooze_reminder(rid, minutes)
            d.destroy()
            self.refresh_current_page()
        button(row, "Done", d.destroy, GREEN).pack(side="left", padx=(0, 6))
        button(row, "Snooze 10 min", lambda: snooze(10), SLATE).pack(side="left", padx=(0, 6))
        button(row, "Snooze 1 hour", lambda: snooze(60), GREY).pack(side="left")
        if self.current_page in ("reminders", "dashboard", "calendar"):
            self.refresh_current_page()


def _show_fatal(message):
    try:
        r = tk.Tk()
        r.withdraw()
        messagebox.showerror("SATVEX could not start", message)
        r.destroy()
    except Exception:
        print(message, file=sys.stderr)


def _fix_windowed_stdio():
    """A windowed .exe has no console: sys.stdout/stderr are None and libraries that print
    (e.g. download progress bars) would crash. Send that output nowhere instead."""
    import os
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def selftest(with_image=False):
    """`SATVEX.exe --selftest [--image]`: check the packaged app can load everything it needs.
    Results go to data/selftest.txt (a windowed exe has no console). Exit code 0 = all passed."""
    import importlib
    import traceback
    results = []

    def check(name, fn):
        try:
            detail = fn()
            results.append(f"PASS  {name}" + (f"  - {detail}" if detail else ""))
        except Exception as exc:
            results.append(f"FAIL  {name}  - {type(exc).__name__}: {exc}")
            log.error("Selftest %s failed\n%s", name, traceback.format_exc())

    check("database", lambda: (initialize_database(), str(database.DATABASE_PATH))[1])
    check("assets", lambda: ", ".join(p.name for p in ASSETS_DIR.iterdir()))
    for module in ("ollama", "pyttsx3", "pyttsx3.drivers.sapi5", "speech_recognition", "pyaudio", "pypdf", "docx",
                   "openpyxl", "plyer.platforms.win.notification", "PIL.ImageTk", "PIL.ImageGrab", "win32clipboard",
                   "pythoncom", "win32gui", "faster_whisper", "ai.agent", "features.library", "features.recorder",
                   "features.study", "features.habits", "features.tray", "ui.smart_pages", "features.web",
                   "youtube_transcript_api"):
        check(f"import {module}", lambda m=module: (importlib.import_module(m), "")[1])

    def tk_check():
        r = tk.Tk()
        r.withdraw()
        version = r.tk.call("info", "patchlevel")
        r.destroy()
        return f"Tk {version}"
    check("tkinter", tk_check)

    from ai import assistant
    check("ollama connection", lambda: (lambda ok_msg: ok_msg[1] if ok_msg[0] else (_ for _ in ()).throw(RuntimeError(ok_msg[1])))(assistant.check_ollama()))

    from features import imagegen
    check("image generation packages", lambda: "installed" if imagegen.is_installed() else
          (_ for _ in ()).throw(RuntimeError("missing " + ", ".join(imagegen.missing_packages()))))
    check("import diffusers pipeline", lambda: (importlib.import_module("diffusers").AutoPipelineForText2Image, "")[1])
    check("import transformers CLIP", lambda: (importlib.import_module("transformers").CLIPTextModel, "")[1])
    if with_image:
        def gen():
            rec = imagegen.generate("a red apple on a wooden table", quality="Fast (1 step)", seed=1)
            return f"{rec['path'].name} in {rec['seconds']:.1f}s"
        check("generate image", gen)
    for label, model in (("smart model", get_setting("smart_model")), ("vision model", get_setting("vision_model")),
                         ("document search model", get_setting("embed_model"))):
        check(label, lambda m=model: f"{m} installed" if assistant.is_model_installed(m) else
              (_ for _ in ()).throw(RuntimeError(f"{m} not installed (ollama pull {m})")))
    from features import voice
    check("microphones", lambda: f"{len(voice.list_input_devices())} input device(s)")

    failed = sum(r.startswith("FAIL") for r in results)
    report = "\n".join(results) + f"\n\n{len(results) - failed} passed, {failed} failed\n"
    database.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (database.DATA_DIR / "selftest.txt").write_text(report, encoding="utf-8")
    log.info("Selftest finished: %s failed", failed)
    return 1 if failed else 0


def main():
    _fix_windowed_stdio()
    setup_logging()
    if "--selftest" in sys.argv:
        sys.exit(selftest(with_image="--image" in sys.argv))
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on high-DPI screens
        except Exception:
            pass
    try:
        initialize_database()
        removed = delete_empty_conversations()
        if removed:
            log.info("Removed %s empty conversations", removed)
        if get_setting("auto_backup") == "1":
            try:
                daily_backup()
            except Exception:
                log.exception("Daily backup failed")
    except Exception as exc:
        log.exception("Startup failed")
        _show_fatal(f"The database could not be opened:\n{exc}\n\nLocation: {database.DATABASE_PATH}\n"
                    f"Details: {database.LOG_PATH}")
        return
    root = tk.Tk()
    SatvexApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
