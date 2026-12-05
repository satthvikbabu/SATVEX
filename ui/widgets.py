"""Reusable Tk widgets: scrollable frames, buttons, inputs and Markdown message rendering."""
import re
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from ui.theme import (BG, CARD, BORDER, BLUE, WHITE, MUTED, ACCENT, CODE_BG, FONT, MONO)


def alive(widget):
    try:
        return widget is not None and bool(widget.winfo_exists())
    except tk.TclError:
        return False


class ScrollableFrame(tk.Frame):
    """A frame with a vertical scrollbar. Put content in ``.inner``.

    The app routes mouse-wheel events to the ScrollableFrame under the pointer, so every page
    (not just chat) scrolls.
    """

    def __init__(self, parent, bg=BG, **kwargs):
        super().__init__(parent, bg=bg, **kwargs)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0, yscrollincrement=20)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner)
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._window, width=e.width))
        for w in (self, self.canvas, self.inner):
            w._scrollable = self

    def _on_inner(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def can_scroll(self):
        first, last = self.canvas.yview()
        return first > 0 or last < 1

    def scroll(self, units):
        if self.can_scroll():
            self.canvas.yview_scroll(units, "units")

    def near_bottom(self):
        return self.canvas.yview()[1] >= 0.97

    def to_bottom(self):
        try:
            self.canvas.update_idletasks()
            self._on_inner()
            self.canvas.yview_moveto(1.0)
        except tk.TclError:
            pass

    def to_top(self):
        self.canvas.yview_moveto(0.0)


def find_scrollable(widget):
    while widget is not None:
        s = getattr(widget, "_scrollable", None)
        if s is not None:
            return s
        widget = getattr(widget, "master", None)
    return None


def button(parent, text, command, color=BLUE, small=False, fg="white"):
    font = (FONT, 8 if small else 9, "bold")
    b = tk.Button(parent, text=text, command=command, font=font, fg=fg, bg=color, activebackground=color,
                  activeforeground=fg, relief="flat", bd=0, padx=9 if small else 13, pady=4 if small else 7,
                  cursor="hand2")
    return b


def entry(parent, width=None, font_size=11):
    e = tk.Entry(parent, font=(FONT, font_size), bg=CARD, fg=WHITE, insertbackground=WHITE, relief="flat",
                 highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE)
    if width:
        e.configure(width=width)
    return e


def textbox(parent, height=8):
    return tk.Text(parent, height=height, font=(FONT, 10), wrap="word", bg=CARD, fg=WHITE, insertbackground=WHITE,
                   relief="flat", highlightthickness=1, highlightbackground=BORDER, highlightcolor=BLUE,
                   padx=8, pady=6, undo=True)


# --------------------------------------------------------------------------- Markdown
_INLINE = re.compile(r"(https?://[^\s<>()\[\]]+|\*\*[^*\n]+\*\*|__[^_\n]+__|`[^`\n]+`|"
                     r"(?<![*\w])\*[^*\s][^*\n]*?\*(?![*\w]))")


def _inline(text, base, out):
    pos = 0
    for m in _INLINE.finditer(text):
        if m.start() > pos:
            out.append((text[pos:m.start()], base))
        tok = m.group(0)
        if tok.startswith("http"):  # a web address: clickable
            url = tok.rstrip(".,;:!?'\"")
            out.append((url, base + ("link",)))
            if len(url) < len(tok):
                out.append((tok[len(url):], base))
        elif tok.startswith(("**", "__")):
            out.append((tok[2:-2], base + ("bold",)))
        elif tok.startswith("`"):
            out.append((tok[1:-1], base + ("code",)))
        else:
            out.append((tok[1:-1], base + ("italic",)))
        pos = m.end()
    if pos < len(text):
        out.append((text[pos:], base))


def parse_markdown(text):
    """Convert Markdown into [(text, tags)] segments for a Tk Text widget."""
    out = []
    in_code = False
    lines = (text or "").split("\n")
    for i, line in enumerate(lines):
        nl = "\n" if i < len(lines) - 1 else ""
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            out.append((line + nl, ("codeblock",)))
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            level = len(m.group(1))
            _inline(m.group(2), ("h1" if level == 1 else "h2" if level == 2 else "h3",), out)
            out.append((nl, ()))
            continue
        if re.match(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$", line):
            out.append(("─" * 28 + nl, ("muted",)))
            continue
        m = re.match(r"^(\s*)[-*+]\s+(.*)$", line)
        if m:
            indent = "    " * (len(m.group(1).expandtabs(4)) // 2)
            out.append((indent + "•  ", ("bullet",)))
            _inline(m.group(2), (), out)
            out.append((nl, ()))
            continue
        m = re.match(r"^(\s*)(\d+[.)])\s+(.*)$", line)
        if m:
            indent = "    " * (len(m.group(1).expandtabs(4)) // 2)
            out.append((indent + m.group(2) + " ", ("bullet",)))
            _inline(m.group(3), (), out)
            out.append((nl, ()))
            continue
        m = re.match(r"^>\s?(.*)$", line)
        if m:
            _inline(m.group(1), ("quote",), out)
            out.append((nl, ()))
            continue
        _inline(line, (), out)
        out.append((nl, ()))
    return [seg for seg in out if seg[0]]


def configure_markdown_tags(t):
    t.tag_configure("bold", font=(FONT, 10, "bold"))
    t.tag_configure("italic", font=(FONT, 10, "italic"))
    t.tag_configure("code", font=(MONO, 10), background=CODE_BG, foreground="#ffd58a")
    t.tag_configure("codeblock", font=(MONO, 10), background=CODE_BG, foreground="#e6edf3",
                    lmargin1=12, lmargin2=12, rmargin=12)
    t.tag_configure("h1", font=(FONT, 15, "bold"), spacing1=8, spacing3=4)
    t.tag_configure("h2", font=(FONT, 13, "bold"), spacing1=6, spacing3=3)
    t.tag_configure("h3", font=(FONT, 11, "bold"), spacing1=4, spacing3=2)
    t.tag_configure("bullet", foreground=ACCENT)
    t.tag_configure("muted", foreground=MUTED)
    t.tag_configure("quote", foreground=MUTED, lmargin1=14, lmargin2=14)
    t.tag_configure("link", foreground=ACCENT, underline=True)
    t.tag_bind("link", "<Enter>", lambda e: t.configure(cursor="hand2"))
    t.tag_bind("link", "<Leave>", lambda e: t.configure(cursor="xterm"))
    t.tag_bind("link", "<Button-1>", lambda e: _open_link(t, e))


def _open_link(t, event):
    """Open the web address under the mouse in the default browser."""
    import webbrowser
    index = t.index(f"@{event.x},{event.y}")
    rng = t.tag_prevrange("link", index + "+1c")
    if rng:
        url = t.get(*rng).strip()
        if url.startswith(("http://", "https://")):
            webbrowser.open(url)


def fit_height(t):
    """Resize a Text widget so all content is visible.

    Measured in pixels (not display lines) because headings, code blocks and paragraph spacing
    are taller than a normal line; Text 'height' is expressed in lines of the base font.
    """
    try:
        if not t.winfo_exists():
            return
        r = t.count("1.0", "end", "update", "ypixels")
        if isinstance(r, tuple):
            r = r[-1]
        pixels = int(r or 0)
        linespace = getattr(t, "_linespace", None)
        if not linespace:
            linespace = t._linespace = max(1, tkfont.Font(font=t.cget("font")).metrics("linespace"))
        lines = max(1, -(-pixels // linespace))
        if int(t.cget("height")) != lines:
            t.configure(height=lines)
        t.yview_moveto(0)
    except tk.TclError:
        pass


def _schedule_fit(t):
    if getattr(t, "_fit_pending", False):
        return
    t._fit_pending = True

    def run():
        t._fit_pending = False
        fit_height(t)
    t.after_idle(run)


def message_text(parent, bg, fg=WHITE, width=20):
    """Read-only, selectable, auto-height Text used for chat messages (copy with Ctrl+C)."""
    t = tk.Text(parent, bg=bg, fg=fg, font=(FONT, 10), wrap="word", relief="flat", bd=0, highlightthickness=0,
                padx=0, pady=0, height=1, width=width, cursor="xterm", insertwidth=0, spacing1=0, spacing3=0,
                selectbackground="#3b5998", inactiveselectbackground="#3b5998", exportselection=True,
                takefocus=0)
    configure_markdown_tags(t)
    t.bind("<Configure>", lambda e: _schedule_fit(t))
    t.configure(state="disabled")
    return t


def set_markdown(t, text):
    if not alive(t):
        return
    t.configure(state="normal")
    t.delete("1.0", "end")
    for segment, tags in parse_markdown(text):
        t.insert("end", segment, tags)
    t.configure(state="disabled")
    _schedule_fit(t)


def set_plain(t, text):
    if not alive(t):
        return
    t.configure(state="normal")
    t.delete("1.0", "end")
    t.insert("end", text)
    t.configure(state="disabled")
    _schedule_fit(t)


def append_plain(t, text):
    if not alive(t):
        return
    t.configure(state="normal")
    t.insert("end", text)
    t.configure(state="disabled")
    _schedule_fit(t)
