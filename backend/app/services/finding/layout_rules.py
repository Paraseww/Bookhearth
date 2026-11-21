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
  that follow each other directly, or are short (up to ``NUMBERED_SHORT_WORDS`` words) with at most one
  short block (``NUMBERED_GAP_WORDS``) between them; one spot for the run. Also a heading whose number is
  glued to its first word (``## 1.Rest``). Real numbered sections (longer titles, or paragraphs of text
  between them) are left alone.
- ``stray_number``: a page number left in the text: a block that is only a number, the same number
  twice in a row (``3 3``), or a number between a sentence end and a capitalised word.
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
NUMBERED_SHORT_WORDS = 4  # a numbered heading this short reads like a list point...
NUMBERED_GAP_WORDS = 30  # ...when at most one block of this many words stands between two of them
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
    for index, (start, end, block) in enumerate(blocks):
        heading = _heading_text(block)
        m = _NUMBERED.fullmatch(heading or "")
        if not m:
            continue
        items.append((index, int(m.group(1)), len(m.group(2).split())))
        if _NUMBER_GLUED.match(heading):
            spots.append(spot(start, end, LAYOUT, NAME, "numbered_heading: number glued to the heading's first word"))

    def linked(a: Tuple[int, int, int], b: Tuple[int, int, int]) -> bool:
        if b[1] != a[1] + 1:
            return False
        if b[0] == a[0] + 1:
            return True
        between = blocks[a[0] + 1:b[0]]
        return (max(a[2], b[2]) <= NUMBERED_SHORT_WORDS and len(between) == 1
                and _heading_text(between[0][2]) is None and len(between[0][2].split()) <= NUMBERED_GAP_WORDS)

    run = items[:1]
    for item in [*items[1:], None]:
        if item is not None and linked(run[-1], item):
            run.append(item)
            continue
        if len(run) >= 2:
            spots.append(spot(blocks[run[0][0]][0], blocks[run[-1][0]][1], LAYOUT, NAME,
                              f"numbered_heading: {len(run)} numbered points read as headings"))
        run = [item] if item is not None else []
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
            repeated = prev == m.group()
            page_like = _SENTENCE_END.search(prev) and (not nxt or nxt[:1].isupper())
            if repeated or page_like:
                spots.append(spot(start + m.start(), start + m.end(), WORD, NAME,
                                  "stray_number: a number that does not belong to the sentence"))
    return spots


def find(text: str, context: Dict[str, Any]) -> List[Spot]:
    """Layout suspects in ``text`` (chapter markdown). ``context`` is unused."""
    blocks = list(blocks_with_spans(text))
    spots = (_split_paragraphs(blocks) + _heading_splits(blocks) + _false_headings(blocks) + _notes_items(blocks)
             + _stray_numbers(blocks) + _numbered_headings(blocks))
    return combine(spots)
