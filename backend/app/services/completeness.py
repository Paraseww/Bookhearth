"""The completeness guard: a chapter is compared with the file's own words, and text it lost is put back.

Docling can drop text (a page-top heading it lists last made the chapter cut lose a whole page; pieces it
reads as part of a picture; pages it skips). The file itself knows every word: the PDF's stored text (or a
Tesseract reading of a scanned page), the EPUB's own pages. The file's words are lined up with the
chapter's in order (difflib); a run of them left over is lost unless its lines appear elsewhere in the
chapter (text Docling read in another order: two-column pages, footnotes moved to a Notes block, side
boxes), judged line by line with 4-grams. A gap of at least ``MIN_GAP`` words (``MIN_GAP_OCR`` on pages read
by OCR, which is noisy) is written back where the file has it: after the chapter word that matches the
file's word just before the gap. Running headers, footers and page numbers are not part of the source;
nor are words inside a region the chapter shows as a picture (the caller leaves them out).

The guard never edits another chapter, never repairs a page side whose chapter marker it could not find
(that could pull a neighbour's words in) and undoes a repair that does not raise coverage.
"""
import difflib
import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from app.services.chapter_detector import PageLines, _digits_masked, clean_line, is_page_number
from app.services.finding.align import norm as _align_norm
from app.services.finding.spots import blocks_with_spans

VERSION = 1
N = 4  # words per n-gram
MIN_GAP = 4  # a run this long missing from the chapter is lost text (text pages)
MIN_GAP_OCR = 8  # pages read by OCR: shorter runs are reading noise
LANDMARK_WORDS = 3  # a run the chapter has in place, inside a lost passage, splits it (a caption between two)
ISLAND = 8  # a matched run shorter than this inside missing text is a coincidence (a common phrase)
MOVED_LINE_WORDS = 8  # shorter lines (headings, labels) are judged with the lines around them
MOVED_SHARE = 0.8  # a source line the chapter has (this share of it, unbroken) elsewhere was moved, not lost
HEADING_MAX_WORDS = 10
IN_PLACE_SHARE = 0.25  # more chapter words than this share of a gap in its place: read differently, not lost
PROSE_SHARE = 0.6  # a lost run is put back only when this share of it is real words
SHORT_LINE = 0.85  # a line shorter than this share of a full line ends its paragraph (when it ends a sentence)
EDGE_NUMBER_LINE_WORDS = 6  # "20 Ioannis Karafyllidis", "Quantum Computing 19": a page's number line

_WORD = re.compile(r"[^\s—–‐‑‒―\-|]+")  # words split at every dash: "measure—something" == "measure-something"
_LINE_END_HYPHEN = re.compile(r"[^\W\d_][-‐‑]$")
_SENTENCE_END = re.compile(r"[.?!:;][\"'”’)]*$")


@lru_cache(maxsize=500_000)
def norm(word: str) -> str:
    return _align_norm(word)


@dataclass
class SourceWord:
    """A word of the file: its text, normalised form, page and line on the page."""

    text: str
    norm: str
    page: int
    ocr: bool
    line: int
    sep: str = " "  # what stands before it on its line: a space, or a dash it was split at ("two-state")


@dataclass
class Gap:
    """A run of source words missing from the chapter; ``after`` / ``before`` are the chapter word indices
    that match the source words just before / after it (None at the chapter's start / end)."""

    words: List[SourceWord]
    after: Optional[int]
    before: Optional[int]
    in_place: int = 0  # chapter words standing between ``after`` and ``before`` (the passage read differently)


@dataclass
class _ChapterWord:
    start: int
    end: int
    block: int
    norm: str


# ---------------------------------------------------------------------------
# The file's words
# ---------------------------------------------------------------------------

