from datetime import datetime

from database import get_connection

COLUMNS = "id,title,description,priority,deadline,completed"
PRIORITIES = ("Low", "Medium", "High")


def _priority(value):
    value = (value or "Medium").strip().capitalize()
    return value if value in PRIORITIES else "Medium"


def add_task(title, description="", priority="Medium", deadline=None):
    title = (title or "").strip()
    if not title:
        raise ValueError("A task needs a title.")
    with get_connection() as c:
        cur = c.execute("INSERT INTO tasks(title,description,priority,deadline) VALUES(?,?,?,?)",
                        (title, (description or "").strip(), _priority(priority), deadline or None))
        return cur.lastrowid


def update_task(task_id, title, description="", priority="Medium", deadline=None):
    with get_connection() as c:
        c.execute("UPDATE tasks SET title=?,description=?,priority=?,deadline=? WHERE id=?",
                  (title.strip(), (description or "").strip(), _priority(priority), deadline or None, task_id))


def get_tasks():
    with get_connection() as c:
        return [tuple(r) for r in c.execute(
            f"SELECT {COLUMNS} FROM tasks ORDER BY completed, id DESC")]


def get_task(task_id):
    with get_connection() as c:
        r = c.execute(f"SELECT {COLUMNS} FROM tasks WHERE id=?", (task_id,)).fetchone()
        return tuple(r) if r else None


def find_task_by_title(title):
    """Exact (case-insensitive) match first, then substring. Empty titles never match.

    The old version used LIKE '%title%', so an empty title matched EVERY task and a
    misclassified chat message could delete the newest task.
    """
    title = (title or "").strip()
    if not title:
        return None
    with get_connection() as c:
        r = c.execute(f"SELECT {COLUMNS} FROM tasks WHERE lower(title)=lower(?) ORDER BY completed, id DESC LIMIT 1",
                      (title,)).fetchone()
        if not r:
            r = c.execute(f"SELECT {COLUMNS} FROM tasks WHERE instr(lower(title), lower(?)) > 0 "
                          "ORDER BY completed, id DESC LIMIT 1", (title,)).fetchone()
        return tuple(r) if r else None


def complete_task(task_id):
    with get_connection() as c:
        c.execute("UPDATE tasks SET completed=1, completed_at=? WHERE id=?",
                  (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), task_id))


def reopen_task(task_id):
    with get_connection() as c:
        c.execute("UPDATE tasks SET completed=0, completed_at=NULL WHERE id=?", (task_id,))


def delete_task(task_id):
    with get_connection() as c:
        c.execute("DELETE FROM tasks WHERE id=?", (task_id,))


def completed_since(since):
    """Number of tasks completed at or after ``since`` (a datetime)."""
    with get_connection() as c:
        return c.execute("SELECT COUNT(*) FROM tasks WHERE completed=1 AND completed_at >= ?",
                         (since.strftime("%Y-%m-%d %H:%M:%S"),)).fetchone()[0]
