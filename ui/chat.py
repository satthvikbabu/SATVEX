"""AI chat page: streamed replies, chat commands, attachments, Stop/Regenerate and voice."""
import itertools
import logging
import os
import threading
import tkinter as tk
from dataclasses import dataclass, field
from pathlib import Path
from tkinter import filedialog, messagebox

from ai import assistant
from ai.commands import execute, perform_confirmed
from ai.context import build_context
from features import imagegen, voice
from features.attachments import add_attachment, delete_attachment, get_attachments
from features.chat_history import (add_message, conversation_exists, count_messages, delete_trailing_assistant,
                                   get_messages, get_title, make_title, new_conversation, rename_conversation)
from features.files import ExtractionError, extract_document
from features.settings import get_int, get_setting, set_setting
from ui.theme import (BG, BLUE, BORDER, CARD, DIM, ERR, FONT, GREY, MUTED, OK, RED, USER_BORDER, USER_BUBBLE,
                      WHITE, CARD_ALT)
from ui.widgets import ScrollableFrame, alive, append_plain, button, message_text, set_markdown, set_plain

log = logging.getLogger("satvex.chat")
_request_ids = itertools.count(1)
DEFAULT_HINT = "Enter to send  ·  Shift+Enter new line  ·  Ctrl+M talk  ·  Esc stop  ·  SATVEX can make mistakes."
FILE_TYPES = [("Documents and data", "*.txt *.md *.pdf *.docx *.csv *.xlsx *.py *.json *.log"), ("All files", "*.*")]


@dataclass
class AIRequest:
    id: int
    conv: int
    message: str
    cancel: threading.Event = field(default_factory=threading.Event)
    partial: list = field(default_factory=list)
    bubble: object = None


