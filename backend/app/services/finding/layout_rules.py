"""Detector 5: layout mistakes, from the shape of the blocks only (no book-specific wording).

- ``split_paragraph``: a plain paragraph ends without a sentence end and the next plain paragraph
  carries on (it starts lowercase, or the first one stops mid-sentence: ``[a-z,;-]``).
- ``heading_split``: a heading that is only a label (``Chapter 3``, ``Part One``, ``12``) or stops
  mid-phrase, directly followed by a heading that is not a label itself: one title cut in two.
- ``false_heading``: a plain paragraph ends without a sentence end and the next block is a heading
  that reads like the rest of the sentence: it starts lowercase, or has a full stop, or runs over
  ``HEADING_MAX_WORDS`` words (``... from one`` / ``## tree to the next. Nobody came.``).
- ``notes_item``: an item under a Notes / Footnotes heading with no footnote mark (number, ``*``,
  ``†``...) linking it to the text: a list item or quote that was moved there.
- ``numbered_heading``: numbered points read as headings: consecutive headings ``1. ...``, ``2. ...``
  that follow each other directly (one spot for the run), or short ones (up to ``NUMBERED_SHORT_WORDS``
  words, within ``NUMBERED_GAP_CHARS`` of each other, whatever text is between: one spot per heading)
  when a list signal is present: the ``1.`` heading follows a block ending in ``:`` (a list intro), or
  the chapter's numbering goes back to 1 and repeats a point's text (1. Rest, 2. Food ... 1. Rest). Headings without a number between points
  don't end the run. Real numbered sections (no intro colon, no restart, text between) are left alone.
- ``glued_number`` (word): a heading whose number is glued to its first word (``## 1.Rest``).
- ``repeated_text`` (word): a heading, or a short line with a number, whose letters are the same text
  twice (``## Garden Walk Garden Walk``, ``1.Rest 1. Rest``): a line read twice.
- ``stray_number``: a page number left in the text: a block that is only a number, the same number
  twice in a row (``3 3``), or a number between a sentence end and a capitalised word. A pair with a
  symbol or number beside it is maths, not a page number (``| 0 0 ⟩``, ``( 1 1 )``, ``1 0 1 1``).
"""
import re
from typing import Any, Dict, List, Optional, Tuple

from app.services.finding.spots import LAYOUT, WORD, Spot, blocks_with_spans, combine, spot
from app.services.quality_check import _LOWER_START, _OPEN_END, _is_prose

NAME = "layout_rules"

_SENTENCE_END = re.compile(r"[.!?…:][\"'”’)\]*_]*$")
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_NUMBER_WORDS = (
    "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|"
    "sixteen|seventeen|eighteen|nineteen|twenty|first|second|third|fourth|fifth|last"
)
_LABEL = re.compile(
    rf"(?i)(?:(?:chapter|part|book|section|lesson|unit|act|volume)\s+)?(?:\d+|[ivxlcdm]+|{_NUMBER_WORDS})"
    r"(?:\W*\s+\d+)*\W*"
)
_NOTES_HEAD = re.compile(r"(?i)^(?:#{1,6}\s*)?(?:\*\*|__)?\s*(?:notes|footnotes|endnotes)\s*:?\s*(?:\*\*|__)?$")
_BULLET = re.compile(r"^\s*(?:[-*+]\s+)?(?:[·•▪●◦‣∙]\s*)?")
_FOOTNOTE_MARK = re.compile(r"^(?:\d+|[*†‡§¶]+|\[\d+\]|\^\d+|[¹²³⁴⁵⁶⁷⁸⁹⁰]+)")
_NUMBER = re.compile(r"\d{1,4}")
_NUMBERED = re.compile(r"(\d{1,2})\.\s*(\S.*)")
_NUMBER_GLUED = re.compile(r"\d{1,2}\.[A-Za-z]")
NUMBERED_SHORT_WORDS = 4  # with a list signal, numbered headings this short are list points...
NUMBERED_GAP_CHARS = 1500  # ...when at most this much text (about half a page) stands between two of them
REPEAT_MIN_LETTERS = 3  # "## Garden Walk Garden Walk": a heading read twice (at least 3 letters repeated)
HEADING_MAX_WORDS = 6  # a longer "heading" right after an unfinished paragraph is more likely text


