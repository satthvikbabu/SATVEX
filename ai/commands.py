"""Execute understood chat commands against the local database.

Destructive actions are never performed here: they return a ``confirm`` result and the UI
asks the user before calling :func:`perform_confirmed`.
"""
from datetime import datetime

from features.memory import delete_memory, get_memories, save_memory
from features.notes import add_note, get_notes, find_note_by_title, delete_note
from features.reminders import (add_reminder, get_reminders, find_reminder_by_title, complete_reminder,
                                delete_reminder, validate_time)
from features.tasks import add_task, get_tasks, find_task_by_title, complete_task, delete_task


def _done(text):
    return {"kind": "done", "text": text}


def _confirm(action, item_id, label, question):
    return {"kind": "confirm", "action": action, "id": item_id, "label": label, "question": question}


def execute(cmd, now=None):
    now = now or datetime.now()
    action = cmd.get("action", "CHAT")
    title = (cmd.get("title") or "").strip()

    if action == "REMEMBER":
        content = cmd.get("content", "")
        if content.startswith("The user's name is "):  # keep only one name
            for mid, old, _cat, _created in get_memories("The user's name is"):
                if old != content:
                    delete_memory(mid)
        save_memory(content)
        return _done(cmd.get("reply") or
                     "Got it - I'll remember that in future SATVEX sessions. You can review it under **AI Memory**.")
    if action == "NAME_QUERY":
        names = [r[1] for r in get_memories("The user's name is")]
        if names:
            name = names[0].replace("The user's name is ", "").rstrip(".")
            return _done(f"Your name is **{name}**. 🙂")
        return _done("I don't know your name yet. Tell me *my name is ...* and I'll remember it.")
    if action == "GET_MEMORIES":
        rows = get_memories()
        if not rows:
            return _done("I haven't saved any memories yet. Say *Remember that ...* to save one.")
        return _done("**Here's what I remember:**\n" + "\n".join(f"- {r[1]}" for r in rows))

    if action == "ADD_TASK":
        if not title:
            return _done("What should the task be called? Try: *add task finish report by friday*.")
        add_task(title, cmd.get("description", ""), cmd.get("priority", "Medium"), cmd.get("deadline") or None)
        extra = []
        if cmd.get("priority", "Medium") != "Medium":
            extra.append(f"{cmd['priority']} priority")
        if cmd.get("deadline"):
            extra.append(f"due {cmd['deadline']}")
        return _done(f"Task added: **{title}**" + (f" ({', '.join(extra)})" if extra else ""))
    if action == "GET_TASKS":
        rows = get_tasks()
        if not rows:
            return _done("You have no tasks yet. Try: *add task revise chapter 3 by tomorrow*.")
        pending = [t for t in rows if not t[5]]
        done = [t for t in rows if t[5]]
        lines = [f"**Pending tasks ({len(pending)})**"] if pending else ["**No pending tasks.**"]
        for i, t in enumerate(pending, 1):
            due = f", due {t[4]}" if t[4] else ""
            lines.append(f"{i}. {t[1]} - {t[3]} priority{due}")
        if done:
            lines += ["", f"**Completed ({len(done)})**"] + [f"- {t[1]}" for t in done[:10]]
        return _done("\n".join(lines))
    if action == "COMPLETE_TASK":
        item = find_task_by_title(title)
        if not item:
            return _done(f"I couldn't find a task matching **{title}**.")
        complete_task(item[0])
        return _done(f"Marked as done: **{item[1]}**")
    if action == "DELETE_TASK":
        item = find_task_by_title(title)
        if not item:
            return _done(f"I couldn't find a task matching **{title}**.")
        return _confirm("DELETE_TASK", item[0], item[1], f"Delete the task \"{item[1]}\"?")

    if action == "ADD_NOTE":
        content = cmd.get("content") or title
        add_note(cmd.get("title") or content[:40], content)
        return _done(f"Note saved: **{(cmd.get('title') or content[:40]).strip()}**")
    if action == "GET_NOTES":
        rows = get_notes()
        if not rows:
            return _done("No notes saved yet. Try: *note: ideas for the project ...*")
        lines = [f"**Your notes ({len(rows)})**"]
        for n in rows[:15]:
            body = n[2] if len(n[2]) <= 200 else n[2][:200] + "..."
            lines.append(f"- **{n[1]}**: {body}")
        if len(rows) > 15:
            lines.append(f"\n...and {len(rows) - 15} more on the Notes page.")
        return _done("\n".join(lines))
    if action == "FIND_NOTE":
        item = find_note_by_title(title)
        return _done(f"**{item[1]}**\n\n{item[2]}" if item else f"No note found for **{title}**.")
    if action == "DELETE_NOTE":
        item = find_note_by_title(title)
        if not item:
            return _done(f"No note found for **{title}**.")
        return _confirm("DELETE_NOTE", item[0], item[1], f"Delete the note \"{item[1]}\"?")

    if action == "ADD_REMINDER":
        if not title:
            return _done("What should I remind you about? Try: *remind me to call mom tomorrow at 6pm*.")
        when = cmd.get("reminder_time", "")
        if not when:
            return _done(f"When should I remind you to **{title}**? Try adding a time, e.g. "
                         f"*remind me to {title} tomorrow at 9am* or *in 30 minutes*.")
        try:
            when = validate_time(when, now=now)
        except ValueError as exc:
            return _done(f"I couldn't set that reminder: {exc}")
        add_reminder(title, when)
        nice = datetime.strptime(when, "%Y-%m-%d %H:%M").strftime("%A %d %B at %H:%M")
        return _done(f"Reminder set: **{title}** - {nice}. Keep SATVEX open (or minimised) to get the alert.")
    if action == "GET_REMINDERS":
        rows = get_reminders()
        if not rows:
            return _done("No reminders saved.")
        pending = [r for r in rows if not r[3]]
        lines = [f"**Upcoming reminders ({len(pending)})**"] + [f"- {r[1]} - {r[2]}" for r in pending]
        if not pending:
            lines = ["**No upcoming reminders.**"]
        return _done("\n".join(lines))
    if action == "COMPLETE_REMINDER":
        item = find_reminder_by_title(title)
        if not item:
            return _done(f"No reminder found for **{title}**.")
        complete_reminder(item[0])
        return _done(f"Reminder completed: **{item[1]}**")
    if action == "DELETE_REMINDER":
        item = find_reminder_by_title(title)
        if not item:
            return _done(f"No reminder found for **{title}**.")
        return _confirm("DELETE_REMINDER", item[0], item[1], f"Delete the reminder \"{item[1]}\"?")

    return None  # CHAT: let the model answer


def perform_confirmed(payload):
    action, item_id, label = payload["action"], payload["id"], payload["label"]
    if action == "DELETE_TASK":
        delete_task(item_id)
        return f"Deleted task: **{label}**"
    if action == "DELETE_NOTE":
        delete_note(item_id)
        return f"Deleted note: **{label}**"
    if action == "DELETE_REMINDER":
        delete_reminder(item_id)
        return f"Deleted reminder: **{label}**"
    raise ValueError(f"Unknown action {action}")
