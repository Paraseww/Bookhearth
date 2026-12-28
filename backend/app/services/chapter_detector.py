"""Rule-based chapter detection from page text. No AI involved.

Input is the text of every page as a list of lines. Output is a list of
sections with exact page ranges::

    {"title", "start_page", "end_page", "kind", "chapter_number",
     "start_marker", "end_marker"}

``kind`` is ``"front"`` (cover, contents, acknowledgments ...), ``"chapter"``
(everything worth narrating, including an introduction or epilogue) or
``"back"`` (index, bibliography ...).

``start_marker`` is the heading line the section starts with. ``end_marker``
is set only when the next section starts part-way down this section's last
page; the extracted text is then cut at that heading so one chapter's end
never leaks into the next.
"""
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

PageLines = Tuple[int, List[str]]
Section = Dict[str, Any]

KIND_FRONT = "front"
KIND_CHAPTER = "chapter"
KIND_BACK = "back"

# A book's opening part is named the way books name it; "Front Matter" was Echo's old name for it.
CONTENTS_TITLE = "Contents"
TITLE_PAGE_TITLE = "Title page"
OLD_FRONT_TITLES = ("Front Matter", "Front matter")
_GENERIC_OPENERS = {"frontmatter", "titlepage", "title", "cover", "front", "opening", "preliminaries", "prelims"}


def is_generic_opener(title: str) -> bool:
    """A name for a book's opening pages that says nothing of what they hold ("Front Matter", "Title page")."""
    return "".join(re.findall(r"[a-z0-9]+", (title or "").lower())) in _GENERIC_OPENERS

MAX_HEADING_CHARS = 90
SNAP_PAGES = 5  # a section start given by bookmarks or Claude may be this many pages off its printed heading
MAX_TITLE_LINE_CHARS = 70
TOP_OF_PAGE_CHARS = 120  # at most this much text above a heading that still "opens" the page
MID_PAGE_CHARS = 200  # at least this much text above a heading that starts mid-page

# ---------------------------------------------------------------------------
# Text normalisation
# ---------------------------------------------------------------------------
_HYPHEN_RUN = re.compile("[-‐‑‒]{2,}")
_SPACES = re.compile("[ \t   ]+")


def clean_text(text: str) -> str:
    """Repairs common PDF text artefacts without touching line structure.

    - non-breaking / thin spaces become plain spaces, runs of spaces collapse
    - soft hyphens and zero-width characters are removed
    - doubled quote marks from broken fonts (apostrophe + prime) become one
    - runs of mixed hyphen characters become a single hyphen
    """
    if not text:
        return ""
    text = text.replace("­", "").replace("​", "").replace("﻿", "")
    text = text.replace("'ʹ", "'").replace("’ʹ", "’")
    text = text.replace('"ʺ', '"').replace("”ʺ", "”").replace("“ʺ", "“")
    text = text.replace("ʹ", "'").replace("ʺ", '"')
    text = _HYPHEN_RUN.sub("-", text)
    text = text.replace("‐", "-").replace("‑", "-")
    return _SPACES.sub(" ", text)


def clean_line(line: str) -> str:
    return clean_text(line).strip()


def tokens(text: str) -> List[str]:
    """Lower-case words and numbers: used to compare headings loosely."""
    return re.findall(r"[a-z0-9]+", clean_text(text).lower())


def norm_key(text: str) -> str:
    return "".join(tokens(text))


# ---------------------------------------------------------------------------
# Numbers
# ---------------------------------------------------------------------------
_WORD_NUMBERS = {
    w: i + 1
    for i, w in enumerate(
        "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen twenty twenty-one twenty-two twenty-three twenty-four "
        "twenty-five twenty-six twenty-seven twenty-eight twenty-nine thirty".split()
    )
}
_ROMAN_VALUES = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
_ROMAN_RE = re.compile(r"^(?=[ivxlc])(c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$", re.I)


def roman_to_int(text: str) -> Optional[int]:
    s = text.strip().lower()
    if not s or not _ROMAN_RE.match(s):
        return None
    total = 0
    for ch, nxt in zip(s, s[1:] + " ", strict=True):
        value = _ROMAN_VALUES[ch]
        total += -value if nxt in _ROMAN_VALUES and _ROMAN_VALUES[nxt] > value else value
    return total


def parse_number(token: str) -> Optional[int]:
    t = token.strip().lower().rstrip(".")
    if t.isdigit():
        return int(t)
    if t in _WORD_NUMBERS:
        return _WORD_NUMBERS[t]
    return roman_to_int(t)


def _display_number(token: str) -> str:
    if token.isdigit():
        return token
    if token.lower() in _WORD_NUMBERS:
        return "-".join(part.capitalize() for part in token.split("-"))
    return token.upper()


