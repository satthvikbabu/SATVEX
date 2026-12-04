from datetime import datetime

from database import get_connection

TIME_FORMAT = "%Y-%m-%d %H:%M"
COLUMNS = "id,title,reminder_time,completed"


def validate_time(value, require_future=True, now=None):
    """Return the normalised 'YYYY-MM-DD HH:MM' string or raise ValueError with a friendly message."""
    try:
        dt = datetime.strptime((value or "").strip(), TIME_FORMAT)
    except ValueError:
        raise ValueError("Use the format YYYY-MM-DD HH:MM, for example 2026-12-24 18:30.") from None
    if require_future and dt <= (now or datetime.now()):
        raise ValueError("That time is already in the past. Choose a future date and time.")
    return dt.strftime(TIME_FORMAT)


REPEATS = {"": "Once", "daily": "Every day", "weekdays": "Weekdays (Mon-Fri)", "weekly": "Every week",
           "monthly": "Every month"}


def add_reminder(title, reminder_time, repeat=""):
    title = (title or "").strip()
    if not title:
        raise ValueError("A reminder needs a title.")
    repeat = repeat if repeat in REPEATS else ""
    when = validate_time(reminder_time)
    with get_connection() as c:
        cur = c.execute("INSERT INTO reminders(title,reminder_time,repeat) VALUES(?,?,?)", (title, when, repeat))
        return cur.lastrowid


def next_occurrence(when, repeat, now=None):
    """Next time a repeating reminder fires, always after ``now``. ``when`` is a datetime."""
    now = now or datetime.now()
    from datetime import timedelta
    while when <= now:
        if repeat == "daily":
            when += timedelta(days=1)
        elif repeat == "weekdays":
            when += timedelta(days=1)
            while when.weekday() >= 5:  # skip Saturday and Sunday
                when += timedelta(days=1)
        elif repeat == "weekly":
            when += timedelta(weeks=1)
        elif repeat == "monthly":
            year, month = (when.year + 1, 1) if when.month == 12 else (when.year, when.month + 1)
            day = when.day
            while True:  # 31 January -> 28/29 February
                try:
                    when = when.replace(year=year, month=month, day=day)
                    break
                except ValueError:
                    day -= 1
        else:
            return None
    return when


def get_repeats():
    """{reminder id: repeat rule} for reminders that repeat."""
    with get_connection() as c:
        return {r["id"]: r["repeat"] for r in c.execute("SELECT id, repeat FROM reminders WHERE repeat <> ''")}


def reschedule_reminder(reminder_id, when_text):
    with get_connection() as c:
        c.execute("UPDATE reminders SET reminder_time=?, completed=0 WHERE id=?", (when_text, reminder_id))


def get_reminders():
    with get_connection() as c:
        return [tuple(r) for r in c.execute(
            f"SELECT {COLUMNS} FROM reminders ORDER BY completed, reminder_time")]


def find_reminder_by_title(title):
    title = (title or "").strip()
    if not title:
        return None
    with get_connection() as c:
        r = c.execute(f"SELECT {COLUMNS} FROM reminders WHERE lower(title)=lower(?) ORDER BY completed, id DESC LIMIT 1",
                      (title,)).fetchone()
        if not r:
            r = c.execute(f"SELECT {COLUMNS} FROM reminders WHERE instr(lower(title), lower(?)) > 0 "
                          "ORDER BY completed, id DESC LIMIT 1", (title,)).fetchone()
        return tuple(r) if r else None


def complete_reminder(reminder_id):
    with get_connection() as c:
        c.execute("UPDATE reminders SET completed=1 WHERE id=?", (reminder_id,))


def snooze_reminder(reminder_id, minutes=10):
    from datetime import timedelta
    when = (datetime.now() + timedelta(minutes=minutes)).strftime(TIME_FORMAT)
    with get_connection() as c:
        c.execute("UPDATE reminders SET reminder_time=?, completed=0 WHERE id=?", (when, reminder_id))
    return when


def delete_reminder(reminder_id):
    with get_connection() as c:
        c.execute("DELETE FROM reminders WHERE id=?", (reminder_id,))
