"""A chapter as a script of units: one narrator paragraph, or one paragraph of a character-voice turn.

Each unit is spoken (and cached) on its own; the pauses between units come from the script.
"""
import hashlib
import logging
import re
from dataclasses import dataclass
from typing import Callable, Dict, List, Tuple

from app.services.kokoro.spoken import roman_value
from app.services.tts_service import HEADING_GAP_S, PARAGRAPH_GAP_S, TURN_GAP_S, TTSService

log = logging.getLogger(__name__)

ENGINE = "kokoro-3"  # 2: Roman numerals and glued footnote numbers said right (kokoro/spoken.py); 3: note numbers
# after a closing quote mark or a two-letter word silent too


@dataclass(frozen=True)
class Unit:
    text: str
    voice: str
    gap_after_s: float
    key: str
    # Character voices: (start, end, voice) pieces of ``text`` spoken one after another into this one unit, so a
    # paragraph stays one unit (resume, read-along). Empty: the whole text in ``voice``.
    pieces: Tuple[Tuple[int, int, str], ...] = ()


def _key(voice: str, text: str) -> str:
    return hashlib.sha256(f"v1|{ENGINE}|{voice}|{text}".encode("utf-8")).hexdigest()[:32]


def _paragraphs(text: str) -> List[str]:
    paras = (" ".join(p.split()) for p in re.split(r"\n\s*\n", text))
    return [p for p in paras if p]


def _with_last_gap_zero(units: List[Unit]) -> List[Unit]:
    if units:
        last = units[-1]
        units[-1] = Unit(last.text, last.voice, 0.0, last.key, last.pieces)
    return units


# Chapter opening (user, 2026-12-16): "Chapter One." short pause, the title, a longer pause, then the text.
NUMBER_GAP_S = 0.5
OPENING_GAP_S = 1.0
TITLE_MAX_WORDS = 15
_NUMBER_WORD = (r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen"
                r"|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
                r"(?:-(?:one|two|three|four|five|six|seven|eight|nine))?")
_CHAPTER_WORD = r"(?:chapter|book|part|volume|act|canto|letter)"


def _is_number(word: str) -> bool:
    """A chapter number as books print it: 12, IV, Seven, Twenty-One."""
    return word.isdigit() or bool(roman_value(word)) or bool(re.fullmatch(_NUMBER_WORD, word, re.I))


def _bare_number(text: str) -> bool:
    return _is_number(text.rstrip(".:"))


def _chapter_and_number(text: str) -> bool:
    """'Chapter 3', 'CHAPTER III.' (no title)."""
    m = re.fullmatch(_CHAPTER_WORD + r"\s+(\S+?)[.:]?", text, re.I)
    return bool(m) and _is_number(m.group(1))


def _chapter_number_title(text: str) -> bool:
    """'Chapter 3: Men Go to Their Caves': number and title on one line."""
    m = re.match(_CHAPTER_WORD + r"\s+(\S+?)[.:\u2014-]\s+\S", text, re.I)
    return bool(m) and _is_number(m.group(1)) and len(text.split()) <= TITLE_MAX_WORDS + 2


def _is_title(text: str) -> bool:
    return len(text.split()) <= TITLE_MAX_WORDS and not text.rstrip("\"'\u201d\u2019)").endswith((".", ",", ";", ":"))


def _is_section_name(text: str) -> bool:
    """'Preface', 'A Note on the Text': a few words, each starting with a capital or a short joining word."""
    words = text.split()
    return 0 < len(words) <= 6 and _is_title(text) and words[0][0].isupper() and all(
        w[0].isupper() or w.lower() in {"a", "an", "the", "of", "on", "and", "to", "in", "for"} for w in words)


def _opening(paras: List[str]) -> Tuple[List[str], Dict[int, float]]:
    """The chapter's first paragraphs as spoken (a bare number gets "Chapter"), and their gaps."""
    if not paras:
        return paras, {}
    first = paras[0]
    head, _, rest = first.partition(" ")
    if rest and head != "I" and _is_number(head) and _is_title(rest) and (rest[0].isupper() or rest[0] in "\"'\u201c\u2018"):
        # Number and title in one line ("V Tom as a Patrician"): spoken as two, like a split heading.
        paras = [head, rest, *paras[1:]]
        first = head
    if _chapter_number_title(first):
        return paras, {0: OPENING_GAP_S}
    if _bare_number(first):
        paras = ["Chapter " + first, *paras[1:]]
    elif not _chapter_and_number(first):
        # A section's name alone ("Preface", "About the Author"): a pause before the text.
        return paras, ({0: OPENING_GAP_S} if len(paras) > 1 and _is_section_name(first) else {})
    if len(paras) > 2 and _is_title(paras[1]):
        return paras, {0: NUMBER_GAP_S, 1: OPENING_GAP_S}
    return paras, {0: OPENING_GAP_S}


