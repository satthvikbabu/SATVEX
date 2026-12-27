"""Tests for the internet features (no network: responses are faked)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SATVEX_DATA_DIR", tempfile.mkdtemp(prefix="satvex_test_"))

import database  # noqa: E402
from ai import assistant  # noqa: E402
from features import web  # noqa: E402
from features.settings import set_setting  # noqa: E402

RSS = """<?xml version="1.0"?><rss><channel><title>feed</title>
<item><title>ISRO launches new satellite - The Hindu</title><link>https://news.example/a</link>
<pubDate>Fri, 04 Dec 2026 10:00:00 GMT</pubDate><source url="https://thehindu.com">The Hindu</source></item>
<item><title>Second story</title><link>https://news.example/b</link><pubDate>Thu, 03 Dec 2026</pubDate>
<source url="x">Akashvani</source></item></channel></rss>"""

PAGE = """<html><head><title>Photosynthesis basics</title><script>var x = "ignore me";</script></head>
<body><nav>Home | About | Contact</nav><h1>Photosynthesis</h1>
<p>Photosynthesis is the process plants use to turn sunlight, water and carbon dioxide into glucose.</p>
<p>It takes place in the chloroplasts, which contain the green pigment chlorophyll and release oxygen.</p>
<footer>Copyright 2026 some site with a long footer text that should be dropped</footer></body></html>"""


class ParsingTests(unittest.TestCase):
    def test_html_to_text(self):
        title, text = web.html_to_text(PAGE)
        self.assertEqual(title, "Photosynthesis basics")
        self.assertIn("chloroplasts", text)
        self.assertNotIn("ignore me", text)
        self.assertNotIn("Copyright", text)
        self.assertNotIn("Home | About", text)

    def test_news_rss(self):
        items = web.parse_news_rss(RSS)
        self.assertEqual(items[0]["title"], "ISRO launches new satellite - The Hindu")
        self.assertEqual(items[0]["url"], "https://news.example/a")
        self.assertIn("The Hindu", items[0]["snippet"])

    def test_youtube_id(self):
        for url in ("https://www.youtube.com/watch?v=jNQXAC9IVRw", "https://youtu.be/jNQXAC9IVRw?t=3",
                    "https://www.youtube.com/shorts/jNQXAC9IVRw", "https://m.youtube.com/watch?feature=x&v=jNQXAC9IVRw"):
            self.assertEqual(web.youtube_id(url), "jNQXAC9IVRw", url)
        self.assertIsNone(web.youtube_id("https://example.com/watch?v=abc"))

    def test_error_query(self):
        tb = ('Traceback (most recent call last):\n  File "C:/app/main.py", line 3, in <module>\n'
              "    total = price * qty\nTypeError: can't multiply sequence by non-int of type 'str'")
        self.assertEqual(web.error_query(tb), "TypeError: can't multiply sequence by non-int of type 'str'")
        self.assertEqual(web.error_query("ModuleNotFoundError: No module named 'numpy'"),
                         "ModuleNotFoundError: No module named 'numpy'")
        self.assertEqual(web.error_query(""), "")

    def test_best_excerpt(self):
        text = "\n\n".join([f"Paragraph {i} about bananas and fruit." for i in range(50)] +
                           ["The capital of France is Paris, famous for the Eiffel Tower."])
        self.assertIn("Paris", web.best_excerpt(text, "what is the capital of france", size=200))

    def test_dated_table_rows(self):
        table = ("<table><tr><th>Opening</th><th>Title</th><th>Director</th></tr>"
                 "<tr><td rowspan=3>DECEMBER</td><td rowspan=2>4</td><td>Alias Rukmini</td><td>M. Devasoth</td><td>[1]</td></tr>"
                 "<tr><td>Srimathi</td><td>V. Khanderao</td></tr>"
                 "<tr><td>11</td><td>Pocket Rockkets</td><td>Rudra Atri</td></tr></table>")
        _t, text = web.html_to_text(table, min_line=10)
        self.assertIn("December 4: Alias Rukmini | M. Devasoth", text)
        self.assertIn("December 4: Srimathi", text)
        self.assertIn("December 11: Pocket Rockkets", text)
        self.assertNotIn("[1]", text)

    def test_relevance_filter(self):
        q = "Telugu films December 2026"
        self.assertTrue(web.is_relevant({"title": "List of Telugu films of 2026", "text": "..."}, q))
        self.assertFalse(web.is_relevant({"title": "List of American films of 2026", "text": "December releases"}, q))
        self.assertFalse(web.is_relevant({"title": "Minions (Despicable Me)", "text": "yellow creatures"}, q))
        self.assertTrue(web.is_relevant({"title": "Vaccine", "text": "vaccines train the immune system"},
                                        "how vaccines train the immune system"))

    def test_excerpt_prefers_dated_rows(self):
        text = "\n".join(["^ Telugu news, Telugu (in Telugu). Retrieved 2026."] * 30 + ["1990 1991 1992"] +
                         ["October 2: Old film | Someone"] * 5 + ["December 4: Alias Rukmini | Director"])
        out = web.best_excerpt(text, "Telugu films December 2026", size=120)
        self.assertIn("December 4: Alias Rukmini", out)
        self.assertNotIn("^ Telugu", out)

    def test_query_rewrite_fallback(self):
        with mock.patch.object(assistant, "_client", side_effect=OSError("no ollama")):
            q = assistant.search_query("can you tell me what movies are released in dec 2026")
        self.assertEqual(q, "movies released in dec 2026")

    def test_weather_text(self):
        w = {"place": "Hyderabad, India", "now": 28, "feels": 30, "sky": "clear sky", "high": 31, "low": 20,
             "rain": 70, "uv": 8, "humidity": 40, "wind": 5, "day_sky": "rain"}
        text = web.weather_text(w)
        self.assertIn("umbrella", text)
        self.assertIn("sunscreen", text)

    def test_needs_live(self):
        for q in ("who is the current prime minister of india", "gold rate today", "latest iphone",
                  "who won the match yesterday", "telugu movies releasing this week", "bitcoin price"):
            self.assertTrue(web.needs_live(q), q)
        for q in ("explain photosynthesis", "write a python function to sort a list", "hi",
                  "what is the meaning of resilience", "how do vaccines work"):
            self.assertFalse(web.needs_live(q), q)


class CommandTests(unittest.TestCase):
    def test_internet_commands(self):
        f = assistant.understand_command
        self.assertEqual(f("search the web for best laptops"), {"action": "WEB", "prompt": "best laptops"})
        self.assertEqual(f("news about ISRO")["prompt"], "latest news ISRO")
        self.assertEqual(f("weather in Hyderabad"), {"action": "WEATHER", "prompt": "hyderabad"})
        self.assertEqual(f("will it rain today")["action"], "WEATHER")
        self.assertEqual(f("https://youtu.be/jNQXAC9IVRw")["action"], "LINK")
        self.assertEqual(f("/error KeyError: 'x'\n  at line 3")["prompt"], "KeyError: 'x'\n  at line 3")
        self.assertEqual(f("add task read https://x.com later")["action"], "ADD_TASK")
        self.assertEqual(f("how is the weather affecting crops?")["action"], "CHAT")


class SearchTests(unittest.TestCase):
    def setUp(self):
        if database.DATABASE_PATH.exists():
            database.DATABASE_PATH.unlink()
        database.initialize_database()

    def test_switch_off(self):
        set_setting("internet", "0")
        with self.assertRaisesRegex(web.WebError, "turned off"):
            web.search("anything")
        set_setting("internet", "1")

    def test_search_combines_sources(self):
        wiki = [{"title": "Paris - Wikipedia", "url": "https://en.wikipedia.org/wiki/Paris", "snippet": "",
                 "text": "Paris is the capital of France."}]
        ia = {"title": "Paris - Wikipedia", "url": "u", "snippet": "Paris is a city", "text": "Paris is a city"}
        with mock.patch.object(web, "wikipedia", return_value=wiki), \
                mock.patch.object(web, "instant_answer", return_value=ia), \
                mock.patch.object(web, "news", side_effect=AssertionError("no news for a plain question")):
            results = web.search("capital of france")
        self.assertEqual([r["text"] for r in results], ["Paris is a city", "Paris is the capital of France."])

    def test_news_used_for_recent_questions(self):
        with mock.patch.object(web, "wikipedia", return_value=[]), \
                mock.patch.object(web, "instant_answer", return_value=None), \
                mock.patch.object(web, "news", return_value=web.parse_news_rss(RSS)):
            results = web.search("latest ISRO launch")
        self.assertEqual(results[0]["url"], "https://news.example/a")

    def test_everything_down(self):
        with mock.patch.object(web, "wikipedia", side_effect=OSError), \
                mock.patch.object(web, "instant_answer", side_effect=OSError):
            with self.assertRaisesRegex(web.WebError, "couldn't reach"):
                web.search("capital of france")


if __name__ == "__main__":
    unittest.main()
