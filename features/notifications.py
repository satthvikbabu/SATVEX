from datetime import datetime
from features.reminders import get_reminders, complete_reminder

def show_notification(title, message):
    try:
        from plyer import notification
        notification.notify(title=title, message=message, app_name="SATVEX", timeout=10)
    except Exception as exc:
        print("Desktop notification unavailable:", exc)
        try:
            import tkinter as tk
            from tkinter import messagebox
            root=tk.Tk(); root.withdraw()
            messagebox.showinfo(title, message)
            root.destroy()
        except Exception:
            print(title + ": " + message)

def check_reminders():
    now=datetime.now()
    for item in get_reminders():
        rid,title,when,done=item
        if done: continue
        try:
            due=datetime.strptime(when,"%Y-%m-%d %H:%M")
        except (ValueError,TypeError):
            continue
        if due <= now:
            # Mark first to avoid repeated alerts if notification raises an error.
            complete_reminder(rid)
            show_notification("SATVEX Reminder", f"It's time for: {title}")
