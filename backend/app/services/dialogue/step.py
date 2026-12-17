"""Casting one chapter: its quotes go to Claude in calls of at most QUOTES_PER_CALL; the book's cast grows."""
from typing import Any, Callable, Dict, List, Tuple

from app.services.dialogue.cast import apply_answer, assign_voices, forget_chapter
from app.services.dialogue.quotes import Quote, find_quotes

QUOTES_PER_CALL = 120
# Fewer quotes than this, in a book with no characters yet: no Claude call, the narrator reads them. Measured 2026-12-17: Men Are from Mars ch 1
# spent 2.6k tokens on 4 quotes, all the narrator's. A story chapter has dozens.
MIN_QUOTES_FOR_CLAUDE = 5
QUOTE_CHARS = 300  # a long speech is cut in what Claude sees (the start says enough about who speaks)

Ask = Callable[[str, List[Dict[str, str]], List[Quote]], Tuple[Dict[str, Any], Dict[str, Any]]]


def known_characters(cast: Dict[str, Any]) -> List[Dict[str, str]]:
    return [{"name": n, "gender": c["gender"]} for n, c in cast["characters"].items()]


def quotes_prompt(title: str, known: List[Dict[str, str]], quotes: List[Quote]) -> str:
    import json

    lines = [f'Chapter "{title}".', f"Known characters: {json.dumps(known, ensure_ascii=False)}", "Quotes:"]
    for q in quotes:
        text = q.text if len(q.text) <= QUOTE_CHARS else q.text[:QUOTE_CHARS] + "…"
        lines.append(f'Q{q.q} | before: {q.before} | quote: "{text}" | after: {q.after}')
    return "\n".join(lines)


def cast_chapter(paragraphs: List[str], title: str, chapter_id: str, cast: Dict[str, Any], ask: Ask,
                 female: List[str], male: List[str],
                 add_usage: Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]]
                 ) -> Tuple[Dict[int, str], Dict[str, Any]]:
    """``({quote number: speaker}, usage)``; ``cast`` (the book's) gets the new characters and their voices."""
    quotes = find_quotes(paragraphs)
    forget_chapter(cast, chapter_id)
    usage: Dict[str, Any] = {}
    # A few quotes in a book with no characters yet (non-fiction, mostly): the narrator reads them. Once a book has
    # characters every chapter is cast, so a character never switches to the narrator's voice (user, 2026-12-17).
    if len(quotes) < MIN_QUOTES_FOR_CLAUDE and not cast["characters"]:
        return {q.q: "narrator" for q in quotes}, usage
    who: Dict[int, str] = {}
    for at in range(0, len(quotes), QUOTES_PER_CALL):
        batch = quotes[at:at + QUOTES_PER_CALL]
        answer, used = ask(title, known_characters(cast), batch)
        add_usage(usage, used)
        who.update(apply_answer(cast, answer, batch, chapter_id))
    assign_voices(cast, set(who.values()), female, male)
    return who, usage
