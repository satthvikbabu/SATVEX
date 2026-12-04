"""Agent mode: turn a goal ("plan my exam week") into concrete tasks, reminders and calendar events.

The model only PROPOSES a plan as JSON. Nothing is saved until the user reviews and approves it,
and every proposed item is validated here first.
"""
import json
import logging
from datetime import datetime

from ai.timeparse import parse_date, parse_when
from features.events import add_event
from features.reminders import REPEATS, add_reminder
from features.tasks import add_task, get_tasks

log = logging.getLogger("satvex.agent")
MAX_ACTIONS = 25

AGENT_SYSTEM = """You are the planning agent of the SATVEX productivity app. Turn the user's goal into a realistic
plan made of concrete items the app can create. Current local date and time: {now} ({weekday}).
Return ONLY JSON in this shape:
{{"summary": "one or two sentences describing the plan",
  "actions": [
    {{"type": "task", "title": "...", "priority": "Low|Medium|High", "deadline": "YYYY-MM-DD"}},
    {{"type": "reminder", "title": "...", "time": "YYYY-MM-DD HH:MM", "repeat": ""}},
    {{"type": "event", "title": "...", "time": "YYYY-MM-DD HH:MM", "details": "..."}}
  ]}}
Rules: use real future dates resolved from today; spread work sensibly with breaks and rest days;
use events for fixed time blocks (study sessions, meetings), tasks for things to finish by a date, and
reminders only for important alerts. At most {max} items. Keep titles short and specific.
Every time must be AFTER the current time. "repeat" must stay "" unless the user explicitly asks for something repeating (then use daily, weekdays, weekly or monthly). Calendar for the next two weeks (use it to resolve day names;
"friday" means the next Friday listed):
{calendar}
The user's pending tasks (avoid duplicating them):
{pending}"""


class AgentError(Exception):
    pass


def _clean_time(value, now):
    value = str(value or "").strip()
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError:
        return parse_when(value, now)


def validate_plan(plan, now=None):
    """Keep only well-formed, future items. Returns (summary, [action dicts])."""
    now = now or datetime.now()
    if not isinstance(plan, dict):
        return "", []
    actions, skipped = [], 0
    for item in plan.get("actions") or []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type", "")).lower().strip()
        title = " ".join(str(item.get("title") or "").split())[:120]
        if not title:
            skipped += 1
            continue
        if kind == "task":
            priority = str(item.get("priority") or "Medium").capitalize()
            deadline = str(item.get("deadline") or "").strip()
            d = None
            if deadline:
                try:
                    d = datetime.strptime(deadline, "%Y-%m-%d").date()
                except ValueError:
                    d = parse_date(deadline, now)
            actions.append({"type": "task", "title": title,
                            "priority": priority if priority in ("Low", "Medium", "High") else "Medium",
                            "deadline": d.isoformat() if d and d >= now.date() else ""})
        elif kind in ("reminder", "event"):
            when = _clean_time(item.get("time"), now)
            if not when or when <= now:
                skipped += 1
                continue
            entry = {"type": kind, "title": title, "time": when.strftime("%Y-%m-%d %H:%M")}
            if kind == "reminder":
                repeat = str(item.get("repeat") or "").lower().strip()
                entry["repeat"] = repeat if repeat in REPEATS else ""
            else:
                entry["details"] = " ".join(str(item.get("details") or "").split())[:200]
            actions.append(entry)
        else:
            skipped += 1
        if len(actions) >= MAX_ACTIONS:
            break
    summary = str(plan.get("summary") or "").strip()
    if skipped:
        summary += f" ({skipped} proposed item(s) were left out because their time had passed or was invalid.)"
    return summary.strip(), actions


def make_plan(goal, model=None, now=None):
    """Ask the local model for a plan. Returns (summary, actions)."""
    from ai import assistant
    goal = (goal or "").strip()
    if not goal:
        raise AgentError("Describe what you want to achieve first.")
    now = now or datetime.now()
    pending = [t for t in get_tasks() if not t[5]][:20]
    pending_text = "\n".join(f"- {t[1]} (due {t[4] or 'no date'})" for t in pending) or "(none)"
    from datetime import timedelta
    calendar = ", ".join(f"{(now + timedelta(days=i)):%a %Y-%m-%d}" + (" (today)" if i == 0 else "")
                         for i in range(15))
    system = AGENT_SYSTEM.format(now=now.strftime("%Y-%m-%d %H:%M"), weekday=now.strftime("%A"),
                                 max=MAX_ACTIONS, pending=pending_text, calendar=calendar)
    try:
        resp = assistant._client().chat(model=model or assistant.model_name(), format="json",
                                        options=assistant._options(temperature=0.3),
                                        messages=[{"role": "system", "content": system},
                                                  {"role": "user", "content": goal}])
        raw = resp["message"]["content"] if isinstance(resp, dict) else resp.message.content
        plan = json.loads(raw)
    except json.JSONDecodeError:
        raise AgentError("The AI returned an unreadable plan. Try again or rephrase your goal.") from None
    summary, actions = validate_plan(plan, now)
    if not actions:
        raise AgentError("The AI couldn't turn that into concrete steps. Add details like dates and "
                         "what needs to be done, e.g. 'plan my exam week: maths on monday, physics on thursday'.")
    return summary, actions


def apply_actions(actions):
    """Create the approved items. Returns a Markdown report."""
    lines, made = [], {"task": 0, "reminder": 0, "event": 0}
    for a in actions:
        try:
            if a["type"] == "task":
                add_task(a["title"], "", a.get("priority", "Medium"), a.get("deadline") or None)
                lines.append(f"- ✅ Task **{a['title']}**" + (f" (due {a['deadline']})" if a.get("deadline") else ""))
            elif a["type"] == "reminder":
                add_reminder(a["title"], a["time"], a.get("repeat", ""))
                lines.append(f"- ⏰ Reminder **{a['title']}** at {a['time']}"
                             + (f", {REPEATS[a['repeat']].lower()}" if a.get("repeat") else ""))
            else:
                add_event(a["title"], a["time"], a.get("details", ""))
                lines.append(f"- 📅 Event **{a['title']}** at {a['time']}")
            made[a["type"]] += 1
        except Exception as exc:
            lines.append(f"- ⚠️ Skipped {a['title']}: {exc}")
    head = f"**Done:** {made['task']} task(s), {made['event']} event(s), {made['reminder']} reminder(s) created."
    return head + "\n\n" + "\n".join(lines)


def describe(action):
    if action["type"] == "task":
        return f"Task · {action['title']}" + (f" · due {action['deadline']}" if action.get("deadline") else "") + \
            f" · {action.get('priority', 'Medium')}"
    if action["type"] == "reminder":
        rep = f" · {REPEATS[action['repeat']].lower()}" if action.get("repeat") else ""
        return f"Reminder · {action['title']} · {action['time']}{rep}"
    return f"Event · {action['title']} · {action['time']}"