# ---------------------------------------------------------------------------
# Heading patterns
# ---------------------------------------------------------------------------
_NUM = r"(\d{1,3}|[IVXLCivxlc]{1,7}|[A-Za-z]+(?:-[A-Za-z]+)?)"
_SEP = "\\s*[:.\\-–—]\\s*"
_CHAPTER_RE = re.compile(rf"^(chapter|chap\.?)\s*{_NUM}(?:{_SEP}(.+)|\s+(.+))?$", re.I)
_PART_RE = re.compile(rf"^(part|book|act)\s+{_NUM}(?:{_SEP}(.+)|\s+(.+))?$", re.I)
_DOTTED_NUMBER = re.compile(rf"^(?:chapter|chap\.?|part|book|act)\s*{_NUM}\.$", re.I)
_BARE_NUMERAL = re.compile(r"^(?:\d{1,3}|[IVXLC]{1,7})\.$")
_APPENDIX_RE = re.compile("^appendix(?:\\s+[A-Za-z0-9]{1,3})?(?:\\s*[:.\\-–—]\\s*.+)?$", re.I)
_PAGE_NUMBER_RE = re.compile("^(?:page\\s+)?[-–— ]*([0-9a-z]{1,7})[-–— ]*(?:of\\s+\\d+)?$", re.I)
_TOC_ENTRY_RE = re.compile("^(.*?\\S)[\\s._·…]*[\\s._·…](\\d{1,4}|[ivxlc]{1,7})$", re.I)
_SENTENCE_END = (".", ",", ";", "!", "?")
_OPENING_QUOTES = "\"'“‘("

# Headings that stand alone on a line, by section kind.
_NAMED_FRONT = (
    "contents", "table of contents", "acknowledgments", "acknowledgements", "acknowledgment",
    "acknowledgement", "dedication", "copyright", "title page", "cover", "epigraph",
    "list of figures", "list of tables", "list of illustrations", "about this book",
)
_NAMED_BODY = (
    "introduction", "prologue", "preface", "foreword", "epilogue", "afterword", "conclusion",
    "conclusions", "author's note", "authors note", "a note from the author", "interlude",
    "intermission", "postscript", "prelude",
)
_NAMED_BACK = (
    "bibliography", "references", "index", "glossary", "notes", "endnotes", "about the author",
    "about the authors", "further reading", "works cited", "selected bibliography", "credits",
    "appendices",
)
# Body headings that are still a section of their own between numbered chapters.
_BETWEEN_CHAPTERS_OK = ("interlude", "intermission")

_NAMED: Dict[str, str] = {}
for _names, _kind in ((_NAMED_FRONT, KIND_FRONT), (_NAMED_BODY, KIND_CHAPTER), (_NAMED_BACK, KIND_BACK)):
    for _name in _names:
        _NAMED["".join(re.findall(r"[a-z0-9]+", _name))] = _kind

_TITLE_PREFIX_KINDS = (
    ("cover", KIND_FRONT), ("titlepage", KIND_FRONT), ("copyright", KIND_FRONT), ("halftitle", KIND_FRONT),
    ("alsoby", KIND_FRONT), ("praisefor", KIND_FRONT), ("dedication", KIND_FRONT),
    ("tableofcontents", KIND_FRONT), ("acknowledg", KIND_FRONT), ("abouttheauthor", KIND_BACK),
    ("bibliograph", KIND_BACK), ("index", KIND_BACK),
)


def is_page_number(line: str) -> bool:
    """``12``, ``- 12 -``, ``Page 12 of 300`` or a roman numeral such as ``xiv``."""
    m = _PAGE_NUMBER_RE.match(line.strip())
    if not m:
        return False
    token = m.group(1)
    return (token.isdigit() and len(token) <= 4) or roman_to_int(token) is not None


def named_heading_kind(line: str) -> Optional[str]:
    """Kind of a stand-alone named heading such as ``Introduction`` or ``Index``."""
    text = line.strip().rstrip(":").strip()
    if not text or len(text) > 40:
        return None
    return _NAMED.get(norm_key(text))


def classify_title(title: str) -> str:
    """Kind for a section title that came from PDF bookmarks or the AI."""
    text = clean_line(title)
    kind = named_heading_kind(text)
    if kind:
        return kind
    if _APPENDIX_RE.match(text):
        return KIND_BACK
    if is_licence_title(text):
        return KIND_BACK
    key = norm_key(text)
    for prefix, pkind in _TITLE_PREFIX_KINDS:
        if key.startswith(prefix) and len(key) <= len(prefix) + 12:
            return pkind
    if key.startswith("abouttheauthor"):  # "About the Authors of the Current Edition": never a chapter
        return KIND_BACK
    return KIND_CHAPTER


def _looks_like_title(line: str, *, continuation: bool = False) -> bool:
    """A short heading-like line, as opposed to the first line of a paragraph.

    ``continuation`` is for the second line of a wrapped title ("and Women Talk"),
    which may start in lower case.
    """
    if not line or len(line) > MAX_TITLE_LINE_CHARS:
        return False
    if line.endswith(_SENTENCE_END) and not (line.isupper() and line[-1] in "!?"):  # "DO YOU BELIEVE IN FAIRIES?"
        return False
    words = [w for w in line.split() if any(c.isalpha() for c in w)]
    if not words or len(words) > (7 if continuation else 12):
        return False
    if not continuation and not (line[0].isupper() or line[0].isdigit() or line[0] in _OPENING_QUOTES):
        return False
    capitalised = sum(1 for w in words if w.lstrip(_OPENING_QUOTES)[:1].isupper())
    return capitalised / len(words) >= 0.5


