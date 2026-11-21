"""Detector 4: words that are not words, and typical OCR slips.

General rules only (no book-specific wording):

- ``non_word``: a lowercase word that is very rare in English (wordfreq ``zipf < 1.5``).
  Capitalised words (names) and words the chapter uses at least twice are left alone.
- ``glued``: a rare lowercase word that splits into two common words (``understandingin``).
- ``pronoun_i``: ``1``, ``l`` or ``T`` read in place of the pronoun ``I`` (``1 am``, ``T'm``, ``lt``, ``lf``).
- ``letter_swap``: a rare word that becomes a common one after undoing one typical OCR letter
  confusion (``rnore`` -> ``more``, ``het`` -> ``her``, ``clay`` is safe because it is common).
- ``digit_in_word``: a digit inside a lowercase word (``he1p``), not ordinals or units (``2nd``, ``5km``).
- ``glued`` also covers a common lowercase word glued to a capitalised one (``theHarbour``), when the
  whole token is not a known word (``YouTube``, ``iPhone`` and ``McDonald`` are left alone).
- ``apostrophe``: a lost apostrophe (``dont``, ``Im``, ``theyre``): the form with an apostrophe
  before a final ``m``/``t``/``s``/``d``/``ll``/``re``/``ve`` is over 10x more common.
"""
import re
from collections import Counter
from typing import Any, Dict, Iterator, List, Optional, Tuple

from wordfreq import zipf_frequency

from app.services.finding.spots import WORD, Spot, blocks_with_spans, combine, spot

NAME = "text_rules"

# wordfreq zipf = log10 of uses per billion words (7 = "the", 3 = once per million, 0 = unseen).
RARE_ZIPF = 1.5  # below this a word is treated as not English (about 1 use in 30 million words)
COMMON_ZIPF = 3.0  # both halves of a glued word must be everyday words, so rare pieces don't make a split
SWAP_MAX_ZIPF = 3.5  # letter_swap only looks at uncommon words; everyday words are left alone...
SWAP_MIN_ZIPF = 5.0  # ...whose corrected form is a very common word (top few thousand)...
SWAP_GAIN = 2.5  # ...and over 300x more common than the word as read, so real rare words survive
# The apostrophe form must be this much more common (1.0 = 10x): "dont" / "don't" differ by 1.5, while
# real words that also have an apostrophe form stay below it ("its" / "it's" 0.2, "lets" / "let's" 0.7).
APOSTROPHE_GAIN = 1.0
APOSTROPHE_ENDINGS = ("ll", "re", "ve", "m", "t", "s", "d")

# Typical OCR letter confusions: (as read, meant).
LETTER_SWAPS = (
    ("rn", "m"), ("m", "rn"), ("cl", "d"), ("vv", "w"), ("li", "h"), ("ii", "u"),
    ("t", "r"), ("r", "t"), ("b", "h"), ("h", "b"), ("c", "e"), ("e", "c"),
    ("l", "i"), ("i", "l"), ("n", "u"), ("u", "n"), ("f", "t"), ("t", "f"),
)
# Words that commonly follow the pronoun "I" (English grammar, not any one book).
I_FOLLOWERS = frozenset(
    """am was have had will would can could should shall may might must do did don't didn't can't
    won't wouldn't couldn't shouldn't haven't hadn't wasn't think thought know knew want wanted feel felt
    need needed said say see saw love loved like liked just really also never always still guess mean
    hope wish believe remember get got go went tried try told asked""".split()
)
_I_LOOKALIKE = re.compile(r"[lT1|][’'](?:m|ll|ve|d)|[lT][ftm]")
_DIGIT_IN_WORD = re.compile(r"[a-z]\d|\d[a-z]")
_ORDINAL_OR_UNIT = re.compile(r"\d+(?:st|nd|rd|th|s|am|pm|km|kg|cm|mm|ml|lb|lbs|k|m|g|x|d|h|min)", re.I)
_EDGE = "\"'“”‘’()[]{}<>*_.,;:!?…—–-·•"
_NOT_PROSE = ("http", "www.", "@", "/", "\\", "{{")
_MARKER = re.compile(r"#{1,6}|[-*+>|]|\d+[.)]")


def _zipf(word: str) -> float:
    return zipf_frequency(word.lower(), "en")


