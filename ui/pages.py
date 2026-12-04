"""Workspace pages: dashboard, tasks, notes, reminders, calendar, planner, analytics and memory."""
import tkinter as tk
from datetime import date, datetime, timedelta
from tkinter import messagebox, ttk

from ai.timeparse import parse_date, parse_when
from features.attachments import add_attachment
from features.chat_history import make_title, new_conversation
from features.events import add_event, delete_event, get_events
from features.memory import delete_memory, get_memories, save_memory
from features.notes import add_note, delete_note, get_note, get_notes, update_note
from features.reminders import REPEATS, add_reminder, complete_reminder, delete_reminder, get_reminders, get_repeats
from features.tasks import (add_task, complete_task, completed_since, delete_task, get_task, get_tasks,
                            reopen_task, update_task)
from ui.theme import (ACCENT, BG, BLUE, CARD, DIM, DONE, ERR, FONT, GREEN, GREY, MUTED, RED, SIDE,
                      SLATE, WARN, WHITE)
from ui.widgets import alive, button, entry, textbox

PRIORITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}
PRIORITY_COLOR = {"High": ERR, "Medium": WARN, "Low": ACCENT}


def parse_user_datetime(text, now=None):
    """Accept 'YYYY-MM-DD HH:MM' or natural language such as 'tomorrow 9am'. Returns datetime or None."""
    text = (text or "").strip()
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError:
        return parse_when(text, now)