def running_lines(pages: Sequence[PageLines], min_count: Optional[int] = None) -> Set[str]:
    """Digit-masked lines found at the top or bottom of many pages: running headers and footers. Book-wide
    (default): on 20% of the pages. Within one chapter (``min_count=2``): a book may print each chapter's
    own name on every other page ("2 Chapter 1. The way of the program")."""
    counts: Counter = Counter()
    for _, lines in pages:
        cleaned = [cl for cl in (clean_line(ln) for ln in lines) if cl]
        counts.update({_edge_key(ln) for ln in cleaned[:2] + cleaned[-2:]})
    threshold = min_count or max(3, math.ceil(0.2 * len(pages)))
    return {key for key, count in counts.items() if count >= threshold and key.strip("# -")}


_EDGE_NUMBER = re.compile(r"^(?:\d{1,4}|[ivxlcdm]{1,7})\s+|\s+(?:\d{1,4}|[ivxlcdm]{1,7})$", re.I)


def _edge_key(line: str) -> str:
    """A page-edge line without the page number printed beside it (arabic or roman), digits masked."""
    bare = _EDGE_NUMBER.sub("", line)
    return _digits_masked(bare if bare.strip() else line)


def header_key(line: str) -> str:
    """A header line as ``running`` holds it; Docling's labelled headers go in the same way."""
    return _edge_key(clean_line(line))


def _is_edge_line(line: str, running: Set[str]) -> bool:
    if is_page_number(line) or _digits_masked(line) in running or _edge_key(line) in running:
        return True
    words = line.split()
    # A short line opening or ending with a page number, with no sentence in it ("20 Ioannis Karafyllidis").
    return (len(words) <= EDGE_NUMBER_LINE_WORDS and not _SENTENCE_END.search(line)
            and bool(re.fullmatch(r"\d{1,4}", words[0]) or re.fullmatch(r"\d{1,4}", words[-1])))


def _page_words(page: int, lines: List[str], running: Set[str], ocr: bool,
                markers: Sequence[str] = ()) -> List[SourceWord]:
    lines = [cl for cl in (clean_line(ln) for ln in lines) if cl]
    # The chapter's own heading lines are never headers, however short ("Chapter 1" ends in a number too).
    marker_words = {n for m in markers for n in (norm(w) for w in _WORD.findall(m)) if n}

    def edge(line: str) -> bool:
        words = {n for n in (norm(w) for w in _WORD.findall(line)) if n}
        return _is_edge_line(line, running) and not (words and words <= marker_words)

    for _ in range(2):  # a page number and a running header can both sit on top (or at the bottom)
        if lines and edge(lines[0]):
            lines.pop(0)
    for _ in range(2):
        if lines and edge(lines[-1]):
            lines.pop()
    # "exam-" at a line's end + "ple" on the next: one word, as the chapter text has it.
    for k in range(len(lines) - 1):
        if _LINE_END_HYPHEN.search(lines[k]) and lines[k + 1][:1].islower():
            head, _, rest = lines[k + 1].partition(" ")
            lines[k] = lines[k][:-1] + head
            lines[k + 1] = rest
    words: List[SourceWord] = []
    for line_no, line in enumerate(lines):
        prev_end = 0
        for m in _WORD.finditer(line):
            raw, between = m.group(), line[prev_end:m.start()]
            prev_end = m.end()
            n = norm(raw)
            if n:
                sep = re.sub(r"\s+", " ", between) if between.strip() else " "
                words.append(SourceWord(raw, n, page, ocr, line_no, sep))
    return words


def _joined(words: List[SourceWord]) -> str:
    """Words written back as the page has them: spaces, and the dashes they were split at."""
    return "".join((w.sep if k else "") + w.text for k, w in enumerate(words))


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
    markers = [m for m in (start_marker, end_marker) if m]
    per_page = [_page_words(p, lines, running, p in ocr_pages, markers) for p, lines in pages]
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

@lru_cache(maxsize=64)
def _chapter_words(text: str) -> Tuple[_ChapterWord, ...]:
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
    return tuple(out)


def _grams(norms: List[str], n: int = N) -> Dict[Tuple[str, ...], int]:
    """n-gram -> index of its first word (first occurrence)."""
    out: Dict[Tuple[str, ...], int] = {}
    for i in range(len(norms) - n + 1):
        out.setdefault(tuple(norms[i:i + n]), i)
    return out


