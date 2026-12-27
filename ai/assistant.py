"""SATVEX AI layer: command understanding and streamed Ollama chat."""
import json
import logging
import re
from datetime import datetime

from ai.timeparse import parse_date, split_title_and_time, parse_when
from features.settings import get_setting, get_int, get_float

log = logging.getLogger("satvex.ai")

CHAT_SYSTEM = (
    "You are SATVEX, a capable local personal productivity partner running on the user's own computer. "
    "Help the user think clearly, plan realistically, learn, and get work done. "
    "Be warm, direct, practical, and concise by default; expand when asked. "
    "Format answers with Markdown (short paragraphs, bullet lists, **bold** for key points, fenced code blocks for code). "
    "Use the user's saved workspace context only when relevant. Never claim you created, changed, sent, or "
    "scheduled something: the SATVEX app performs those actions itself and confirms them. "
    "If you are unsure, say so and suggest the next useful step. "
    "For programming help, explain in beginner-friendly steps when appropriate. "
    "Avoid generic motivational filler and do not invent personal facts. "
    "You cannot store memories yourself: you only know the facts listed under 'Things the user asked you to "
    "remember'. If asked to remember something, explain that SATVEX saves it when the user writes "
    "'remember that ...' or 'my name is ...'. Never pretend to remember anything else."
)

COMMAND_SYSTEM = """You classify productivity commands for the SATVEX app. Return ONLY valid JSON.
Current local date and time: {now} ({weekday}).
Actions:
ADD_TASK {{action,title,description,priority,deadline}} (priority Low|Medium|High, deadline YYYY-MM-DD or "")
GET_TASKS {{action}}; COMPLETE_TASK {{action,title}}; DELETE_TASK {{action,title}}
ADD_NOTE {{action,title,content}}; GET_NOTES {{action}}; FIND_NOTE {{action,title}}; DELETE_NOTE {{action,title}}
ADD_REMINDER {{action,title,reminder_time}} (reminder_time YYYY-MM-DD HH:MM, resolved from the current date)
GET_REMINDERS {{action}}; COMPLETE_REMINDER {{action,title}}; DELETE_REMINDER {{action,title}}
CHAT {{action}}
Rules: if the message is a question or a request for an explanation/help, return CHAT.
Only use a DELETE/COMPLETE action when the user clearly names the item. If unsure, return CHAT."""

ACTIONS = {"ADD_TASK", "GET_TASKS", "COMPLETE_TASK", "DELETE_TASK", "ADD_NOTE", "GET_NOTES", "FIND_NOTE",
           "DELETE_NOTE", "ADD_REMINDER", "GET_REMINDERS", "COMPLETE_REMINDER", "DELETE_REMINDER",
           "REMEMBER", "GET_MEMORIES", "IMAGE", "CHAT", "NAME_QUERY", "AGENT", "DOCS", "BRIEFING",
           "WEB", "LINK", "ERROR", "WEATHER"}
NEEDS_TITLE = {"ADD_TASK", "COMPLETE_TASK", "DELETE_TASK", "FIND_NOTE", "DELETE_NOTE",
               "COMPLETE_REMINDER", "DELETE_REMINDER"}

_QUESTION_START = re.compile(r"^(?:how|what|why|when|where|which|who|can you explain|explain|is|are|does|do|should|could|would)\b")
_COMMAND_START = re.compile(r"^(?:please\s+|pls\s+|can you\s+|could you\s+|kindly\s+)?"
                            r"(?:add|create|make|new|save|delete|remove|erase|complete|finish|mark|tick|check off|"
                            r"remind|set|schedule|show|list|view|get|find|open|search|put)\b")
_COMMAND_NOUN = re.compile(r"\b(?:task|tasks|todo|to-do|note|notes|reminder|reminders|remind)\b")


# --------------------------------------------------------------------------- Ollama helpers
def _client():
    import ollama
    return ollama


def ollama_running(timeout=2):
    import httpx
    try:
        return httpx.get("http://127.0.0.1:11434/api/version", timeout=timeout).status_code == 200
    except Exception:
        return False


