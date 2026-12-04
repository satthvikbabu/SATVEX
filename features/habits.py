"""Daily habits with streaks (e.g. "Study 1 hour", "Drink water")."""
from datetime import date, timedelta

from database import get_connection


def add_habit(name):
    name = " ".join((name or "").split())
    if not name:
        raise ValueError("A habit needs a name.")
    with get_connection() as c:
        c.execute("INSERT OR IGNORE INTO habits(name) VALUES(?)", (name,))


def delete_habit(habit_id):
    with get_connection() as c:
        c.execute("DELETE FROM habit_log WHERE habit_id=?", (habit_id,))
        c.execute("DELETE FROM habits WHERE id=?", (habit_id,))


def toggle_today(habit_id, today=None):
    """Tick or untick a habit for today. Returns True if it is now done."""
    day = (today or date.today()).isoformat()
    with get_connection() as c:
        if c.execute("SELECT 1 FROM habit_log WHERE habit_id=? AND day=?", (habit_id, day)).fetchone():
            c.execute("DELETE FROM habit_log WHERE habit_id=? AND day=?", (habit_id, day))
            return False
        c.execute("INSERT INTO habit_log(habit_id, day) VALUES(?,?)", (habit_id, day))
        return True


def streak(days_done, today=None):
    """Consecutive days ending today (or yesterday, so an unticked today doesn't break the streak yet)."""
    today = today or date.today()
    day = today if today.isoformat() in days_done else today - timedelta(days=1)
    count = 0
    while day.isoformat() in days_done:
        count += 1
        day -= timedelta(days=1)
    return count


def get_habits(today=None):
    """[{id, name, done_today, streak, last7: [bool x7, oldest first]}]"""
    today = today or date.today()
    with get_connection() as c:
        habits = c.execute("SELECT id, name FROM habits ORDER BY id").fetchall()
        logs = {}
        for r in c.execute("SELECT habit_id, day FROM habit_log"):
            logs.setdefault(r["habit_id"], set()).add(r["day"])
    result = []
    for h in habits:
        days = logs.get(h["id"], set())
        result.append({"id": h["id"], "name": h["name"], "done_today": today.isoformat() in days,
                        "streak": streak(days, today),
                        "last7": [(today - timedelta(days=6 - i)).isoformat() in days for i in range(7)]})
    return result
