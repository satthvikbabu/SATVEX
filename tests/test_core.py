"""Unit tests for SATVEX core logic. Run with:  python -m unittest discover -s tests -v"""
import os
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_TMP = tempfile.mkdtemp(prefix="satvex_test_")
os.environ["SATVEX_DATA_DIR"] = _TMP  # never touch the real database

import database  # noqa: E402
from ai import assistant, commands  # noqa: E402
from ai.timeparse import parse_clock, parse_when, split_title_and_time  # noqa: E402
from features import attachments, chat_history, notes, reminders, settings, tasks  # noqa: E402
from features.files import extract_document, profile_table  # noqa: E402
from features.voice import strip_markdown  # noqa: E402

NOW = datetime(2026, 12, 2, 14, 30)  # a Wednesday


def reset_db():
    if database.DATABASE_PATH.exists():
        database.DATABASE_PATH.unlink()
    database.initialize_database()


class TimeParseTests(unittest.TestCase):
    def test_clock(self):
        self.assertEqual(parse_clock("5pm").hour, 17)
        self.assertEqual(parse_clock("12am").hour, 0)
        self.assertEqual(parse_clock("18:45").minute, 45)
        self.assertIsNone(parse_clock("25:00"))
        self.assertIsNone(parse_clock("banana"))

    def test_when(self):
        self.assertEqual(parse_when("tomorrow at 5pm", NOW), datetime(2026, 12, 3, 17, 0))
        self.assertEqual(parse_when("in 20 minutes", NOW), NOW + timedelta(minutes=20))
        self.assertEqual(parse_when("friday at 9", NOW), datetime(2026, 12, 4, 9, 0))
        self.assertEqual(parse_when("wednesday", NOW), datetime(2026, 12, 9, 9, 0))  # never "today"
        self.assertEqual(parse_when("2026-12-24 18:30", NOW), datetime(2026, 12, 24, 18, 30))
        self.assertEqual(parse_when("at 9am", NOW), datetime(2026, 12, 3, 9, 0))  # already past today
        self.assertEqual(parse_when("5pm tomorrow", NOW), datetime(2026, 12, 3, 17, 0))
        self.assertEqual(parse_when("tonight", NOW), datetime(2026, 12, 2, 20, 0))
        self.assertIsNone(parse_when("whenever you like", NOW))

    def test_split(self):
        title, when = split_title_and_time("call mom tomorrow at 6pm", NOW)
        self.assertEqual((title, when), ("call mom", datetime(2026, 12, 3, 18, 0)))
        title, when = split_title_and_time("check in with Bob at 5pm", NOW)
        self.assertEqual(title, "check in with Bob")
        title, when = split_title_and_time("water the plants", NOW)
        self.assertIsNone(when)