def _numbered_heading(line: str, pattern: re.Pattern, *, strict: bool) -> Optional[Tuple[str, int, str]]:
    """Returns (label, number, inline title) for ``Chapter 3: Title`` style lines.

    ``strict`` is used away from the top of a page, where a sentence that merely
    starts with the word "Chapter" must not be mistaken for a heading.
    """
    if len(line) > MAX_HEADING_CHARS:
        return None
    if _DOTTED_NUMBER.match(line):
        # "CHAPTER I." is a heading; away from a page's top "Chapter 2." may be the end of a sentence.
        if strict and not line.split()[0].isupper():
            return None
        line = line[:-1]
    m = pattern.match(line)
    if not m or not m.group(1)[0].isupper():
        return None
    number = parse_number(m.group(2))
    if number is None or number > 200:
        return None
    separated, spaced = m.group(3), m.group(4)
    inline = (separated or spaced or "").strip()
    if inline:
        if inline.endswith(_SENTENCE_END) and len(inline.split()) > 6:
            return None
        if spaced and (strict or not _looks_like_title(inline)):
            return None
    word = "Chapter" if m.group(1).lower().startswith("chap") else m.group(1).capitalize()
    return f"{word} {_display_number(m.group(2))}", number, inline


def _is_heading_like(line: str) -> bool:
    return bool(
        _numbered_heading(line, _CHAPTER_RE, strict=False)
        or _numbered_heading(line, _PART_RE, strict=False)
        or named_heading_kind(line)
    )


# ---------------------------------------------------------------------------
# What a free e-book puts around the story: title pages and the distributor's licence
# ---------------------------------------------------------------------------
GUTENBERG_LICENCE_TITLE = "Project Gutenberg License"
# The line that ends the story in every Project Gutenberg book; older files print "End of ... by ..." above it.
GUTENBERG_END = re.compile(
    r"^\W*(?:\*{2,} ?END OF (?:THE|THIS) PROJECT GUTENBERG|End of (?:the )?Project Gutenberg(?:'s|’s)?\b.{0,20}\b(?:e-?book|e-?text|by)\b)", re.I)
TITLE_PAGE_MAX_WORDS = 150
EDITION_MAX_WORDS = 30  # "The Millennium Fulcrum Edition 3.0", not a "Note to the Third Edition"
_NUMBERED_TITLE = re.compile(r"^(?:chapter|chap|letter|part|book|act|scene|canto|stave|section)\b\W*(?:\d|[ivxlc]+\b|one\b|the first\b|first\b)|^(?:\d+|[ivxlc]+)\b\s*[.:]", re.I)


def is_licence_title(title: str) -> bool:
    key = norm_key(title)
    return "projectgutenberg" in key and ("license" in key or "licence" in key)


def is_title_page(title: str, text: str, book_title: str, author: str = "") -> bool:
    """A short section that only names the book: its title is the book's, or it carries the author's name, or it is a
    line or two of a title or edition ("or, the Modern Prometheus")."""
    if _NUMBERED_TITLE.match(clean_line(title)) or len(text.split()) > TITLE_PAGE_MAX_WORDS:
        return False
    key, book = norm_key(title), norm_key(book_title)
    if len(key) >= 4 and book and (book.startswith(key) or key.startswith(book) or (len(key) >= 8 and key in book)):
        return True
    names = [norm_key(a) for a in re.split(r",| and |&|;", author or "") if len(norm_key(a)) >= 5]
    body = norm_key(text)
    if any(f"by{name}" in body for name in names):
        return True
    return "edition" in key and len(text.split()) <= EDITION_MAX_WORDS


def is_numbered_title(title: str) -> bool:
    """"Chapter 1", "CHAPTER II.", "Letter 3", "IV. The Flight"."""
    return bool(_NUMBERED_TITLE.match(clean_line(title)))


# ---------------------------------------------------------------------------
# Page preparation
# ---------------------------------------------------------------------------
def _digits_masked(line: str) -> str:
    return re.sub(r"\d+", "#", line.lower())


def prepare_pages(pages: Sequence[PageLines]) -> List[PageLines]:
    """Cleans lines and removes page numbers and running headers/footers."""
    cleaned: List[PageLines] = []
    for page_no, lines in pages:
        cleaned.append((page_no, [cl for cl in (clean_line(ln) for ln in lines) if cl]))

    # A first/last line repeated (digits aside) on many pages is a running header/footer.
    # Chapter headings are never treated as running lines here: a "Chapter 3" header
    # repeated on every page is handled later, by keeping only its first occurrence.
    edge_counts: Counter = Counter()
    for _, lines in cleaned:
        edge_lines = set(lines[:2]) | set(lines[-1:])
        edges = {_digits_masked(ln) for ln in edge_lines if not _is_heading_like(ln)}
        edge_counts.update(e for e in edges if e.strip("# -"))
    threshold = max(4, int(len(cleaned) * 0.3))
    running = {key for key, count in edge_counts.items() if count >= threshold}

    result: List[PageLines] = []
    for page_no, lines in cleaned:
        lines = list(lines)
        for _ in range(2):  # a page number and a running header can both sit on top
            if lines and (is_page_number(lines[0]) or _digits_masked(lines[0]) in running):
                lines.pop(0)
        for _ in range(2):
            if lines and (is_page_number(lines[-1]) or _digits_masked(lines[-1]) in running):
                lines.pop()
        result.append((page_no, lines))
    return result


