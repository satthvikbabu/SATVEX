from datetime import datetime

from database import get_connection


def add_event(title, event_date, details=""):
    title = (title or "").strip()
    if not title:
        raise ValueError("An event needs a title.")
    try:
        when = datetime.strptime(event_date.strip(), "%Y-%m-%d %H:%M").strftime("%Y-%m-%d %H:%M")
    except ValueError:
        raise ValueError("Use the format YYYY-MM-DD HH:MM.") from None
    with get_connection() as c:
        cur = c.execute("INSERT INTO events(title,event_date,details) VALUES(?,?,?)", (title, when, (details or "").strip()))
        return cur.lastrowid


def get_events():
    with get_connection() as c:
        return [tuple(r) for r in c.execute("SELECT id,title,event_date,details FROM events ORDER BY event_date")]


def delete_event(event_id):
    with get_connection() as c:
        c.execute("DELETE FROM events WHERE id=?", (event_id,))