def _aligned_raw(own: List[SourceWord], chapter: Sequence[_ChapterWord]) -> List[Optional[int]]:
    """For each source word, the chapter word it lines up with, in order (difflib), or None."""
    src, chap = [w.norm for w in own], [w.norm for w in chapter]
    at = _find_sublist(src, chap)
    if at is not None:  # the usual case: the chapter has the page's words unchanged, in one piece
        return [at + i for i in range(len(src))]  # type: ignore[misc]
    sm = difflib.SequenceMatcher(None, [w.norm for w in own], [w.norm for w in chapter], autojunk=False)
    match: List[Optional[int]] = [None] * len(own)
    for tag, i1, i2, j1, _j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                match[i1 + k] = j1 + k
    return match


def _find_sublist(needle: List[str], hay: List[str]) -> Optional[int]:
    """Index where ``needle`` stands whole inside ``hay`` (word lists), or None."""
    if not needle or len(needle) > len(hay):
        return None
    joined = "\x00" + "\x00".join(hay) + "\x00"
    pos = joined.find("\x00" + "\x00".join(needle) + "\x00")
    return None if pos < 0 else joined.count("\x00", 0, pos + 1) - 1


def _drop_islands(match: List[Optional[int]]) -> List[Optional[int]]:
    """A short matched run with missing words on both sides is a coincidence (a common phrase lined up with
    a later copy of it), not this passage: it counts as missing too, so a lost passage stays whole and is
    anchored only where the chapter really has the text around it."""
    out = list(match)
    i = 0
    while i < len(out):
        if out[i] is None:
            i += 1
            continue
        j = i
        while j < len(out) and out[j] is not None:
            j += 1
        if j - i < ISLAND and i > 0 and j < len(out):
            out[i:j] = [None] * (j - i)
        i = j
    return out


def _moved(run: List[SourceWord], matcher: difflib.SequenceMatcher, chapter_len: int, words: Set[str]) -> List[bool]:
    """For each word of an unmatched run, whether the chapter has it somewhere else (text Docling read in
    another order: a second column, a side box, a footnote). Judged line by line, so lines of two columns read
    across each other still count: a line of ``MOVED_LINE_WORDS``+ words is present when at least ``MOVED_SHARE`` of it appears
    in one unbroken piece in the chapter (a sentence that only shares phrases with it does not count); a
    shorter line (a heading, a label) only when the run's long lines all are."""
    lines: List[List[int]] = []
    for k, w in enumerate(run):
        if not lines or (run[lines[-1][0]].page, run[lines[-1][0]].line) != (w.page, w.line):
            lines.append([])
        lines[-1].append(k)
    present: Dict[int, bool] = {}
    long_lines = [ln for ln in lines if len(ln) >= MOVED_LINE_WORDS]
    if not long_lines:  # only short lines: each is judged on its own (4+ words), a run of short ones moved together
        long_lines = [ln for ln in lines if len(ln) >= N]
    for ln in long_lines:
        norms = [run[k].norm for k in ln]
        matcher.set_seq1(norms)  # the chapter's word index is built once, in _status
        longest = matcher.find_longest_match(0, len(norms), 0, chapter_len).size
        present[id(ln)] = longest >= MOVED_SHARE * len(norms)
    all_long_present = bool(long_lines) and all(present[id(ln)] for ln in long_lines)
    out = [False] * len(run)
    for ln in lines:
        if id(ln) in present:
            here = present[id(ln)]
        else:
            here = all_long_present and all(run[k].norm in words for k in ln)
        for k in ln:
            out[k] = here
    return out


def _status(own: List[SourceWord], text: str):
    """(chapter words, each source word's place in the chapter or None, whether an unplaced word was moved,
    the place before short coincidental runs were dropped)."""
    chapter = _chapter_words(text)
    raw = _aligned_raw(own, chapter)
    match = _drop_islands(raw)
    norms = [w.norm for w in chapter]
    words = set(norms)
    matcher = difflib.SequenceMatcher(None, [], norms, autojunk=False)
    moved = [False] * len(own)
    i = 0
    while i < len(own):
        if match[i] is not None:
            i += 1
            continue
        j = i
        while j < len(own) and match[j] is None:
            j += 1
        moved[i:j] = _moved(own[i:j], matcher, len(norms), words)
        i = j
    return chapter, match, moved, raw


