"""Flashcards with spaced repetition (the SM-2 method used by Anki)."""
from datetime import date, timedelta

from database import get_connection

COLUMNS = "id,deck,front,back,ease,interval,reps,due"


def add_card(deck, front, back, today=None):
    deck, front, back = (deck or "General").strip() or "General", (front or "").strip(), (back or "").strip()
    if not front or not back:
        raise ValueError("A card needs a question and an answer.")
    with get_connection() as c:
        cur = c.execute("INSERT INTO flashcards(deck,front,back,due) VALUES(?,?,?,?)",
                        (deck, front, back, (today or date.today()).isoformat()))
        return cur.lastrowid


def decks(today=None):
    """[(deck, total cards, cards due today)]"""
    today = (today or date.today()).isoformat()
    with get_connection() as c:
        return [tuple(r) for r in c.execute(
            "SELECT deck, COUNT(*), SUM(CASE WHEN due <= ? THEN 1 ELSE 0 END) FROM flashcards "
            "GROUP BY deck ORDER BY deck", (today,))]


def due_cards(deck=None, today=None, limit=50):
    today = (today or date.today()).isoformat()
    sql = f"SELECT {COLUMNS} FROM flashcards WHERE due <= ?" + (" AND deck=?" if deck else "") + " ORDER BY due, id LIMIT ?"
    args = (today, deck, limit) if deck else (today, limit)
    with get_connection() as c:
        return [dict(r) for r in c.execute(sql, args)]


def schedule(card, grade, today=None):
    """SM-2: grade 0 = forgot, 3 = hard, 4 = good, 5 = easy. Returns (ease, interval days, reps, due date)."""
    today = today or date.today()
    ease, interval, reps = card["ease"], card["interval"], card["reps"]
    if grade < 3:
        reps, interval = 0, 1               # forgotten: see it again tomorrow
    else:
        reps += 1
        interval = 1 if reps == 1 else 6 if reps == 2 else round(interval * ease)
        if grade == 5:
            interval = round(interval * 1.3)
    ease = max(1.3, ease + 0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02))
    return ease, interval, reps, (today + timedelta(days=interval)).isoformat()


def review(card, grade, today=None):
    ease, interval, reps, due = schedule(card, grade, today)
    with get_connection() as c:
        c.execute("UPDATE flashcards SET ease=?, interval=?, reps=?, due=? WHERE id=?",
                  (ease, interval, reps, due, card["id"]))
    return due


def delete_deck(deck):
    with get_connection() as c:
        c.execute("DELETE FROM flashcards WHERE deck=?", (deck,))


CARDS_SYSTEM = ("You write study flashcards. From the material, create {n} clear question/answer flashcards that test "
                "the most important facts and ideas. Answers must be short (max 2 sentences) and correct according to "
                "the material. Return ONLY JSON: {{\"cards\": [{{\"front\": \"question\", \"back\": \"answer\"}}]}}")


def generate_cards(material, count=10, model=None):
    """Ask the local model for flashcards. Returns [(front, back)]."""
    import json
    from ai import assistant
    material = (material or "").strip()
    if not material:
        raise ValueError("Give me a topic, some notes or a document first.")
    if len(material) < 200:
        material = f"Topic: {material}. Use your general knowledge of this topic at a student level."
    resp = assistant._client().chat(model=model or assistant.model_name(), format="json",
                                    options=assistant._options(temperature=0.3),
                                    messages=[{"role": "system", "content": CARDS_SYSTEM.format(n=count)},
                                              {"role": "user", "content": material[:16000]}])
    raw = resp["message"]["content"] if isinstance(resp, dict) else resp.message.content
    try:
        cards = json.loads(raw).get("cards", [])
    except (ValueError, AttributeError):
        cards = []
    result = []
    for c in cards if isinstance(cards, list) else []:
        if isinstance(c, dict) and str(c.get("front", "")).strip() and str(c.get("back", "")).strip():
            result.append((str(c["front"]).strip()[:300], str(c["back"]).strip()[:500]))
    if not result:
        raise ValueError("The AI didn't return usable flashcards. Try again with more material.")
    return result[:count]
