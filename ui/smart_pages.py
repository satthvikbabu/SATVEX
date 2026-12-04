"""SATVEX 6 pages: Agent, My Documents, Recorder, Study Cards, Habits, the plan-review dialog and Quick Ask."""
import logging
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from ai import agent, assistant
from features import habits, library, recorder, study
from features.settings import get_setting
from ui.theme import (ACCENT, BG, BLUE, CARD, CARD_ALT, DIM, DONE, ERR, FONT, GREEN, GREY, MUTED, OK, RED, SIDE,
                      SLATE, WARN, WHITE)
from ui.widgets import alive, button, entry, message_text, set_markdown, textbox

log = logging.getLogger("satvex.smart")


def _fmt_secs(s):
    s = int(s or 0)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class SmartMixin:
    def init_smart(self):
        self.rec = None              # the Recorder while recording
        self.rec_job = None          # {"id", "cancel"} while transcribing / writing notes
        self.rec_selected = None
        self.lib_job = None
        self.study_session = None    # {"deck", "cards", "index", "shown"}

    def _bg_task(self, work, done):
        """Run work() on a thread, then done(result, error) on the Tk thread."""
        def run():
            try:
                result, err = work(), None
            except Exception as exc:
                log.exception("Background task failed")
                result, err = None, exc
            self.ui_queue.put(("call", lambda: done(result, err)))
        threading.Thread(target=run, daemon=True).start()

    # ================================================================== Agent
    def show_agent(self):
        self.clear(page="agent")
        self.heading("Agent", "Describe a goal. SATVEX plans it as tasks, calendar blocks and reminders - you review "
                              "everything before anything is created.")
        card = tk.Frame(self.body, bg=CARD)
        card.pack(fill="x", padx=36, pady=4)
        tk.Label(card, text="What do you want to achieve?", fg=WHITE, bg=CARD, font=(FONT, 11, "bold")).pack(
            anchor="w", padx=16, pady=(14, 4))
        goal = textbox(card, height=4)
        goal.pack(fill="x", padx=16)
        examples = tk.Frame(card, bg=CARD)
        examples.pack(anchor="w", padx=16, pady=(8, 0))
        for text in ("Plan my exam week: maths on monday, physics on thursday, 2 study blocks a day",
                     "Help me finish my project report by friday",
                     "Build a habit of exercising 3 times a week this month"):
            tk.Button(examples, text=text[:46] + ("…" if len(text) > 46 else ""), font=(FONT, 8), fg="#dce5f5",
                      bg=CARD_ALT, relief="flat", bd=0, padx=8, pady=5, cursor="hand2",
                      command=lambda t=text: (goal.delete("1.0", "end"), goal.insert("1.0", t))).pack(side="left", padx=(0, 6))
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x", padx=16, pady=(10, 14))
        status = tk.Label(row, text="Tip: in chat you can also type  /plan your goal", fg=MUTED, bg=CARD, font=(FONT, 9))

        def go():
            text = goal.get("1.0", "end").strip()
            if not text:
                status.configure(text="Describe your goal first.", fg=ERR)
                return
            btn.configure(state="disabled")
            status.configure(text="Planning with your local AI... (10-40 seconds)", fg=ACCENT)

            def done(result, err):
                if alive(btn):
                    btn.configure(state="normal")
                if err:
                    if alive(status):
                        status.configure(text=str(err) if isinstance(err, agent.AgentError)
                                         else assistant.friendly_error(err).replace("**", ""), fg=ERR)
                    return
                if alive(status):
                    status.configure(text="Plan ready - review it in the window.", fg=OK)
                self.review_plan(result[0], result[1], lambda report: self._agent_done(report))
            self._bg_task(lambda: agent.make_plan(text, model=assistant.model_name(
                "smart" if smart.get() and assistant.is_model_installed(assistant.model_name("smart")) else "fast")), done)
        btn = button(row, "Make a plan", go, BLUE)
        btn.pack(side="left")
        smart = tk.IntVar(value=0)
        tk.Checkbutton(row, text="Use Smart model", variable=smart, bg=CARD, fg=WHITE, selectcolor=CARD,
                       activebackground=CARD, activeforeground=WHITE).pack(side="left", padx=10)
        status.pack(side="left", padx=6)
        goal.focus_set()

    def _agent_done(self, report):
        self.refresh_current_page()
        messagebox.showinfo("Agent", report.replace("**", "").replace("- ", "• "), parent=self.root)

    def review_plan(self, summary, actions, on_done):
        """Dialog listing proposed items with tick boxes. on_done(report_markdown) after Apply or Cancel."""
        d = self.dialog("Review the plan", 640, 560)
        tk.Label(d, text="Review the plan", fg=WHITE, bg=SIDE, font=(FONT, 14, "bold")).pack(anchor="w", padx=20, pady=(16, 2))
        if summary:
            tk.Label(d, text=summary, fg=MUTED, bg=SIDE, wraplength=590, justify="left").pack(anchor="w", padx=20)
        tk.Label(d, text="Untick anything you don't want. Nothing is created until you click Create.", fg=DIM,
                 bg=SIDE, font=(FONT, 9)).pack(anchor="w", padx=20, pady=(6, 6))
        from ui.widgets import ScrollableFrame
        box = ScrollableFrame(d, bg=SIDE)
        box.pack(fill="both", expand=True, padx=14)
        icons = {"task": "✅", "event": "📅", "reminder": "⏰"}
        vars_ = []
        for a in actions:
            v = tk.IntVar(value=1)
            vars_.append(v)
            tk.Checkbutton(box.inner, text=f"{icons[a['type']]}  {agent.describe(a)}", variable=v, anchor="w",
                           justify="left", wraplength=560, bg=SIDE, fg=WHITE, selectcolor=CARD, activebackground=SIDE,
                           activeforeground=WHITE, font=(FONT, 10)).pack(fill="x", anchor="w", pady=2)
        row = tk.Frame(d, bg=SIDE)
        row.pack(fill="x", padx=20, pady=12)
        state = {"done": False}

        def finish(apply):
            if state["done"]:
                return
            state["done"] = True
            chosen = [a for a, v in zip(actions, vars_) if v.get()] if apply else []
            report = agent.apply_actions(chosen) if chosen else "Okay - nothing was created."
            d.destroy()
            on_done(report)
        button(row, f"Create selected ({len(actions)})", lambda: finish(True), GREEN).pack(side="left")
        button(row, "Cancel", lambda: finish(False), GREY).pack(side="left", padx=8)
        d.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        d.bind("<Escape>", lambda e: finish(False))

    # ================================================================== My Documents
    def show_library(self):
        self.clear(page="library")
        self.heading("My Documents", "Add folders of PDFs, Word and text files. Then ask questions across all of them "
                                     "in chat (📚 Docs button) - answers cite the file and page.")
        st = library.stats()
        embed_model = get_setting("embed_model")
        meaning = assistant.is_model_installed(embed_model)
        info = (f"{st['files']} file(s) · {st['chunks']} passages indexed · "
                + ("meaning-based search ON" if meaning else f"keyword search (for meaning-based search: ollama pull {embed_model})"))
        tk.Label(self.body, text=info, fg=OK if meaning else MUTED, bg=BG, font=(FONT, 9)).pack(anchor="w", padx=38)

        bar = tk.Frame(self.body, bg=BG)
        bar.pack(anchor="w", padx=36, pady=10)
        status = tk.Label(self.body, text="", fg=MUTED, bg=BG, font=(FONT, 9), anchor="w")

        def index(paths, folder=None):
            if self.lib_job:
                return
            cancel = threading.Event()
            self.lib_job = {"cancel": cancel}

            def progress(i, n, name):
                self.ui_queue.put(("call", lambda: alive(status) and status.configure(
                    text=f"Indexing {i}/{n}: {name}  (embedding takes a few seconds per file)", fg=ACCENT)))

            def work():
                if folder:
                    return library.add_folder(folder, progress, cancel)
                errors, chunks = [], 0
                for i, p in enumerate(paths, 1):
                    progress(i, len(paths), p)
                    try:
                        chunks += library.add_file(p)
                    except Exception as exc:
                        errors.append(f"{p}: {exc}")
                return len(paths), chunks, errors

            def done(result, err):
                self.lib_job = None
                if self.current_page == "library":
                    self.show_library()
                if err:
                    messagebox.showerror("My Documents", str(err), parent=self.root)
                elif result[2]:
                    messagebox.showwarning("My Documents", "Some files couldn't be read:\n\n" + "\n".join(result[2][:10]),
                                           parent=self.root)
            self._bg_task(work, done)
            status.configure(text="Starting...", fg=ACCENT)

        button(bar, "+ Add folder...", lambda: (lambda f: f and index(None, folder=f))(
            filedialog.askdirectory(title="Choose a folder of documents", parent=self.root)), BLUE).pack(side="left")
        button(bar, "+ Add files...", lambda: (lambda fs: fs and index(list(fs)))(filedialog.askopenfilenames(
            title="Choose documents", parent=self.root,
            filetypes=[("Documents", "*.pdf *.docx *.txt *.md *.py *.json *.log")])), GREY).pack(side="left", padx=8)
        status.pack(fill="x", padx=38)
        if self.lib_job:
            status.configure(text="Indexing in progress...", fg=ACCENT)

        ask = tk.Frame(self.body, bg=CARD)
        ask.pack(fill="x", padx=36, pady=8)
        tk.Label(ask, text="Ask your documents", fg=WHITE, bg=CARD, font=(FONT, 11, "bold")).pack(anchor="w", padx=16, pady=(12, 4))
        row = tk.Frame(ask, bg=CARD)
        row.pack(fill="x", padx=16, pady=(0, 14))
        q = entry(row)
        q.pack(side="left", fill="x", expand=True, ipady=5)

        def ask_docs(_e=None):
            text = q.get().strip()
            if text:
                self.docs_mode = True
                self.new_chat()
                self._insert_prompt(text, send=True)
        button(row, "Ask", ask_docs, BLUE).pack(side="left", padx=8)
        q.bind("<Return>", ask_docs)

        sources = library.list_sources()
        self.section(f"Indexed files ({len(sources)})")
        if not sources:
            self.empty("No documents yet. Add your notes, textbooks or project files above.")
        for s in sources[:300]:
            r = tk.Frame(self.body, bg=CARD)
            r.pack(fill="x", padx=36, pady=2)
            tk.Label(r, text=f"📄  {s['name']}", fg=WHITE, bg=CARD, font=(FONT, 10), anchor="w").pack(side="left", padx=12, pady=7)
            tk.Label(r, text=f"{s['chunks']} passages", fg=DIM, bg=CARD, font=(FONT, 8)).pack(side="left")
            button(r, "Remove", lambda x=s["id"]: (library.remove_source(x), self.show_library()), RED,
                   small=True).pack(side="right", padx=8)
            button(r, "Open", lambda p=s["path"]: self.open_file(p), SLATE, small=True).pack(side="right")

    # ================================================================== Recorder
    def show_recorder(self):
        self.clear(page="recorder")
        self.heading("Meeting & Lecture Recorder", "Record, transcribe offline with Whisper, then get notes and "
                                                   "action items. Audio never leaves this computer.")
        from features.voice import whisper_available
        if not whisper_available():
            tk.Label(self.body, text="Offline transcription isn't installed yet: run Install_Voice_Input.bat and "
                                     "answer Y. You can still record now and transcribe later.",
                     fg=WARN, bg=BG, wraplength=760, justify="left").pack(anchor="w", padx=38, pady=(0, 6))
        card = tk.Frame(self.body, bg=CARD)
        card.pack(fill="x", padx=36, pady=4)
        top = tk.Frame(card, bg=CARD)
        top.pack(fill="x", padx=16, pady=14)
        title = entry(top, width=36)
        title.pack(side="left", ipady=5)
        title.insert(0, "Lecture / meeting title")
        title.bind("<FocusIn>", lambda e: title.get() == "Lecture / meeting title" and title.delete(0, "end"))
        rec_btn = button(top, "● Record", None, RED)
        rec_btn.pack(side="left", padx=10)
        clock = tk.Label(top, text="0:00", fg=WHITE, bg=CARD, font=(FONT, 16, "bold"))
        clock.pack(side="left", padx=8)
        level = ttk.Progressbar(top, mode="determinate", length=160, maximum=100)
        level.pack(side="left", padx=8)
        status = tk.Label(card, text="", fg=MUTED, bg=CARD, font=(FONT, 9), anchor="w")
        status.pack(fill="x", padx=16, pady=(0, 12))

        def tick():
            if self.rec and alive(clock):
                clock.configure(text=_fmt_secs(self.rec.elapsed()))
                level.configure(value=int(self.rec.level * 100))
                self.root.after(200, tick)

        def toggle():
            if self.rec is None:
                device = (get_setting("mic_device") or "").strip()
                r = recorder.Recorder(int(device) if device.isdigit() else None)
                try:
                    r.start()
                except recorder.RecorderError as exc:
                    messagebox.showerror("Recorder", str(exc), parent=self.root)
                    return
                self.rec = r
                rec_btn.configure(text="■ Stop & transcribe", bg=GREY, activebackground=GREY)
                status.configure(text="Recording... you can switch to other pages; come back here to stop.", fg=ACCENT)
                tick()
            else:
                name = title.get().strip()
                rec_id = self.rec.stop(None if name == "Lecture / meeting title" else name)
                self.rec = None
                self.rec_selected = rec_id
                self.process_recording(rec_id, notes=True)
                self.show_recorder()
        rec_btn.configure(command=toggle)
        if self.rec:
            rec_btn.configure(text="■ Stop & transcribe", bg=GREY, activebackground=GREY)
            status.configure(text="Recording...", fg=ACCENT)
            tick()
        if self.rec_job:
            status.configure(text=self.rec_job.get("status", "Working..."), fg=ACCENT)
            self.rec_job["label"] = status

        items = recorder.list_recordings()
        if self.rec_selected is None and items:
            self.rec_selected = items[0]["id"]
        sel = next((r for r in items if r["id"] == self.rec_selected), None)
        if sel:
            self._recording_detail(sel)
        self.section(f"Recordings ({len(items)})")
        if not items:
            self.empty("No recordings yet.")
        for r in items:
            row = tk.Frame(self.body, bg=BLUE if sel and r["id"] == sel["id"] else CARD)
            row.pack(fill="x", padx=36, pady=2)
            inner = tk.Frame(row, bg=CARD)
            inner.pack(fill="x", padx=(3, 0))
            state = "notes ready" if r["summary"] else "transcribed" if r["transcript"] else "audio only"
            tk.Button(inner, text=f"🎙  {r['title']}   ·  {_fmt_secs(r['seconds'])}  ·  {state}", anchor="w", fg=WHITE,
                      bg=CARD, relief="flat", bd=0, cursor="hand2", font=(FONT, 10),
                      command=lambda x=r["id"]: (setattr(self, "rec_selected", x), self.show_recorder())).pack(
                side="left", fill="x", expand=True, padx=10, pady=7)
            button(inner, "Delete", lambda x=r: self._delete_recording(x), RED, small=True).pack(side="right", padx=8)

    def _recording_detail(self, r):
        self.section(r["title"])
        bar = tk.Frame(self.body, bg=BG)
        bar.pack(anchor="w", padx=36, pady=(0, 6))
        busy = self.rec_job is not None
        for label, fn, color in (("Transcribe" if not r["transcript"] else "Re-transcribe",
                                  lambda: self.process_recording(r["id"], notes=False), SLATE),
                                 ("Make notes", lambda: self.process_recording(r["id"], notes=True, transcribe=False), GREEN),
                                 ("Find tasks", lambda: self._recording_tasks(r), BLUE),
                                 ("Chat about it", lambda: self._recording_chat(r), GREY),
                                 ("Play audio", lambda: self.open_file(r["path"]), GREY)):
            b = button(bar, label, fn, color, small=True)
            b.pack(side="left", padx=(0, 6))
            if busy or (label in ("Make notes", "Find tasks", "Chat about it") and not r["transcript"]):
                b.configure(state="disabled")
        if r["summary"]:
            t = message_text(self.body, CARD)
            t.pack(fill="x", padx=36, pady=4)
            set_markdown(t, r["summary"])
        if r["transcript"]:
            tk.Label(self.body, text="Transcript", fg=MUTED, bg=BG, font=(FONT, 9, "bold")).pack(anchor="w", padx=38, pady=(8, 2))
            box = textbox(self.body, height=10)
            box.pack(fill="x", padx=36)
            box.insert("1.0", r["transcript"])
            box.configure(state="disabled")

    def process_recording(self, rec_id, notes=True, transcribe=True):
        if self.rec_job:
            return
        cancel = threading.Event()
        job = {"cancel": cancel, "status": "Starting...", "label": None}
        self.rec_job = job

        def say(text):
            job["status"] = text
            self.ui_queue.put(("call", lambda: alive(job["label"]) and job["label"].configure(text=text, fg=ACCENT)))

        def work():
            r = recorder.get_recording(rec_id)
            transcript = r["transcript"]
            if transcribe or not transcript:
                say("Transcribing offline... 0%")
                transcript = recorder.transcribe_file(r["path"], get_setting("whisper_model") or "base",
                                                      progress=lambda f: say(f"Transcribing offline... {int(f * 100)}%"),
                                                      cancel=cancel)
                recorder.update_recording(rec_id, transcript=transcript)
            if notes and transcript.strip():
                say("Writing notes with your local AI...")
                recorder.update_recording(rec_id, summary=recorder.make_notes(transcript))
            return True

        def done(_result, err):
            self.rec_job = None
            if err:
                messagebox.showerror("Recorder", str(err) if isinstance(err, recorder.RecorderError)
                                     else assistant.friendly_error(err).replace("**", ""), parent=self.root)
            elif self.current_page != "recorder":
                self.set_chat_status("Your recording notes are ready (Recorder page).")
            if self.current_page == "recorder":
                self.show_recorder()
        self._bg_task(work, done)
        if self.current_page == "recorder":
            self.show_recorder()

    def _recording_tasks(self, r):
        def done(items, err):
            if err:
                messagebox.showerror("Recorder", assistant.friendly_error(err).replace("**", ""), parent=self.root)
                return
            if not items:
                messagebox.showinfo("Recorder", "No action items were found in this recording.", parent=self.root)
                return
            actions = [{"type": "task", "title": i["title"], "priority": "Medium", "deadline": i["deadline"]}
                       for i in items]
            self.review_plan(f"Action items from \"{r['title']}\"", actions, lambda report: self._agent_done(report))
        self._bg_task(lambda: recorder.find_actions(r["transcript"]), done)
        messagebox.showinfo("Recorder", "Looking for action items... the review window opens when ready.", parent=self.root)

    def _recording_chat(self, r):
        from features.attachments import add_attachment
        from features.chat_history import make_title, new_conversation
        conv = new_conversation(make_title("Recording: " + r["title"]))
        add_attachment(conv, f"Transcript - {r['title']}", r["transcript"])
        self.load_conversation(conv)
        self._insert_prompt("Using the transcript, ")

    def _delete_recording(self, r):
        if messagebox.askyesno("Delete recording", f"Delete \"{r['title']}\" (audio, transcript and notes)?",
                               parent=self.root):
            recorder.delete_recording(r["id"])
            if self.rec_selected == r["id"]:
                self.rec_selected = None
            self.show_recorder()

    # ================================================================== Study cards
    def show_study(self):
        self.clear(page="study cards")
        if self.study_session:
            return self._study_review()
        self.heading("Study Cards", "Flashcards made by your local AI, reviewed with spaced repetition: cards you know "
                                    "come back later, cards you forget come back tomorrow.")
        card = tk.Frame(self.body, bg=CARD)
        card.pack(fill="x", padx=36, pady=4)
        tk.Label(card, text="Create cards with AI", fg=WHITE, bg=CARD, font=(FONT, 11, "bold")).pack(anchor="w", padx=16, pady=(12, 4))
        row = tk.Frame(card, bg=CARD)
        row.pack(fill="x", padx=16)
        tk.Label(row, text="Deck", fg=MUTED, bg=CARD).pack(side="left")
        deck = entry(row, width=22)
        deck.pack(side="left", padx=(6, 14), ipady=3)
        tk.Label(row, text="Cards", fg=MUTED, bg=CARD).pack(side="left")
        count = ttk.Combobox(row, values=["5", "10", "15", "20"], state="readonly", width=4)
        count.set("10")
        count.pack(side="left", padx=6)
        tk.Label(card, text="Paste notes, or type a topic (e.g. 'Newton's laws of motion'):", fg=MUTED, bg=CARD,
                 font=(FONT, 9)).pack(anchor="w", padx=16, pady=(8, 2))
        material = textbox(card, height=6)
        material.pack(fill="x", padx=16)
        acts = tk.Frame(card, bg=CARD)
        acts.pack(fill="x", padx=16, pady=(8, 14))
        status = tk.Label(acts, text="", fg=MUTED, bg=CARD, font=(FONT, 9))

        def from_file():
            path = filedialog.askopenfilename(parent=self.root, filetypes=[("Documents", "*.pdf *.docx *.txt *.md")])
            if path:
                from features.files import extract_document
                try:
                    text, _t = extract_document(path)
                except Exception as exc:
                    messagebox.showerror("Study Cards", str(exc), parent=self.root)
                    return
                material.delete("1.0", "end")
                material.insert("1.0", text)
                if not deck.get().strip():
                    from pathlib import Path
                    deck.insert(0, Path(path).stem[:30])

        def create():
            text = material.get("1.0", "end").strip()
            name = deck.get().strip() or (text[:30] if len(text) < 60 else "General")
            if not text:
                status.configure(text="Paste notes or type a topic first.", fg=ERR)
                return
            gen.configure(state="disabled")
            status.configure(text="Writing flashcards with your local AI...", fg=ACCENT)

            def done(cards, err):
                if alive(gen):
                    gen.configure(state="normal")
                if err:
                    if alive(status):
                        status.configure(text=str(err) if isinstance(err, ValueError)
                                         else assistant.friendly_error(err).replace("**", ""), fg=ERR)
                    return
                for front, back in cards:
                    study.add_card(name, front, back)
                if self.current_page == "study cards":
                    self.show_study()
                messagebox.showinfo("Study Cards", f"Added {len(cards)} cards to \"{name}\".", parent=self.root)
            self._bg_task(lambda: study.generate_cards(text, int(count.get())), done)
        gen = button(acts, "✨ Create cards", create, GREEN)
        gen.pack(side="left")
        button(acts, "From a file...", from_file, GREY).pack(side="left", padx=8)
        status.pack(side="left", padx=8)

        decks = study.decks()
        self.section("Decks")
        if not decks:
            self.empty("No decks yet. Create your first cards above.")
        for name, total, due in decks:
            r = tk.Frame(self.body, bg=CARD)
            r.pack(fill="x", padx=36, pady=3)
            tk.Label(r, text=f"🗂  {name}", fg=WHITE, bg=CARD, font=(FONT, 11, "bold")).pack(side="left", padx=12, pady=10)
            tk.Label(r, text=f"{total} cards · {due or 0} due today", fg=WARN if due else MUTED, bg=CARD,
                     font=(FONT, 9)).pack(side="left", padx=8)
            button(r, "Delete", lambda n=name: messagebox.askyesno("Delete deck", f"Delete the deck \"{n}\"?",
                                                                   parent=self.root) and (study.delete_deck(n), self.show_study()),
                   RED, small=True).pack(side="right", padx=8)
            b = button(r, f"Review ({due or 0})", lambda n=name: self._start_review(n), BLUE, small=True)
            b.pack(side="right")
            if not due:
                b.configure(state="disabled")

    def _start_review(self, deck):
        cards = study.due_cards(deck)
        if cards:
            self.study_session = {"deck": deck, "cards": cards, "index": 0, "shown": False, "right": 0}
            self.show_study()

    def _study_review(self):
        s = self.study_session
        if s["index"] >= len(s["cards"]):
            self.study_session = None
            self.heading("Session complete 🎉", f"You reviewed {len(s['cards'])} cards from \"{s['deck']}\".")
            button(self.body, "Back to decks", self.show_study, BLUE).pack(anchor="w", padx=36, pady=10)
            return
        c = s["cards"][s["index"]]
        self.heading(s["deck"], f"Card {s['index'] + 1} of {len(s['cards'])}")
        box = tk.Frame(self.body, bg=CARD)
        box.pack(fill="x", padx=36, pady=8)
        tk.Label(box, text=c["front"], fg=WHITE, bg=CARD, font=(FONT, 15, "bold"), wraplength=720,
                 justify="left").pack(anchor="w", padx=20, pady=20)
        row = tk.Frame(self.body, bg=BG)
        row.pack(anchor="w", padx=36, pady=8)
        if not s["shown"]:
            show = button(row, "Show answer  (Space)", lambda: (s.update(shown=True), self.show_study()), BLUE)
            show.pack(side="left")
            self.root.bind("<space>", lambda e: (s.update(shown=True), self.show_study()) if self.current_page == "study cards" else None)
        else:
            self.root.unbind("<space>")
            ans = tk.Frame(self.body, bg=CARD_ALT)
            ans.pack(fill="x", padx=36, pady=(0, 8), before=row)
            tk.Label(ans, text=c["back"], fg=DONE, bg=CARD_ALT, font=(FONT, 12), wraplength=720,
                     justify="left").pack(anchor="w", padx=20, pady=16)

            def grade(g):
                study.review(c, g)
                s["index"] += 1
                s["shown"] = False
                self.show_study()
            for label, g, color in (("Again", 0, RED), ("Hard", 3, SLATE), ("Good", 4, BLUE), ("Easy", 5, GREEN)):
                button(row, label, lambda g=g: grade(g), color).pack(side="left", padx=(0, 8))
        button(row, "End session", lambda: (setattr(self, "study_session", None), self.root.unbind("<space>"),
                                            self.show_study()), GREY, small=True).pack(side="left", padx=20)

    # ================================================================== Habits
    def show_habits(self):
        self.clear(page="habits")
        self.heading("Habits", "Tick a habit each day you do it. Keep the 🔥 streak going.")
        add = tk.Frame(self.body, bg=BG)
        add.pack(fill="x", padx=36, pady=(0, 10))
        e = entry(add, width=40)
        e.pack(side="left", ipady=6)

        def save(_e=None):
            try:
                habits.add_habit(e.get())
            except ValueError:
                return
            self.show_habits()
        button(add, "+ Add habit", save).pack(side="left", padx=8)
        e.bind("<Return>", save)
        items = habits.get_habits()
        if not items:
            self.empty("No habits yet. Try: Study 1 hour · Drink 8 glasses of water · Read 10 pages · Exercise")
        for h in items:
            r = tk.Frame(self.body, bg=CARD)
            r.pack(fill="x", padx=36, pady=3)
            tick = tk.Label(r, text="✔" if h["done_today"] else "○", font=(FONT, 15, "bold"),
                            fg=DONE if h["done_today"] else MUTED, bg=CARD, cursor="hand2", width=2)
            tick.pack(side="left", padx=(10, 4), pady=8)
            tick.bind("<Button-1>", lambda ev, x=h["id"]: (habits.toggle_today(x), self.show_habits()))
            tk.Label(r, text=h["name"], fg=WHITE, bg=CARD, font=(FONT, 11, "bold")).pack(side="left", padx=6)
            tk.Label(r, text=f"🔥 {h['streak']} day{'s' if h['streak'] != 1 else ''}", fg=WARN if h["streak"] else DIM,
                     bg=CARD, font=(FONT, 10)).pack(side="left", padx=12)
            button(r, "Delete", lambda x=h: messagebox.askyesno("Delete habit", f"Delete \"{x['name']}\" and its history?",
                                                                parent=self.root) and (habits.delete_habit(x["id"]), self.show_habits()),
                   RED, small=True).pack(side="right", padx=8)
            week = tk.Frame(r, bg=CARD)
            week.pack(side="right", padx=10)
            for done in h["last7"]:
                tk.Label(week, text="●", fg=OK if done else "#3a4252", bg=CARD, font=(FONT, 11)).pack(side="left")
        if items:
            tk.Label(self.body, text="Dots = the last 7 days, today on the right.", fg=DIM, bg=BG,
                     font=(FONT, 8)).pack(anchor="w", padx=38, pady=4)

    # ================================================================== Quick Ask (global hotkey)
    def quick_ask(self):
        if alive(getattr(self, "quick_window", None)):
            self.quick_window.deiconify()
            self.quick_window.lift()
            self.quick_window.focus_force()
            return
        w = tk.Toplevel(self.root)
        self.quick_window = w
        w.overrideredirect(True)  # no title bar: a floating search-style box
        w.attributes("-topmost", True)
        w.configure(bg=BLUE)
        sw = w.winfo_screenwidth()
        w.geometry(f"640x64+{(sw - 640) // 2}+160")
        inner = tk.Frame(w, bg=SIDE)
        inner.pack(fill="both", expand=True, padx=2, pady=2)
        tk.Label(inner, text="SATVEX", fg=ACCENT, bg=SIDE, font=(FONT, 11, "bold")).pack(side="left", padx=(14, 8))
        e = tk.Entry(inner, font=(FONT, 13), bg=SIDE, fg=WHITE, insertbackground=WHITE, relief="flat")
        e.pack(side="left", fill="both", expand=True, pady=12)
        tk.Label(inner, text="Enter ↵  ·  Esc", fg=DIM, bg=SIDE, font=(FONT, 8)).pack(side="right", padx=12)

        def send(_e=None):
            text = e.get().strip()
            w.destroy()
            if text:
                self.show_main_window()
                if self.active_request is not None:
                    self.set_chat_status("SATVEX is still replying - your quick question was put in the box.")
                    if not alive(self.ai_entry):
                        self.show_ai()
                    self._insert_prompt(text)
                    return
                self.new_chat()
                self._insert_prompt(text, send=True)
        e.bind("<Return>", send)
        w.bind("<Escape>", lambda ev: w.destroy())
        e.bind("<FocusOut>", lambda ev: w.after(150, lambda: alive(w) and w.focus_get() is None and w.destroy()))
        w.after(50, lambda: (w.focus_force(), e.focus_set()))