# A short breath where the voice changes inside a paragraph ("Let me in!" | cried Tom.)
PIECE_GAP_S = 0.15


def _pieces_key(voice: str, text: str, pieces: Tuple[Tuple[int, int, str], ...]) -> str:
    if not pieces:
        return _key(voice, text)
    spoken = "|".join(f"{a}-{b}-{v}" for a, b, v in pieces)
    return hashlib.sha256(f"v1|{ENGINE}|{voice}|{text}|{spoken}".encode("utf-8")).hexdigest()[:32]


# A footnote number glued to the end of a quote: 1-3 digits, then a space, a dash or the end (not "1999").
_NOTE_AFTER_QUOTE = re.compile(r"\d{1,3}(?=[\s\u2014]|$)")


def _voice_pieces(text: str, voice: str, quoted: List[Tuple[int, int, str]]) -> Tuple[Tuple[int, int, str], ...]:
    """The paragraph as (start, end, voice) pieces: quoted spans in their voices, the rest in ``voice``; spaces
    between pieces dropped, neighbours with one voice joined. Empty when it is all one voice."""
    cuts: List[Tuple[int, int, str]] = []
    at = 0
    for a, b, v in sorted(quoted):
        note = _NOTE_AFTER_QUOTE.match(text, b)
        if note:  # 'hang!"17': the note number stays with its quote, where the voice knows to skip it
            b = note.end()
        if a > at:
            cuts.append((at, a, voice))
        cuts.append((a, b, v))
        at = max(at, b)
    if at < len(text):
        cuts.append((at, len(text), voice))
    pieces: List[Tuple[int, int, str]] = []
    for a, b, v in cuts:
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if a == b:
            continue
        if pieces and pieces[-1][2] == v:
            pieces[-1] = (pieces[-1][0], b, v)
        else:
            pieces.append((a, b, v))
    return tuple(pieces) if len(pieces) > 1 or (pieces and pieces[0][2] != voice) else ()


_QUOTE_MARKS = set('"“”\'‘’«»')
_DASHES = set("\u2014\u2013-")


def piece_problems(text: str, pieces: Tuple[Tuple[int, int, str], ...]) -> List[str]:
    """What would be heard wrongly if ``text`` were spoken as these voice pieces: text spoken twice or never,
    a word cut between two voices ('hang!"|17' reads "seventeen"), or a quote mark cut from its word
    ('Harriet, "|You': a letter's body in the wrong voice). Empty when every word is spoken once, whole."""
    problems: List[str] = []
    at = 0
    for a, b, _ in pieces:
        if a < at:
            problems.append(f"spoken twice: {text[a:at].strip()[:40]!r}")
        elif text[at:a].strip():
            problems.append(f"never spoken: {text[at:a].strip()[:40]!r}")
        at = max(at, b)
    if text[at:].strip():
        problems.append(f"never spoken: {text[at:].strip()[:40]!r}")
    for (_, b, _), (a, _, _) in zip(pieces, pieces[1:], strict=False):
        if b != a or a == 0 or a >= len(text) or text[a - 1].isspace() or text[a].isspace():
            continue  # the voices change at a space
        left = re.search(r"\S*$", text[:a]).group()
        right = re.match(r"\S*", text[a:]).group()
        if left[-1] in _DASHES or right[0] in _DASHES:
            continue  # 'both—|"Then': a long dash is a pause, spoken apart anyway
        if any(c.isalnum() for c in right) and (any(c.isalnum() for c in left) or set(left) <= _QUOTE_MARKS):
            problems.append(f"word cut between voices: {left + '|' + right!r}")
    return problems


