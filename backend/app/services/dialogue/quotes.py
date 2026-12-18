"""Quotes in a chapter's narration paragraphs, numbered Q1..Qn (character voices, 2026-12-17).

Code finds the quotes; Claude only says who speaks each one (never retypes the book). The paragraphs are the
narration's (``listening.script``), after speech preparation, so every quote mark is straight: ``"`` and ``'``.

Rules:
- ``"`` opens at the paragraph start or after a space, an opening bracket, a dash, ``:`` or ``;``, and closes
  otherwise.
- A speech over several paragraphs opens each one with ``"`` and closes only the last: one quote.
- A quote left open when the next paragraph does not start with ``"`` ends with its paragraph.
- The chapter's style is the mark with more complete pairs (books printed with single quotes; one stray ``"``
  never decides it). An apostrophe inside a word (Tom's, don't) and old short forms ('Twas, 'Tis) never open or
  close a single quote. Mistakes are cheap: Claude calls a span that
  is not speech "narrator".
- A quote is ``tagged`` when its paragraph has narration outside the quotes (``"Go," said Tom.``). Quotes in a
  row with no narration in their paragraphs ("Yes." / "No." / "Why?") form an exchange (``exchanges``), sent to
  Claude as one block that starts at the last tagged line before it.
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

BEFORE_CHARS = 200
AFTER_CHARS = 120
_OPENERS = " \t([{—-:;"
# Old short forms that start with an apostrophe ('Twas, 'Tis): never the start of a quote.
_SHORT_FORMS = {"tis", "twas", "twere", "twill", "twould", "twixt", "em", "til", "cause", "neath", "gainst", "bout"}
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass
class Quote:
    q: int
    spans: List[Tuple[int, int, int]] = field(default_factory=list)  # (paragraph, start, end), quote marks included
    text: str = ""
    before: str = ""
    after: str = ""
    tagged: bool = True  # its paragraph has narration (a speaker tag, mostly), not only quotes


def _opens(text: str, i: int) -> bool:
    return i == 0 or text[i - 1] in _OPENERS


def _single_closes(text: str, i: int) -> bool:
    nxt = text[i + 1] if i + 1 < len(text) else ""
    prev = text[i - 1] if i > 0 else ""
    if not prev or prev.isspace():
        return False
    if nxt.isalpha():  # don't, Tom's
        return False
    if prev == "s" and re.match(r" [a-z]", text[i + 1:i + 3]):
        return False  # "the boys' dog": a plural owner
    return True


def _single_opens(text: str, i: int) -> bool:
    nxt = text[i + 1] if i + 1 < len(text) else ""
    word = re.match(r"[A-Za-z]*", text[i + 1:]).group(0).lower()
    if word in _SHORT_FORMS:
        return False
    return _opens(text, i) and (nxt.isupper() or nxt.isdigit() or nxt in "\"'.")


def _marks(text: str, mark: str) -> List[Tuple[int, bool]]:
    """(position, opens) of each quote mark; for ``'`` only the ones that can open or close a quote."""
    out = []
    for m in re.finditer(re.escape(mark), text):
        i = m.start()
        if mark == '"':
            out.append((i, _opens(text, i)))
        elif _single_opens(text, i):
            out.append((i, True))
        elif _single_closes(text, i):
            out.append((i, False))
    return out


def _last_sentence(text: str, limit: int) -> str:
    text = text.strip()
    if not text:
        return ""
    parts = _SENTENCE_END.split(text)
    tail = parts[-1] if parts[-1] else text
    return tail[-limit:].strip()


def find_quotes(paragraphs: List[str]) -> List[Quote]:
    """The chapter's quotes in the style it is printed in: the mark ("double" or 'single') with more complete
    pairs, so one stray mark (an inch sign, a typo) never decides it."""
    if not any('"' in p for p in paragraphs):
        return _find(paragraphs, "'")
    double = _find(paragraphs, '"')
    if not any("'" in p for p in paragraphs):
        return double
    single = _find(paragraphs, "'")
    return single if _closed(single, paragraphs, "'") > _closed(double, paragraphs, '"') else double