# ---------------------------------------------------------------------------
# Table of contents
# ---------------------------------------------------------------------------
def _toc_entry(line: str) -> Optional[Tuple[str, str]]:
    m = _TOC_ENTRY_RE.match(line)
    if not m:
        return None
    title = m.group(1).strip(" ._·…")
    if len(title) < 3 or len(title) > 120:
        return None
    return title, m.group(2)


def is_contents_title(line: str) -> bool:
    return norm_key(line.rstrip(":")) in ("contents", "tableofcontents")


def opening_title(pages: Sequence[PageLines]) -> str:
    """Name of a book's opening block: "Contents" when one of its pages is a contents page, else "Title page"."""
    for _, lines in prepare_pages(pages):
        if is_toc_page(lines):
            return CONTENTS_TITLE
    return TITLE_PAGE_TITLE


def _listed_titles(lines: Sequence[str]) -> List[str]:
    """The lines under a "Contents" heading near a page's top."""
    top = next((i for i, ln in enumerate(lines[:4]) if is_contents_title(ln)), None)
    out: List[str] = []
    for ln in lines[top + 1:] if top is not None else []:
        if out and _BARE_NUMERAL.match(out[-1]):  # a scan reads "I." and its title as two lines
            out[-1] = f"{out[-1]} {ln}"
        else:
            out.append(ln)
    return out


def _lists_titles(lines: Sequence[str]) -> bool:
    """A contents page without page numbers (a printed web page): "Contents", then nothing but short titles."""
    listed = _listed_titles(lines)
    if sum(1 for ln in listed if _toc_entry(ln)) >= 3:
        return False  # it has page numbers
    return len(listed) >= 3 and all(len(ln) <= MAX_HEADING_CHARS for ln in listed) \
        and sum(_looks_like_title(ln) for ln in listed) >= 0.8 * len(listed)


def _contents_pages(pages: Sequence[PageLines], limit: int) -> List[int]:
    """The contents pages up to page ``limit``, with the pages their list starts on (its foot) and ends on (its top)."""
    found = {p for p, lines in pages if p <= limit and is_toc_page(lines)}
    for p, lines in pages:
        at = next((i for i, ln in enumerate(lines) if is_contents_title(ln)), None)
        if p + 1 in found and at is not None and len(lines) > at + 1 and all(_is_heading_like(ln) for ln in lines[at + 1:]):
            found.add(p)
        elif p <= limit and p - 1 in found and lines and all(
                _numbered_heading(ln, _CHAPTER_RE, strict=False) for ln in lines):
            found.add(p)
    return sorted(found)


def is_toc_page(lines: Sequence[str]) -> bool:
    """A contents page: several lines that end in a page number, or many heading-like lines."""
    if len(lines) < 3:
        return False
    entries = [_toc_entry(ln) for ln in lines]
    with_page = sum(1 for e in entries if e)
    heading_like = sum(1 for ln, e in zip(lines, entries, strict=True) if _is_heading_like(ln) or (e and _is_heading_like(e[0])))
    if any(is_contents_title(ln) for ln in lines[:4]) and with_page >= 3:
        return True
    if heading_like >= 4 or _lists_titles(lines):
        return True
    return with_page >= 6 and with_page >= len(lines) * 0.6


def parse_toc(lines: Sequence[str]) -> List[str]:
    """Titles listed on a contents page, in order."""
    if _lists_titles(lines):
        return _listed_titles(lines)
    titles = []
    for ln in lines:
        entry = _toc_entry(ln)
        if entry:
            titles.append(entry[0])
        elif _is_heading_like(ln) and not is_contents_title(ln):
            titles.append(ln)
    return titles


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------
def _collect_title_lines(lines: Sequence[str], start: int) -> List[str]:
    """Short title lines that directly follow a bare ``Chapter N`` heading."""
    out: List[str] = []
    for ln in lines[start:start + 3]:
        if not _looks_like_title(ln, continuation=bool(out)) or _is_heading_like(ln):
            break
        out.append(ln)
    return out


def _candidates_on_page(page_no: int, lines: Sequence[str]) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    chars_before = 0
    for i, line in enumerate(lines):
        # "Top" tolerates a short stray line (a book title, a date) above the heading.
        at_top = i == 0 or (i <= 2 and chars_before < TOP_OF_PAGE_CHARS)
        mid = chars_before >= MID_PAGE_CHARS
        chars_before += len(line) + 1

        chapter = _numbered_heading(line, _CHAPTER_RE, strict=not at_top)
        part = None if chapter else _numbered_heading(line, _PART_RE, strict=True)
        if chapter or part:
            label, number, inline = chapter or part
            subtitle = inline or " ".join(_collect_title_lines(lines, i + 1))
            found.append({
                "page": page_no, "line": i, "type": "chapter" if chapter else "part", "number": number,
                "label": label, "subtitle": subtitle, "marker": line, "kind": KIND_CHAPTER, "mid": mid,
            })
            continue
        if at_top:
            kind = named_heading_kind(line)
            if kind is None and _APPENDIX_RE.match(line) and len(line) <= MAX_HEADING_CHARS:
                kind = KIND_BACK
            if kind:
                found.append({
                    "page": page_no, "line": i, "type": "named", "number": None,
                    "label": line.rstrip(":").strip(), "subtitle": "", "marker": line, "kind": kind, "mid": False,
                })
    return found