def _first_word(block: str) -> re.Match:
    return re.search(r"\S+", block)  # type: ignore[return-value]


def _last_word(block: str) -> re.Match:
    return list(re.finditer(r"\S+", block))[-1]


def _heading_text(block: str) -> Optional[str]:
    m = _HEADING.match(block)
    return m.group(2).strip() if m and "\n" not in block else None


def _split_paragraphs(blocks: List[Tuple[int, int, str]]) -> List[Spot]:
    spots = []
    for (s1, _, prev), (s2, _, nxt) in zip(blocks, blocks[1:], strict=False):
        if not (_is_prose(prev) and _is_prose(nxt)) or prev.startswith("<!--") or nxt.startswith("<!--"):
            continue
        if _SENTENCE_END.search(prev) or not (_OPEN_END.search(prev) or _LOWER_START.match(nxt)):
            continue
        last, first = _last_word(prev), _first_word(nxt)
        spots.append(spot(s1 + last.start(), s2 + first.end(), LAYOUT, NAME,
                          "split_paragraph: the sentence carries on in the next paragraph"))
    return spots


def _heading_splits(blocks: List[Tuple[int, int, str]]) -> List[Spot]:
    spots = []
    for (s1, _, first), (_, e2, second) in zip(blocks, blocks[1:], strict=False):
        one, two = _heading_text(first), _heading_text(second)
        if one is None or two is None or _LABEL.fullmatch(two):
            continue
        if _LABEL.fullmatch(one) or re.search(r"[,:;–—-]$|[a-z]$", one) and two[:1].islower():
            spots.append(spot(s1, e2, LAYOUT, NAME, "heading_split: one title split into two headings"))
    return spots


def _false_headings(blocks: List[Tuple[int, int, str]]) -> List[Spot]:
    spots = []
    for (s1, _, prev), (_, e2, nxt) in zip(blocks, blocks[1:], strict=False):
        heading = _heading_text(nxt)
        if heading is None or not _is_prose(prev) or prev.startswith("<!--") or _SENTENCE_END.search(prev):
            continue
        if heading[:1].islower() or "." in heading or len(heading.split()) > HEADING_MAX_WORDS:
            spots.append(spot(s1 + _last_word(prev).start(), e2, LAYOUT, NAME,
                              "false_heading: the paragraph carries on in a block marked as a heading"))
    return spots


def _numbered_headings(blocks: List[Tuple[int, int, str]]) -> List[Spot]:
    items = []  # (block index, number, words in the heading text)
    spots = []
    for index, (start, _, block) in enumerate(blocks):
        heading = _heading_text(block)
        m = _NUMBERED.fullmatch(heading or "")
        if not m:
            continue
        items.append((index, int(m.group(1)), len(m.group(2).split())))
        if _NUMBER_GLUED.match(heading):
            at = start + block.index(heading)
            spots.append(spot(at, at + len(heading), WORD, NAME, "glued_number: number glued to the heading's first word"))
    # Numbering that goes back to 1 within the chapter and repeats a point (1. Rest, 2. Food ... 1. Rest)
    # is a list read twice, not sections. A bare restart is not enough: a document with two parts
    # numbers its real sections from 1 again ("1. Overview, 2. Dataset ... 1. Report, 2. Code").
    texts = [_letters(blocks[i][2].lstrip("# ")[len(str(n)) + 1:]) for i, n, _ in items]
    restart = any(b[1] == 1 and any(a[1] >= 2 for a in items[:k]) and texts[k] in texts[:k]
                  for k, b in enumerate(items))

    def list_intro(item: Tuple[int, int, int]) -> bool:
        before = blocks[item[0] - 1][2].rstrip(" *_") if item[0] > 0 else ""
        return item[1] == 1 and before.endswith(":")

    def linked(a: Tuple[int, int, int], b: Tuple[int, int, int], signal: bool) -> bool:
        if b[1] != a[1] + 1:
            return False
        if b[0] == a[0] + 1:
            return True
        return (signal and max(a[2], b[2]) <= NUMBERED_SHORT_WORDS
                and blocks[b[0]][0] - blocks[a[0]][1] <= NUMBERED_GAP_CHARS)

    run = items[:1]
    for item in [*items[1:], None]:
        if item is not None and linked(run[-1], item, restart or list_intro(run[0])):
            run.append(item)
            continue
        if len(run) >= 2:
            reason = f"numbered_heading: {len(run)} numbered points read as headings"
            if all(b[0] == a[0] + 1 for a, b in zip(run, run[1:], strict=False)):
                spots.append(spot(blocks[run[0][0]][0], blocks[run[-1][0]][1], LAYOUT, NAME, reason))
            else:  # text between the points: one spot per heading, so each picture piece stays small
                spots.extend(spot(blocks[i][0], blocks[i][1], LAYOUT, NAME, reason) for i, _, _ in run)
        run = [item] if item is not None else []
    return spots


