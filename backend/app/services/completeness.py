"""The completeness guard: a chapter is compared with the file's own words, and text it lost is put back.

Docling can drop text (a page-top heading it lists last made the chapter cut lose a whole page; pieces it
reads as part of a picture; pages it skips). The file itself knows every word: the PDF's stored text (or a
Tesseract reading of a scanned page), the EPUB's own pages. Words are compared as runs, not in reading
order: the chapter's word 4-grams go in a set, and a *gap* is a run of the file's words none of whose
4-grams the chapter has. Two-column pages, footnotes moved to a Notes block and sidebars Docling moved
elsewhere therefore count as present. A gap of at least ``MIN_GAP`` words (``MIN_GAP_OCR`` on pages read
by OCR, which is noisy) is written back where the file has it: after the chapter word that matches the
file's word just before the gap. Running headers, footers and page numbers are not part of the source;
nor are words inside a region the chapter shows as a picture (the caller leaves them out).

The guard never edits another chapter, never repairs a page side whose chapter marker it could not find
(that could pull a neighbour's words in) and undoes a repair that does not raise coverage.
"""
import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from app.services.chapter_detector import PageLines, _digits_masked, clean_line, is_page_number
from app.services.finding.align import norm
from app.services.finding.spots import blocks_with_spans

VERSION = 1
N = 4  # words per n-gram
MIN_GAP = 4  # a run this long missing from the chapter is lost text (text pages)
MIN_GAP_OCR = 8  # pages read by OCR: shorter runs are reading noise
HEADING_MAX_WORDS = 10
EDGE_NUMBER_LINE_WORDS = 6  # "20 Ioannis Karafyllidis", "Quantum Computing 19": a page's number line

_WORD = re.compile(r"[^\s—–|]+")
_SENTENCE_END = re.compile(r"[.?!:;][\"'”’)]*$")


@dataclass
class SourceWord:
    """A word of the file: its text, normalised form, page and line on the page."""

    text: str
    norm: str
    page: int
    ocr: bool
    line: int


@dataclass
class Gap:
    """A run of source words missing from the chapter; ``after`` / ``before`` are the chapter word indices
    that match the source words just before / after it (None at the chapter's start / end)."""

    words: List[SourceWord]
    after: Optional[int]
    before: Optional[int]


@dataclass
class _ChapterWord:
    start: int
    end: int
    block: int
    norm: str


# ---------------------------------------------------------------------------
# The file's words
# ---------------------------------------------------------------------------

def running_lines(pages: Sequence[PageLines]) -> Set[str]:
    """Digit-masked lines found at the top or bottom of many pages: running headers and footers."""
    counts: Counter = Counter()
    for _, lines in pages:
        cleaned = [cl for cl in (clean_line(ln) for ln in lines) if cl]
        counts.update({_digits_masked(ln) for ln in cleaned[:2] + cleaned[-2:]})
    threshold = max(3, math.ceil(0.2 * len(pages)))
    return {key for key, count in counts.items() if count >= threshold and key.strip("# -")}


def _is_edge_line(line: str, running: Set[str]) -> bool:
    if is_page_number(line) or _digits_masked(line) in running:
        return True
    words = line.split()
    # A short line opening or ending with a page number, with no sentence in it ("20 Ioannis Karafyllidis").
    return (len(words) <= EDGE_NUMBER_LINE_WORDS and not _SENTENCE_END.search(line)
            and bool(re.fullmatch(r"\d{1,4}", words[0]) or re.fullmatch(r"\d{1,4}", words[-1])))


def _page_words(page: int, lines: List[str], running: Set[str], ocr: bool) -> List[SourceWord]:
    lines = [cl for cl in (clean_line(ln) for ln in lines) if cl]
    for _ in range(2):  # a page number and a running header can both sit on top (or at the bottom)
        if lines and _is_edge_line(lines[0], running):
            lines.pop(0)
    for _ in range(2):
        if lines and _is_edge_line(lines[-1], running):
            lines.pop()
    words: List[SourceWord] = []
    for line_no, line in enumerate(lines):
        for raw in _WORD.findall(line):
            # "exam-" at a line's end + "ple" on the next: one word, as the chapter text has it.
            if words and words[-1].line == line_no - 1 and words[-1].text.endswith("-") \
                    and _last_on_line(words, line_no - 1) and raw[:1].islower():
                prev = words[-1]
                joined = prev.text[:-1] + raw
                words[-1] = SourceWord(joined, norm(joined), page, ocr, prev.line)
                continue
            n = norm(raw)
            if n:
                words.append(SourceWord(raw, n, page, ocr, line_no))
    return words


def _last_on_line(words: List[SourceWord], line_no: int) -> bool:
    return bool(words) and words[-1].line == line_no


