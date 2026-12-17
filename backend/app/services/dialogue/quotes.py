"""Quotes in a chapter's narration paragraphs, numbered Q1..Qn (character voices, 2026-12-17).

Code finds the quotes; Claude only says who speaks each one (never retypes the book). The paragraphs are the
narration's (``listening.script``), after speech preparation, so every quote mark is straight: ``"`` and ``'``.

Rules:
- ``"`` opens at the paragraph start or after a space or an opening bracket/dash, and closes otherwise.
- A speech over several paragraphs opens each one with ``"`` and closes only the last: one quote.
- A quote left open when the next paragraph does not start with ``"`` ends with its paragraph.
- ``'`` quotes are used only when the chapter has no ``"`` at all (books printed with single quotes). An
  apostrophe inside a word (Tom's, don't) never opens or closes one. Mistakes are cheap: Claude calls a span that
  is not speech "narrator".
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

BEFORE_CHARS = 200
AFTER_CHARS = 120
_OPENERS = " \t([{—-"
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass
class Quote:
    q: int
    spans: List[Tuple[int, int, int]] = field(default_factory=list)  # (paragraph, start, end), quote marks included
    text: str = ""
    before: str = ""
    after: str = ""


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
    mark = '"' if any('"' in p for p in paragraphs) else "'"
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
    return quotes