def with_cast(units: List[Unit], paragraphs: List[str], quotes: List, who: Dict[int, str],
              voice_for: Callable[[str], str]) -> List[Unit]:
    """The narrator's units with each quote read in its speaker's voice (``who``: quote number -> speaker,
    ``voice_for``: speaker -> voice). Units stay one per paragraph; a paragraph without a character keeps its key."""
    if len(units) != len(paragraphs) or any(u.text != p for u, p in zip(units, paragraphs, strict=True)):
        return units
    quoted: Dict[int, List[Tuple[int, int, str]]] = {}
    for q in quotes:
        speaker = who.get(q.q, "narrator")
        for para, a, b in q.spans:
            v = voice_for(speaker)
            if v != units[para].voice:
                quoted.setdefault(para, []).append((a, b, v))
    out = list(units)
    for para, spans in quoted.items():
        u = units[para]
        pieces = _voice_pieces(u.text, u.voice, spans)
        problems = piece_problems(u.text, pieces) if pieces else []
        if problems:  # safe: the narrator reads the whole paragraph, every word once
            log.warning("Character voices left out of one paragraph (%s): %s", "; ".join(problems), u.text[:80])
        elif pieces:
            out[para] = Unit(u.text, u.voice, u.gap_after_s, _pieces_key(u.voice, u.text, pieces), pieces)
    return out


def narration_paragraphs(prepared_text: str) -> List[str]:
    """The paragraphs the voice reads, in order (one unit each): quotes are numbered on these."""
    return _opening(_paragraphs(prepared_text))[0]


def narrator_units(prepared_text: str, voice: str) -> List[Unit]:
    paras, opening = _opening(_paragraphs(prepared_text))
    units = [
        Unit(p, voice, opening.get(i, HEADING_GAP_S if TTSService._is_subheading_line(p) else PARAGRAPH_GAP_S),
             _key(voice, p))
        for i, p in enumerate(paras)
    ]
    return _with_last_gap_zero(units)


def cinematic_units(segments: List[Dict], voice_of: Callable[[str], str]) -> List[Unit]:
    units: List[Unit] = []
    for seg in segments:
        voice = voice_of(seg.get("speaker", ""))
        paras = _paragraphs(seg.get("text", ""))
        for i, p in enumerate(paras):
            gap = PARAGRAPH_GAP_S if i < len(paras) - 1 else TURN_GAP_S
            units.append(Unit(p, voice, gap, _key(voice, p)))
    return _with_last_gap_zero(units)


def _words(text: str) -> List[str]:
    out = (re.sub(r"[^\w]|_", "", w.lower()) for w in text.split())
    return [w for w in out if w]


def start_at_sentence(units: List[Unit], start: int, sentence: str) -> List[Unit]:
    """The units with the session's first unit cut to begin at ``sentence``: the first words from where the voice
    stopped, as the reader sends them (that very word since 2026-12-17), not the paragraph's start. Unchanged
    when they aren't found there."""
    want = _words(sentence)
    if not want or not 0 <= start < len(units):
        return units
    unit = units[start]
    spans = [(m.start(), re.sub(r"[^\w]|_", "", m.group().lower())) for m in re.finditer(r"\S+", unit.text)]
    spans = [(at, w) for at, w in spans if w]
    words = [w for _, w in spans]
    n = len(want)
    for k in range(1, len(words) - n + 1):  # k = 0 is the paragraph's start: nothing to cut
        # The reader's snippet may end in the middle of a word.
        if words[k:k + n - 1] == want[:-1] and words[k + n - 1].startswith(want[-1]):
            cut = spans[k][0]
            text = unit.text[cut:]
            pieces = tuple((max(a - cut, 0), b - cut, v) for a, b, v in unit.pieces if b > cut)
            return [*units[:start], Unit(text, unit.voice, unit.gap_after_s, _pieces_key(unit.voice, text, pieces),
                                         pieces), *units[start + 1:]]
    return units


def find_start(units: List[Unit], snippet: str, fraction: float) -> int:
    """Index of the unit to start at: the snippet's unit nearest to ``fraction`` of the words, else the unit at that fraction."""
    if not units:
        return 0
    counts = [len(_words(u.text)) for u in units]
    total = sum(counts) or 1
    shares, before = [], 0
    for c in counts:
        shares.append(before / total)
        before += c
    target = min(max(fraction, 0.0), 1.0)
    snip = _words(snippet)
    if snip:
        n = len(snip)

        def opens(words: List[str]) -> bool:
            if words[:n] == snip:
                return True
            # The reader's snippet (40 letters) may end in the middle of a word.
            return 1 < n <= len(words) and words[:n - 1] == snip[:-1] and words[n - 1].startswith(snip[-1])

        hits = [i for i, u in enumerate(units) if opens(_words(u.text))]
        if hits:
            return min(hits, key=lambda i: abs(shares[i] - target))
    at = [i for i, s in enumerate(shares) if s <= target]
    return at[-1] if at else 0