def _find_run(words: List[SourceWord], marker: str, start: int = 0) -> Optional[int]:
    target = [n for n in (norm(w) for w in marker.split()) if n]
    if not target:
        return None
    for i in range(start, len(words) - len(target) + 1):
        if all(words[i + k].norm == target[k] for k in range(len(target))):
            return i
    return None


def source_words(pages: Sequence[PageLines], running: Set[str], start_marker: str = "", end_marker: str = "",
                 ocr_pages: FrozenSet[int] = frozenset()) -> Tuple[List[SourceWord], List[SourceWord],
                                                                    List[SourceWord], List[str]]:
    """(the neighbour's words before the start marker, this chapter's words, the neighbour's words from the
    end marker on, notes). A marker is searched on the first / last page only."""
    pages = sorted(pages, key=lambda p: p[0])
    per_page = [_page_words(p, lines, running, p in ocr_pages) for p, lines in pages]
    notes: List[str] = []
    if not per_page:
        return [], [], [], notes
    first, last = 0, len(per_page) - 1
    before: List[SourceWord] = []
    after: List[SourceWord] = []
    start_at = 0
    if start_marker:
        idx = _find_run(per_page[first], start_marker)
        if idx is None:
            notes.append(f"start marker not found on page {pages[first][0]}")
        else:
            before, per_page[first] = per_page[first][:idx], per_page[first][idx:]
            start_at = 0
    if end_marker:
        idx = _find_run(per_page[last], end_marker, start_at)
        if idx is None:
            notes.append(f"end marker not found on page {pages[last][0]}")
        else:
            per_page[last], after = per_page[last][:idx], per_page[last][idx:]
    own = [w for words in per_page for w in words]
    return before, own, after, notes


def unsure_pages(notes: List[str]) -> Set[int]:
    """Pages whose chapter edge could not be placed: their gaps are noted, never repaired."""
    return {int(m.group(1)) for n in notes for m in [re.search(r"marker not found on page (\d+)", n)] if m}


# ---------------------------------------------------------------------------
# The chapter's words
# ---------------------------------------------------------------------------

def _chapter_words(text: str) -> List[_ChapterWord]:
    """Every word of the chapter text with its span and block, table cells and notes included; Echo's
    ``<!-- -->`` markers and markdown signs are left out."""
    out: List[_ChapterWord] = []
    for index, (b_start, _, block) in enumerate(blocks_with_spans(text)):
        if block.startswith("<!--"):
            continue
        for m in _WORD.finditer(block):
            token = m.group()
            if re.fullmatch(r"#{1,6}|-{3,}|[-*+>]", token):
                continue
            n = norm(token)
            if n:
                out.append(_ChapterWord(b_start + m.start(), b_start + m.end(), index, n))
    return out


def _grams(norms: List[str], n: int = N) -> Dict[Tuple[str, ...], int]:
    """n-gram -> index of its first word (first occurrence)."""
    out: Dict[Tuple[str, ...], int] = {}
    for i in range(len(norms) - n + 1):
        out.setdefault(tuple(norms[i:i + n]), i)
    return out


def _covered(own: List[SourceWord], chapter: List[_ChapterWord]) -> List[Optional[int]]:
    """For each source word, the chapter word index it matches, or None when the chapter lacks it."""
    norms = [w.norm for w in chapter]
    if len(own) < N or len(norms) < N:  # tiny: compare single words
        where = {}
        for i, n in enumerate(norms):
            where.setdefault(n, i)
        return [where.get(w.norm) for w in own]
    grams = _grams(norms)
    src = [w.norm for w in own]
    match: List[Optional[int]] = [None] * len(own)
    for s in range(len(own) - N + 1):
        hit = grams.get(tuple(src[s:s + N]))
        if hit is None:
            continue
        for k in range(N):
            if match[s + k] is None:
                match[s + k] = hit + k
    return match


def coverage(own: List[SourceWord], text: str) -> float:
    if not own:
        return 1.0
    return sum(m is not None for m in _covered(own, _chapter_words(text))) / len(own)


def find_gaps(own: List[SourceWord], text: str) -> List[Gap]:
    chapter = _chapter_words(text)
    match = _covered(own, chapter)
    gaps: List[Gap] = []
    i = 0
    while i < len(own):
        if match[i] is not None:
            i += 1
            continue
        j = i
        while j < len(own) and match[j] is None:
            j += 1
        run = own[i:j]
        need = MIN_GAP_OCR if any(w.ocr for w in run) else MIN_GAP
        if len(run) >= need:
            after = match[i - 1] if i > 0 else None
            before = match[j] if j < len(own) else None
            gaps.append(Gap(run, after, before))
        i = j
    return gaps


# ---------------------------------------------------------------------------
# Putting text back
# ---------------------------------------------------------------------------

