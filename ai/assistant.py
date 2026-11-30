"""Local SATVEX assistant: fast command routing and streamed Ollama chat."""
import json
import re
from datetime import datetime

CHAT_SYSTEM = (
    "You are SATVEX, a capable local personal productivity partner. "
    "Your job is to help the user think clearly, plan realistically, learn, and get work done. "
    "Be warm, direct, practical, and concise by default; expand when asked. "
    "Use the user's saved workspace context only when relevant. Never claim you created, changed, "
    "sent, or scheduled something unless the application confirms that action. "
    "If you are unsure, say so and suggest the next useful step. "
    "For programming help, explain in beginner-friendly steps when appropriate. "
    "Avoid generic motivational filler and do not invent personal facts."
)

COMMAND_SYSTEM = """You classify productivity commands. Return ONLY valid JSON.
Actions: ADD_TASK {action,title,description,priority}; GET_TASKS {action}; COMPLETE_TASK {action,title}; DELETE_TASK {action,title};
ADD_NOTE {action,title,content}; GET_NOTES {action}; FIND_NOTE {action,title}; DELETE_NOTE {action,title};
ADD_REMINDER {action,title,reminder_time}; GET_REMINDERS {action}; COMPLETE_REMINDER {action,title}; DELETE_REMINDER {action,title}; CHAT {action}.
Reminder time must be YYYY-MM-DD HH:MM. If a clear date and time are missing, return CHAT.
"""


def _client():
    import ollama
    return ollama


def _fast_command(message):
    """Handle common commands locally so normal requests do not need a classifier call."""
    text = message.strip()
    low = text.lower()
    patterns = [
        (r"^(?:show|list|view|get)\s+(?:my\s+)?tasks?\??$", {"action": "GET_TASKS"}),
        (r"^(?:show|list|view|get)\s+(?:my\s+)?notes?\??$", {"action": "GET_NOTES"}),
        (r"^(?:show|list|view|get)\s+(?:my\s+)?reminders?\??$", {"action": "GET_REMINDERS"}),
    ]
    for pattern, result in patterns:
        if re.match(pattern, low):
            return result

    m = re.match(r"^(?:add|create|make)\s+(?:a\s+)?task\s+(?:called|named|:)?\s*(.+)$", text, re.I)
    if m:
        title = m.group(1).strip().strip('"\'')
        return {"action": "ADD_TASK", "title": title, "description": "", "priority": "Medium"}
    m = re.match(r"^(?:add|create|save)\s+(?:a\s+)?note\s+(?:called|named|titled)\s+(.+?)\s*:\s*(.+)$", text, re.I | re.S)
    if m:
        return {"action": "ADD_NOTE", "title": m.group(1).strip(), "content": m.group(2).strip()}
    m = re.match(r"^(?:complete|finish|mark complete)\s+(?:the\s+)?task\s+(.+)$", text, re.I)
    if m:
        return {"action": "COMPLETE_TASK", "title": m.group(1).strip()}
    m = re.match(r"^(?:delete|remove)\s+(?:the\s+)?task\s+(.+)$", text, re.I)
    if m:
        return {"action": "DELETE_TASK", "title": m.group(1).strip()}
    return None


def understand_command(message):
    """Fast local parsing first; use one small model call only for likely commands."""
    quick = _fast_command(message)
    if quick:
        return quick
    low = message.lower()
    command_words = ("task", "note", "reminder", "complete", "delete", "remove", "save", "add", "create", "finish")
    if not any(word in low for word in command_words):
        return {"action": "CHAT"}
    try:
        response = _client().chat(
            model="llama3.2",
            messages=[{"role": "system", "content": COMMAND_SYSTEM}, {"role": "user", "content": message}],
            format="json", options={"temperature": 0}
        )
        raw = response["message"]["content"].strip()
        parsed = json.loads(raw)
        if isinstance(parsed, dict) and parsed.get("action"):
            return parsed
    except Exception:
        pass
    return {"action": "CHAT"}


def stream_ai(message, history=None, context=None):
    """Yield generated text chunks from Ollama; history is a list of chat messages."""
    messages = [{"role": "system", "content": CHAT_SYSTEM}]
    if context:
        messages.append({"role": "system", "content": "Relevant information from the user's SATVEX workspace. Use it only when helpful; do not invent details:\n" + context})
    if history:
        messages.extend(history[-12:])
    messages.append({"role": "user", "content": message})
    response = _client().chat(
        model="llama3.2", messages=messages, stream=True,
        options={"temperature": 0.6}
    )
    for part in response:
        chunk = part.get("message", {}).get("content", "")
        if chunk:
            yield chunk


def ask_ai(message):
    """Compatibility helper for any other modules using the old function."""
    try:
        return "".join(stream_ai(message))
    except Exception as exc:
        return "I couldn't connect to the local AI model. Make sure Ollama is running and Llama 3.2 is installed. Details: " + str(exc)