def coverage(own: List[SourceWord], text: str, status=None) -> float:
    """Share of the file's real words (equation symbols aside: pictures show them) the chapter has."""
    _, match, moved, _ = status or _status(own, text)
    counted = [m is not None or mv for w, m, mv in zip(own, match, moved, strict=True) if _is_prose_word(w.text)]
    return sum(counted) / len(counted) if counted else 1.0


def find_gaps(own: List[SourceWord], text: str, status=None) -> List[Gap]:
    chapter, match, moved, raw = status or _status(own, text)
    gaps: List[Gap] = []
    i = 0
    while i < len(own):
        if match[i] is not None:
            i += 1
            continue
        j = i
        while j < len(own) and match[j] is None:
            j += 1
        outer_after = match[i - 1] if i > 0 else None
        outer_before = match[j] if j < len(own) else None
        lo = -1 if outer_after is None else outer_after
        hi = len(chapter) if outer_before is None else outer_before
        # A short run the chapter has right here, between the passage's outer anchors (a caption between two
        # lost paragraphs), is not lost: it splits the passage and anchors the pieces on either side of it.
        here = [raw[k] is not None and lo < raw[k] < hi for k in range(i, j)]
        landmark = [False] * (j - i)
        a = 0
        while a < len(here):
            b = a
            while b < len(here) and here[b]:
                b += 1
            if b - a >= LANDMARK_WORDS:
                landmark[a:b] = [True] * (b - a)
            a = max(b, a + 1)
        pieces: List[Tuple[List[int], Optional[int], Optional[int]]] = []
        current: List[int] = []
        after = outer_after
        for k in range(i, j):
            if landmark[k - i]:
                if current:
                    pieces.append((current, after, raw[k]))
                current, after = [], raw[k]
            else:
                current.append(k)
        pieces.append((current, after, outer_before))
        for ks, p_after, p_before in pieces:
            lost = [own[k] for k in ks if not moved[k]]
            need = MIN_GAP_OCR if any(w.ocr for w in lost) else MIN_GAP
            if len(lost) >= need:
                p_lo = p_after + 1 if p_after is not None else 0
                p_hi = p_before if p_before is not None else len(chapter)
                gaps.append(Gap(lost, p_after, p_before, max(0, p_hi - p_lo)))
        i = j
    return gaps


# ---------------------------------------------------------------------------
# Putting text back
# ---------------------------------------------------------------------------