def parse_user_date(text):
    text = (text or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return parse_date(text)


def _sort_tasks(tasks):
    return sorted(tasks, key=lambda t: (t[5], PRIORITY_ORDER.get(t[3], 1), t[4] or "9999-99-99", -t[0]))


def _nice_day(day):
    today = date.today()
    if day == today:
        return "Today"
    if day == today + timedelta(days=1):
        return "Tomorrow"
    if day == today - timedelta(days=1):
        return "Yesterday"
    return day.strftime("%A %d %B %Y")


class PagesMixin:
    # ------------------------------------------------------------------ dashboard
    def show_dashboard(self):
        self.clear(page="dashboard")
        now = datetime.now()
        greet = "Good morning" if now.hour < 12 else "Good afternoon" if now.hour < 17 else "Good evening"
        self.heading(greet, now.strftime("%A, %d %B %Y") + "  ·  your productivity at a glance")
        tasks = get_tasks()
        reminders = get_reminders()
        pending = [t for t in tasks if not t[5]]
        today = date.today().isoformat()
        overdue = [t for t in pending if t[4] and t[4] < today]
        upcoming = [r for r in reminders if not r[3]]
        week_done = completed_since(now - timedelta(days=7))

        row = tk.Frame(self.body, bg=BG)
        row.pack(fill="x", padx=36, pady=(4, 10))
        for label, value, color in [("PENDING TASKS", len(pending), WHITE), ("OVERDUE", len(overdue), ERR if overdue else WHITE),
                                    ("DONE THIS WEEK", week_done, DONE), ("NOTES", len(get_notes()), WHITE),
                                    ("REMINDERS", len(upcoming), WHITE)]:
            box = tk.Frame(row, bg=CARD, width=132, height=84)
            box.pack(side="left", padx=(0, 9))
            box.pack_propagate(False)
            tk.Label(box, text=label, font=(FONT, 8, "bold"), fg=MUTED, bg=CARD).pack(anchor="w", padx=12, pady=(13, 2))
            tk.Label(box, text=str(value), font=(FONT, 21, "bold"), fg=color, bg=CARD).pack(anchor="w", padx=12)

        actions = tk.Frame(self.body, bg=BG)
        actions.pack(anchor="w", padx=36, pady=(2, 6))
        button(actions, "+ Task", lambda: self.open_task()).pack(side="left", padx=(0, 6))
        button(actions, "+ Note", lambda: self.open_note(), GREY).pack(side="left", padx=(0, 6))
        button(actions, "+ Reminder", lambda: self.open_reminder(), GREY).pack(side="left", padx=(0, 6))
        button(actions, "Plan my day with AI", self.plan_with_ai, GREEN).pack(side="left", padx=(0, 6))
        button(actions, "☀ Daily briefing", self.run_briefing, SLATE).pack(side="left", padx=(0, 6))
        button(actions, "🤖 Agent", self.show_agent, SLATE).pack(side="left")

        from features import habits, study
        hs = habits.get_habits()
        due_cards = sum(d[2] or 0 for d in study.decks())
        if hs or due_cards:
            strip = tk.Frame(self.body, bg=BG)
            strip.pack(anchor="w", padx=36, pady=(6, 0))
            if hs:
                left = sum(1 for h in hs if not h["done_today"])
                best = max(h["streak"] for h in hs)
                tk.Button(strip, text=f"Habits: {len(hs) - left}/{len(hs)} done today  ·  best streak 🔥 {best}",
                          command=self.show_habits, fg=WARN if left else DONE, bg=CARD, relief="flat", bd=0, padx=10,
                          pady=6, cursor="hand2", font=(FONT, 9)).pack(side="left", padx=(0, 8))
            if due_cards:
                tk.Button(strip, text=f"🗂 {due_cards} flashcard(s) due", command=self.show_study, fg=ACCENT, bg=CARD,
                          relief="flat", bd=0, padx=10, pady=6, cursor="hand2", font=(FONT, 9)).pack(side="left")

        self.section("Today")
        agenda = self._agenda_items()
        todays = [i for i in agenda if i[0][:10] <= today]
        if not todays:
            self.empty("Nothing scheduled or overdue for today.")
        for when, kind, label, _extra in todays[:8]:
            self._agenda_row(when, kind, label)

        self.section("Top tasks")
        if not pending:
            self.empty("No pending tasks. Add one with + Task, or type 'add task ...' in chat.")
        for t in _sort_tasks(pending)[:6]:
            self.task_row(t, compact=True)

    def plan_with_ai(self):
        self.new_chat()
        self._insert_prompt("Help me plan my day. Look at my pending tasks, deadlines and reminders, then give me a "
                            "realistic, time-blocked plan with breaks. Put overdue and high-priority work first.", send=True)

    def _agenda_items(self):
        items = []
        for t in get_tasks():
            if not t[5] and t[4]:
                items.append((t[4] + " 23:59", "Task due", t[1], t[0]))
        for r in get_reminders():
            if not r[3]:
                items.append((r[2], "Reminder", r[1], r[0]))
        for e in get_events():
            items.append((e[2], "Event", e[1] + (f" — {e[3]}" if e[3] else ""), e[0]))
        items.sort(key=lambda x: x[0])
        return items

    def _agenda_row(self, when, kind, label, on_delete=None):
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        late = when < now
        row = tk.Frame(self.body, bg=CARD)
        row.pack(fill="x", padx=36, pady=3)
        time_text = "all day" if when.endswith("23:59") and kind == "Task due" else when[11:16]
        tk.Label(row, text=time_text, width=8, font=(FONT, 10, "bold"), fg=ERR if late else ACCENT, bg=CARD).pack(side="left", padx=(10, 4), pady=10)
        tk.Label(row, text=kind.upper(), width=10, font=(FONT, 8, "bold"), fg=MUTED, bg=CARD, anchor="w").pack(side="left")
        tk.Label(row, text=label + ("   (overdue)" if late and kind == "Task due" else ""), font=(FONT, 10),
                 fg=WHITE, bg=CARD, anchor="w", justify="left", wraplength=560).pack(side="left", fill="x", expand=True, padx=6)
        if on_delete:
            button(row, "Delete", on_delete, RED, small=True).pack(side="right", padx=10)

    # ------------------------------------------------------------------ tasks
    def task_row(self, t, compact=False):
        tid, title, desc, priority, deadline, done = t
        row = tk.Frame(self.body, bg=CARD)
        row.pack(fill="x", padx=36, pady=3)
        toggle = tk.Label(row, text="✔" if done else "○", font=(FONT, 13, "bold"),
                          fg=DONE if done else MUTED, bg=CARD, cursor="hand2", width=2)
        toggle.pack(side="left", padx=(10, 2), pady=8)
        toggle.bind("<Button-1>", lambda e: self._toggle_task(tid, done))
        info = tk.Frame(row, bg=CARD)
        info.pack(side="left", fill="x", expand=True, padx=6, pady=8)
        tk.Label(info, text=title, font=(FONT, 10, "bold"), fg=DIM if done else WHITE, bg=CARD, anchor="w",
                 justify="left", wraplength=560).pack(anchor="w")
        meta = tk.Frame(info, bg=CARD)
        meta.pack(anchor="w")
        tk.Label(meta, text=priority, font=(FONT, 8, "bold"), fg=PRIORITY_COLOR.get(priority, MUTED), bg=CARD).pack(side="left")
        if deadline:
            late = not done and deadline < date.today().isoformat()
            tk.Label(meta, text=f"   due {deadline}" + (" (overdue)" if late else ""), font=(FONT, 8),
                     fg=ERR if late else MUTED, bg=CARD).pack(side="left")
        if desc and not compact:
            tk.Label(info, text=desc[:300], font=(FONT, 9), fg=MUTED, bg=CARD, anchor="w", justify="left",
                     wraplength=560).pack(anchor="w", pady=(2, 0))
        if not compact:
            button(row, "Delete", lambda: self.confirm_delete_task(tid, title), RED, small=True).pack(side="right", padx=(4, 10))
            button(row, "Edit", lambda: self.open_task(tid), SLATE, small=True).pack(side="right", padx=4)

    def _toggle_task(self, tid, done):
        (reopen_task if done else complete_task)(tid)
        self.refresh_current_page()

    def confirm_delete_task(self, tid, title):
        if messagebox.askyesno("Delete task", f"Delete \"{title}\"?", parent=self.root):
            delete_task(tid)
            self.refresh_current_page()

    def show_tasks(self):
        self.clear(page="tasks")
        self.heading("Tasks", "Create, prioritise and track your work. Click the circle to complete a task.")
        bar = tk.Frame(self.body, bg=BG)
        bar.pack(fill="x", padx=36, pady=(0, 10))
        button(bar, "+ Add Task", lambda: self.open_task()).pack(side="left")
        current = getattr(self, "task_filter", "Pending")
        for name in ("All", "Completed", "Pending"):  # packed right-to-left -> shows Pending, Completed, All
            b = button(bar, name, lambda n=name: self._set_task_filter(n), BLUE if name == current else GREY, small=True)
            b.pack(side="right", padx=3)
        tasks = _sort_tasks(get_tasks())
        if current == "Pending":
            tasks = [t for t in tasks if not t[5]]
        elif current == "Completed":
            tasks = [t for t in tasks if t[5]]
        if not tasks:
            self.empty("No tasks here. Add one, or type 'add task revise chapter 3 by friday' in chat.")
        for t in tasks:
            self.task_row(t)

    def _set_task_filter(self, name):
        self.task_filter = name
        self.show_tasks()

    def open_task(self, task_id=None):
        task = get_task(task_id) if task_id else None
        w = self.dialog("Edit Task" if task else "Add Task", 460, 470)
        self.form_label(w, "Task title")
        title = entry(w)
        title.pack(fill="x", padx=24)
        self.form_label(w, "Description (optional)")
        desc = textbox(w, height=4)
        desc.pack(fill="x", padx=24)
        self.form_label(w, "Deadline (optional) - YYYY-MM-DD or e.g. 'friday', 'tomorrow'")
        drow = tk.Frame(w, bg=SIDE)
        drow.pack(fill="x", padx=24)
        deadline = entry(drow, width=18)
        deadline.pack(side="left", ipady=3)
        for label, days in (("Today", 0), ("Tomorrow", 1), ("+1 week", 7)):
            button(drow, label, lambda d=days: (deadline.delete(0, "end"),
                                                deadline.insert(0, (date.today() + timedelta(days=d)).isoformat())),
                   GREY, small=True).pack(side="left", padx=(6, 0))
        self.form_label(w, "Priority")
        priority = ttk.Combobox(w, values=["Low", "Medium", "High"], state="readonly", width=12)
        priority.set("Medium")
        priority.pack(anchor="w", padx=24)
        if task:
            title.insert(0, task[1])
            desc.insert("1.0", task[2] or "")
            deadline.insert(0, task[4] or "")
            priority.set(task[3] or "Medium")

        def save(_event=None):
            name = title.get().strip()
            if not name:
                messagebox.showwarning("SATVEX", "Enter a task title.", parent=w)
                return
            raw = deadline.get().strip()
            due = parse_user_date(raw) if raw else None
            if raw and not due:
                messagebox.showwarning("SATVEX", "I couldn't understand that deadline. Use YYYY-MM-DD.", parent=w)
                return
            due_text = due.isoformat() if due else None
            if task:
                update_task(task[0], name, desc.get("1.0", "end"), priority.get(), due_text)
            else:
                add_task(name, desc.get("1.0", "end"), priority.get(), due_text)
            w.destroy()
            self.refresh_current_page()
        button(w, "Save Task", save).pack(pady=18)
        title.bind("<Return>", save)
        title.focus_set()

    # ------------------------------------------------------------------ notes
    def show_notes(self):
        self.clear(page="notes")
        self.heading("Notes", "Save ideas, class notes and useful information. Search updates as you type.")
        top = tk.Frame(self.body, bg=BG)
        top.pack(fill="x", padx=36, pady=(0, 10))
        search = entry(top, width=34)
        search.pack(side="left", ipady=6)
        button(top, "+ Add Note", lambda: self.open_note()).pack(side="left", padx=8)
        self.notes_area = tk.Frame(self.body, bg=BG)
        self.notes_area.pack(fill="both", expand=True)
        pending = {"job": None}

        def on_key(_event=None):
            if pending["job"]:
                self.root.after_cancel(pending["job"])
            pending["job"] = self.root.after(250, lambda: self.render_notes(search.get()))
        search.bind("<KeyRelease>", on_key)
        self.render_notes()
        search.focus_set()

    def render_notes(self, query=""):
        if not alive(getattr(self, "notes_area", None)):
            return
        for w in self.notes_area.winfo_children():
            w.destroy()
        notes = get_notes(query)
        if not notes:
            tk.Label(self.notes_area, text="No matching notes." if query else "No notes yet.", fg=MUTED, bg=BG).pack(anchor="w", padx=40, pady=12)
        for nid, title, content, created in notes:
            row = tk.Frame(self.notes_area, bg=CARD)
            row.pack(fill="x", padx=36, pady=4)
            body = tk.Frame(row, bg=CARD)
            body.pack(side="left", fill="x", expand=True, padx=14, pady=10)
            tk.Label(body, text=title, font=(FONT, 11, "bold"), fg=WHITE, bg=CARD, anchor="w").pack(anchor="w")
            preview = content if len(content) <= 350 else content[:350] + "..."
            tk.Label(body, text=preview, font=(FONT, 9), fg="#c4cad4", bg=CARD, wraplength=600, justify="left",
                     anchor="w").pack(anchor="w", pady=4)
            btns = tk.Frame(row, bg=CARD)
            btns.pack(side="right", padx=10)
            button(btns, "Edit", lambda x=nid: self.open_note(x), SLATE, small=True).pack(fill="x", pady=2)
            button(btns, "Ask AI", lambda x=nid: self.ask_ai_about_note(x), GREEN, small=True).pack(fill="x", pady=2)
            button(btns, "Delete", lambda x=nid, t=title: self.delete_note_confirm(x, t), RED, small=True).pack(fill="x", pady=2)

    def ask_ai_about_note(self, nid):
        note = get_note(nid)
        if not note:
            return
        conv = new_conversation(make_title("Note: " + note[1]))
        add_attachment(conv, f"Note - {note[1]}", note[2])
        self.load_conversation(conv)
        self._insert_prompt("Summarise this note, then suggest clear next steps.")

    def delete_note_confirm(self, nid, title):
        if messagebox.askyesno("Delete note", f"Delete the note \"{title}\"?", parent=self.root):
            delete_note(nid)
            self.refresh_current_page()

    def open_note(self, note_id=None):
        note = get_note(note_id) if note_id else None
        w = self.dialog("Edit Note" if note else "Add Note", 560, 520)
        self.form_label(w, "Note title")
        title = entry(w)
        title.pack(fill="x", padx=24)
        self.form_label(w, "Content")
        content = textbox(w, height=14)
        content.pack(fill="both", expand=True, padx=24)
        if note:
            title.insert(0, note[1])
            content.insert("1.0", note[2])

        def save(_event=None):
            if not content.get("1.0", "end").strip():
                messagebox.showwarning("SATVEX", "Write something in the note first.", parent=w)
                return
            name = title.get().strip() or content.get("1.0", "end").strip()[:40]
            if note:
                update_note(note[0], name, content.get("1.0", "end"))
            else:
                add_note(name, content.get("1.0", "end"))
            w.destroy()
            self.refresh_current_page()
            return "break"
        button(w, "Save Note  (Ctrl+S)", save).pack(pady=14)
        w.bind("<Control-s>", save)
        title.focus_set()

    # ------------------------------------------------------------------ reminders
    def show_reminders(self):
        self.clear(page="reminders")
        self.heading("Reminders", "Desktop alerts at the time you choose (keep SATVEX open or minimised).")
        bar = tk.Frame(self.body, bg=BG)
        bar.pack(anchor="w", padx=36, pady=(0, 10))
        button(bar, "+ Add Reminder", lambda: self.open_reminder()).pack(side="left")
        reminders = get_reminders()
        pending = [r for r in reminders if not r[3]]
        done = [r for r in reminders if r[3]]
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        self.section("Upcoming")
        if not pending:
            self.empty("No upcoming reminders. Tip: type 'remind me to stretch in 30 minutes' in chat.")
        repeats = get_repeats()
        for rid, title, when, _d in pending:
            row = tk.Frame(self.body, bg=CARD)
            row.pack(fill="x", padx=36, pady=3)
            tk.Label(row, text=when, font=(FONT, 10, "bold"), fg=ERR if when <= now else ACCENT, bg=CARD,
                     width=17, anchor="w").pack(side="left", padx=(12, 4), pady=11)
            if repeats.get(rid):
                tk.Label(row, text="🔁 " + REPEATS[repeats[rid]].lower(), font=(FONT, 8), fg=MUTED, bg=CARD).pack(side="left", padx=(0, 6))
            tk.Label(row, text=title, font=(FONT, 10), fg=WHITE, bg=CARD, anchor="w", wraplength=480,
                     justify="left").pack(side="left", fill="x", expand=True)
            button(row, "Delete", lambda x=rid, t=title: self.delete_reminder_confirm(x, t), RED, small=True).pack(side="right", padx=(4, 10))
            button(row, "Done", lambda x=rid: (complete_reminder(x), self.show_reminders()), GREEN, small=True).pack(side="right", padx=4)
        if done:
            self.section("Completed")
            for rid, title, when, _d in done[:30]:
                row = tk.Frame(self.body, bg=CARD)
                row.pack(fill="x", padx=36, pady=2)
                tk.Label(row, text=f"✔  {title}   ·   {when}", font=(FONT, 9), fg=DIM, bg=CARD, anchor="w").pack(side="left", padx=12, pady=8)
                button(row, "Delete", lambda x=rid, t=title: self.delete_reminder_confirm(x, t), RED, small=True).pack(side="right", padx=10)

    def delete_reminder_confirm(self, rid, title):
        if messagebox.askyesno("Delete reminder", f"Delete the reminder \"{title}\"?", parent=self.root):
            delete_reminder(rid)
            self.refresh_current_page()

    def _datetime_field(self, w, initial):
        """Entry that accepts 'YYYY-MM-DD HH:MM' or natural language, with a live interpretation."""
        when = entry(w)
        when.pack(fill="x", padx=24)
        when.insert(0, initial)
        preview = tk.Label(w, text="", font=(FONT, 9), fg=MUTED, bg=SIDE, anchor="w")
        preview.pack(fill="x", padx=24, pady=(4, 0))
        quick = tk.Frame(w, bg=SIDE)
        quick.pack(fill="x", padx=24, pady=(6, 0))

        def update(_e=None):
            dt = parse_user_datetime(when.get())
            preview.configure(text=("→ " + dt.strftime("%A %d %B %Y at %H:%M")) if dt else
                              "Examples: 2026-12-24 18:30, tomorrow 9am, friday at 5pm, in 20 minutes",
                              fg=ACCENT if dt else MUTED)

        def set_value(value):
            when.delete(0, "end")
            when.insert(0, value)
            update()
        for label, fn in (("+15 min", lambda: datetime.now() + timedelta(minutes=15)),
                          ("+1 hour", lambda: datetime.now() + timedelta(hours=1)),
                          ("Tonight 8pm", lambda: datetime.combine(date.today(), datetime.min.time()).replace(hour=20)),
                          ("Tomorrow 9am", lambda: datetime.combine(date.today() + timedelta(days=1), datetime.min.time()).replace(hour=9))):
            button(quick, label, lambda f=fn: set_value(f().strftime("%Y-%m-%d %H:%M")), GREY, small=True).pack(side="left", padx=(0, 6))
        when.bind("<KeyRelease>", update)
        update()
        return when

    def open_reminder(self):
        w = self.dialog("Add Reminder", 470, 390)
        self.form_label(w, "Remind me to...")
        title = entry(w)
        title.pack(fill="x", padx=24)
        self.form_label(w, "When")
        start = (datetime.now() + timedelta(hours=1)).replace(second=0, microsecond=0)
        start = start.replace(minute=(start.minute // 5) * 5)
        when = self._datetime_field(w, start.strftime("%Y-%m-%d %H:%M"))
        self.form_label(w, "Repeat")
        repeat = ttk.Combobox(w, values=list(REPEATS.values()), state="readonly", width=20)
        repeat.set(REPEATS[""])
        repeat.pack(anchor="w", padx=24)

        def save(_event=None):
            name = title.get().strip()
            if not name:
                messagebox.showwarning("SATVEX", "Enter what to be reminded about.", parent=w)
                return
            dt = parse_user_datetime(when.get())
            if not dt:
                messagebox.showwarning("SATVEX", "I couldn't understand that time. Use YYYY-MM-DD HH:MM.", parent=w)
                return
            try:
                add_reminder(name, dt.strftime("%Y-%m-%d %H:%M"),
                             next((k for k, v in REPEATS.items() if v == repeat.get()), ""))
            except ValueError as exc:
                messagebox.showwarning("SATVEX", str(exc), parent=w)
                return
            w.destroy()
            self.refresh_current_page()
        button(w, "Save Reminder", save).pack(pady=18)
        title.bind("<Return>", save)
        title.focus_set()

    # ------------------------------------------------------------------ calendar
    def show_calendar(self):
        self.clear(page="calendar")
        self.heading("Calendar / Agenda", "Events, task deadlines and reminders, grouped by day.")
        bar = tk.Frame(self.body, bg=BG)
        bar.pack(anchor="w", padx=36, pady=(0, 8))
        button(bar, "+ Add event", self.open_event).pack(side="left")
        show_past = getattr(self, "calendar_show_past", False)
        button(bar, "Hide past" if show_past else "Show past", self._toggle_calendar_past, GREY, small=True).pack(side="left", padx=8)
        today = date.today().isoformat()
        items = self._agenda_items()
        if not show_past:
            items = [i for i in items if i[0][:10] >= today or i[1] == "Task due"]
        if not items:
            self.empty("Your agenda is clear. Add an event or give a task a deadline.")
        current_day = None
        for when, kind, label, item_id in items:
            day = when[:10]
            if day != current_day:
                current_day = day
                try:
                    nice = _nice_day(datetime.strptime(day, "%Y-%m-%d").date())
                except ValueError:
                    nice = day
                tk.Label(self.body, text=nice, font=(FONT, 12, "bold"), fg=ERR if day < today else WHITE,
                         bg=BG).pack(anchor="w", padx=38, pady=(14, 4))
            on_delete = (lambda x=item_id, t=label: self._delete_event_confirm(x, t)) if kind == "Event" else None
            self._agenda_row(when, kind, label, on_delete)

    def _toggle_calendar_past(self):
        self.calendar_show_past = not getattr(self, "calendar_show_past", False)
        self.show_calendar()

    def _delete_event_confirm(self, event_id, title):
        if messagebox.askyesno("Delete event", f"Delete \"{title}\"?", parent=self.root):
            delete_event(event_id)
            self.refresh_current_page()

    def open_event(self):
        w = self.dialog("Add Calendar Event", 470, 400)
        self.form_label(w, "Event title")
        title = entry(w)
        title.pack(fill="x", padx=24)
        self.form_label(w, "When")
        start = (datetime.now() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
        when = self._datetime_field(w, start.strftime("%Y-%m-%d %H:%M"))
        self.form_label(w, "Details (optional)")
        details = entry(w)
        details.pack(fill="x", padx=24)

        def save(_event=None):
            dt = parse_user_datetime(when.get())
            if not title.get().strip():
                messagebox.showwarning("SATVEX", "Enter an event title.", parent=w)
                return
            if not dt:
                messagebox.showwarning("SATVEX", "I couldn't understand that time. Use YYYY-MM-DD HH:MM.", parent=w)
                return
            add_event(title.get(), dt.strftime("%Y-%m-%d %H:%M"), details.get())
            w.destroy()
            self.refresh_current_page()
        button(w, "Save event", save).pack(pady=18)
        title.focus_set()

    # ------------------------------------------------------------------ analytics
    def show_analytics(self):
        self.clear(page="analytics")
        self.heading("Productivity", "A summary of your saved work.")
        tasks = get_tasks()
        total = len(tasks)
        done = sum(1 for t in tasks if t[5])
        pending = total - done
        today = date.today().isoformat()
        overdue = sum(1 for t in tasks if not t[5] and t[4] and t[4] < today)
        now = datetime.now()
        rate = (done / total * 100) if total else 0

        self.section("Completion")
        card = tk.Frame(self.body, bg=CARD)
        card.pack(fill="x", padx=36, pady=4)
        tk.Label(card, text=f"{rate:.0f}% of all tasks completed  ({done} of {total})", font=(FONT, 11, "bold"),
                 fg=WHITE, bg=CARD).pack(anchor="w", padx=14, pady=(12, 6))
        self._bar(card, rate / 100, GREEN)

        self.section("Pending tasks by priority")
        card = tk.Frame(self.body, bg=CARD)
        card.pack(fill="x", padx=36, pady=4)
        counts = {p: sum(1 for t in tasks if not t[5] and t[3] == p) for p in ("High", "Medium", "Low")}
        biggest = max(counts.values()) or 1
        for p, n in counts.items():
            line = tk.Frame(card, bg=CARD)
            line.pack(fill="x", padx=14, pady=4)
            tk.Label(line, text=f"{p:<7} {n}", width=10, anchor="w", font=(FONT, 10), fg=PRIORITY_COLOR[p], bg=CARD).pack(side="left")
            self._bar(line, n / biggest, PRIORITY_COLOR[p], side="left")
        tk.Frame(card, bg=CARD, height=8).pack()

        self.section("Numbers")
        stats = [("Completed in the last 7 days", completed_since(now - timedelta(days=7))),
                 ("Completed in the last 30 days", completed_since(now - timedelta(days=30))),
                 ("Tasks pending", pending), ("Overdue tasks", overdue),
                 ("Notes saved", len(get_notes())),
                 ("Upcoming reminders", sum(1 for r in get_reminders() if not r[3])),
                 ("Upcoming events", sum(1 for e in get_events() if e[2][:10] >= today)),
                 ("Saved memories", len(get_memories()))]
        for label, value in stats:
            row = tk.Frame(self.body, bg=CARD)
            row.pack(fill="x", padx=36, pady=2)
            tk.Label(row, text=label, fg=WHITE, bg=CARD, font=(FONT, 10)).pack(side="left", padx=14, pady=9)
            tk.Label(row, text=str(value), fg=ERR if label == "Overdue tasks" and value else ACCENT, bg=CARD,
                     font=(FONT, 12, "bold")).pack(side="right", padx=18)

    def _bar(self, parent, fraction, color, side=None):
        holder = tk.Frame(parent, bg="#262d3b", height=12, width=420)
        if side:
            holder.pack(side=side, padx=(4, 0))
        else:
            holder.pack(anchor="w", padx=14, pady=(0, 14))
        holder.pack_propagate(False)
        fill = tk.Frame(holder, bg=color, height=12, width=max(2, int(420 * max(0.0, min(1.0, fraction)))))
        fill.pack(side="left", fill="y")

    # ------------------------------------------------------------------ planner
    def show_planner(self):
        self.clear(page="planner")
        self.heading("Daily Planner", "A time-blocked plan from your pending tasks: overdue and high priority first.")
        now = datetime.now()
        tk.Label(self.body, text=now.strftime("%A, %d %B %Y"), fg=ACCENT, bg=BG, font=(FONT, 12, "bold")).pack(anchor="w", padx=38, pady=(0, 6))
        bar = tk.Frame(self.body, bg=BG)
        bar.pack(anchor="w", padx=36, pady=(0, 8))
        button(bar, "Refine this plan with AI", self.plan_with_ai, GREEN).pack(side="left")
        button(bar, "+ Add Task", lambda: self.open_task(), GREY).pack(side="left", padx=8)
        today = date.today().isoformat()
        tasks = [t for t in get_tasks() if not t[5]]
        tasks.sort(key=lambda t: (0 if (t[4] and t[4] < today) else 1 if t[4] == today else 2,
                                  PRIORITY_ORDER.get(t[3], 1), t[4] or "9999"))
        if not tasks:
            self.empty("No pending tasks. Add tasks to build your daily plan.")
            return

        def effort(task):
            text = (task[1] + " " + (task[2] or "")).lower()
            if any(k in text for k in ("project", "report", "prepare", "assignment", "study", "write", "build")):
                return 60
            if any(k in text for k in ("revise", "practice", "complete", "review", "read")):
                return 45
            return 30
        start = 9 * 60
        minutes_now = now.hour * 60 + now.minute
        if minutes_now > start:
            start = ((minutes_now + 29) // 30) * 30  # next half hour
        end_of_day = 21 * 60
        cursor = start
        planned = 0
        for i, t in enumerate(tasks):
            duration = effort(t)
            if cursor + duration > end_of_day:
                break
            end = cursor + duration
            row = tk.Frame(self.body, bg=CARD)
            row.pack(fill="x", padx=36, pady=3)
            tk.Label(row, text=f"{cursor // 60:02d}:{cursor % 60:02d} – {end // 60:02d}:{end % 60:02d}", fg=ACCENT,
                     bg=CARD, font=(FONT, 10, "bold"), width=14).pack(side="left", padx=10, pady=11)
            late = t[4] and t[4] < today
            label = f"{t[1]}   ·   {t[3]} priority" + ("   ·   OVERDUE" if late else (f"   ·   due {t[4]}" if t[4] else ""))
            tk.Label(row, text=label, fg=ERR if late else WHITE, bg=CARD, font=(FONT, 10), anchor="w").pack(side="left", padx=8)
            planned += 1
            cursor = end + 10
            if planned % 3 == 0 and cursor + 20 <= end_of_day:
                brk = tk.Frame(self.body, bg=BG)
                brk.pack(fill="x", padx=36)
                tk.Label(brk, text=f"   {cursor // 60:02d}:{cursor % 60:02d}  ·  20-minute break", fg=DIM, bg=BG,
                         font=(FONT, 9)).pack(anchor="w", pady=2)
                cursor += 20
        if planned == 0:
            self.empty("It's late in the day - your plan will start fresh tomorrow morning.")
        if len(tasks) > planned:
            self.empty(f"{len(tasks) - planned} more task(s) don't fit today - consider moving them to tomorrow.")

    # ------------------------------------------------------------------ memory
    def show_memory(self):
        self.clear(page="memory")
        self.heading("AI Memory", "Facts SATVEX uses to personalise answers. Stored only on this computer.")
        add = tk.Frame(self.body, bg=BG)
        add.pack(fill="x", padx=36, pady=(0, 10))
        e = entry(add, width=60)
        e.pack(side="left", ipady=6, fill="x", expand=True)

        def save(_event=None):
            if save_memory(e.get()):
                self.show_memory()
        button(add, "Remember", save).pack(side="left", padx=8)
        e.bind("<Return>", save)
        tk.Label(self.body, text="In chat you can also say: \"Remember that I prefer Python examples\" or ask \"What do you remember?\"",
                 fg=MUTED, bg=BG, font=(FONT, 9)).pack(anchor="w", padx=38, pady=(0, 8))
        rows = get_memories()
        if not rows:
            self.empty("No saved memories yet.")
        for mid, content, _cat, _created in rows:
            box = tk.Frame(self.body, bg=CARD)
            box.pack(fill="x", padx=36, pady=3)
            tk.Label(box, text=content, fg=WHITE, bg=CARD, wraplength=620, justify="left", anchor="w").pack(side="left", fill="x", expand=True, padx=12, pady=10)
            button(box, "Forget", lambda x=mid: (delete_memory(x), self.show_memory()), RED, small=True).pack(side="right", padx=10)


