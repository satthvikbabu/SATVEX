import logging
from datetime import datetime

from features.reminders import (complete_reminder, get_repeats, get_reminders, next_occurrence,
                                reschedule_reminder)

log = logging.getLogger("satvex.notifications")


def show_desktop_notification(title, message):
    """Windows toast via plyer. Returns False if unavailable (caller shows an in-app alert)."""
    try:
        from plyer import notification
        notification.notify(title=title, message=message[:250], app_name="SATVEX", timeout=10)
        return True
    except Exception as exc:
        log.warning("Desktop notification unavailable: %s", exc)
        return False


def due_reminders(now=None):
    """Return reminders that are due and mark them completed (so they alert only once)."""
    now = now or datetime.now()
    due = []
    repeats = get_repeats()
    for rid, title, when, done in get_reminders():
        if done:
            continue
        try:
            when_dt = datetime.strptime(when, "%Y-%m-%d %H:%M")
        except (ValueError, TypeError):
            continue
        if when_dt <= now:
            nxt = next_occurrence(when_dt, repeats.get(rid, ""), now)
            if nxt:  # repeating: move to the next time instead of completing
                reschedule_reminder(rid, nxt.strftime("%Y-%m-%d %H:%M"))
            else:
                complete_reminder(rid)
            due.append((rid, title, when))
    return due
