"""Casting one chapter: its quotes go to Claude in calls of at most QUOTES_PER_CALL; the book's cast grows."""
from typing import Any, Callable, Dict, List, Sequence, Tuple

from app.services.dialogue.cast import (GENDERS, aliases_of, apply_answer, apply_genders, assign_voices,
                                        forget_chapter)
from app.services.dialogue.quotes import Quote, find_quotes

QUOTES_PER_CALL = 120
# Fewer quotes than this, in a book with no characters yet: no Claude call, the narrator reads them. Measured 2026-12-17: Men Are from Mars ch 1
# spent 2.6k tokens on 4 quotes, all the narrator's. A story chapter has dozens.
MIN_QUOTES_FOR_CLAUDE = 5
QUOTE_CHARS = 300  # a long speech is cut in what Claude sees (the start says enough about who speaks)

Ask = Callable[..., Tuple[Dict[str, Any], Dict[str, Any]]]  # (title, known, quotes, summary=...) -> (answer, usage)


def known_characters(cast: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The characters Claude is told about: those with a known gender or more than one line (one-off unnamed
    speakers stay out, so the list does not grow with every chapter), with their other names."""
    out: List[Dict[str, Any]] = []
    for n, c in cast["characters"].items():
        if c["gender"] in GENDERS or c["lines"] >= 2:
            item: Dict[str, Any] = {"name": n, "gender": c["gender"]}
            also = aliases_of(cast, n)
            if also:
                item["also"] = also
            out.append(item)
    return out


def quotes_prompt(title: str, known: List[Dict[str, str]], quotes: List[Quote], summary: str = "",
                  characters: Sequence[Dict[str, str]] = ()) -> str:
    """``summary``: the chapter's saved summary (the guide's), so Claude can tell who is who, and whether each one
    is a man or a woman, beyond the few words around each quote; ``characters``: the chapter's characters with
    their genders, from the same guide."""
    import json

    lines = [f'Chapter "{title}".']
    if summary.strip():
        lines.append(f"Chapter summary: {' '.join(summary.split())}")
    if characters:
        lines.append(f"Characters in this chapter: {json.dumps(list(characters), ensure_ascii=False)}")
    lines += [f"Known characters: {json.dumps(known, ensure_ascii=False)}", "Quotes:"]
    for q in quotes:
        text = q.text if len(q.text) <= QUOTE_CHARS else q.text[:QUOTE_CHARS] + "…"
        lines.append(f'Q{q.q} | before: {q.before} | quote: "{text}" | after: {q.after}')
    return "\n".join(lines)


def skips_claude(quote_count: int, cast: Dict[str, Any]) -> bool:
    """A few quotes in a book with no characters yet (non-fiction, mostly): the narrator reads them. Once a book
    has characters every chapter is cast, so a character never switches to the narrator's voice (user, 2026-12-17)."""
    return quote_count < MIN_QUOTES_FOR_CLAUDE and not cast["characters"]


def cast_chapter(paragraphs: List[str], title: str, chapter_id: str, cast: Dict[str, Any], ask: Ask,
                 female: List[str], male: List[str],
                 add_usage: Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]],
                 summary: str = "", characters: Sequence[Dict[str, str]] = ()
                 ) -> Tuple[Dict[int, str], Dict[str, Any]]:
    """``({quote number: speaker}, usage)``; ``cast`` (the book's) gets the new characters and their voices.
    ``summary`` and ``characters`` (both from the chapter's guide) go with every call; the characters' genders are
    filled in first, so each one's first voice is already of the right gender."""
    quotes = find_quotes(paragraphs)
    forget_chapter(cast, chapter_id)
    apply_genders(cast, characters)
    usage: Dict[str, Any] = {}
    if skips_claude(len(quotes), cast):
        return {q.q: "narrator" for q in quotes}, usage
    who: Dict[int, str] = {}
    for at in range(0, len(quotes), QUOTES_PER_CALL):
        batch = quotes[at:at + QUOTES_PER_CALL]
        answer, used = ask(title, known_characters(cast), batch, summary=summary, characters=characters)
        add_usage(usage, used)
        who.update(apply_answer(cast, answer, batch, chapter_id))
    assign_voices(cast, set(who.values()), female, male)
    return who, usage
