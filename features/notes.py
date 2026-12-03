from database import get_connection

COLUMNS = "id,title,content,created_at"


def add_note(title, content):
    title = (title or "").strip() or "Quick note"
    content = (content or "").strip()
    if not content:
        raise ValueError("A note needs some content.")
    with get_connection() as c:
        cur = c.execute("INSERT INTO notes(title,content) VALUES(?,?)", (title, content))
        return cur.lastrowid


def update_note(note_id, title, content):
    with get_connection() as c:
        c.execute("UPDATE notes SET title=?,content=? WHERE id=?", (title.strip(), content.strip(), note_id))


def get_notes(search=""):
    """Newest first. Search is a literal, case-insensitive substring (no % / _ wildcards)."""
    search = (search or "").strip()
    with get_connection() as c:
        if search:
            rows = c.execute(f"SELECT {COLUMNS} FROM notes WHERE instr(lower(title), lower(?)) > 0 "
                             "OR instr(lower(content), lower(?)) > 0 ORDER BY id DESC", (search, search))
        else:
            rows = c.execute(f"SELECT {COLUMNS} FROM notes ORDER BY id DESC")
        return [tuple(r) for r in rows]


def get_note(note_id):
    with get_connection() as c:
        r = c.execute(f"SELECT {COLUMNS} FROM notes WHERE id=?", (note_id,)).fetchone()
        return tuple(r) if r else None


def find_note_by_title(title):
    """Exact title match, then title substring, then content substring. Empty never matches."""
    title = (title or "").strip()
    if not title:
        return None
    with get_connection() as c:
        for sql in (f"SELECT {COLUMNS} FROM notes WHERE lower(title)=lower(?) ORDER BY id DESC LIMIT 1",
                    f"SELECT {COLUMNS} FROM notes WHERE instr(lower(title), lower(?)) > 0 ORDER BY id DESC LIMIT 1"):
            r = c.execute(sql, (title,)).fetchone()
            if r:
                return tuple(r)
    rows = get_notes(title)
    return rows[0] if rows else None


def delete_note(note_id):
    with get_connection() as c:
        c.execute("DELETE FROM notes WHERE id=?", (note_id,))
