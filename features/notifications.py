import logging
from datetime import datetime

from features.reminders import get_reminders, complete_reminder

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
    for rid, title, when, done in get_reminders():
        if done:
            continue
        try:
            when_dt = datetime.strptime(when, "%Y-%m-%d %H:%M")
        except (ValueError, TypeError):
            continue
        if when_dt <= now:
            complete_reminder(rid)
            due.append((rid, title, when))
    return due
