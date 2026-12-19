"""Casting one chapter: its quotes go to Claude in calls of at most QUOTES_PER_CALL (an exchange of untagged
quotes stays in one call when it fits); the book's cast grows."""
import json
import logging
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from app.services.dialogue.cast import (GENDERS, aliases_of, apply_answer, apply_genders, assign_voices,
                                        described_age, find_character, forget_chapter, quote_number,
                                        voice_parts)
from app.services.dialogue.quotes import Quote, exchanges, find_quotes

logger = logging.getLogger("echo.voices")

QUOTES_PER_CALL = 120
# Claude's answer must give a speaker for most quotes of the call (desktop, 2026-12-19: one answer gave none of
# chapter III's 59 and was saved as all narrator). Below ASK_AGAIN_BELOW it is asked once more and the better
# answer kept; below FAIL_BELOW even then, the step fails (nothing saved) instead of leaving the narrator.
ASK_AGAIN_BELOW = 0.8
class UnreadableAnswer(RuntimeError):
    """Claude's casting answer was not the JSON asked for; it is asked once more, like an answer missing quotes."""


MAX_VOICE_QUESTIONS = 6  # at most this many "choose again" calls per chapter; the rest get the nearest age
FAIL_BELOW = 0.5
# Fewer quotes than this, in a book with no characters yet: no Claude call, the narrator reads them. Measured 2026-12-17: Men Are from Mars ch 1
# spent 2.6k tokens on 4 quotes, all the narrator's. A story chapter has dozens.
MIN_QUOTES_FOR_CLAUDE = 5
QUOTE_CHARS = 300  # a long speech is cut in what Claude sees (the start says enough about who speaks)

Ask = Callable[..., Tuple[Dict[str, Any], Dict[str, Any]]]  # (title, known, quotes, summary=...) -> (answer, usage)
# (title, {"name", "gender", "description"}, why the last choice failed, free voices) -> ({"voice": id}, usage)
Choose = Callable[[str, Dict[str, str], str, Optional[Dict[str, List[Dict[str, str]]]]],
                  Tuple[Dict[str, Any], Dict[str, Any]]]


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
                  characters: Sequence[Dict[str, str]] = (),
                  free_voices: Optional[Dict[str, List[Dict[str, str]]]] = None) -> str:
    """``summary``: the chapter's saved summary (the guide's), so Claude can tell who is who, and whether each one
    is a man or a woman, beyond the few words around each quote; ``characters``: the chapter's characters with
    their genders, from the same guide; ``free_voices``: the voices no character has yet, by gender, with how each
    sounds (Claude chooses one for each new character)."""
    lines = [f'Chapter "{title}".']
    if summary.strip():
        lines.append(f"Chapter summary: {' '.join(summary.split())}")
    if characters:
        lines.append(f"Characters in this chapter: {json.dumps(list(characters), ensure_ascii=False)}")
    if free_voices:
        lines.append(f"Free voices: {json.dumps(free_voices, ensure_ascii=False)}")
    lines += [f"Known characters: {json.dumps(known, ensure_ascii=False)}", "Quotes:"]
    for unit in exchanges(quotes):
        if len(unit) == 1:
            lines.append(_quote_line(unit[0]))
            continue
        # An exchange: context only on its first line (the others' context is the line before them).
        lead = f" after Q{unit[0].q}" if unit[0].tagged else ""
        lines.append(f"Exchange Q{unit[0].q}-Q{unit[-1].q} (no speaker tags{lead}):")
        lines.append(f"  {_quote_line(unit[0])}")
        lines += [f'  Q{q.q}: "{_cut(q.text)}"' for q in unit[1:]]
    return "\n".join(lines)


def _cut(text: str) -> str:
    return text if len(text) <= QUOTE_CHARS else text[:QUOTE_CHARS] + "…"


def _quote_line(q: Quote) -> str:
    return f'Q{q.q} | before: {q.before} | quote: "{_cut(q.text)}" | after: {q.after}'


def batches(quotes: List[Quote]) -> List[List[Quote]]:
    """The quotes in calls of at most QUOTES_PER_CALL, an exchange never cut unless it is longer than one call."""
    out: List[List[Quote]] = []
    current: List[Quote] = []
    for unit in exchanges(quotes):
        for at in range(0, len(unit), QUOTES_PER_CALL):
            piece = unit[at:at + QUOTES_PER_CALL]
            if current and len(current) + len(piece) > QUOTES_PER_CALL:
                out.append(current)
                current = []
            current += piece
    if current:
        out.append(current)
    return out


def _free_voices(cast: Dict[str, Any], female: List[str], male: List[str], notes: Optional[Dict[str, str]],
                 characters: Sequence[Dict[str, str]] = ()) -> Optional[Dict[str, List[Dict[str, str]]]]:
    """The voices no character has, by gender, with how each sounds; None without descriptions. Voices sharing a
    part with the voice of a known character in this chapter (its guide's ``characters``) are left out, as they
    would sound alike (unless that leaves none of a gender)."""
    if not notes:
        return None
    chars = cast["characters"]
    taken = {c["voice"] for c in chars.values() if c["voice"]}
    near: set = set()
    for c in characters:
        known = find_character(cast, c.get("name") or "")
        if known is not None and chars[known]["voice"]:
            near |= voice_parts(chars[known]["voice"])
    out = {}
    for gender, pool in (("female", female), ("male", male)):
        free = [v for v in pool if v not in taken and v in notes]
        apart = [v for v in free if not voice_parts(v) & near] or free
        out[gender] = [{"id": v, "sounds": notes[v]} for v in apart]
    return out