class CommandParsingTests(unittest.TestCase):
    def test_questions_are_not_commands(self):
        for q in ("how do I delete a file in python?", "what is a task scheduler",
                  "explain how to create a list", "Can you explain delete note functions?"):
            self.assertFalse(assistant.looks_like_command(q), q)
            self.assertEqual(assistant.understand_command(q, NOW)["action"], "CHAT", q)

    def test_fast_commands(self):
        cmd = assistant.fast_command("add task finish report by friday high priority", NOW)
        self.assertEqual(cmd["action"], "ADD_TASK")
        self.assertEqual(cmd["priority"], "High")
        self.assertEqual(cmd["deadline"], "2026-12-04")
        self.assertEqual(cmd["title"], "finish report")
        cmd = assistant.fast_command("remind me to call mom tomorrow at 6pm", NOW)
        self.assertEqual((cmd["title"], cmd["reminder_time"]), ("call mom", "2026-12-03 18:00"))
        self.assertEqual(assistant.fast_command("remember that I like tea", NOW),
                         {"action": "REMEMBER", "content": "I like tea"})
        self.assertIsNone(assistant.fast_command("remember when we met?", NOW))
        self.assertEqual(assistant.fast_command("mark finish report as done", NOW)["action"], "COMPLETE_TASK")
        self.assertEqual(assistant.fast_command("show my tasks", NOW)["action"], "GET_TASKS")
        self.assertEqual(assistant.fast_command("delete note shopping", NOW),
                         {"action": "DELETE_NOTE", "title": "shopping"})

    def test_normalize_rejects_empty_destructive(self):
        self.assertEqual(assistant.normalize_command({"action": "DELETE_TASK", "title": ""}), {"action": "CHAT"})
        self.assertEqual(assistant.normalize_command({"action": "NOPE"}), {"action": "CHAT"})
        self.assertEqual(assistant.normalize_command("garbage"), {"action": "CHAT"})
        fixed = assistant.normalize_command({"action": "ADD_REMINDER", "title": "x", "reminder_time": "tomorrow 9am"}, NOW)
        self.assertEqual(fixed["reminder_time"], "2026-12-03 09:00")

    def test_build_messages_includes_attachments_and_date(self):
        msgs = assistant.build_messages("hi", [{"role": "user", "content": "a"}], "ctx",
                                        [(1, "doc.txt", "DOC BODY")], now=NOW)
        joined = "\n".join(m["content"] for m in msgs)
        self.assertIn("DOC BODY", joined)
        self.assertIn("2026", msgs[0]["content"])
        self.assertEqual(msgs[-1], {"role": "user", "content": "hi"})


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        reset_db()

    def test_empty_title_never_matches(self):
        tasks.add_task("Important work")
        self.assertIsNone(tasks.find_task_by_title(""))
        self.assertIsNone(tasks.find_task_by_title("   "))
        self.assertIsNone(notes.find_note_by_title(""))
        self.assertIsNone(reminders.find_reminder_by_title(""))

    def test_literal_search(self):
        tasks.add_task("Write report")
        self.assertIsNone(tasks.find_task_by_title("%"))
        notes.add_note("100% done", "body")
        self.assertEqual(len(notes.get_notes("%")), 1)
        self.assertEqual(len(notes.get_notes("_")), 0)

    def test_exact_match_preferred(self):
        tasks.add_task("Report")
        tasks.add_task("Report draft")
        self.assertEqual(tasks.find_task_by_title("report")[1], "Report")

    def test_delete_requires_confirmation(self):
        tasks.add_task("Buy milk")
        result = commands.execute({"action": "DELETE_TASK", "title": "buy milk"})
        self.assertEqual(result["kind"], "confirm")
        self.assertEqual(len(tasks.get_tasks()), 1)  # nothing deleted yet
        commands.perform_confirmed(result)
        self.assertEqual(len(tasks.get_tasks()), 0)

    def test_complete_and_stats(self):
        tid = tasks.add_task("Ship it")
        tasks.complete_task(tid)
        self.assertEqual(tasks.completed_since(datetime.now() - timedelta(days=1)), 1)
        tasks.reopen_task(tid)
        self.assertEqual(tasks.completed_since(datetime.now() - timedelta(days=1)), 0)

    def test_reminder_validation(self):
        with self.assertRaises(ValueError):
            reminders.add_reminder("past", "2000-01-01 10:00")
        with self.assertRaises(ValueError):
            reminders.add_reminder("bad", "tomorrow-ish")
        future = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
        reminders.add_reminder("ok", future)
        r = commands.execute({"action": "ADD_REMINDER", "title": "x", "reminder_time": ""})
        self.assertIn("When should I remind you", r["text"])

    def test_conversations_and_attachments(self):
        cid = chat_history.new_conversation("Test")
        empty = chat_history.new_conversation("New chat")
        chat_history.add_message(cid, "user", "hello world")
        chat_history.add_message(cid, "assistant", "hi")
        attachments.add_attachment(cid, "a.txt", "content")
        self.assertEqual(chat_history.delete_empty_conversations(), 1)
        self.assertFalse(chat_history.conversation_exists(empty))
        self.assertEqual(chat_history.search_conversations("WORLD")[0][0], cid)
        self.assertEqual(chat_history.delete_trailing_assistant(cid), "hello world")
        self.assertEqual(chat_history.get_messages(cid), [("user", "hello world")])
        chat_history.delete_conversation(cid)
        self.assertEqual(attachments.get_attachments(cid), [])

    def test_settings(self):
        self.assertEqual(settings.get_setting("model"), "qwen3:4b-instruct")
        settings.set_setting("model", "qwen2.5:3b")
        self.assertEqual(settings.get_setting("model"), "qwen2.5:3b")
        self.assertEqual(settings.get_int("num_ctx", 0), 8192)

    def test_migrates_old_database(self):
        database.DATABASE_PATH.unlink()
        conn = sqlite3.connect(database.DATABASE_PATH)
        conn.execute("CREATE TABLE tasks(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, description TEXT, "
                     "priority TEXT, deadline TEXT, completed INTEGER DEFAULT 0)")
        conn.execute("INSERT INTO tasks(title) VALUES('old task')")
        conn.commit()
        conn.close()
        database.initialize_database()
        database.initialize_database()  # idempotent
        self.assertEqual(tasks.get_tasks()[0][1], "old task")
        with database.get_connection() as c:
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], len(database.MIGRATIONS))

    def test_daily_backup(self):
        tasks.add_task("backup me")
        target = database.daily_backup()
        self.assertTrue(target.exists())
        old = database.BACKUP_DIR / "satvex_2000-01-01.db"
        old.write_bytes(b"")
        for i in range(2, 10):
            (database.BACKUP_DIR / f"satvex_2000-01-0{i}.db").write_bytes(b"")
        database.daily_backup(keep=7)
        self.assertEqual(len(list(database.BACKUP_DIR.glob("satvex_*.db"))), 7)
        self.assertFalse(old.exists())


class FileTests(unittest.TestCase):
    def test_profile_csv(self):
        path = Path(_TMP) / "sales.csv"
        path.write_text("region,amount\nNorth,10\nSouth,30\nNorth,20\n", encoding="utf-8")
        text = profile_table(path)
        self.assertIn("Rows: 3", text)
        self.assertIn("amount: numeric; min 10, max 30, mean 20", text)
        self.assertIn("region: text; 2 distinct", text)

    def test_text_extraction_limit(self):
        path = Path(_TMP) / "long.txt"
        path.write_text("x" * 50000, encoding="utf-8")
        text, truncated = extract_document(path, limit=1000)
        self.assertEqual(len(text), 1000)
        self.assertTrue(truncated)


class TextHelperTests(unittest.TestCase):
    def test_strip_markdown(self):
        self.assertEqual(strip_markdown("## Title\n- **bold** item\n```py\ncode\n```"), "Title\nbold item\n (code omitted)")

    def test_parse_markdown(self):
        try:
            from ui.widgets import parse_markdown
        except Exception as exc:  # tkinter missing on some CI machines
            self.skipTest(str(exc))
        segs = parse_markdown("# Hi\nSome **bold** and `code`\n```\nx = 1\n```")
        tags = {t for _s, ts in segs for t in ts}
        self.assertTrue({"h1", "bold", "code", "codeblock"} <= tags)
        self.assertNotIn("```", "".join(s for s, _ in segs))



class IdentityTests(unittest.TestCase):
    def test_system_prompt_names_model(self):
        from ai import assistant
        msgs = assistant.build_messages("which model are you?", model="qwen3:8b")
        self.assertIn("qwen3:8b", msgs[0]["content"])
        self.assertIn("not your model", msgs[0]["content"])

if __name__ == "__main__":
    unittest.main()
