"""AI tool pages: study, coding, data analyst, file assistant, web search and quick controls."""
import subprocess
import sys
import tkinter as tk
import webbrowser
from urllib.parse import quote_plus

from tkinter import messagebox

from ui.theme import BG, CARD, FONT, MUTED, SLATE, WHITE
from ui.widgets import button, entry

STUDY_PROMPT = ("Act as my study assistant. Explain the topic step by step with a simple example, then give me "
                "a short study plan and 5 practice questions (answers at the end).\n\nMy topic is: ")
CODING_PROMPT = ("Act as my programming mentor. Explain clearly, write beginner-friendly code with comments, "
                 "and help me debug errors.\n\nMy programming question: ")


class ToolsMixin:
    def _tool_intro(self, title, subtitle, bullets):
        self.clear(page=title.lower())
        self.heading(title, subtitle)
        card = tk.Frame(self.body, bg=CARD)
        card.pack(fill="x", padx=36, pady=6)
        for b in bullets:
            tk.Label(card, text="•  " + b, fg=WHITE, bg=CARD, font=(FONT, 10), anchor="w", justify="left",
                     wraplength=720).pack(anchor="w", padx=16, pady=3)
        tk.Frame(card, bg=CARD, height=8).pack()
        row = tk.Frame(self.body, bg=BG)
        row.pack(anchor="w", padx=36, pady=12)
        return row

    def show_study_assistant(self):
        self.new_chat()
        self._insert_prompt(STUDY_PROMPT)
        self.set_chat_status("Study assistant: type your topic after the prompt and press Enter. "
                             "Use + File to study from your own notes or a PDF.")

    def show_coding_assistant(self):
        self.new_chat()
        self._insert_prompt(CODING_PROMPT)
        self.set_chat_status("Coding assistant: paste your code or error message (Shift+Enter for new lines). "
                             "Use + File to attach a .py file.")

    def show_voice_assistant(self):
        self.show_ai(status="Voice assistant: click Mic (or press Ctrl+M) and speak. Turn on 'Voice: On' to hear replies. "
                            "Choose your microphone and offline/online recognition in Settings.")

    def show_data_analyst(self):
        row = self._tool_intro("Data Analyst", "Analyse CSV and Excel files with your local AI.", [
            "SATVEX scans the whole file itself and computes exact statistics per column (row count, min, max, "
            "mean, sum, distinct values), then shares those plus the first 40 rows with the model.",
            "So answers about totals and averages use real numbers, not guesses from a preview.",
            "Everything is processed locally by Ollama - the file never leaves this computer."])
        button(row, "Choose CSV / Excel file", lambda: self.attach_file(
            prompt="Summarise this dataset: what it contains, notable patterns, and 3 questions worth investigating.")).pack(side="left")

    def show_file_assistant(self):
        row = self._tool_intro("File Assistant", "Attach a document and chat about it.", [
            "Supported: PDF, Word (.docx), TXT, Markdown, CSV, Excel, Python, JSON and log files.",
            "The file is attached to a conversation - ask follow-up questions as long as you like.",
            "Scanned PDFs (images only) can't be read because OCR is not included."])
        button(row, "Choose a document", lambda: self.attach_file(
            prompt="Summarise this document and list the key points.")).pack(side="left")

    def show_web_search(self):
        self.clear(page="web")
        self.heading("Search the web", "Opens results in your default browser (needs internet).")
        row = tk.Frame(self.body, bg=BG)
        row.pack(fill="x", padx=36, pady=10)
        e = entry(row, font_size=12)
        e.pack(side="left", ipady=8, fill="x", expand=True)

        def search(_event=None):
            q = e.get().strip()
            if q:
                webbrowser.open("https://www.google.com/search?q=" + quote_plus(q))
        button(row, "Search web", search).pack(side="left", padx=8)
        e.bind("<Return>", search)
        e.focus_set()
        tk.Label(self.body, text="SATVEX doesn't read web pages automatically. Copy text you find into chat "
                                 "(or save the page as PDF and attach it) to have it summarised.",
                 fg=MUTED, bg=BG, wraplength=740, justify="left").pack(anchor="w", padx=38, pady=12)

    def show_system_control(self):
        self.clear(page="controls")
        self.heading("Quick Controls", "Open common tools and websites. Only these predefined actions are available.")
        box = tk.Frame(self.body, bg=CARD)
        box.pack(fill="x", padx=36, pady=10)
        tk.Label(box, text="Desktop applications", font=(FONT, 13, "bold"), fg=WHITE, bg=CARD).pack(anchor="w", padx=16, pady=(14, 8))
        row = tk.Frame(box, bg=CARD)
        row.pack(anchor="w", padx=16, pady=(0, 14))

        def open_app(name):
            commands = {
                "win32": {"Calculator": ["calc.exe"], "Notepad": ["notepad.exe"], "Paint": ["mspaint.exe"],
                          "File Explorer": ["explorer.exe"]},
                "darwin": {"Calculator": ["open", "-a", "Calculator"], "Notepad": ["open", "-a", "TextEdit"],
                           "Paint": ["open", "-a", "Preview"], "File Explorer": ["open", "."]},
            }.get(sys.platform, {"Calculator": ["gnome-calculator"], "Notepad": ["gedit"], "Paint": ["pinta"],
                                 "File Explorer": ["xdg-open", "."]})
            try:
                subprocess.Popen(commands[name])
            except Exception as exc:
                messagebox.showerror("Quick Controls", f"Could not open {name}. It may not be installed.\n\n{exc}", parent=self.root)
        for name in ("Calculator", "Notepad", "Paint", "File Explorer"):
            button(row, f"Open {name}", lambda n=name: open_app(n)).pack(side="left", padx=(0, 8))
        tk.Label(box, text="Websites", font=(FONT, 13, "bold"), fg=WHITE, bg=CARD).pack(anchor="w", padx=16, pady=(4, 8))
        row2 = tk.Frame(box, bg=CARD)
        row2.pack(anchor="w", padx=16, pady=(0, 14))
        for label, url in (("Google", "https://www.google.com"), ("YouTube", "https://www.youtube.com"),
                           ("GitHub", "https://github.com"), ("Wikipedia", "https://www.wikipedia.org")):
            button(row2, f"Open {label}", lambda u=url: webbrowser.open(u), SLATE).pack(side="left", padx=(0, 8))
        tk.Label(box, text="Safety: SATVEX only opens the applications and websites shown here. It never runs "
                           "arbitrary commands.", fg=MUTED, bg=CARD, wraplength=720, justify="left").pack(anchor="w", padx=16, pady=(0, 16))