def ensure_ollama(wait=25):
    """Start Ollama (the program that runs the Qwen models) if it isn't running. Returns True when it is up."""
    if ollama_running():
        return True
    import os
    import shutil
    import subprocess
    import time
    local = os.environ.get("LOCALAPPDATA", "")
    app = os.path.join(local, "Programs", "Ollama", "ollama app.exe")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    try:
        if os.path.exists(app):
            subprocess.Popen([app], creationflags=flags, close_fds=True)
        else:
            exe = shutil.which("ollama") or os.path.join(local, "Programs", "Ollama", "ollama.exe")
            if not os.path.exists(exe):
                return False
            subprocess.Popen([exe, "serve"], creationflags=flags, close_fds=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    end = time.time() + wait
    while time.time() < end:
        time.sleep(1)
        if ollama_running():
            return True
    return False


def model_name(mode="fast"):
    """The chat model for a mode: "fast" (the default model) or "smart" (bigger and slower)."""
    if mode == "smart":
        return (get_setting("smart_model") or "qwen3:8b").strip()
    return (get_setting("model") or "qwen3:4b-instruct").strip()


def is_model_installed(model):
    try:
        return _model_installed(model, list_models())
    except Exception:
        return False


def _options(temperature=None):
    return {"temperature": get_float("temperature", 0.6) if temperature is None else temperature,
            "num_ctx": max(2048, get_int("num_ctx", 8192))}


def list_models():
    """Installed Ollama model names. Works with both old (dict) and new (object) ollama clients."""
    resp = _client().list()
    models = getattr(resp, "models", None)
    if models is None and isinstance(resp, dict):
        models = resp.get("models", [])
    names = []
    for m in models or []:
        name = getattr(m, "model", None) or getattr(m, "name", None)
        if name is None and isinstance(m, dict):
            name = m.get("model") or m.get("name")
        if name:
            names.append(name)
    return sorted(names)


def _model_installed(model, names):
    for n in names:
        if n == model or n == f"{model}:latest" or (":" not in model and n.split(":")[0] == model):
            return True
    return False


def check_ollama():
    """Return (ok, message) describing whether the local AI is ready."""
    model = model_name()
    try:
        names = list_models()
    except ImportError:
        return False, "Python package 'ollama' missing - run SATVEX_Setup.bat"
    except Exception:
        return False, "Ollama is not running - start the Ollama app"
    if not _model_installed(model, names):
        return False, f"Model '{model}' not installed - run: ollama pull {model}"
    return True, f"{model} ready (local)"


# --------------------------------------------------------------------------- command understanding
def looks_like_command(message):
    low = " ".join(message.lower().strip().split())
    if not low or len(low) > 220 or "\n" in message.strip():
        return False
    if _QUESTION_START.match(low):
        return False
    return bool(_COMMAND_START.match(low) and _COMMAND_NOUN.search(low))


def _priority_and_deadline(title, now):
    priority = "Medium"
    if re.search(r"\b(?:high[- ]priority|urgent|important|asap)\b", title, re.I):
        priority = "High"
    elif re.search(r"\blow[- ]priority\b", title, re.I):
        priority = "Low"
    title = re.sub(r"[,(]?\s*\b(?:with\s+)?(?:high|medium|low)[- ]priority\b\)?|\b(?:urgent|asap)\b", "", title, flags=re.I)
    deadline = ""
    m = re.search(r"\s+(?:by|due(?:\s+on)?|before|deadline)\s+(.+)$", title, re.I)
    if m:
        d = parse_date(m.group(1), now)
        if d:
            deadline = d.isoformat()
            title = title[:m.start()]
    return " ".join(title.split()).strip(" ,.-:"), priority, deadline


def fast_command(message, now=None):
    """Recognise common commands locally (instant, no model call). Returns a dict or None."""
    now = now or datetime.now()
    text = " ".join(message.strip().split())
    low = text.lower().rstrip("?.! ")

    # natural memory: "my name is ...", "call me ...", "i study ...", "can you remember my name?"
    m = re.match(r"^(?:(?:hi|hello|hey)[,!]?\s+)?(?:my name is|my name's|call me|i am called|i'm called)\s+"
                 r"([A-Za-z][A-Za-z.'-]*(?:\s+[A-Za-z][A-Za-z.'-]*){0,3}?)(?:\s+and\b.*|\s*[,.!].*)?$", text, re.I)
    if m and not text.endswith("?"):
        name = " ".join(w[:1].upper() + w[1:] for w in m.group(1).split()).rstrip(".'-")
        return {"action": "REMEMBER", "content": f"The user's name is {name}.",
                "reply": f"Nice to meet you, **{name}**! I'll remember your name in future SATVEX sessions."}
    if re.fullmatch(r"(?:(?:can|could|will|do|did) you (?:remember|know|recall) my name|what(?:'s| is) my name|"
                    r"who am i|do you know who i am)", low):
        return {"action": "NAME_QUERY"}
    if (re.match(r"^(?:i study|i'm studying|i am studying|i live in|i work (?:as|at)|i prefer|my (?:birthday|college|"
                 r"university|school|job|goal|major|branch|favou?rite \w+) is)\b.+", text, re.I)
            and not text.endswith("?") and len(text) <= 160):
        return {"action": "REMEMBER", "content": text.rstrip(".!"),
                "reply": "Got it - I'll remember that. You can review it under **AI Memory**."}

    # internet: error search, links / YouTube, web lookups, news, weather
    m = re.match(r"^\s*(?:/error|search (?:this|the|my) error|fix this error|google this error)\s*:?\s*(.+)$",
                 message, re.I | re.S)
    if m and m.group(1).strip():
        return {"action": "ERROR", "prompt": m.group(1).strip()}
    url = re.search(r"https?://[^\s<>\"')\]]+", text)
    if url and len(text) <= 600 and not re.match(r"^(?:please\s+)?(?:add|create|make|new|save|remind|set|note|task|"
                                                  r"to-?do|remember|delete|remove)\b", text, re.I):
        rest = (text[:url.start()] + " " + text[url.end():]).strip(" :-")
        return {"action": "LINK", "prompt": url.group(0).rstrip(".,;!?"), "content": rest}
    m = re.match(r"^(?:/web|/search|search (?:the )?(?:web|internet|online)(?: for| about)?|search online(?: for)?|"
                 r"look up|lookup|look online for|google)\s*:?\s+(.+)$", text, re.I)
    if m:
        return {"action": "WEB", "prompt": m.group(1).strip()}
    m = re.match(r"^(?:/news|(?:what(?:'s| is) the |show me the |any )?(?:latest )?news(?: on| about| for)?)\s*:?\s*(.+)$",
                 text, re.I)
    if m and m.group(1).strip() and not re.match(r"^(?:paper|letter|reporter)", m.group(1), re.I):
        return {"action": "WEB", "prompt": "latest news " + m.group(1).strip(), "content": "news"}
    m = re.fullmatch(r"(?:what(?:'s| is) the |how(?:'s| is) the |show (?:me )?the |check the )?weather(?: like)?"
                     r"(?:\s+(?:in|at|for)\s+([a-z][a-z .'-]{1,40}?))?(?:\s+(?:today|now|right now|tomorrow))?|"
                     r"will it rain(?: today| tomorrow)?(?:\s+in\s+([a-z][a-z .'-]{1,40}?))?(?: today| tomorrow)?|/weather(?:\s+(.+))?",
                     low)
    if m:
        city = next((g for g in m.groups() if g), "")
        return {"action": "WEATHER", "prompt": city.strip()}

    # agent mode, document questions and the daily briefing
    m = re.match(r"^(?:/plan|/agent|agent\s*:|plan and schedule|schedule my)\s*(.+)$", text, re.I)
    if m and m.group(1).strip():
        return {"action": "AGENT", "prompt": m.group(1).strip()}
    m = re.match(r"^(?:/docs?|search my (?:documents|docs|files|notes) (?:for|about)|according to my "
                 r"(?:documents|docs|files|notes),?)\s*(.+)$", text, re.I)
    if m and m.group(1).strip():
        return {"action": "DOCS", "prompt": m.group(1).strip()}
    if re.fullmatch(r"(?:/briefing|(?:give me |show )?(?:my )?(?:daily |morning )?briefing|good morning(?: satvex)?)", low):
        return {"action": "BRIEFING"}

    m = re.match(r"^(?:please\s+)?remember(?:\s+that|\s*:)?\s+(?!when\b|what\b|how\b|why\b|who\b|where\b|if\b|the time\b)(.+)$",
                 text, re.I)
    if m and not text.endswith("?"):
        return {"action": "REMEMBER", "content": m.group(1).strip()}
    if re.fullmatch(r"(?:what do you remember(?: about me)?|show (?:me )?(?:my |your )?memor(?:y|ies)|list (?:my )?memor(?:y|ies))", low):
        return {"action": "GET_MEMORIES"}

    m = (re.match(r"^/(?:image|img|draw)\s+(.+)$", text, re.I)
         or re.match(r"^(?:please\s+|can you\s+|could you\s+)?(?:draw|paint|sketch|illustrate)\s+(?:me\s+)?(.+)$", text, re.I)
         or re.match(r"^(?:please\s+|can you\s+|could you\s+)?(?:generate|create|make|render|design|show me)\s+(?:me\s+)?"
                     r"(?:an?\s+)?(?:image|picture|photo|illustration|drawing|painting|wallpaper|logo|icon|poster)"
                     r"\s*(?:of|showing|with|for|:|-)?\s+(.+)$", text, re.I))
    if m:
        prompt = m.group(1).strip().rstrip("?.!").strip("\"'")
        prompt = re.sub(r"^(?:an?\s+)?(?:image|picture|photo|drawing|painting|illustration)\s+(?:of|showing)\s+", "",
                        prompt, flags=re.I)
        if prompt:
            return {"action": "IMAGE", "prompt": prompt}

    for noun, action in (("tasks?|to-?dos?", "GET_TASKS"), ("notes?", "GET_NOTES"), ("reminders?", "GET_REMINDERS")):
        if re.fullmatch(rf"(?:please\s+)?(?:show|list|view|get|display|what are)\s+(?:me\s+)?(?:all\s+)?(?:my\s+)?(?:pending\s+|open\s+)?(?:{noun})", low):
            return {"action": action}

    m = re.match(r"^(?:please\s+)?(?:add|create|make|new)\s+(?:a\s+)?(?:new\s+)?(?:task|to-?do)\s*(?:called|named|titled|:|-|to)?\s+(.+)$", text, re.I) \
        or re.match(r"^(?:task|to-?do)\s*:\s*(.+)$", text, re.I)
    if m:
        title, priority, deadline = _priority_and_deadline(m.group(1).strip().strip("\"'"), now)
        if title:
            return {"action": "ADD_TASK", "title": title, "description": "", "priority": priority, "deadline": deadline}

    m = re.match(r"^(?:add|create|save|make|new)\s+(?:a\s+)?note\s+(?:called|named|titled)\s+(.+?)\s*:\s*(.+)$", text, re.I)
    if m:
        return {"action": "ADD_NOTE", "title": m.group(1).strip(), "content": m.group(2).strip()}
    m = re.match(r"^(?:(?:add|create|save|make|new)\s+(?:a\s+)?note|note)\s*:\s*(.+)$", text, re.I)
    if m:
        content = m.group(1).strip()
        return {"action": "ADD_NOTE", "title": content[:40], "content": content}

    m = re.match(r"^(?:complete|finish|mark|tick off|check off)\s+(?:the\s+)?task\s+(.+?)(?:\s+as\s+(?:done|complete|completed|finished))?$", text, re.I) \
        or re.match(r"^mark\s+(.+?)\s+as\s+(?:done|complete|completed|finished)$", text, re.I) \
        or re.match(r"^i (?:have\s+)?(?:finished|completed|done)\s+(?:the\s+)?task\s+(.+)$", text, re.I)
    if m:
        return {"action": "COMPLETE_TASK", "title": re.sub(r"^(?:the\s+)?task\s+", "", m.group(1).strip(), flags=re.I).strip("\"'")}

    m = re.match(r"^(?:please\s+)?(?:delete|remove|erase)\s+(?:the\s+)?(task|note|reminder)\s+(?:called|named|titled|about)?\s*(.+)$", text, re.I)
    if m:
        return {"action": f"DELETE_{m.group(1).upper()}", "title": m.group(2).strip().strip("\"'")}

    m = re.match(r"^(?:please\s+)?(?:remind me|set (?:a\s+)?reminder|add (?:a\s+)?reminder|create (?:a\s+)?reminder)\s*(?:to|about|for|:)?\s+(.+)$",
                 text, re.I)
    if m:
        title, when = split_title_and_time(m.group(1), now)
        return {"action": "ADD_REMINDER", "title": title,
                "reminder_time": when.strftime("%Y-%m-%d %H:%M") if when else ""}
    return None


def normalize_command(cmd, now=None):
    """Validate a command dict from the classifier; anything doubtful becomes CHAT."""
    if not isinstance(cmd, dict):
        return {"action": "CHAT"}
    action = str(cmd.get("action", "CHAT")).strip().upper()
    if action not in ACTIONS:
        return {"action": "CHAT"}
    clean = {"action": action}
    for key in ("title", "description", "priority", "deadline", "content", "reminder_time", "prompt", "reply"):
        value = cmd.get(key)
        if value is not None:
            clean[key] = str(value).strip()
    if action in NEEDS_TITLE and not clean.get("title"):
        return {"action": "CHAT"}
    if action in ("IMAGE", "AGENT", "DOCS", "WEB", "LINK", "ERROR") and not clean.get("prompt"):
        return {"action": "CHAT"}
    if action == "ADD_NOTE" and not (clean.get("content") or clean.get("title")):
        return {"action": "CHAT"}
    if action == "ADD_REMINDER" and clean.get("reminder_time"):
        try:
            datetime.strptime(clean["reminder_time"], "%Y-%m-%d %H:%M")
        except ValueError:
            when = parse_when(clean["reminder_time"], now)
            clean["reminder_time"] = when.strftime("%Y-%m-%d %H:%M") if when else ""
    return clean


def understand_command(message, now=None):
    """Fast local parsing first; the model is only consulted for messages that look like commands."""
    quick = fast_command(message, now)
    if quick:
        return normalize_command(quick, now)
    if not looks_like_command(message):
        return {"action": "CHAT"}
    now = now or datetime.now()
    try:
        response = _client().chat(
            model=model_name(),
            messages=[{"role": "system", "content": COMMAND_SYSTEM.format(now=now.strftime("%Y-%m-%d %H:%M"),
                                                                           weekday=now.strftime("%A"))},
                      {"role": "user", "content": message}],
            format="json", options=_options(temperature=0))
        raw = response["message"]["content"].strip()
        return normalize_command(json.loads(raw), now)
    except Exception as exc:
        log.warning("Command classifier failed: %s", exc)
        return {"action": "CHAT"}


# --------------------------------------------------------------------------- chat
def identity_line(model):
    """Tell the model what it actually is, so "which model are you?" gets a true answer."""
    family = model.split(":")[0].rstrip("0123456789.") or model
    return (f"\nYou are running on the open-source model {model} (the {family} family), served locally by "
            "Ollama. Ollama is only the program that runs you, not your model. If asked which model or AI "
            f"you are, say you are SATVEX running {model}.")


def build_messages(message, history=None, context=None, attachments=None, now=None, images=None, model=None):
    now = now or datetime.now()
    if not model:
        try:
            model = model_name()
        except Exception:  # no database yet (e.g. in tests)
            model = "qwen3:4b-instruct"
    system = CHAT_SYSTEM + identity_line(model) + f"\nCurrent local date and time: {now:%A, %d %B %Y, %H:%M}."
    messages = [{"role": "system", "content": system}]
    if context:
        messages.append({"role": "system", "content": "Relevant information from the user's SATVEX workspace. "
                                                      "Use it only when helpful; do not invent details:\n" + context})
    if attachments:
        budget, parts = 20000, []
        for _aid, name, content in reversed(attachments):  # newest first within the budget
            if budget <= 0:
                break
            piece = content[:budget]
            budget -= len(piece)
            parts.append(f"### {name}\n{piece}")
        messages.append({"role": "system", "content": "Files the user attached to this conversation "
                                                      "(answer questions about them using this text):\n\n" + "\n\n".join(reversed(parts))})
    for item in (history or [])[-12:]:
        if item.get("role") in ("user", "assistant") and item.get("content"):
            messages.append({"role": item["role"], "content": item["content"]})
    last = {"role": "user", "content": message}
    if images:
        last["images"] = [str(p) for p in images]  # vision models read these
    messages.append(last)
    return messages


def stream_ai(message, history=None, context=None, attachments=None, cancel_event=None, model=None,
              images=None, extra_system=None):
    """Yield generated text chunks from Ollama. Stops promptly when ``cancel_event`` is set.

    model: which Ollama model to use (default: the Fast model). images: picture paths for a vision model.
    extra_system: an additional system message (e.g. passages from My Documents)."""
    model = model or model_name()
    messages = build_messages(message, history, context, attachments, images=images, model=model)
    if extra_system:
        messages.insert(1, {"role": "system", "content": extra_system})
    if not ollama_running():
        ensure_ollama()
    response = _client().chat(model=model, stream=True, options=_options(), messages=messages)
    try:
        for part in response:
            if cancel_event is not None and cancel_event.is_set():
                break
            msg = part.get("message") if isinstance(part, dict) else getattr(part, "message", None)
            if isinstance(msg, dict):
                chunk = msg.get("content", "")
            else:
                chunk = getattr(msg, "content", "") or ""
            if chunk:
                yield chunk
    finally:
        close = getattr(response, "close", None)
        if close:
            try:
                close()  # closes the HTTP stream so Ollama stops generating
            except Exception:
                pass


QUERY_SYSTEM = ("Turn the user's latest message into ONE short web search query (2-8 words, English). Include the "
                "specific names, places, languages and dates it refers to, taking them from the earlier conversation "
                "when the message depends on it (e.g. 'and in december?' after talking about Telugu films -> "
                "'Telugu films December 2026'). Expand vague dates using today's date: {today}. "
                "Return ONLY JSON: {{\"query\": \"...\"}}")
_FILLER = re.compile(r"\b(?:can|could|would|will|you|u|please|pls|tell|me|show|give|let|know|i|want|to|what|which|"
                     r"are|is|the|a|an|about|going|and|some|any|list|of|do|does)\b", re.I)


def search_query(message, history=None, model=None, now=None):
    """A short, specific search query for a chatty question (falls back to keyword cleanup)."""
    now = now or datetime.now()
    recent = "\n".join(f"{h['role']}: {h['content'][:300]}" for h in (history or [])[-4:]
                       if h.get("role") in ("user", "assistant"))
    try:
        resp = _client().chat(model=model or model_name(), format="json",
                              options={**_options(temperature=0), "num_predict": 40},
                              messages=[{"role": "system", "content": QUERY_SYSTEM.format(today=now.strftime("%d %B %Y"))},
                                        {"role": "user", "content": (f"Earlier conversation:\n{recent}\n\n" if recent else "")
                                         + f"Latest message: {message}"}])
        raw = resp["message"]["content"] if isinstance(resp, dict) else resp.message.content
        query = " ".join(str(json.loads(raw).get("query", "")).split())[:120]
        if 2 <= len(query) and len(query.split()) <= 12:
            return query
    except Exception as exc:
        log.info("Query rewrite failed: %s", exc)
    words = _FILLER.sub(" ", message)
    return " ".join(re.sub(r"[^\w\s'-]", " ", words).split())[:120] or message[:120]


IMAGE_PROMPT_SYSTEM = (
    "You turn a short image idea into a prompt for the Stable Diffusion image generator. "
    "Describe the subject, setting, lighting, composition and visual style as comma-separated phrases. "
    "Maximum 45 words. Output only the prompt: no quotes, no preamble, no explanations.")


def enhance_image_prompt(idea):
    """Use the local chat model to expand a short idea into a detailed image prompt."""
    response = _client().chat(model=model_name(), options=_options(temperature=0.7),
                              messages=[{"role": "system", "content": IMAGE_PROMPT_SYSTEM},
                                        {"role": "user", "content": idea}])
    msg = response["message"]["content"] if isinstance(response, dict) else response.message.content
    text = " ".join(msg.strip().strip('"').split())
    text = re.sub(r"^(?:prompt|here is[^:]*):\s*", "", text, flags=re.I)
    return text or idea


def ask_ai(message):
    """Compatibility helper: whole reply as one string."""
    try:
        return "".join(stream_ai(message))
    except Exception as exc:
        return ("I couldn't connect to the local AI model. Make sure Ollama is running and the model is installed. "
                "Details: " + str(exc))


def friendly_error(exc):
    text = str(exc)
    low = text.lower()
    if "not found" in low and "model" in low:
        m = model_name()
        return f"The model **{m}** is not installed. Open a terminal and run:\n\n```\nollama pull {m}\n```"
    if any(k in low for k in ("connect", "refused", "10061", "failed to establish", "timed out")):
        return ("I can't reach Ollama, the program that runs the Qwen AI model, and starting it automatically "
                "didn't work. Open the **Ollama** app from the Start menu, then try again.\n\n"
                "Your tasks, notes and chats are not affected.")
    if isinstance(exc, ImportError):
        return "The Python package **ollama** is missing. Run `SATVEX_Setup.bat` again."
    return f"Something went wrong while talking to the local AI: {text}\n\nYour saved data is not affected."