def _gap_blocks(words: List[SourceWord]) -> List[str]:
    """The gap's words as markdown blocks, read from the page's lines the way a printed page shows them: a
    short title-like line of its own becomes a heading; a paragraph ends at a line that ends a sentence and
    stops short of the full line width; a short one-line sentence (a figure caption) stands alone."""
    groups: List[List[SourceWord]] = []
    for w in words:
        if not groups or (groups[-1][0].page, groups[-1][0].line) != (w.page, w.line):
            groups.append([])
        groups[-1].append(w)
    lines = [[w.text for w in g] for g in groups]
    texts = [_joined(g) for g in groups]
    widths = sorted(len(t) for t in texts)
    full = widths[len(widths) // 2] if widths else 0  # a typical (full) line's length
    blocks: List[str] = []
    paragraph: List[str] = []

    def close() -> None:
        if paragraph:
            blocks.append(" ".join(paragraph))
            paragraph.clear()

    prev_ended = True
    for k, (line, text) in enumerate(zip(lines, texts, strict=True)):
        nxt = lines[k + 1][0] if k + 1 < len(lines) else ""
        ends = bool(_SENTENCE_END.search(text))
        short = len(text) < SHORT_LINE * full
        if prev_ended and len(line) < HEADING_MAX_WORDS and not ends and (line[0][:1].isupper() or line[0][:1].isdigit()) \
                and (not nxt or not nxt[:1].islower()):
            close()
            blocks.append(f"## {text}")
        elif prev_ended and ends and short and not paragraph:
            blocks.append(text)  # a one-line paragraph: a caption, a closing remark
        else:
            paragraph.append(text)
            if ends and short:
                close()
        prev_ended = ends
    close()
    return blocks


def put_back(text: str, gaps: List[Gap], inline: bool = True) -> str:
    """The text with each gap written back where the file has it. ``inline``: a gap whose neighbours share a
    paragraph joins that paragraph; without it every gap becomes blocks of its own (an EPUB, whose HTML
    blocks must stay in step with the markdown)."""
    chapter = _chapter_words(text)
    blocks = list(blocks_with_spans(text))
    inserts: List[Tuple[int, str]] = []  # (position in text, what goes there)
    for gap in gaps:
        a = chapter[gap.after] if gap.after is not None else None
        b = chapter[gap.before] if gap.before is not None else None
        if inline and a is not None and b is not None and a.block == b.block and not blocks[a.block][2].startswith("#"):
            inserts.append((a.end, " " + _joined(gap.words)))  # inside its paragraph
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


def _is_prose_word(word: str) -> bool:
    """A real word in any alphabet (2+ letters), not an equation symbol (maths italic letters, operators)."""
    core = re.sub(r"^[^\w]+|[^\w]+$", "", word)
    return len(core) >= 2 and all(c.isalpha() or c in "'’-" for c in core) \
        and not any(0x1D400 <= ord(c) <= 0x1D7FF for c in core)


def reads_as_text(words: List[SourceWord]) -> bool:
    """Whether a lost run is prose worth putting back, not equation symbols or scattered characters left
    beside a picture of an equation (they are shown in the picture)."""
    return sum(_is_prose_word(w.text) for w in words) >= PROSE_SHARE * len(words)


def guard(text: str, before: List[SourceWord], own: List[SourceWord], after: List[SourceWord],
          notes: List[str]) -> Tuple[str, Dict]:
    """The chapter text with the neighbour's stray blocks removed and lost text put back, and its record."""
    trimmed_text = trim_neighbour(text, before, after, own)
    kept = {b for _, _, b in blocks_with_spans(trimmed_text)}
    trimmed = [" ".join(w.norm for w in _chapter_words(b)[:4]) for _, _, b in blocks_with_spans(text) if b not in kept]
    text = trimmed_text
    status = _status(own, text)
    first = coverage(own, text, status)
    gaps = find_gaps(own, text, status)
    unsure = unsure_pages(notes)
    # A passage the chapter has in its place in other words was read differently (OCR, a broken font): the
    # find/fix steps handle it; adding the file's version would show it twice.
    differs = [g for g in gaps if g.in_place > IN_PLACE_SHARE * len(g.words)]
    notes = list(notes) + [f"read differently, left for the fix step: {' '.join(w.text for w in g.words[:8])}"
                           for g in differs]
    fixable = [g for g in gaps if g not in differs and not any(w.page in unsure for w in g.words)
               and reads_as_text(g.words)]
    unrepaired = [" ".join(w.text for w in g.words[:8]) for g in gaps if g not in fixable and g not in differs]
    repaired_text, repaired = text, 0
    final_status = status
    if fixable:
        candidate = put_back(text, fixable)
        candidate_status = _status(own, candidate)
        if coverage(own, candidate, candidate_status) > first:
            repaired_text, repaired, final_status = candidate, len(fixable), candidate_status
        else:
            unrepaired += [" ".join(w.text for w in g.words[:8]) for g in fixable]
    final = coverage(own, repaired_text, final_status)
    prose = sum(_is_prose_word(w.text) for w in own)
    # What is really left behind: real words still in a lost passage (4+ words) after the repair. Short
    # scraps that do not line up word for word (inline maths, a hyphenation) and text read differently are
    # in the chapter in some form.
    left = sum(_is_prose_word(w.text) for g in find_gaps(own, repaired_text, final_status)
               if g.in_place <= IN_PLACE_SHARE * len(g.words) and reads_as_text(g.words) for w in g.words)
    record = {
        "version": VERSION,
        "coverage_before": round(first, 4),
        "coverage": round(final, 4),  # the file's words the chapter has word for word
        "not_lost": round(1.0 - (left / prose if prose else 0.0), 4),  # share of real words not left behind
        "source_words": len(own),
        "gaps_found": len(gaps),
        "gaps_repaired": repaired,
        "pictures_added": 0,
        "notes": list(notes),
        "repaired": [" ".join(w.text for w in g.words[:8]) for g in fixable] if repaired else [],
        "trimmed": trimmed,  # first words of blocks removed as the neighbour chapter's text
        "unrepaired": unrepaired,
    }
    return repaired_text, record


def insert_picture(text: str, line_above: str, marker: str, at_start: bool) -> Optional[str]:
    """The text with a picture's marker placed after the block holding the line printed just above the
    picture (its last few words), or right after the chapter's title when nothing is above it and the
    picture may open the chapter (``at_start``). None when the line is not in this chapter."""
    blocks = list(blocks_with_spans(text))
    if not line_above.strip():
        if not at_start:
            return None
        pos = blocks[0][1] if blocks and blocks[0][2].startswith("# ") else 0
        return text[:pos] + ("\n\n" if pos else "") + marker + ("" if pos else "\n\n") + text[pos:]
    target = [n for n in (norm(w) for w in _WORD.findall(line_above)) if n][-N:]
    chapter = _chapter_words(text)
    norms = [w.norm for w in chapter]
    for i in range(len(norms) - len(target) + 1):
        if target and norms[i:i + len(target)] == target:
            end = blocks[chapter[i + len(target) - 1].block][1]
            return text[:end] + "\n\n" + marker + text[end:]
    return None


TEXT_BOX_MIN_WORDS = 8
TEXT_BOX_SHOWN = 0.8


def text_already_shown(inside: str, text: str) -> bool:
    """Whether a box's own stored text (8+ words) is mostly in the chapter text already: then the box is a
    frame around text (a definition, a note), not a picture to show."""
    words = [n for n in (norm(w) for w in _WORD.findall(inside)) if n]
    if len(words) < TEXT_BOX_MIN_WORDS:
        return False
    have = {w.norm for w in _chapter_words(text)}
    return sum(w in have for w in words) >= TEXT_BOX_SHOWN * len(words)


def has_words(text: str, phrase: str) -> bool:
    """Whether ``phrase``'s words stand together, in order, in ``text`` (case and punctuation aside)."""
    target = [n for n in (norm(w) for w in _WORD.findall(phrase)) if n]
    words = [n for n in (norm(w) for w in _WORD.findall(text)) if n]
    return bool(target) and _find_sublist(target, words) is not None


ANCHOR_MIN_WORDS = 3  # a line used to place a picture must have this many words (not "is:" or a lone number)


def place_picture(text: str, above: List[str], earlier: List[str], marker: str, start_marker: str,
                  end_marker: str, first_page: bool, last_page: bool) -> Tuple[Optional[str], str]:
    """(the text with a picture's marker placed after the nearest line above it that is in the chapter, or
    None; why not). ``above``: the picture's page lines above it; ``earlier``: the previous page's lines (a
    picture at the top of a page follows them). A picture under the next chapter's heading belongs to that
    chapter; on the first page, one above this chapter's heading belongs to the chapter before."""
    above_text = " ".join(above)
    if last_page and end_marker and has_words(above_text, end_marker):
        return None, "after the end of this chapter"
    if first_page and start_marker and not has_words(above_text, start_marker):
        return None, "before the start of this chapter"
    for line in list(reversed(above)) + ([] if first_page else list(reversed(earlier))):
        if len([w for w in _WORD.findall(line) if norm(w)]) < ANCHOR_MIN_WORDS:
            continue
        placed = insert_picture(text, line, marker, at_start=False)
        if placed is not None:
            return placed, ""
    if first_page and not start_marker:
        return insert_picture(text, "", marker, at_start=True), ""
    return None, "no line above it is in this chapter"
