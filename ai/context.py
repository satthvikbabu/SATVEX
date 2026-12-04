"""Build a compact workspace snapshot for the chat model, only including what the question needs."""
import logging
import re
from datetime import datetime

from features.events import get_events
from features.memory import get_memories
from features.notes import get_notes
from features.reminders import get_reminders
from features.tasks import get_tasks

log = logging.getLogger("satvex.context")

_PLANNING = re.compile(r"\b(task|tasks|todo|plan|planner|schedule|today|tomorrow|week|deadline|due|busy|"
                       r"priorit\w*|agenda|calendar|event|remind\w*|focus|productiv\w*|work on|free time)\b", re.I)
_NOTES = re.compile(r"\b(note|notes|wrote|written|saved)\b", re.I)
_STOP = {"the", "and", "for", "with", "that", "this", "what", "about", "from", "have", "your", "you", "my",
         "are", "how", "can", "please", "tell", "give", "make", "into", "when", "where", "which"}


def build_context(message, now=None, planning=False):
    now = now or datetime.now()
    try:
        lines = []
        memories = get_memories()[:15]
        if memories:
            lines += ["Things the user asked you to remember:"] + [f"- {m[1]}" for m in memories]

        if planning or _PLANNING.search(message):
            pending = [t for t in get_tasks() if not t[5]]
            if pending:
                lines += ["Pending tasks:"] + [f"- {t[1]} ({t[3]} priority; due {t[4] or 'not set'})" for t in pending[:15]]
            reminders = [r for r in get_reminders() if not r[3]][:8]
            if reminders:
                lines += ["Upcoming reminders:"] + [f"- {r[1]} at {r[2]}" for r in reminders]
            today = now.strftime("%Y-%m-%d")
            events = [e for e in get_events() if e[2] >= today][:8]
            if events:
                lines += ["Upcoming events:"] + [f"- {e[1]} at {e[2]}" for e in events]

        words = {w for w in re.findall(r"[a-z0-9]{4,}", message.lower()) if w not in _STOP}
        notes = get_notes()
        relevant = [n for n in notes if words & set(re.findall(r"[a-z0-9]{4,}", (n[1] + " " + n[2]).lower()))]
        if _NOTES.search(message) and not relevant:
            relevant = notes[:5]
        if relevant:
            lines += ["Relevant saved notes:"] + [f"- {n[1]}: {n[2][:400]}" for n in relevant[:5]]
        return "\n".join(lines)
    except Exception:
        log.exception("Could not build workspace context")
        return ""
