from database import get_connection

def new_conversation(title="New chat"):
    with get_connection() as c:
        cur=c.execute("INSERT INTO conversations(title) VALUES(?)",(title,))
        return cur.lastrowid

def list_conversations(limit=100):
    with get_connection() as c:
        return [tuple(r) for r in c.execute(
            "SELECT id,title,created_at,updated_at FROM conversations ORDER BY updated_at DESC LIMIT ?",(limit,))]

def add_message(conversation_id, role, content):
    with get_connection() as c:
        c.execute("INSERT INTO chat_messages(conversation_id,role,content) VALUES(?,?,?)",
                  (conversation_id,role,content))
        c.execute("UPDATE conversations SET updated_at=CURRENT_TIMESTAMP WHERE id=?",(conversation_id,))

def get_messages(conversation_id):
    with get_connection() as c:
        return [tuple(r) for r in c.execute(
            "SELECT role,content FROM chat_messages WHERE conversation_id=? ORDER BY id",(conversation_id,))]

def rename_conversation(conversation_id,title):
    with get_connection() as c:
        c.execute("UPDATE conversations SET title=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(title,conversation_id))

def delete_conversation(conversation_id):
    with get_connection() as c:
        c.execute("DELETE FROM chat_messages WHERE conversation_id=?",(conversation_id,))
        c.execute("DELETE FROM conversations WHERE id=?",(conversation_id,))
