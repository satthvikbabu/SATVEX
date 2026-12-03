from database import get_connection


def save_memory(content, category="General"):
    content = (content or "").strip()
    if not content:
        return False
    with get_connection() as conn:
        conn.execute("INSERT OR IGNORE INTO memories(content, category) VALUES(?, ?)", (content, category))
    return True


def get_memories(query=""):
    query = (query or "").strip()
    with get_connection() as conn:
        if query:
            rows = conn.execute("SELECT id, content, category, created_at FROM memories "
                                "WHERE instr(lower(content), lower(?)) > 0 OR instr(lower(category), lower(?)) > 0 "
                                "ORDER BY id DESC", (query, query))
        else:
            rows = conn.execute("SELECT id, content, category, created_at FROM memories ORDER BY id DESC")
        return [tuple(r) for r in rows]


def delete_memory(memory_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM memories WHERE id=?", (memory_id,))