def _letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def _repeated_text(blocks: List[Tuple[int, int, str]]) -> List[Spot]:
    spots = []
    for start, _, block in blocks:
        heading = _heading_text(block)
        line = heading if heading is not None else block
        short_numbered_line = "\n" not in block and len(block.split()) <= 10 and re.search(r"\d", block)
        if heading is None and not short_numbered_line:
            continue
        if "](" in line or "http" in line:
            continue  # a markdown link shows its address twice on purpose
        letters = _letters(line)
        half = len(letters) // 2
        if half >= REPEAT_MIN_LETTERS and letters[:half] * 2 == letters:
            at = start + block.index(line)
            spots.append(spot(at, at + len(line), WORD, NAME, "repeated_text: the same text twice in one line"))
    return spots


def _notes_items(blocks: List[Tuple[int, int, str]]) -> List[Spot]:
    spots = []
    in_notes = False
    for start, _, block in blocks:
        if _NOTES_HEAD.match(block):
            in_notes = True
            continue
        if block.startswith("#"):
            in_notes = False
        if not in_notes:
            continue
        offset = 0
        for line in block.split("\n"):
            body = line[_BULLET.match(line).end():].rstrip()
            if body and not _FOOTNOTE_MARK.match(body):
                at = start + offset + line.index(body)
                spots.append(spot(at, at + len(body), LAYOUT, NAME,
                                  "notes_item: text under Notes without a footnote mark"))
            offset += len(line) + 1
    return spots


def _stray_numbers(blocks: List[Tuple[int, int, str]]) -> List[Spot]:
    spots = []
    for start, _, block in blocks:
        if block.startswith("<!--") or block.startswith("|"):
            continue
        if _NUMBER.fullmatch(block):
            spots.append(spot(start, start + len(block), WORD, NAME, "stray_number: a page number on its own"))
            continue
        words = list(re.finditer(r"\S+", block))
        for i, m in enumerate(words):
            if not _NUMBER.fullmatch(m.group()) or i == 0:
                continue
            prev = words[i - 1].group()
            nxt = words[i + 1].group() if i + 1 < len(words) else ""
            outer = [words[i - 2].group() if i >= 2 else "", words[i + 1].group() if i + 1 < len(words) else ""]
            maths = any(w and not re.search(r"[^\W\d_]", w) for w in outer)  # a neighbour without letters
            repeated = prev == m.group() and not maths
            page_like = _SENTENCE_END.search(prev) and (not nxt or nxt[:1].isupper())
            if repeated or page_like:
                spots.append(spot(start + m.start(), start + m.end(), WORD, NAME,
                                  "stray_number: a number that does not belong to the sentence"))
    return spots


def find(text: str, context: Dict[str, Any]) -> List[Spot]:
    """Layout suspects in ``text`` (chapter markdown). ``context`` is unused."""
    blocks = list(blocks_with_spans(text))
    spots = (_split_paragraphs(blocks) + _heading_splits(blocks) + _false_headings(blocks) + _notes_items(blocks)
             + _stray_numbers(blocks) + _numbered_headings(blocks) + _repeated_text(blocks))
    return combine(spots)