def answered_share(answer: Dict[str, Any], batch: List[Quote]) -> float:
    """The share of the call's quotes Claude's answer names a speaker for ("narrator" counts)."""
    wanted = {q.q for q in batch}
    if not wanted:
        return 1.0
    named = {quote_number(item.get("q")) for item in answer.get("quotes") or []
             if isinstance(item, dict) and str(item.get("speaker") or "").strip()}
    return len(wanted & named) / len(wanted)


def skips_claude(quote_count: int, cast: Dict[str, Any]) -> bool:
    """A few quotes in a book with no characters yet (non-fiction, mostly): the narrator reads them. Once a book
    has characters every chapter is cast, so a character never switches to the narrator's voice (user, 2026-12-17)."""
    return quote_count < MIN_QUOTES_FOR_CLAUDE and not cast["characters"]


def cast_chapter(paragraphs: List[str], title: str, chapter_id: str, cast: Dict[str, Any], ask: Ask,
                 female: List[str], male: List[str],
                 add_usage: Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]],
                 summary: str = "", characters: Sequence[Dict[str, str]] = (),
                 voice_notes: Optional[Dict[str, str]] = None,
                 choose: Optional[Choose] = None) -> Tuple[Dict[int, str], Dict[str, Any]]:
    """``({quote number: speaker}, usage)``; ``cast`` (the book's) gets the new characters and their voices.
    ``summary`` and ``characters`` (both from the chapter's guide) go with every call; the characters' genders are
    filled in first, so each one's first voice is already of the right gender. ``voice_notes`` (voice id -> how it
    sounds): the free voices are offered with them, so Claude can choose one that suits each new character.
    ``choose`` asks Claude again for one character whose choice broke a guard (gender, or a voice someone else has);
    without it, or when the second choice fails too, the free voice nearest the character's age is given."""
    quotes = find_quotes(paragraphs)
    forget_chapter(cast, chapter_id)
    apply_genders(cast, characters)
    usage: Dict[str, Any] = {}
    if skips_claude(len(quotes), cast):
        return {q.q: "narrator" for q in quotes}, usage
    who: Dict[int, str] = {}
    for batch in batches(quotes):
        def call(batch: List[Quote] = batch) -> Dict[str, Any]:
            try:
                answer, used = ask(title, known_characters(cast), batch, summary=summary, characters=characters,
                                   free_voices=_free_voices(cast, female, male, voice_notes, characters))
            except UnreadableAnswer as e:
                logger.warning(f"Casting {chapter_id}: {e}")
                return {}  # counts as no quotes answered: asked once more below
            add_usage(usage, used)
            return answer

        answer = call()
        share = answered_share(answer, batch)
        if share < ASK_AGAIN_BELOW:
            logger.warning(f"Casting {chapter_id}: Claude named the speaker of {share:.0%} of {len(batch)} quotes; "
                           f"asking again. Its answer began: {json.dumps(answer, ensure_ascii=False)[:500]}")
            again = call()
            if answered_share(again, batch) > share:
                answer, share = again, answered_share(again, batch)
        if share < FAIL_BELOW:
            raise RuntimeError("Claude's answer about who speaks left out most quotes.")
        who.update(apply_answer(cast, answer, batch, chapter_id))
    speaking = set(who.values())
    ages, guide_of = _ages(cast, characters)
    held = assign_voices(cast, speaking, female, male, voice_notes, ages, hold=choose is not None)
    for name in list(held)[:MAX_VOICE_QUESTIONS]:
        entry = cast["characters"][name]
        character = {"name": name, "gender": entry["gender"], "description": guide_of.get(name, "")}
        try:
            answer, used = choose(title, character, held[name], _free_voices(cast, female, male, voice_notes or
                                                                              {v: "" for v in female + male}))
            add_usage(usage, used)
        except Exception as e:  # the casting is not lost over one voice: the nearest age is given below
            logger.warning(f"Asking Claude again for {name}'s voice failed: {e}")
            continue
        entry["wish"] = str((answer or {}).get("voice") or "").strip()
    if held:
        assign_voices(cast, speaking, female, male, voice_notes, ages)
    return who, usage


def _ages(cast: Dict[str, Any], characters: Sequence[Dict[str, str]]) -> Tuple[Dict[str, float], Dict[str, str]]:
    """Each known character's age and description from the guide, by their name in the book's cast."""
    ages: Dict[str, float] = {}
    described: Dict[str, str] = {}
    for c in characters:
        name = find_character(cast, c.get("name") or "")
        if name is None or not c.get("description"):
            continue
        described.setdefault(name, c["description"])
        age = described_age(c["description"])
        if age is not None:
            ages.setdefault(name, age)
    return ages, described