def _closed(quotes: List[Quote], paragraphs: List[str], mark: str) -> int:
    """Quotes that end with their closing mark (a pair, not a lone mark)."""
    n = 0
    for q in quotes:
        para, start, end = q.spans[-1]
        if end - start >= 2 and paragraphs[para][end - 1] == mark:
            n += 1
    return n


def _find(paragraphs: List[str], mark: str) -> List[Quote]:
    quotes: List[Quote] = []
    open_q: Optional[Quote] = None
    open_at = 0  # where the open quote's piece starts in the current paragraph

    def close(q: Quote, para: int, end: int) -> None:
        q.spans.append((para, open_at, end))

    for pi, text in enumerate(paragraphs):
        marks = _marks(text, mark)
        if open_q is not None:
            if marks and marks[0] == (0, True):
                marks = marks[1:]  # the speech goes on in this paragraph
                open_at = 0
            else:
                quotes.append(open_q)  # never closed: it ended with its paragraph
                open_q = None
        for i, opens in marks:
            if open_q is None:
                if opens:
                    open_q, open_at = Quote(q=0), i
            else:
                close(open_q, pi, i + 1)
                quotes.append(open_q)
                open_q = None
        if open_q is not None:
            close(open_q, pi, len(text))

    if open_q is not None:
        quotes.append(open_q)

    for n, q in enumerate(quotes, 1):
        q.q = n
        inner = []
        for para, start, end in q.spans:
            piece = paragraphs[para][start:end]
            inner.append(piece.strip().strip(mark).strip())
        q.text = " ".join(p for p in inner if p)
        first_para, first_start, _ = q.spans[0]
        head = paragraphs[first_para][:first_start]
        q.before = _last_sentence(head, BEFORE_CHARS) if head.strip() else (
            _last_sentence(paragraphs[first_para - 1], BEFORE_CHARS) if first_para > 0 else "")
        last_para, _, last_end = q.spans[-1]
        rest = paragraphs[last_para][last_end:]
        nxt = rest.find(mark)
        q.after = (rest[:nxt] if nxt >= 0 else rest).strip()[:AFTER_CHARS].strip()
    narrated = _narrated(paragraphs, quotes)
    for q in quotes:
        q.tagged = any(narrated[para] for para, _, _ in q.spans)
    return quotes


def _narrated(paragraphs: List[str], quotes: List[Quote]) -> List[bool]:
    """For each paragraph: does it have words outside its quotes?"""
    covered: List[List[Tuple[int, int]]] = [[] for _ in paragraphs]
    for q in quotes:
        for para, start, end in q.spans:
            covered[para].append((start, end))
    out = []
    for text, spans in zip(paragraphs, covered, strict=True):
        rest, at = [], 0
        for start, end in sorted(spans):
            rest.append(text[at:start])
            at = max(at, end)
        rest.append(text[at:])
        out.append(bool(re.search(r"\w", "".join(rest))))
    return out


def exchanges(quotes: List[Quote]) -> List[List[Quote]]:
    """The quotes in units, in order: a run of 2 or more untagged quotes in following paragraphs is one unit, led
    by the tagged quote just before it when that one is in the paragraph before (the last line that says who
    speaks); every other quote is a unit of its own."""
    units: List[List[Quote]] = []
    for q in quotes:
        last = units[-1] if units else None
        if (last and not q.tagged and q.spans and last[-1].spans
                and q.spans[0][0] <= last[-1].spans[-1][0] + 1 and (len(last) == 1 or not last[-1].tagged)):
            last.append(q)
        else:
            units.append([q])
    out: List[List[Quote]] = []
    for unit in units:
        if sum(not q.tagged for q in unit) >= 2:
            out.append(unit)
        else:
            out += [[q] for q in unit]
    return out