def _words(text: str) -> Iterator[Tuple[int, int, str]]:
    """``(start, end, core word)`` for every word of the prose, punctuation stripped."""
    for b_start, _, block in blocks_with_spans(text):
        if block.startswith("<!--") or block.startswith("|"):
            continue  # Echo's markers and tables
        for m in re.finditer(r"\S+", block):
            raw = m.group()
            if _MARKER.fullmatch(raw) or any(mark in raw for mark in _NOT_PROSE):
                continue
            core = raw.strip(_EDGE)
            if not core:
                continue
            start = b_start + m.start() + raw.index(core)
            yield start, start + len(core), core


def _bare(word: str) -> str:
    """Lowercase, curly apostrophe made straight, possessive dropped."""
    word = word.lower().replace("’", "'")
    return word[:-2] if word.endswith("'s") else word


def _is_lower_word(word: str) -> bool:
    return bool(re.fullmatch(r"[a-z]+(?:['’][a-z]+)?", word))


def _glued_split(word: str) -> Optional[Tuple[str, str]]:
    best, best_score = None, 0.0
    for i in range(1, len(word)):
        left, right = word[:i], word[i:]
        if min(len(left), len(right)) < 2 and "a" not in (left, right):
            continue
        low = min(_zipf(left), _zipf(right))
        if low >= COMMON_ZIPF and low > best_score:
            best, best_score = (left, right), low
    return best


def _letter_swap(word: str) -> Optional[str]:
    here = _zipf(word)
    if here >= SWAP_MAX_ZIPF:
        return None
    for read, meant in LETTER_SWAPS:
        for m in re.finditer(re.escape(read), word):
            candidate = word[: m.start()] + meant + word[m.end():]
            there = _zipf(candidate)
            if there >= SWAP_MIN_ZIPF and there >= here + SWAP_GAIN:
                return candidate
    return None


def _apostrophe(word: str) -> Optional[str]:
    """The word with its lost apostrophe put back, when that form is far more common."""
    if not word.isalpha():
        return None
    here = _zipf(word)
    for ending in APOSTROPHE_ENDINGS:
        if len(word) > len(ending) and word.lower().endswith(ending):
            candidate = f"{word[: -len(ending)]}'{word[-len(ending):]}"
            if _zipf(candidate) >= here + APOSTROPHE_GAIN:
                return candidate
    return None


def _capital_glued(word: str) -> Optional[Tuple[str, str]]:
    """``theHarbour`` -> (``the``, ``Harbour``): a common lowercase word glued to a capitalised one."""
    m = re.fullmatch(r"([a-z]+)([A-Z][a-z]+)", word)
    if not m or _zipf(word) >= RARE_ZIPF:
        return None
    left, right = m.groups()
    if _zipf(left) >= COMMON_ZIPF and (len(left) >= 2 or left == "a"):
        return left, right
    return None


def _check(word: str, next_word: str, seen: int) -> Optional[str]:
    """The reason ``word`` looks wrong, or ``None``."""
    if word == "1" and next_word.lower() in I_FOLLOWERS:
        return f"pronoun_i: '1' where 'I' fits (before '{next_word}')"
    if _I_LOOKALIKE.fullmatch(word):
        return f"pronoun_i: '{word}' looks like 'I' misread"
    if _DIGIT_IN_WORD.search(word) and not _ORDINAL_OR_UNIT.fullmatch(word) and word == word.lower():
        return f"digit_in_word: digit inside '{word}'"
    restored = _apostrophe(word)
    if restored:
        return f"apostrophe: '{word}' may be '{restored}'"
    if seen >= 2:
        return None
    split = _capital_glued(word)
    if split:
        return f"glued: '{word}' looks like '{split[0]} {split[1]}'"
    if not _is_lower_word(word):
        return None
    rare = _zipf(word) < RARE_ZIPF
    # One OCR letter slip is a more specific explanation than two glued words ("rnore": "more", not "rn ore").
    swap = _letter_swap(word)
    if swap:
        return f"letter_swap: '{word}' may be '{swap}'"
    if rare:
        split = _glued_split(word)
        if split:
            return f"glued: '{word}' looks like '{split[0]} {split[1]}'"
        return f"non_word: '{word}' is not a known word"
    return None


def find(text: str, context: Dict[str, Any]) -> List[Spot]:
    """Word-level suspects in ``text`` (chapter markdown). ``context`` is unused."""
    words = list(_words(text))
    counts = Counter(_bare(w) for _, _, w in words)
    spots = []
    for i, (start, end, word) in enumerate(words):
        next_word = words[i + 1][2] if i + 1 < len(words) else ""
        reason = _check(word, next_word, counts[_bare(word)])
        if reason:
            spots.append(spot(start, end, WORD, NAME, reason))
    return combine(spots)