def _gap_blocks(words: List[SourceWord]) -> List[str]:
    """The gap's words as markdown blocks: a short title-like line of its own becomes a heading, other
    lines run together as one paragraph."""
    lines: List[List[str]] = []
    keys: List[Tuple[int, int]] = []
    for w in words:
        key = (w.page, w.line)
        if not keys or keys[-1] != key:
            keys.append(key)
            lines.append([])
        lines[-1].append(w.text)
    blocks: List[str] = []
    paragraph: List[str] = []
    prev_ended = True
    for k, line in enumerate(lines):
        text = " ".join(line)
        nxt = lines[k + 1][0] if k + 1 < len(lines) else ""
        heading = (prev_ended and len(line) < HEADING_MAX_WORDS and not _SENTENCE_END.search(text)
                   and (line[0][:1].isupper() or line[0][:1].isdigit()) and (not nxt or not nxt[:1].islower()))
        if heading:
            if paragraph:
                blocks.append(" ".join(paragraph))
                paragraph = []
            blocks.append(f"## {text}")
            prev_ended = True
            continue
        paragraph.append(text)
        prev_ended = bool(_SENTENCE_END.search(text))
    if paragraph:
        blocks.append(" ".join(paragraph))
    return blocks


def put_back(text: str, gaps: List[Gap]) -> str:
    chapter = _chapter_words(text)
    blocks = list(blocks_with_spans(text))
    inserts: List[Tuple[int, str]] = []  # (position in text, what goes there)
    for gap in gaps:
        a = chapter[gap.after] if gap.after is not None else None
        b = chapter[gap.before] if gap.before is not None else None
        if a is not None and b is not None and a.block == b.block and not blocks[a.block][2].startswith("#"):
            inserts.append((a.end, " " + " ".join(w.text for w in gap.words)))  # inside its paragraph
            continue
        body = "\n\n".join(_gap_blocks(gap.words))
        if a is not None:
            inserts.append((blocks[a.block][1], "\n\n" + body))
        elif blocks and blocks[0][2].startswith("# "):
            inserts.append((blocks[0][1], "\n\n" + body))  # after the chapter's title
        else:
            inserts.append((0, body + ("\n\n" if text.strip() else "")))
    for pos, piece in sorted(inserts, key=lambda p: p[0], reverse=True):
        text = text[:pos] + piece + text[pos:]
    return text


def trim_neighbour(text: str, before: List[SourceWord], after: List[SourceWord], own: List[SourceWord]) -> str:
    """Drops opening / closing blocks that are wholly the neighbour chapter's words (and none of ours)."""
    own_grams = set(_grams([w.norm for w in own]))
    blocks = [b for _, _, b in blocks_with_spans(text)]

    def foreign(block: str, neighbour: List[SourceWord]) -> bool:
        if block.startswith("# ") or block.startswith("<!--") or not neighbour:
            return False
        words = [w.norm for w in _chapter_words(block)]
        if len(words) < N:
            return False
        grams = list(_grams(words))
        theirs = set(_grams([w.norm for w in neighbour]))
        return all(g in theirs for g in grams) and not any(g in own_grams for g in grams)

    start = 1 if blocks and blocks[0].startswith("# ") else 0
    while start < len(blocks) and foreign(blocks[start], before):
        del blocks[start]
    while len(blocks) > start and foreign(blocks[-1], after):
        blocks.pop()
    trimmed = "\n\n".join(blocks)
    return text if trimmed == "\n\n".join(b for _, _, b in blocks_with_spans(text)) else trimmed


def guard(text: str, before: List[SourceWord], own: List[SourceWord], after: List[SourceWord],
          notes: List[str]) -> Tuple[str, Dict]:
    """The chapter text with the neighbour's stray blocks removed and lost text put back, and its record."""
    text = trim_neighbour(text, before, after, own)
    first = coverage(own, text)
    gaps = find_gaps(own, text)
    unsure = unsure_pages(notes)
    fixable = [g for g in gaps if not any(w.page in unsure for w in g.words)]
    unrepaired = [" ".join(w.text for w in g.words[:8]) for g in gaps if g not in fixable]
    repaired_text, repaired = text, 0
    if fixable:
        candidate = put_back(text, fixable)
        if coverage(own, candidate) > first:
            repaired_text, repaired = candidate, len(fixable)
        else:
            unrepaired += [" ".join(w.text for w in g.words[:8]) for g in fixable]
    record = {
        "version": VERSION,
        "coverage_before": round(first, 4),
        "coverage": round(coverage(own, repaired_text), 4),
        "source_words": len(own),
        "gaps_found": len(gaps),
        "gaps_repaired": repaired,
        "pictures_added": 0,
        "notes": list(notes),
        "unrepaired": unrepaired,
    }
    return repaired_text, record
