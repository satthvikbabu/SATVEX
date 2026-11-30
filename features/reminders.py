from database import get_connection

def add_reminder(title, reminder_time):
    with get_connection() as c:
        c.execute("INSERT INTO reminders(title,reminder_time) VALUES(?,?)",(title.strip(),reminder_time))
    return "Reminder added."

def get_reminders():
    with get_connection() as c:
        return [tuple(r) for r in c.execute(
            "SELECT id,title,reminder_time,completed FROM reminders ORDER BY completed, reminder_time")]

def find_reminder_by_title(title):
    with get_connection() as c:
        r=c.execute("SELECT id,title,reminder_time,completed FROM reminders WHERE title LIKE ? ORDER BY id DESC LIMIT 1",
                    (f"%{title}%",)).fetchone()
        return tuple(r) if r else None

def complete_reminder(reminder_id):
    with get_connection() as c: c.execute("UPDATE reminders SET completed=1 WHERE id=?", (reminder_id,))

def delete_reminder(reminder_id):
    with get_connection() as c: c.execute("DELETE FROM reminders WHERE id=?", (reminder_id,))