class ChatMixin:
    # ------------------------------------------------------------------ state
    def init_chat(self):
        self.current_conversation_id = None
        self.active_request = None
        self.listening = False
        self.voice_enabled = get_setting("speak_replies") == "1"
        self.ollama_state = (None, "Checking local AI...")
        self.speaker = voice.Speaker(on_error=lambda m: self.ui_queue.put(("status", m)),
                                     rate_getter=lambda: get_int("voice_rate", 175))
        self.reset_chat_widgets()

    def reset_chat_widgets(self):
        self.ai_entry = self.send_button = self.feed = self.chat_status = None
        self.mic_button = self.voice_button = self.ollama_label = self.attach_bar = self.welcome_frame = None

    def check_ollama_async(self):
        def run():
            ok, msg = assistant.check_ollama()
            self.ui_queue.put(("ollama", (ok, msg)))
        threading.Thread(target=run, daemon=True).start()

    def _render_ollama_state(self):
        if not alive(self.ollama_label):
            return
        ok, msg = self.ollama_state
        color = MUTED if ok is None else (OK if ok else ERR)
        self.ollama_label.configure(text="●  " + msg, fg=color)

    # ------------------------------------------------------------------ page
    def show_ai(self, status=None):
        self.clear(scroll=False, page="chat")
        page = self.body
        conv = self.current_conversation_id
        if conv is not None and not conversation_exists(conv):
            conv = self.current_conversation_id = None

        header = tk.Frame(page, bg=BG)
        header.pack(side="top", fill="x", padx=34, pady=(16, 4))
        titlebox = tk.Frame(header, bg=BG)
        titlebox.pack(side="left")
        tk.Label(titlebox, text=get_title(conv) if conv else "New chat", font=(FONT, 16, "bold"),
                 fg=WHITE, bg=BG).pack(anchor="w")
        self.ollama_label = tk.Label(titlebox, text="", font=(FONT, 9), fg=MUTED, bg=BG)
        self.ollama_label.pack(anchor="w")
        self._render_ollama_state()
        button(header, "New chat", self.new_chat, BLUE).pack(side="right")
        button(header, "Export", self.export_current_chat, GREY).pack(side="right", padx=6)
        button(header, "↻ Regenerate", lambda: self.handle_ai(regenerate=True), GREY).pack(side="right")

        bottom = tk.Frame(page, bg=BG)
        bottom.pack(side="bottom", fill="x", padx=34, pady=(6, 10))
        self.attach_bar = tk.Frame(bottom, bg=BG)
        self.attach_bar.pack(fill="x")
        composer = tk.Frame(bottom, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
        composer.pack(fill="x", pady=(4, 0))
        controls = tk.Frame(composer, bg=CARD)  # packed first so the buttons always keep their space
        controls.pack(side="right", anchor="s", padx=8, pady=8)
        self.ai_entry = tk.Text(composer, height=3, width=10, font=(FONT, 11), bg=CARD, fg=WHITE,
                                insertbackground=WHITE, relief="flat", wrap="word", bd=0, padx=14, pady=10, undo=True)
        self.ai_entry.pack(side="left", fill="both", expand=True)
        self.ai_entry.bind("<Return>", self._composer_enter)
        button(controls, "+ File", self.attach_file, GREY).pack(side="left", padx=3)
        self.mic_button = button(controls, "Mic", self.start_listening, "#176b60")
        self.mic_button.pack(side="left", padx=3)
        self.voice_button = button(controls, self._voice_label(), self.toggle_voice, GREY)
        self.voice_button.pack(side="left", padx=3)
        self.send_button = button(controls, "Send ↑", self.handle_ai, BLUE)
        self.send_button.pack(side="left", padx=3)
        self.chat_status = tk.Label(bottom, text=status or DEFAULT_HINT, font=(FONT, 8),
                                    fg=MUTED if status else DIM, bg=BG, anchor="w", justify="left", wraplength=760)
        self.chat_status.pack(fill="x", pady=(6, 0))

        self.feed = ScrollableFrame(page, bg=BG)
        self.feed.pack(side="top", fill="both", expand=True, padx=(24, 8))

        rows = get_messages(conv) if conv else []
        for role, content in rows:
            self.chat_add(role, content)
        if not rows:
            self._show_welcome()
        req = self.active_request
        if req is not None and conv is not None and req.conv == conv:
            req.bubble = self.chat_add("assistant", "".join(req.partial), streaming=True)
        self._render_attachments()
        self._update_send_button()
        self._update_mic_button()
        self.root.after(80, lambda: alive(self.feed) and self.feed.to_bottom())
        self.ai_entry.focus_set()

    def _show_welcome(self):
        w = tk.Frame(self.feed.inner, bg=BG)
        w.pack(fill="x", pady=(50, 20))
        self.welcome_frame = w
        tk.Label(w, text="What would you like to work on?", font=(FONT, 21, "bold"), fg=WHITE, bg=BG).pack()
        tk.Label(w, text="Ask a question, plan your day, manage tasks, or attach a document to discuss.",
                 font=(FONT, 10), fg=MUTED, bg=BG).pack(pady=(8, 16))
        chips = [("Plan my day", lambda: self._insert_prompt("Help me plan my day based on my pending tasks and reminders.", send=True)),
                 ("Show my tasks", lambda: self._insert_prompt("show my tasks", send=True)),
                 ("Explain a topic", lambda: self._insert_prompt("Explain this topic step by step, with a simple example: ")),
                 ("Improve writing", lambda: self._insert_prompt("Improve this text and briefly explain the changes:\n\n")),
                 ("Summarise a file", lambda: self.attach_file(prompt="Summarise this document and list the key points.")),
                 ("Set a reminder", lambda: self._insert_prompt("remind me to "))]
        for row_items in (chips[:3], chips[3:]):
            row = tk.Frame(w, bg=BG)
            row.pack()
            for label, fn in row_items:
                tk.Button(row, text=label, command=fn, font=(FONT, 9), fg="#dce5f5", bg=CARD_ALT,
                          activebackground="#2b3a50", activeforeground=WHITE, relief="flat", bd=0, padx=14, pady=9,
                          cursor="hand2").pack(side="left", padx=4, pady=4)
        tk.Label(w, text="Try:  add task finish report by friday   ·   remind me to call mom tomorrow at 6pm   "
                         "·   remember that I prefer Python examples",
                 font=(FONT, 8), fg=DIM, bg=BG, wraplength=700).pack(pady=(14, 0))

    def _remove_welcome(self):
        if alive(self.welcome_frame):
            self.welcome_frame.destroy()
        self.welcome_frame = None

    def _composer_enter(self, event):
        if event.state & 0x0001:  # Shift+Enter inserts a newline
            return None
        self.handle_ai()
        return "break"

    def _insert_prompt(self, prompt, send=False):
        if not alive(self.ai_entry):
            self.show_ai()
        self.ai_entry.delete("1.0", "end")
        self.ai_entry.insert("1.0", prompt)
        self.ai_entry.mark_set("insert", "end")
        self.ai_entry.focus_set()
        if send:
            self.handle_ai()

    def set_chat_status(self, text=None, color=None):
        if alive(self.chat_status):
            self.chat_status.configure(text=text or DEFAULT_HINT, fg=color or (MUTED if text else DIM))

    def chat_add(self, role, text, streaming=False):
        if not alive(self.feed):
            return None
        self._remove_welcome()
        row = tk.Frame(self.feed.inner, bg=BG)
        row.pack(fill="x", padx=(10, 18), pady=7)
        if role == "user":
            tk.Label(row, text="YOU", font=(FONT, 8, "bold"), fg="#a9c8ff", bg=BG).pack(anchor="e", padx=4)
            bubble = tk.Frame(row, bg=USER_BUBBLE, highlightthickness=1, highlightbackground=USER_BORDER)
            bubble.pack(anchor="e")
            longest = max((len(line) for line in text.split("\n")), default=1)
            t = message_text(bubble, USER_BUBBLE, width=max(4, min(longest + 1, 64)))
            t.pack(padx=12, pady=9)
            set_plain(t, text)
            t._raw = text
            return t
        tk.Label(row, text="SATVEX", font=(FONT, 8, "bold"), fg="#79d9b0", bg=BG).pack(anchor="w")
        t = message_text(row, BG)
        t.pack(fill="x", anchor="w", pady=(2, 0))
        t._raw = text
        actions = tk.Frame(row, bg=BG)
        actions.pack(anchor="w", pady=(3, 0))
        t._actions = actions
        if streaming:
            t._waiting = not text
            set_plain(t, text or "…")
        else:
            self._render_assistant(t, text)
        for label, fn in (("Copy", lambda w=t: self._copy_message(w)),
                          ("Read aloud", lambda w=t: self.speaker.say(getattr(w, "_raw", "")))):
            link = tk.Label(actions, text=label, font=(FONT, 8), fg=DIM, bg=BG, cursor="hand2")
            link.pack(side="left", padx=(0, 12))
            link.bind("<Button-1>", lambda e, f=fn: f())
        return t

    def _render_assistant(self, t, text):
        """Render Markdown text plus any generated images referenced in it."""
        for old in getattr(t, "_thumbs", []):
            if alive(old):
                old.destroy()
        t._thumbs = []
        names = imagegen.IMAGE_REF.findall(text or "")
        set_markdown(t, imagegen.IMAGE_REF.sub("", text or "").strip())
        for name in names:
            thumb = self.image_thumbnail(t.master, imagegen.resolve_ref(name), 360, bg=BG, label=name)
            actions = getattr(t, "_actions", None)
            if alive(actions):
                thumb.pack(anchor="w", pady=(6, 0), before=actions)
            else:
                thumb.pack(anchor="w", pady=(6, 0))
            t._thumbs.append(thumb)

    def image_thumbnail(self, parent, path, max_size, bg=BG, label=""):
        """A clickable thumbnail (opens the full image). Falls back to text if the file/PIL is missing."""
        if path is None:
            return tk.Label(parent, text=f"[image no longer available: {label}]", font=(FONT, 9), fg=DIM, bg=bg)
        try:
            from PIL import Image, ImageTk
            with Image.open(path) as img:
                img.thumbnail((max_size, max_size))
                photo = ImageTk.PhotoImage(img)
            w = tk.Label(parent, image=photo, bg=bg, cursor="hand2", bd=0)
            w.image = photo  # keep a reference or Tk shows nothing
        except Exception:
            w = tk.Label(parent, text=f"⎘  {Path(path).name}  (click to open)", font=(FONT, 9, "underline"),
                         fg="#a9c8ff", bg=bg, cursor="hand2")
        w.bind("<Button-1>", lambda e, p=path: self.open_file(p))
        return w

    def open_file(self, path):
        try:
            os.startfile(str(path))  # Windows default viewer
        except Exception as exc:
            messagebox.showerror("SATVEX", f"Couldn't open {path}:\n{exc}", parent=self.root)

    def _copy_message(self, t):
        text = getattr(t, "_raw", None) or t.get("1.0", "end-1c")
        text = imagegen.IMAGE_REF.sub("", text).strip()
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.set_chat_status("Copied to clipboard.")

    # ------------------------------------------------------------------ sending
    def new_chat(self):
        self.current_conversation_id = None  # created lazily on the first message (no empty chats)
        self.show_ai()
        self.refresh_chat_list()

    def load_conversation(self, cid):
        self.current_conversation_id = cid
        self.show_ai()
        self.refresh_chat_list()

    def handle_ai(self, regenerate=False):
        if self.active_request is not None:
            self.set_chat_status("SATVEX is still replying - press Stop (Esc) first.", ERR)
            return
        if regenerate:
            conv = self.current_conversation_id
            msg = delete_trailing_assistant(conv) if conv else None
            if not msg:
                self.set_chat_status("Nothing to regenerate yet.")
                return
            self.show_ai()
        else:
            if not alive(self.ai_entry):
                return
            msg = self.ai_entry.get("1.0", "end").strip()
            if not msg:
                return
            self.ai_entry.delete("1.0", "end")
            conv = self.current_conversation_id
            if conv is None:
                conv = self.current_conversation_id = new_conversation(make_title(msg))
            elif count_messages(conv) == 0 and get_title(conv) in ("New chat", ""):
                rename_conversation(conv, make_title(msg))
            add_message(conv, "user", msg)
            self.chat_add("user", msg)

        conv = self.current_conversation_id
        history = [{"role": r, "content": c} for r, c in get_messages(conv)][:-1]
        req = AIRequest(id=next(_request_ids), conv=conv, message=msg)
        self.active_request = req
        req.bubble = self.chat_add("assistant", "", streaming=True)
        self.speaker.stop()
        self._update_send_button()
        self.set_chat_status("Thinking...")
        self.refresh_chat_list()
        if alive(self.feed):
            self.root.after(30, self.feed.to_bottom)
        threading.Thread(target=self._ai_worker, args=(req, history[-12:]), daemon=True).start()

    def _ai_worker(self, req, history):
        def put(kind, payload=None):
            self.ui_queue.put(("ai", (req.id, kind, payload)))
        try:
            cmd = assistant.understand_command(req.message)
            if cmd.get("action") == "IMAGE":
                self._image_worker(req, cmd["prompt"], put)
                return
            if cmd.get("action") != "CHAT":
                result = execute(cmd)
                if result is not None:
                    put(result["kind"], result)
                    return
            context = build_context(req.message)
            attachments = get_attachments(req.conv)
            for chunk in assistant.stream_ai(req.message, history, context, attachments, req.cancel):
                put("chunk", chunk)
            put("done", {"chat": True})
        except Exception as exc:
            log.exception("AI request failed")
            put("error", assistant.friendly_error(exc))

    def _image_worker(self, req, prompt, put):
        """Generate an image for a chat request (runs on the worker thread)."""
        if not imagegen.is_installed():
            put("done", {"text": imagegen.NOT_INSTALLED})
            return
        try:
            rec = imagegen.generate(
                prompt, style=get_setting("img_style"), size=get_setting("img_size"),
                quality=get_setting("img_quality"), cancel=req.cancel,
                status=lambda m: put("progress", m),
                progress=lambda s, n: put("progress", f"Generating image... step {s} of {n}  (Esc to stop)"))
            text = (f"Here's your image of **{prompt}** - {rec['width']}×{rec['height']}, "
                    f"{rec['seconds']:.0f} s, seed {rec['seed']}. Click it to open full size; "
                    f"all images are in **Image Studio**.\n\n{imagegen.image_ref(rec)}")
            put("done", {"text": text})
        except imagegen.ImageGenCancelled:
            put("done", {"text": "*(Image generation stopped.)*"})
        except imagegen.ImageGenError as exc:
            put("done", {"text": str(exc)})

    def stop_ai(self):
        self.speaker.stop()
        if self.active_request is not None:
            self.active_request.cancel.set()
            self.set_chat_status("Stopping...")

    def handle_ai_event(self, rid, kind, payload):
        req = self.active_request
        if req is None or req.id != rid:
            return  # stale event from a cancelled/abandoned request
        if kind == "progress":
            if alive(req.bubble):
                req.bubble._waiting = True  # placeholder text, replaced when finished
                set_plain(req.bubble, payload)
            self.set_chat_status(payload)
        elif kind == "chunk":
            req.partial.append(payload)
            if alive(req.bubble):
                follow = alive(self.feed) and self.feed.near_bottom()
                if getattr(req.bubble, "_waiting", False):
                    req.bubble._waiting = False
                    set_plain(req.bubble, "")
                    self.set_chat_status("Replying...  (Esc to stop)")
                append_plain(req.bubble, payload)
                if follow:
                    self.root.after(20, self.feed.to_bottom)
        elif kind == "done":
            if payload.get("chat"):
                text = "".join(req.partial).strip()
                if req.cancel.is_set():
                    text = (text + "\n\n*(stopped)*") if text else "*(Response stopped.)*"
                elif not text:
                    text = "*(The model returned an empty reply. Try rephrasing, or Regenerate.)*"
            else:
                text = payload.get("text", "")
            self._finish_request(req, text)
        elif kind == "confirm":
            ok = messagebox.askyesno("Please confirm", payload["question"] + "\n\nThis cannot be undone.", parent=self.root)
            try:
                text = perform_confirmed(payload) if ok else "Okay - nothing was deleted."
            except Exception as exc:
                log.exception("Confirmed action failed")
                text = f"That didn't work: {exc}"
            self._finish_request(req, text)
            self.refresh_current_page()
        elif kind == "error":
            self._finish_request(req, payload, speak=False)

    def _finish_request(self, req, text, speak=True):
        follow = alive(self.feed) and self.feed.near_bottom()
        try:
            if conversation_exists(req.conv):
                add_message(req.conv, "assistant", text)
        except Exception:
            log.exception("Could not save the assistant reply")
        if alive(req.bubble):
            req.bubble._waiting = False
            req.bubble._raw = text
            self._render_assistant(req.bubble, text)
        self.active_request = None
        self._update_send_button()
        self.set_chat_status(None)
        self.refresh_chat_list()
        if speak and self.voice_enabled and text:
            self.speaker.say(text)
        if follow:
            self.root.after(60, lambda: alive(self.feed) and self.feed.to_bottom())

    def _update_send_button(self):
        if not alive(self.send_button):
            return
        if self.active_request is not None:
            self.send_button.configure(text="■ Stop", bg=RED, activebackground=RED, command=self.stop_ai)
        else:
            self.send_button.configure(text="Send ↑", bg=BLUE, activebackground=BLUE, command=self.handle_ai)

    # ------------------------------------------------------------------ attachments
    def attach_file(self, path=None, prompt=None):
        if self.active_request is not None:
            self.set_chat_status("Wait for the current reply to finish first.", ERR)
            return
        path = path or filedialog.askopenfilename(title="Attach a document or dataset", filetypes=FILE_TYPES,
                                                  parent=self.root)
        if not path:
            return
        try:
            self.root.config(cursor="watch")
            self.root.update_idletasks()
            text, truncated = extract_document(path)
        except ExtractionError as exc:
            messagebox.showerror("Attach file", str(exc), parent=self.root)
            return
        except Exception as exc:
            log.exception("Could not read %s", path)
            messagebox.showerror("Attach file", f"Could not read this file.\n\n{exc}", parent=self.root)
            return
        finally:
            self.root.config(cursor="")
        if not text.strip():
            messagebox.showinfo("Attach file", "No readable text was found in this file.", parent=self.root)
            return
        name = Path(path).name
        conv = self.current_conversation_id
        if conv is None or not conversation_exists(conv):
            conv = self.current_conversation_id = new_conversation(make_title("File: " + name))
        add_attachment(conv, name, text)
        note = " Only the first part of this long file is used." if truncated else ""
        self.show_ai(status=f"Attached {name}.{note} Ask anything about it.")
        if prompt:
            self._insert_prompt(prompt)
        self.refresh_chat_list()

    def _render_attachments(self):
        if not alive(self.attach_bar):
            return
        for child in self.attach_bar.winfo_children():
            child.destroy()
        for aid, name, content in get_attachments(self.current_conversation_id):
            chip = tk.Frame(self.attach_bar, bg=CARD_ALT, highlightthickness=1, highlightbackground=BORDER)
            chip.pack(side="left", padx=(0, 6), pady=(0, 2))
            tk.Label(chip, text=f"⎘  {name}  ({len(content):,} chars)", font=(FONT, 8), fg=WHITE,
                     bg=CARD_ALT).pack(side="left", padx=(8, 4), pady=3)
            x = tk.Label(chip, text="✕", font=(FONT, 8, "bold"), fg=MUTED, bg=CARD_ALT, cursor="hand2")
            x.pack(side="left", padx=(0, 8))
            x.bind("<Button-1>", lambda e, a=aid, n=name: self._remove_attachment(a, n))

    def _remove_attachment(self, aid, name):
        if messagebox.askyesno("Remove file", f"Remove {name} from this conversation?", parent=self.root):
            delete_attachment(aid)
            self._render_attachments()

    # ------------------------------------------------------------------ export
    def export_current_chat(self):
        conv = self.current_conversation_id
        rows = get_messages(conv) if conv else []
        if not rows:
            messagebox.showinfo("Export chat", "This conversation is empty.", parent=self.root)
            return
        title = get_title(conv)
        safe = "".join(ch for ch in title if ch.isalnum() or ch in " -_").strip() or "satvex_conversation"
        path = filedialog.asksaveasfilename(defaultextension=".md", initialfile=safe[:50] + ".md", parent=self.root,
                                            filetypes=[("Markdown", "*.md"), ("Text file", "*.txt")])
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"# {title}\n\n")
                files = get_attachments(conv)
                if files:
                    f.write("Attached files: " + ", ".join(n for _a, n, _c in files) + "\n\n")
                for role, content in rows:
                    f.write(f"## {'You' if role == 'user' else 'SATVEX'}\n\n{content}\n\n")
            self.set_chat_status(f"Conversation exported to {path}")
        except Exception as exc:
            messagebox.showerror("Export chat", str(exc), parent=self.root)

    # ------------------------------------------------------------------ voice
    def _voice_label(self):
        return "Voice: On" if self.voice_enabled else "Voice: Off"

    def toggle_voice(self):
        self.voice_enabled = not self.voice_enabled
        set_setting("speak_replies", "1" if self.voice_enabled else "0")
        if not self.voice_enabled:
            self.speaker.stop()
        if alive(self.voice_button):
            self.voice_button.configure(text=self._voice_label(), bg=BLUE if self.voice_enabled else GREY,
                                        activebackground=BLUE if self.voice_enabled else GREY)
        self.set_chat_status("Spoken replies ON - SATVEX will read answers aloud (Esc stops speech)."
                             if self.voice_enabled else "Spoken replies OFF.")

    def _update_mic_button(self):
        if alive(self.mic_button):
            if self.listening:
                self.mic_button.configure(text="● Listening", bg=RED, activebackground=RED)
            else:
                self.mic_button.configure(text="Mic", bg="#176b60", activebackground="#176b60")
        if alive(self.voice_button):
            self.voice_button.configure(bg=BLUE if self.voice_enabled else GREY,
                                        activebackground=BLUE if self.voice_enabled else GREY)

    def start_listening(self):
        if self.listening:
            self.set_chat_status("Already listening...")
            return
        if self.active_request is not None:
            self.set_chat_status("Wait for the current reply to finish (or press Esc to stop it).", ERR)
            return
        if self.current_page != "chat":
            self.show_ai()
        ok, message = voice.microphone_status()
        if not ok:
            messagebox.showerror("Voice input unavailable", message, parent=self.root)
            return
        self.speaker.stop()
        self.listening = True
        self._update_mic_button()
        device = (get_setting("mic_device") or "").strip()
        device_index = int(device) if device.isdigit() else None
        engine = get_setting("stt_engine") or "auto"
        whisper_model = get_setting("whisper_model") or "base"

        def run():
            try:
                text = voice.transcribe_once(device_index, engine, whisper_model,
                                             on_status=lambda s: self.ui_queue.put(("status", s)))
                self.ui_queue.put(("voice_text", text))
            except voice.VoiceError as exc:
                self.ui_queue.put(("voice_error", str(exc)))
            except Exception as exc:
                log.exception("Voice input failed")
                self.ui_queue.put(("voice_error", f"Microphone error: {type(exc).__name__}: {exc}"))
            finally:
                self.ui_queue.put(("voice_end", None))
        threading.Thread(target=run, name="satvex-listen", daemon=True).start()

    def on_voice_text(self, text):
        if self.current_page != "chat" or not alive(self.ai_entry):
            self.show_ai()
        self.ai_entry.delete("1.0", "end")
        self.ai_entry.insert("1.0", text)
        if get_setting("voice_autosend") == "1":
            self.handle_ai()
        else:
            self.set_chat_status(f"Heard: \"{text}\" - press Enter to send or edit it first.")
