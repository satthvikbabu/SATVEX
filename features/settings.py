"""Persistent user settings (stored in the SQLite settings table)."""
from database import get_connection

DEFAULTS = {
    "model": "qwen3:4b-instruct",
    "num_ctx": "8192",          # Ollama's default (2k-4k) silently truncates long prompts
    "temperature": "0.6",
    "speak_replies": "0",
    "voice_rate": "175",
    "mic_device": "",           # "" = system default microphone
    "stt_engine": "auto",       # auto | whisper | google
    "whisper_model": "base",    # tiny | base | small
    "voice_autosend": "1",
    "auto_backup": "1",
    "img_style": "None",
    "img_size": "Square 512",
    "img_quality": "Balanced (2 steps)",
    "img_last_prompt": "",
}


def get_setting(key, default=None):
    """Saved value, else the built-in default from DEFAULTS, else ``default``."""
    with get_connection() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    if r is not None and r["value"] is not None:
        return r["value"]
    return DEFAULTS.get(key, default)


def get_int(key, default=0):
    try:
        return int(float(get_setting(key)))
    except (TypeError, ValueError):
        return default


def get_float(key, default=0.0):
    try:
        return float(get_setting(key))
    except (TypeError, ValueError):
        return default


def set_setting(key, value):
    with get_connection() as c:
        c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, "" if value is None else str(value)))
