"""SQLite storage for SATVEX: paths, connections, schema migrations and backups."""
import logging
import os
import sqlite3
import sys
from contextlib import contextmanager
from datetime import date
from logging.handlers import RotatingFileHandler
from pathlib import Path

if getattr(sys, "frozen", False):
    # PyInstaller build: data lives next to SATVEX.exe, bundled assets in _MEIPASS.
    BASE_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", BASE_DIR))
else:
    BASE_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = BASE_DIR



def _default_data_dir():
    """Source runs keep data next to the code. The installed app (SATVEX.exe) stores data in
    %LOCALAPPDATA%/SATVEX/data so it survives updates/uninstalls and needs no admin rights.
    Put an empty 'portable.txt' next to SATVEX.exe to keep data beside the exe instead."""
    if os.environ.get("SATVEX_DATA_DIR"):
        return Path(os.environ["SATVEX_DATA_DIR"])
    if getattr(sys, "frozen", False) and not (BASE_DIR / "portable.txt").exists():
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(local) / "SATVEX" / "data"
    return BASE_DIR / "data"


DATA_DIR = _default_data_dir()
DATABASE_PATH = DATA_DIR / "satvex.db"
BACKUP_DIR = DATA_DIR / "backups"
LOG_PATH = DATA_DIR / "satvex.log"
ASSETS_DIR = RESOURCE_DIR / "assets"

log = logging.getLogger("satvex")


def setup_logging():
    """Log to data/satvex.log (pythonw has no console, so print() output is lost)."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    if any(isinstance(h, RotatingFileHandler) for h in root.handlers):
        return
    handler = RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)


@contextmanager
def get_connection():
    """Open a connection, commit on success, roll back on error and ALWAYS close it.

    (``with sqlite3.connect()`` alone commits but never closes, which leaks
    connections and keeps the database file locked on Windows.)
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DATABASE_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _columns(conn, table):
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}


def _migration_1(conn):
    """Original SATVEX schema. Uses IF NOT EXISTS so older databases upgrade safely."""
    conn.execute("""CREATE TABLE IF NOT EXISTS tasks(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL, description TEXT DEFAULT '',
        priority TEXT DEFAULT 'Medium', deadline TEXT,
        completed INTEGER DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS notes(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL, content TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS reminders(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL, reminder_time TEXT NOT NULL,
        completed INTEGER DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS memories(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        content TEXT NOT NULL UNIQUE,
        category TEXT DEFAULT 'General',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS conversations(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL DEFAULT 'New chat',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS chat_messages(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id INTEGER NOT NULL,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS events(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL, event_date TEXT NOT NULL,
        details TEXT DEFAULT '', created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    if "created_at" not in _columns(conn, "tasks"):
        conn.execute("ALTER TABLE tasks ADD COLUMN created_at TEXT")


def _migration_2(conn):
    """Settings, conversation attachments, task completion time and indexes."""
    conn.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("""CREATE TABLE IF NOT EXISTS attachments(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        content TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE)""")
    if "completed_at" not in _columns(conn, "tasks"):
        conn.execute("ALTER TABLE tasks ADD COLUMN completed_at TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_messages_conversation ON chat_messages(conversation_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_attachments_conversation ON attachments(conversation_id)")


def _migration_3(conn):
    """Generated images gallery."""
    conn.execute("""CREATE TABLE IF NOT EXISTS images(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        prompt TEXT NOT NULL, style TEXT DEFAULT 'None', filename TEXT NOT NULL,
        width INTEGER, height INTEGER, steps INTEGER, seed INTEGER, seconds REAL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")


def _migration_4(conn):
    """SATVEX 6: recurring reminders, habits, chat modes, document library, flashcards, recordings."""
    if "repeat" not in _columns(conn, "reminders"):
        conn.execute("ALTER TABLE reminders ADD COLUMN repeat TEXT DEFAULT ''")
    if "mode" not in _columns(conn, "conversations"):
        conn.execute("ALTER TABLE conversations ADD COLUMN mode TEXT DEFAULT 'fast'")
    conn.execute("""CREATE TABLE IF NOT EXISTS habits(
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS habit_log(
        habit_id INTEGER NOT NULL, day TEXT NOT NULL, PRIMARY KEY(habit_id, day),
        FOREIGN KEY(habit_id) REFERENCES habits(id) ON DELETE CASCADE)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS doc_sources(
        id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
        modified REAL, chunks INTEGER DEFAULT 0, added_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS doc_chunks(
        id INTEGER PRIMARY KEY AUTOINCREMENT, source_id INTEGER NOT NULL, page INTEGER,
        text TEXT NOT NULL, embedding BLOB,
        FOREIGN KEY(source_id) REFERENCES doc_sources(id) ON DELETE CASCADE)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_source ON doc_chunks(source_id)")
    conn.execute("""CREATE TABLE IF NOT EXISTS flashcards(
        id INTEGER PRIMARY KEY AUTOINCREMENT, deck TEXT NOT NULL, front TEXT NOT NULL, back TEXT NOT NULL,
        ease REAL DEFAULT 2.5, interval INTEGER DEFAULT 0, reps INTEGER DEFAULT 0, due TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS recordings(
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, filename TEXT NOT NULL,
        seconds REAL DEFAULT 0, transcript TEXT DEFAULT '', summary TEXT DEFAULT '',
        created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")


MIGRATIONS = [_migration_1, _migration_2, _migration_3, _migration_4]


def initialize_database():
    """Create or upgrade the schema, tracked with PRAGMA user_version."""
    with get_connection() as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        for number, migrate in enumerate(MIGRATIONS, start=1):
            if version < number:
                migrate(conn)
                conn.execute(f"PRAGMA user_version = {number}")
                log.info("Database migrated to version %s", number)


def backup_database(target):
    """Consistent copy using SQLite's online backup API (safe while SATVEX is running)."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(DATABASE_PATH)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return target


def daily_backup(keep=7):
    """Create today's automatic backup once, keeping only the newest ``keep`` files."""
    if not DATABASE_PATH.exists():
        return None
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"satvex_{date.today():%Y-%m-%d}.db"
    if not target.exists():
        backup_database(target)
        log.info("Daily backup created: %s", target)
    backups = sorted(BACKUP_DIR.glob("satvex_????-??-??.db"))
    for old in backups[:-keep]:
        try:
            old.unlink()
        except OSError:
            pass
    return target
