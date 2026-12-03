"""Documents attached to a conversation. Stored separately so chat history stays readable."""
from database import get_connection

MAX_ATTACHMENT_CHARS = 16000


def add_attachment(conversation_id, name, content):
    content = (content or "")[:MAX_ATTACHMENT_CHARS]
    with get_connection() as c:
        cur = c.execute("INSERT INTO attachments(conversation_id,name,content) VALUES(?,?,?)",
                        (conversation_id, name, content))
        c.execute("UPDATE conversations SET updated_at=CURRENT_TIMESTAMP WHERE id=?", (conversation_id,))
        return cur.lastrowid


def get_attachments(conversation_id):
    if conversation_id is None:
        return []
    with get_connection() as c:
        return [tuple(r) for r in c.execute(
            "SELECT id,name,content FROM attachments WHERE conversation_id=? ORDER BY id", (conversation_id,))]


def delete_attachment(attachment_id):
    with get_connection() as c:
        c.execute("DELETE FROM attachments WHERE id=?", (attachment_id,))
