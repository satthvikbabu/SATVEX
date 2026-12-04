from database import get_connection


def make_title(text, limit=40):
    line = " ".join((text or "").strip().split())
    return (line[:limit - 1] + "…") if len(line) > limit else (line or "New chat")


def new_conversation(title="New chat"):
    with get_connection() as c:
        cur = c.execute("INSERT INTO conversations(title) VALUES(?)", (title,))
        return cur.lastrowid


def conversation_exists(conversation_id):
    with get_connection() as c:
        return c.execute("SELECT 1 FROM conversations WHERE id=?", (conversation_id,)).fetchone() is not None


def get_title(conversation_id):
    with get_connection() as c:
        r = c.execute("SELECT title FROM conversations WHERE id=?", (conversation_id,)).fetchone()
        return r["title"] if r else "SATVEX conversation"


def list_conversations(limit=100):
    with get_connection() as c:
        return [tuple(r) for r in c.execute(
            "SELECT id,title,created_at,updated_at FROM conversations ORDER BY updated_at DESC, id DESC LIMIT ?",
            (limit,))]


def add_message(conversation_id, role, content):
    with get_connection() as c:
        c.execute("INSERT INTO chat_messages(conversation_id,role,content) VALUES(?,?,?)",
                  (conversation_id, role, content))
        c.execute("UPDATE conversations SET updated_at=CURRENT_TIMESTAMP WHERE id=?", (conversation_id,))


def get_messages(conversation_id):
    with get_connection() as c:
        return [tuple(r) for r in c.execute(
            "SELECT role,content FROM chat_messages WHERE conversation_id=? ORDER BY id", (conversation_id,))]


def count_messages(conversation_id):
    with get_connection() as c:
        return c.execute("SELECT COUNT(*) FROM chat_messages WHERE conversation_id=?",
                         (conversation_id,)).fetchone()[0]


def delete_trailing_assistant(conversation_id):
    """Remove assistant replies after the last user message; return that user message (for Regenerate)."""
    with get_connection() as c:
        last_user = c.execute("SELECT id,content FROM chat_messages WHERE conversation_id=? AND role='user' "
                              "ORDER BY id DESC LIMIT 1", (conversation_id,)).fetchone()
        if not last_user:
            return None
        c.execute("DELETE FROM chat_messages WHERE conversation_id=? AND id>? AND role='assistant'",
                  (conversation_id, last_user["id"]))
        return last_user["content"]


def rename_conversation(conversation_id, title):
    with get_connection() as c:
        c.execute("UPDATE conversations SET title=?,updated_at=CURRENT_TIMESTAMP WHERE id=?", (title, conversation_id))


def delete_conversation(conversation_id):
    with get_connection() as c:
        c.execute("DELETE FROM chat_messages WHERE conversation_id=?", (conversation_id,))
        c.execute("DELETE FROM attachments WHERE conversation_id=?", (conversation_id,))
        c.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))


def delete_empty_conversations():
    """Remove 'New chat' entries that never received a message or attachment."""
    with get_connection() as c:
        cur = c.execute("""DELETE FROM conversations WHERE
            NOT EXISTS (SELECT 1 FROM chat_messages m WHERE m.conversation_id=conversations.id) AND
            NOT EXISTS (SELECT 1 FROM attachments a WHERE a.conversation_id=conversations.id)""")
        return cur.rowcount


def search_conversations(query, limit=100):
    """One SQL query over titles and message text (instead of loading every chat into Python)."""
    query = (query or "").strip()
    if not query:
        return []
    with get_connection() as c:
        return [tuple(r) for r in c.execute("""
            SELECT c.id, c.title, c.updated_at FROM conversations c
            WHERE instr(lower(c.title), lower(?)) > 0
               OR EXISTS (SELECT 1 FROM chat_messages m WHERE m.conversation_id=c.id
                          AND instr(lower(m.content), lower(?)) > 0)
            ORDER BY c.updated_at DESC LIMIT ?""", (query, query, limit))]


def get_mode(conversation_id):
    """'fast' or 'smart' (the chat model chosen for this conversation)."""
    if conversation_id is None:
        return "fast"
    with get_connection() as c:
        r = c.execute("SELECT mode FROM conversations WHERE id=?", (conversation_id,)).fetchone()
    return (r["mode"] if r and r["mode"] else "fast")


def set_mode(conversation_id, mode):
    with get_connection() as c:
        c.execute("UPDATE conversations SET mode=? WHERE id=?", ("smart" if mode == "smart" else "fast", conversation_id))
