from database import get_connection

def add_note(title, content):
    with get_connection() as c:
        c.execute("INSERT INTO notes(title,content) VALUES(?,?)", (title.strip(),content.strip()))
    return "Note saved."

def get_notes(search=""):
    with get_connection() as c:
        if search:
            rows=c.execute("SELECT id,title,content,created_at FROM notes WHERE title LIKE ? OR content LIKE ? ORDER BY id DESC",
                           (f"%{search}%",f"%{search}%"))
        else:
            rows=c.execute("SELECT id,title,content,created_at FROM notes ORDER BY id DESC")
        return [tuple(r) for r in rows]

def find_note_by_title(title):
    rows=get_notes(title)
    return rows[0] if rows else None

def delete_note(note_id):
    with get_connection() as c: c.execute("DELETE FROM notes WHERE id=?", (note_id,))
