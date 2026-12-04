"""Tests for SATVEX 6 features (no AI model needed: model calls are faked)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SATVEX_DATA_DIR", tempfile.mkdtemp(prefix="satvex_test_"))

import database  # noqa: E402
from ai import agent, assistant, commands  # noqa: E402
from features import habits, library, memory, reminders, study  # noqa: E402
from features.notifications import due_reminders  # noqa: E402

NOW = datetime(2026, 12, 2, 14, 30)  # a Wednesday


def reset_db():
    if database.DATABASE_PATH.exists():
        database.DATABASE_PATH.unlink()
    database.initialize_database()


class NaturalMemoryTests(unittest.TestCase):
    def setUp(self):
        reset_db()

    def test_name_is_saved_and_recalled(self):
        cmd = assistant.understand_command("Hi, my name is satthvik babu and I study CSE")
        self.assertEqual(cmd["content"], "The user's name is Satthvik Babu.")
        commands.execute(cmd)
        self.assertIn("Satthvik Babu", commands.execute(assistant.understand_command("what is my name?"))["text"])
        commands.execute(assistant.understand_command("call me Sat."))  # replaces the old name
        names = [m[1] for m in memory.get_memories("The user's name is")]
        self.assertEqual(names, ["The user's name is Sat."])

    def test_unknown_name_is_honest(self):
        text = commands.execute(assistant.understand_command("can you remember my name"))["text"]
        self.assertIn("don't know your name", text)

    def test_facts_and_non_commands(self):
        self.assertEqual(assistant.understand_command("I study computer science")["action"], "REMEMBER")
        self.assertEqual(assistant.understand_command("my name is?")["action"], "CHAT")
        self.assertEqual(assistant.understand_command("/plan revise for exams")["action"], "AGENT")
        self.assertEqual(assistant.understand_command("search my documents for photosynthesis"),
                         {"action": "DOCS", "prompt": "photosynthesis"})
        self.assertEqual(assistant.understand_command("good morning")["action"], "BRIEFING")


class RecurringReminderTests(unittest.TestCase):
    def setUp(self):
        reset_db()

    def test_next_occurrence(self):
        fri = datetime(2026, 12, 4, 9, 0)
        self.assertEqual(reminders.next_occurrence(fri, "weekdays", fri), datetime(2026, 12, 7, 9, 0))  # Monday
        self.assertEqual(reminders.next_occurrence(fri, "daily", fri), datetime(2026, 12, 5, 9, 0))
        self.assertEqual(reminders.next_occurrence(datetime(2027, 1, 31, 8), "monthly", datetime(2027, 1, 31, 8)),
                         datetime(2027, 2, 28, 8))
        self.assertIsNone(reminders.next_occurrence(fri, "", fri))

    def test_repeating_reminder_is_rescheduled(self):
        future = (datetime.now().replace(second=0, microsecond=0)).replace(year=datetime.now().year + 1)
        rid = reminders.add_reminder("Stand up", future.strftime("%Y-%m-%d %H:%M"), "daily")
        later = future.replace(hour=23, minute=59)
        due = due_reminders(now=later)
        self.assertEqual([d[0] for d in due], [rid])
        row = [r for r in reminders.get_reminders() if r[0] == rid][0]
        self.assertEqual(row[3], 0)  # still pending
        self.assertGreater(row[2], later.strftime("%Y-%m-%d %H:%M"))


class HabitTests(unittest.TestCase):
    def setUp(self):
        reset_db()

    def test_streak(self):
        today = date(2026, 12, 10)
        days = {"2026-12-10", "2026-12-09", "2026-12-08", "2026-12-06"}
        self.assertEqual(habits.streak(days, today), 3)
        self.assertEqual(habits.streak({"2026-12-09", "2026-12-08"}, today), 2)  # today not ticked yet
        self.assertEqual(habits.streak(set(), today), 0)

    def test_toggle(self):
        habits.add_habit("Read 10 pages")
        h = habits.get_habits()[0]
        self.assertTrue(habits.toggle_today(h["id"]))
        self.assertTrue(habits.get_habits()[0]["done_today"])
        self.assertFalse(habits.toggle_today(h["id"]))


class StudyTests(unittest.TestCase):
    def setUp(self):
        reset_db()

    def test_sm2_schedule(self):
        today = date(2026, 12, 2)
        card = {"ease": 2.5, "interval": 0, "reps": 0}
        ease, interval, reps, due = study.schedule(card, 4, today)
        self.assertEqual((interval, reps, due), (1, 1, "2026-12-03"))
        ease, interval, reps, due = study.schedule({"ease": ease, "interval": interval, "reps": reps}, 4, today)
        self.assertEqual(interval, 6)
        _e, interval, reps, _d = study.schedule({"ease": 2.5, "interval": 6, "reps": 2}, 0, today)
        self.assertEqual((interval, reps), (1, 0))  # forgotten -> tomorrow

    def test_cards_and_review(self):
        study.add_card("Physics", "F = ?", "m × a")
        self.assertEqual(study.decks(), [("Physics", 1, 1)])
        card = study.due_cards("Physics")[0]
        study.review(card, 5)
        self.assertEqual(study.decks()[0][2], 0)

    def test_generate_cards_parses_json(self):
        fake = {"message": {"content": json.dumps({"cards": [{"front": "Q1", "back": "A1"}, {"front": "", "back": "x"}]})}}
        with mock.patch("ollama.chat", return_value=fake):
            self.assertEqual(study.generate_cards("photosynthesis", 5), [("Q1", "A1")])


class LibraryTests(unittest.TestCase):
    def setUp(self):
        reset_db()

    def test_chunking(self):
        text = " ".join(f"Sentence number {i} talks about topic {i % 5}." for i in range(200))
        chunks = library.chunk_text(text, size=300, overlap=50)
        self.assertTrue(all(len(c) <= 360 for c in chunks))
        self.assertGreater(len(chunks), 10)

    def test_index_and_search(self):
        folder = Path(tempfile.mkdtemp())
        (folder / "biology.txt").write_text("Photosynthesis converts light energy into chemical energy in "
                                            "chloroplasts. Plants release oxygen.", encoding="utf-8")
        (folder / "history.md").write_text("The French Revolution began in 1789 with the storming of the Bastille.",
                                           encoding="utf-8")
        with mock.patch.object(library, "embed", return_value=None):  # keyword search only
            files, chunks, errors = library.add_folder(folder)
            self.assertEqual((files, errors), (2, []))
            hits = library.search("when did the french revolution start?")
            self.assertEqual(hits[0]["name"], "history.md")
            self.assertEqual(library.search("photosynthesis oxygen")[0]["name"], "biology.txt")
            self.assertEqual(library.search("quantum chromodynamics"), [])
            self.assertEqual(library.add_file(folder / "biology.txt"), 1)  # unchanged file: not re-indexed
        self.assertIn("[1] (history.md)", library.format_sources(hits[:1]))


class AgentTests(unittest.TestCase):
    def setUp(self):
        reset_db()

    def test_validate_plan(self):
        plan = {"summary": "Exam prep", "actions": [
            {"type": "task", "title": "Revise maths", "priority": "high", "deadline": "2026-12-07"},
            {"type": "event", "title": "Study block", "time": "2026-12-03 10:00", "details": "chapter 1"},
            {"type": "reminder", "title": "Sleep early", "time": "tomorrow 10pm", "repeat": "daily"},
            {"type": "reminder", "title": "In the past", "time": "2026-11-01 09:00"},
            {"type": "spaceship", "title": "??"}, {"type": "task", "title": ""}]}
        summary, actions = agent.validate_plan(plan, NOW)
        self.assertTrue(summary.startswith("Exam prep (3 proposed item(s) were left out"))
        self.assertEqual([a["type"] for a in actions], ["task", "event", "reminder"])
        self.assertEqual(actions[0]["priority"], "High")
        self.assertEqual(actions[2]["time"], "2026-12-03 22:00")

    def test_apply_actions(self):
        future = datetime.now().replace(year=datetime.now().year + 1).strftime("%Y-%m-%d 10:00")
        report = agent.apply_actions([{"type": "task", "title": "T1", "priority": "Low", "deadline": ""},
                                      {"type": "event", "title": "E1", "time": future, "details": ""},
                                      {"type": "reminder", "title": "R1", "time": future, "repeat": "weekly"}])
        self.assertIn("1 task(s), 1 event(s), 1 reminder(s)", report)
        self.assertEqual(reminders.get_repeats(), {1: "weekly"})


class RecorderTests(unittest.TestCase):
    def test_resolve_deadline(self):
        from features.recorder import resolve_deadline
        fri = datetime(2026, 12, 4, 20, 0)
        self.assertEqual(resolve_deadline("next Monday", fri), "2026-12-07")
        self.assertEqual(resolve_deadline("by Friday", fri), "2026-12-11")
        self.assertEqual(resolve_deadline("the 24th December", fri), "2026-12-24")
        self.assertEqual(resolve_deadline("sometime soon", fri), "")

    def test_load_wav_resamples(self):
        import wave
        from features.recorder import load_wav
        path = Path(tempfile.mkdtemp()) / "a.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(32000)
            w.writeframes(b"\x00\x10" * 2 * 32000)  # 1 second of stereo
        self.assertEqual(len(load_wav(path)), 16000)


class MigrationTests(unittest.TestCase):
    def test_version(self):
        reset_db()
        with database.get_connection() as c:
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 4)


if __name__ == "__main__":
    unittest.main()