def _toc_title_candidates(pages: Sequence[PageLines], toc_titles: Sequence[str], taken: set) -> List[Dict[str, Any]]:
    """Finds contents-page titles at the top of later pages (books with creative chapter names)."""
    wanted: Dict[str, str] = {}
    for title in toc_titles:
        key = norm_key(title)
        if len(key) >= 4 and not _is_heading_like(title):
            wanted.setdefault(key, title)
    if not wanted:
        return []
    found = []
    seen = set()
    for page_no, lines in pages:
        if page_no in taken or not lines:
            continue
        for span in (1, 2, 3):
            key = norm_key(" ".join(lines[:span]))
            if key in wanted and key not in seen:
                seen.add(key)
                found.append({
                    "page": page_no, "line": 0, "type": "toc", "number": None, "label": wanted[key],
                    "subtitle": "", "marker": lines[0], "kind": classify_title(wanted[key]), "mid": False,
                })
                break
    # Only trust this when most of the contents page was located.
    return found if len(found) >= max(2, int(len(wanted) * 0.6)) else []


def _numeral_candidates(pages: Sequence[PageLines], toc_titles: Sequence[str], skip: set) -> List[Dict[str, Any]]:
    """Chapters headed only by a number and a name at the top of a page ("IV." / "THE FLIGHT"). Trusted when at least
    three count up from one; the name is the contents page's where it lists it (a scan's heading may be misread)."""
    listed = {norm_key(t): t for t in toc_titles}
    found: List[Dict[str, Any]] = []
    for page_no, lines in pages:
        if page_no in skip or len(lines) < 2 or not _BARE_NUMERAL.match(lines[0]) or not _looks_like_title(lines[1]):
            continue
        if parse_number(lines[0].rstrip(".")) != len(found) + 1:
            continue
        name = f"{lines[0]} {lines[1]}"
        found.append({"page": page_no, "line": 0, "type": "toc", "number": None, "label": listed.get(norm_key(name), name),
                      "subtitle": "", "marker": lines[0], "kind": KIND_CHAPTER, "mid": False})
    return found if len(found) >= 3 else []


