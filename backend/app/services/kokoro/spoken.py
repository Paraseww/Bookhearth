"""Words Kokoro would read wrongly, and what to say instead. Only the sound changes: the written token (and so
the page text and word highlighting) stays as printed.

- Roman numerals: misaki reads a word in capitals as an abbreviation, so "IV" came out as "I V". After a section
  word ("Chapter IV", "World War II") or alone as a heading it is a number ("4"); after a name ("Henry VIII")
  an ordinal ("the 8th"). Anywhere else it is left alone ("an IV drip", "MIX").
- Footnote numbers glued to a word ("prentices1", 'grievously!"3', "do.9"): the number is not read.
"""
import re
from typing import List, Optional

_ROMAN = re.compile(r"M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})")
_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}
_TRAILING = ".,;:!?)]’”'\""
SECTION_WORDS = {
    "chapter", "book", "part", "volume", "vol", "section", "act", "scene", "canto", "appendix", "article",
    "lesson", "unit", "stage", "phase", "type", "class", "level", "grade", "war", "figure", "table", "psalm",
    "letter", "number", "no",
}
# A lower-case word of 3+ letters (capital first allowed, possessive allowed), closing punctuation, then 1-3 digits;
# or a two-letter word, but only with closing punctuation before the digits ("do.9", not "mp3"), never "No.5" or "Ch.3".
_FOOTNOTE = re.compile(r"([A-Za-z][a-z]{2,}(?:['’]s)?[.,;:!?'\"’”)\]]*|(?!(?i:no|ch|pp|op|vs)\W)[A-Za-z][a-z][.,;:!?'\"’”)\]]+)"
                       r"(\d{1,3})")
# The same number when spaCy cut it off with the closing mark before it ('livelihood."12' -> 'livelihood.' '"12').
_NOTE_AFTER_MARK = re.compile(r"([’”'\")\]]+)\d{1,3}")


def roman_value(word: str) -> int:
    """The value of an upper-case Roman numeral, else 0."""
    if not word or not word.isupper() or not _ROMAN.fullmatch(word):
        return 0
    total = 0
    for a, b in zip(word, word[1:] + " ", strict=True):
        v = _VALUES[a]
        total += -v if b != " " and _VALUES[b] > v else v
    return total


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"the {n}{suffix}"


def _is_word(text: str) -> bool:
    return any(c.isalnum() for c in text)


def _numeral(texts: List[str], i: int) -> Optional[str]:
    word = texts[i].rstrip(_TRAILING)
    n = roman_value(word)
    if not n:
        return None
    if sum(1 for t in texts if _is_word(t)) == 1:  # alone: a heading
        return str(n)
    j = next((j for j in range(i - 1, -1, -1) if _is_word(texts[j])), None)
    if j is None:
        return None
    before = texts[j]
    if before.lower() in SECTION_WORDS:  # "Chapter IV", "Chapter: IV"
        return str(n)
    after_name = (j == i - 1 and len(word) >= 2 and before.isalpha() and len(before) >= 2
                  and before[0].isupper() and not roman_value(before))
    return _ordinal(n) if after_name else None


def respell(texts: List[str]) -> List[Optional[str]]:
    """For each token of one paragraph, the text to say instead, or None to say it as written."""
    out: List[Optional[str]] = []
    for i, text in enumerate(texts):
        said = _numeral(texts, i)
        if said is None:
            m = _FOOTNOTE.fullmatch(text) or _NOTE_AFTER_MARK.fullmatch(text)
            said = m.group(1) if m else None
        out.append(said)
    return out
