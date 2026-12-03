from tkinter import ttk

BG = "#0f1117"
SIDE = "#151922"
CARD = "#181d27"
CARD_ALT = "#1c2230"
BORDER = "#2a3242"
BLUE = "#315efb"
MUTED = "#9aa3b2"
DIM = "#707b8c"
WHITE = "#f4f6fb"
TEXT = "#d7dbe3"
GREEN = "#238636"
RED = "#b42318"
AMBER = "#b7791f"
GREY = "#303746"
SLATE = "#586174"
ACCENT = "#83a5ff"
DONE = "#7dff9b"
OK = "#4ade80"
WARN = "#f0b429"
ERR = "#f87171"
USER_BUBBLE = "#243b61"
USER_BORDER = "#34445d"
CODE_BG = "#0b0e14"
HOVER = "#242a36"

FONT = "Segoe UI"
MONO = "Consolas"


def apply_ttk_style(root):
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        return
    for orient in ("Vertical", "Horizontal"):
        style.configure(f"{orient}.TScrollbar", background=GREY, troughcolor=BG, bordercolor=BG,
                        arrowcolor=MUTED, lightcolor=GREY, darkcolor=GREY, gripcount=0)
        style.map(f"{orient}.TScrollbar", background=[("active", SLATE)])
    style.configure("TCombobox", fieldbackground=CARD, background=GREY, foreground=WHITE, arrowcolor=WHITE,
                    bordercolor=BORDER, lightcolor=CARD, darkcolor=CARD, insertcolor=WHITE)
    style.map("TCombobox", fieldbackground=[("readonly", CARD)], foreground=[("readonly", WHITE)],
              selectbackground=[("readonly", CARD)], selectforeground=[("readonly", WHITE)])
    style.configure("TCheckbutton", background=CARD, foreground=WHITE)
    style.map("TCheckbutton", background=[("active", CARD)])
    style.configure("Horizontal.TProgressbar", background=BLUE, troughcolor=CARD_ALT, bordercolor=CARD,
                    lightcolor=BLUE, darkcolor=BLUE)
    root.option_add("*TCombobox*Listbox.background", CARD)
    root.option_add("*TCombobox*Listbox.foreground", WHITE)
    root.option_add("*TCombobox*Listbox.selectBackground", BLUE)
    root.option_add("*TCombobox*Listbox.font", (FONT, 10))