def _filter_candidates(cands: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Drops repeated chapter headings and named headings that are really sub-sections."""
    out: List[Dict[str, Any]] = []
    last_chapter: Optional[int] = None
    last_part: Optional[int] = None
    part_since_chapter = False
    for cand in cands:
        if cand["type"] == "chapter":
            n = cand["number"]
            if last_chapter is not None and n <= last_chapter and not (part_since_chapter and n == 1):
                continue  # running header or cross reference
            if last_chapter is not None and cand["mid"] and n > last_chapter + 3:
                continue  # a mid-page "Chapter 40" right after chapter 3 is a reference
            last_chapter = n
            part_since_chapter = False
        elif cand["type"] == "part":
            n = cand["number"]
            if last_part is not None and n <= last_part:
                continue
            last_part = n
            part_since_chapter = True
        out.append(cand)

    chapter_pages = [c["page"] for c in out if c["type"] == "chapter"]
    if not chapter_pages:
        return out
    first_ch, last_ch = min(chapter_pages), max(chapter_pages)
    seen_names = set()
    kept = []
    for cand in out:
        if cand["type"] == "named":
            inside = first_ch < cand["page"] < last_ch
            key = norm_key(cand["label"])
            if cand["kind"] == KIND_BACK and cand["page"] < last_ch:
                continue  # "Notes" / "References" at the end of every chapter
            if inside and (cand["kind"] == KIND_FRONT or key not in _BETWEEN_CHAPTERS_OK):
                continue  # "Introduction" / "Conclusion" sub-headings inside chapters
            if key in seen_names:
                continue  # the same heading again: a running header
            seen_names.add(key)
        kept.append(cand)
    return kept


def _title_for(cand: Dict[str, Any], toc_titles: Sequence[str]) -> str:
    label, subtitle = cand["label"], cand["subtitle"]
    if cand["type"] in ("chapter", "part"):
        # The contents page has the full title on one line ("Chapter 3: Men Go to Their Caves
        # and Women Talk"); the page itself may wrap it, so prefer the contents wording.
        pattern = _CHAPTER_RE if cand["type"] == "chapter" else _PART_RE
        for entry in toc_titles:
            parsed = _numbered_heading(entry, pattern, strict=False)
            if parsed and parsed[1] == cand["number"] and parsed[2]:
                if not subtitle or norm_key(parsed[2]).startswith(norm_key(subtitle)):
                    subtitle = parsed[2]
                break
    return f"{label}: {subtitle}" if subtitle else label


def _licence_start(pages: Sequence[PageLines]) -> Optional[Dict[str, Any]]:
    """The line where a Project Gutenberg book ends and its licence begins, as a section start."""
    for page_no, lines in reversed(pages):
        for i, line in enumerate(lines):
            if GUTENBERG_END.match(line) and any(before for p, before in pages if p < page_no):
                return {"page": page_no, "line": i, "type": "licence", "number": None, "label": GUTENBERG_LICENCE_TITLE,
                        "subtitle": "", "marker": line, "kind": KIND_BACK, "mid": i > 0}
    return None


def _front_matter_start() -> Dict[str, Any]:
    return {"page": 1, "line": 0, "type": "front", "number": None, "label": "Front Matter", "subtitle": "",
            "marker": "", "kind": KIND_FRONT, "mid": False}


def detect_sections(pages: Sequence[PageLines], total_pages: Optional[int] = None) -> List[Section]:
    """Detects sections from page lines. Returns ``[]`` when the book has no recognisable headings."""
    prepared = prepare_pages(pages)
    if not prepared:
        return []
    total = total_pages or max(p for p, _ in prepared)
    page_lines = dict(prepared)

    toc_pages = _contents_pages(prepared, max(30, total // 5))
    toc_titles: List[str] = []
    for p in toc_pages:
        toc_titles.extend(parse_toc(page_lines[p]))

    cands: List[Dict[str, Any]] = []
    for page_no, lines in prepared:
        if page_no not in toc_pages:
            cands.extend(_candidates_on_page(page_no, lines))
    cands = _filter_candidates(cands)
    licence = _licence_start(prepared)
    if licence:
        cands = [c for c in cands if (c["page"], c["line"]) < (licence["page"], licence["line"])] + [licence]

    taken = {c["page"] for c in cands} | set(toc_pages)
    cands.extend(_toc_title_candidates(prepared, toc_titles, taken))
    cands.sort(key=lambda c: (c["page"], c["line"]))

    numbered = [c for c in cands if c["type"] == "chapter"]
    body = [c for c in cands if c["kind"] == KIND_CHAPTER and c["type"] != "part"]
    if len(numbered) < 2 and len(body) < 3:
        counted = _numeral_candidates(prepared, toc_titles, set(toc_pages))
        if not counted:
            return []
        cands = sorted([c for c in cands if c["type"] == "licence" or c["kind"] != KIND_CHAPTER] + counted,
                       key=lambda c: (c["page"], c["line"]))

    # A part divider ("Part Two") directly before a chapter is folded into that chapter.
    merged: List[Dict[str, Any]] = []
    pending_part: Optional[Dict[str, Any]] = None
    for cand in cands:
        if cand["type"] == "part":
            if pending_part is not None:
                merged.append(pending_part)
            pending_part = cand
            continue
        if pending_part is not None:
            if cand["type"] == "chapter" and cand["page"] - pending_part["page"] <= 1:
                cand = {**cand, "page": pending_part["page"], "line": pending_part["line"],
                        "marker": pending_part["marker"], "mid": pending_part["mid"]}
            else:
                merged.append(pending_part)
            pending_part = None
        merged.append(cand)
    if pending_part is not None:
        merged.append(pending_part)
    cands = merged

    body_pages = [c["page"] for c in cands if c["kind"] == KIND_CHAPTER]
    first_body_page, last_body_page = min(body_pages), max(body_pages)

    if toc_pages:
        # Everything up to and including the contents page is one front-matter section.
        toc_end = max(toc_pages)
        cands = [c for c in cands if c["page"] > toc_end or c["kind"] == KIND_CHAPTER]
    starts: List[Dict[str, Any]] = []
    if cands[0]["page"] > 1 or cands[0]["mid"]:
        starts.append(_front_matter_start())
    starts.extend(cands)

    sections: List[Section] = []
    for i, cand in enumerate(starts):
        nxt = starts[i + 1] if i + 1 < len(starts) else None
        if nxt is None:
            end_page, end_marker = total, ""
        elif nxt["mid"] and nxt["page"] >= cand["page"]:
            end_page, end_marker = nxt["page"], nxt["marker"]  # the next section starts mid-page
        else:
            end_page, end_marker = max(cand["page"], nxt["page"] - 1), ""
        kind = cand["kind"]
        if kind == KIND_FRONT and cand["page"] > last_body_page:
            kind = KIND_BACK  # e.g. acknowledgments printed at the end
        elif kind == KIND_BACK and cand["page"] < first_body_page:
            kind = KIND_FRONT
        sections.append({
            "title": cand["label"] if cand["type"] == "front" else _title_for(cand, toc_titles),
            "start_page": cand["page"],
            "end_page": min(end_page, total),
            "kind": kind,
            "chapter_number": cand["number"] if cand["type"] == "chapter" else None,
            "start_marker": cand["marker"],
            "end_marker": end_marker,
        })
    return sections


# ---------------------------------------------------------------------------
# Sections that came from bookmarks or the AI: add kinds and heading markers
# ---------------------------------------------------------------------------
def _find_heading_line(lines: Sequence[str], title: str) -> Optional[Tuple[int, int, str]]:
    """Locates ``title`` on a page. Returns (line index, characters before it, the line)."""
    want = tokens(title)
    if not want:
        return None
    chars_before = 0
    for i, line in enumerate(lines):
        have = tokens(line)
        if have and len(line) <= MAX_HEADING_CHARS + 40:
            if have == want or (len(have) >= 2 and want[:len(have)] == have) or (len(want) >= 2 and have[:len(want)] == want):
                return i, chars_before, line
        chars_before += len(line) + 1
    return None


_SUB_ENTRY = re.compile(r"^\d+(?:\.\d+)+\b")  # "1.1 Two-state systems": a section inside a chapter
OFFSET_SEARCH = range(-5, 61)
TITLE_TOP_LINES = 4  # a chapter's heading is printed among a page's first lines (not a mention in the text)
TITLE_FOUND_SHARE = 0.6  # titles searched for: at least this share of the listed chapters must be found  # printed page n is PDF page n + offset; front pages usually push it up


def _contents_entries(pages: Sequence[PageLines], total_pages: int) -> List[Tuple[str, Optional[int]]]:
    """(title, printed page) of the chapters a book's contents pages list, in order; the page is None for a
    roman-numbered front page (Introduction ... i). Sub-entries ("1.1 ...") are left out."""
    prepared = prepare_pages(pages)
    limit = max(30, total_pages // 5)
    entries: List[Tuple[str, Optional[int]]] = []
    previous_was_toc = False
    for page_no, lines in prepared:
        listed = [ln for ln in lines if _toc_entry(ln)]
        # A contents page, or its short last page: mostly "title .... page" lines right after one.
        is_toc = page_no <= limit and (is_toc_page(lines) or (previous_was_toc and lines and len(listed) * 2 >= len(lines)))
        previous_was_toc = is_toc or (previous_was_toc and not lines)  # a blank page between does not break it
        if not is_toc:
            continue
        for line in lines:
            entry = _toc_entry(line)
            if not entry or _SUB_ENTRY.match(entry[0]):
                continue
            entries.append((clean_line(entry[0]), int(entry[1]) if entry[1].isdigit() else None))
    return entries


def _chapter_title(title: str) -> str:
    """"Chapter 1 The Coin" as Echo names chapters elsewhere: "Chapter 1: The Coin"."""
    m = _CHAPTER_RE.match(title)
    rest = (m.group(3) or m.group(4) or "").strip() if m else ""
    return f"Chapter {m.group(2)}: {rest}" if m and rest else title


def toc_sections(pages: Sequence[PageLines], total_pages: int) -> List[Section]:
    """Chapters from the book's own contents page: its titles and printed page numbers. The printed numbers
    are mapped to PDF pages by the offset that puts the most listed titles on a page printing them as a
    heading; with no title found printed anywhere, the contents page is not trusted ([]). Each start then
    snaps to its printed heading (``refine_sections``)."""
    entries = _contents_entries(pages, total_pages)
    if len([e for e in entries if e[1] is not None]) < 2:
        return []
    page_lines = dict(prepare_pages(pages))
    toc_pages = {p for p, lines in page_lines.items() if is_toc_page(lines)}
    votes: Counter = Counter()
    numbered = [(t, n) for t, n in entries if n is not None]
    for title, printed in numbered:
        for k in OFFSET_SEARCH:
            p = printed + k
            if 1 <= p <= total_pages and p not in toc_pages and _find_heading_line(page_lines.get(p, []), title):
                votes[k] += 1
    offset, hits = votes.most_common(1)[0] if votes else (0, 0)
    sections: List[Section] = []
    if numbered and hits * 2 >= len(numbered):
        # Most listed chapters sit where the printed numbers say, once shifted by the front pages.
        for title, printed in numbered:
            start = printed + offset
            if 1 <= start <= total_pages and (not sections or start >= sections[-1]["start_page"]):
                sections.append({"title": _chapter_title(title), "start_page": start})
    else:
        # The numbers do not fit this file (a re-typeset PDF lists the print edition's pages): each listed
        # title is looked for, in order, as a heading at the top of a page after the previous chapter.
        after = 0
        for title, _printed in entries:
            page = next((p for p in sorted(page_lines) if p > after and p not in toc_pages
                         and _find_heading_line(page_lines[p][:TITLE_TOP_LINES], title)), None)
            if page is not None:
                sections.append({"title": _chapter_title(title), "start_page": page})
                after = page
        if len(sections) < TITLE_FOUND_SHARE * len(entries):
            return []
    if len(sections) < 2:
        return []
    # Back parts the contents leaves out (References, Index, Bibliography...) printed as a page's heading
    # after the last listed chapter get their own section.
    listed = {norm_key(s["title"]) for s in sections}
    for page_no in sorted(page_lines):
        if page_no <= sections[-1]["start_page"] or page_no in toc_pages:
            continue
        for line in page_lines[page_no][:2]:
            if named_heading_kind(line) == KIND_BACK and norm_key(line) not in listed:
                sections.append({"title": clean_line(line).rstrip(":"), "start_page": page_no})
                listed.add(norm_key(line))
                break
    return refine_sections(sections, pages, total_pages)


def refine_sections(sections: Sequence[Section], pages: Sequence[PageLines], total_pages: int) -> List[Section]:
    """Completes sections that only have a title and a start page.

    Adds ``kind``, finds each heading on its start page (``start_marker``), and
    when a heading sits part-way down the page lets the previous section run
    onto that page up to the heading (``end_marker``). Pages before the first
    section become a front-matter section.
    """
    page_lines = dict(prepare_pages(pages)) if pages else {}
    ordered = sorted(
        ({**s} for s in sections if s.get("title") and s.get("start_page")), key=lambda s: s["start_page"]
    )
    if not ordered:
        return []

    # A start page given by bookmarks or Claude may be off (Claude counts from the contents page's numbers, or a
    # few pages early): when the heading is not printed there, the nearest page within SNAP_PAGES that prints it
    # (never a contents page, which lists every title) is the start.
    toc_pages = {p for p, lines in page_lines.items() if is_toc_page(lines)}

    def heading_on(page: int, title: str):
        return None if page in toc_pages else _find_heading_line(page_lines.get(page, []), title)

    for sec in ordered:
        start = max(1, min(int(sec["start_page"]), total_pages))
        if page_lines and heading_on(start, sec["title"]) is None:
            for d in range(1, SNAP_PAGES + 1):
                found = next((p for p in (start + d, start - d) if 1 <= p <= total_pages and heading_on(p, sec["title"])),
                             None)
                if found:
                    start = found
                    break
        sec["start_page"] = start
    ordered.sort(key=lambda s: s["start_page"])
    licence = _licence_start(sorted(page_lines.items()))
    if licence and licence["page"] >= max([s["start_page"] for s in ordered if not is_licence_title(s["title"])] or [1]):
        ordered = [s for s in ordered if not is_licence_title(s["title"])]
    else:
        licence = None

    out: List[Section] = []
    if ordered[0]["start_page"] > 1:
        out.append({"title": "Front Matter", "start_page": 1, "kind": KIND_FRONT, "start_marker": "", "mid": False})
    for sec in ordered:
        start = max(1, min(int(sec["start_page"]), total_pages))
        hit = heading_on(start, sec["title"])
        m = _CHAPTER_RE.match(clean_line(sec["title"]))
        out.append({
            "title": clean_line(sec["title"]),
            "start_page": start,
            "kind": sec.get("kind") or classify_title(sec["title"]),
            "chapter_number": sec.get("chapter_number") or (parse_number(m.group(2)) if m else None),
            "start_marker": hit[2] if hit else "",
            "mid": bool(hit and hit[1] >= MID_PAGE_CHARS),
        })

    if licence:
        out.append({"title": licence["label"], "start_page": licence["page"], "kind": KIND_BACK, "chapter_number": None,
                    "start_marker": licence["marker"], "mid": licence["mid"]})
    body_pages = [s["start_page"] for s in out if s["kind"] == KIND_CHAPTER]
    for i, sec in enumerate(out):
        nxt = out[i + 1] if i + 1 < len(out) else None
        if nxt is None:
            sec["end_page"], sec["end_marker"] = total_pages, ""
        elif nxt["mid"] and nxt["start_page"] >= sec["start_page"]:
            sec["end_page"], sec["end_marker"] = nxt["start_page"], nxt["start_marker"]
        else:
            sec["end_page"], sec["end_marker"] = max(sec["start_page"], nxt["start_page"] - 1), ""
        if body_pages:
            if sec["kind"] == KIND_FRONT and sec["start_page"] > max(body_pages):
                sec["kind"] = KIND_BACK
            elif sec["kind"] == KIND_BACK and sec["start_page"] < min(body_pages):
                sec["kind"] = KIND_FRONT
        sec.setdefault("chapter_number", None)
    for sec in out:
        sec.pop("mid", None)
    return out


# ---------------------------------------------------------------------------
# Cutting extracted text at the chapter's own headings
# ---------------------------------------------------------------------------
def _marker_line_index(lines: Sequence[str], marker: List[str], *, reverse: bool = False) -> Optional[int]:
    marker_chars = sum(len(t) for t in marker)
    order = range(len(lines) - 1, -1, -1) if reverse else range(len(lines))
    for i in order:
        have = tokens(lines[i])
        if not have or len(lines[i]) > marker_chars + 160:
            continue
        if have == marker or (marker_chars >= 4 and have[:len(marker)] == marker):
            return i
    return None


def trim_to_markers(text: str, start_marker: str = "", end_marker: str = "") -> str:
    """Cuts ``text`` so it starts at ``start_marker`` and stops before ``end_marker``.

    Both markers are heading lines. A marker that cannot be found leaves that
    side of the text untouched, so this never loses a chapter.
    """
    if not text or not (start_marker or end_marker):
        return text
    lines = text.split("\n")
    start, end = tokens(start_marker), tokens(end_marker)

    if end:
        idx = _marker_line_index(lines, end, reverse=True)
        # Only trust a match in the second half: the next chapter starts on the last page.
        if idx is not None and idx > len(lines) * 0.5:
            lines = lines[:idx]
    if start:
        idx = _marker_line_index(lines, start)
        # Only trust a match near the top: the heading is on the first page.
        if idx is not None and sum(len(ln) for ln in lines[:idx]) <= 4000:
            lines = lines[idx:]
    return "\n".join(lines).strip("\n")


def apply_chapter_heading(text: str, title: str) -> str:
    """Makes the text open with one ``# Title`` heading.

    Leading lines that only repeat part of the title ("## Chapter 1", then
    "## Men Are from Mars") are replaced by that single heading.
    """
    title = clean_line(title)
    if not title:
        return text
    title_key = norm_key(title)
    lines = text.split("\n")
    i = 0
    consumed = 0
    while i < len(lines) and consumed < 5:
        key = norm_key(lines[i].lstrip("#").strip(" *_"))
        if not key:
            i += 1
            continue
        if key in title_key and len(lines[i]) <= len(title) + 40:
            consumed += 1
            i += 1
            continue
        break
    body = "\n".join(lines[i:] if consumed else lines).lstrip("\n")
    return f"# {title}\n\n{body}" if body else f"# {title}\n"
