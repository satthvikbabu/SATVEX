from database import get_connection

def add_task(title, description="", priority="Medium", deadline=None):
    with get_connection() as c:
        c.execute("INSERT INTO tasks(title,description,priority,deadline) VALUES(?,?,?,?)",
                  (title.strip(), description.strip(), priority, deadline or None))
    return "Task added."

def get_tasks():
    with get_connection() as c:
        return [tuple(r) for r in c.execute(
            "SELECT id,title,description,priority,deadline,completed FROM tasks ORDER BY completed, id DESC")]

def find_task_by_title(title):
    with get_connection() as c:
        r=c.execute("SELECT id,title,description,priority,deadline,completed FROM tasks WHERE title LIKE ? ORDER BY id DESC LIMIT 1",
                    (f"%{title}%",)).fetchone()
        return tuple(r) if r else None

def complete_task(task_id):
    with get_connection() as c: c.execute("UPDATE tasks SET completed=1 WHERE id=?", (task_id,))

def reopen_task(task_id):
    with get_connection() as c: c.execute("UPDATE tasks SET completed=0 WHERE id=?", (task_id,))

def delete_task(task_id):
    with get_connection() as c: c.execute("DELETE FROM tasks WHERE id=?", (task_id,))
