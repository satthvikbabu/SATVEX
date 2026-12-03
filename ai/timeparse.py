"""Small natural-language date/time parser for reminders and deadlines (no extra dependencies).

Understands e.g. "tomorrow at 5pm", "today 18:30", "in 20 minutes", "friday at 9",
"next monday morning", "2026-12-24 18:30", "at 7pm", "tonight".
"""
import re
from datetime import datetime, time, timedelta

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
PARTS_OF_DAY = {"morning": time(9, 0), "noon": time(12, 0), "midday": time(12, 0), "afternoon": time(15, 0),
                "evening": time(18, 0), "night": time(20, 0), "tonight": time(20, 0), "midnight": time(0, 0)}


def parse_clock(text):
    s = (text or "").strip().lower().replace(".", "")
    s = re.sub(r"^(?:at|by|around|@)\s+", "", s)
    s = re.sub(r"^(?:in the|this)\s+", "", s)
    s = re.sub(r"\s*o'?clock$", "", s)
    if not s:
        return None
    if s in PARTS_OF_DAY:
        return PARTS_OF_DAY[s]
    m = re.fullmatch(r"(\d{1,2})(?:[:h](\d{2}))?\s*(am|pm|a|p)?", s)
    if not m:
        return None
    hour, minute, ampm = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ampm:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ampm.startswith("p") else 0)
    if hour > 23 or minute > 59:
        return None
    return time(hour, minute)


def parse_when(text, now=None):
    """Return a datetime for a natural-language time expression, or None if not understood."""
    now = now or datetime.now()
    s = " ".join((text or "").lower().strip().rstrip(".!?").split())
    s = re.sub(r"^(?:on|at|by|for)\s+", "", s)
    if not s:
        return None

    m = re.fullmatch(r"(\d{4}-\d{1,2}-\d{1,2})(?:\s+(?:at\s+)?(.+))?", s)
    if m:
        try:
            day = datetime.strptime(m.group(1), "%Y-%m-%d").date()
        except ValueError:
            return None
        clock = parse_clock(m.group(2)) if m.group(2) else time(9, 0)
        return datetime.combine(day, clock) if clock else None

    m = re.fullmatch(r"in\s+(\d+|an?|one|half an?)\s*(minutes?|mins?|m|hours?|hrs?|h|days?|weeks?)", s)
    if m:
        qty = m.group(1)
        amount = 0.5 if qty.startswith("half") else (1 if qty in ("a", "an", "one") else int(qty))
        unit = m.group(2)
        if unit.startswith("m"):
            delta = timedelta(minutes=amount)
        elif unit.startswith("h"):
            delta = timedelta(hours=amount)
        elif unit.startswith("w"):
            delta = timedelta(weeks=amount)
        else:
            delta = timedelta(days=amount)
        return (now + delta).replace(second=0, microsecond=0)

    # "5pm tomorrow" -> "tomorrow 5pm"
    m = re.fullmatch(r"(.+?)\s+(today|tonight|tomorrow|day after tomorrow|(?:next\s+|this\s+)?(?:%s))" % "|".join(WEEKDAYS), s)
    if m and parse_clock(m.group(1)):
        s = f"{m.group(2)} {m.group(1)}"

    day, rest, default_clock = None, s, time(9, 0)
    m = re.match(r"(day after tomorrow|today|tonight|tomorrow)\b\s*(.*)$", s)
    if m:
        word, rest = m.group(1), m.group(2)
        offset = {"today": 0, "tonight": 0, "tomorrow": 1, "day after tomorrow": 2}[word]
        day = now.date() + timedelta(days=offset)
        if word == "tonight":
            default_clock = time(20, 0)
    else:
        m = re.match(r"(next\s+|this\s+)?(%s)\b\s*(.*)$" % "|".join(WEEKDAYS), s)
        if m:
            # "friday", "this friday" and "next friday" all mean the coming friday (never today).
            target = WEEKDAYS.index(m.group(2))
            ahead = (target - now.weekday()) % 7 or 7
            day = now.date() + timedelta(days=ahead)
            rest = m.group(3)
        else:
            m = re.match(r"next week\b\s*(.*)$", s)
            if m:
                day = now.date() + timedelta(days=7)
                rest = m.group(1)

    rest = rest.strip()
    clock = parse_clock(rest) if rest else None
    if rest and clock is None:
        return None
    if day is None:
        if clock is None:
            return None
        result = datetime.combine(now.date(), clock)
        return result if result > now else result + timedelta(days=1)
    return datetime.combine(day, clock or default_clock)


def parse_date(text, now=None):
    """Date-only variant for task deadlines. Returns a date or None."""
    dt = parse_when(text, now)
    return dt.date() if dt else None


def split_title_and_time(text, now=None):
    """Split "call mom tomorrow at 5pm" into ("call mom", datetime). Returns (text, None) if no time found."""
    text = (text or "").strip().rstrip(".!")
    for m in re.finditer(r"\b(?:at|on|in|by|tomorrow|today|tonight|next|this|day after|\d{4}-\d{1,2}-\d{1,2}|%s)\b"
                         % "|".join(WEEKDAYS), text, re.I):
        candidate = text[m.start():]
        when = parse_when(candidate, now)
        title = text[:m.start()].strip(" ,-")
        if when and title:
            return title, when
    # leading form: "tomorrow at 9 to submit the report"
    m = re.match(r"^(.+?)\s+(?:to|about)\s+(.+)$", text, re.I)
    if m:
        when = parse_when(m.group(1), now)
        if when:
            return m.group(2).strip(), when
    return text, None


