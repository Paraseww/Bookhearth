"""Lines up the words another OCR pass read on the page pictures with the words of the chapter text.

Both page detectors (``ocr_confidence``, ``second_reader``) read the scanned pages again and need
to know which chapter words each word they read stands for. Words are compared normalised: case,
quote style and punctuation other than an inner apostrophe are ignored (``“Don’t,”`` == ``don't``), long dashes between words
split them, and a word hyphenated at a line end is joined again (``exam-`` + ``ple``).
"""
import difflib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Tuple

from app.services.finding.spots import blocks_with_spans

_SPLIT = re.compile(r"[^\s—–]+")  # words: split at spaces and at long dashes
_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "ʹ": "'", "ʺ": '"'})
# Some PDFs store every quote twice through a broken font: the quote, then a modifier prime
# (U+02B9 / U+02BA, which count as letters): ``"ʺwould``, ``It'ʹs``.
_DOUBLED = re.compile(r"(?<=['\"‘’“”])[ʹʺ]")


def norm(word: str) -> str:
    """Lowercase letters, digits and inner apostrophes only: ``“Don’t,”`` -> ``don't``.

    The apostrophe stays so that a lost one ("dont", "Im") is a difference.
    """
    word = _DOUBLED.sub("", word).translate(_QUOTES).lower()
    word = re.sub(r"(?<=\w)'(?=\w)", "\x01", word)
    return re.sub(r"[^\w\x01]|_", "", word).replace("\x01", "'")


@dataclass
class TextWord:
    """A word of the chapter text: ``text[start:end]``, its block number and normalised form."""

    start: int
    end: int
    block: int
    norm: str
    heading: bool = False


@dataclass
class ReadWord:
    """A word read from a page picture, with whatever the reader knows about it (``info``)."""

    text: str
    norm: str
    info: Dict[str, Any] = field(default_factory=dict)


def text_words(text: str) -> List[TextWord]:
    """The chapter's words with spans; Echo's ``<!-- -->`` markers and table rows are left out."""
    words = []
    for index, (b_start, _, block) in enumerate(blocks_with_spans(text)):
        if block.startswith("<!--") or block.startswith("|"):
            continue
        for m in _SPLIT.finditer(block):
            n = norm(m.group())
            if not n or re.fullmatch(r"#{1,6}|[-*+>]|\d+[.)]", m.group()):
                continue  # punctuation only, or a heading / list marker
            core = re.search(r"[\w’'].*[\w’']|[\w]", m.group())
            start = b_start + m.start() + (core.start() if core else 0)
            end = b_start + m.start() + (core.end() if core else len(m.group()))
            words.append(TextWord(start, end, index, n, block.startswith("#")))
    return words


def read_words(lines: List[Tuple[List[str], Dict[str, Any]]]) -> List[ReadWord]:
    """Words of read lines, in order. ``lines`` is ``[(words, info), ...]``, one entry per line.

    A line whose last word ends in a hyphen is joined with the first word of the next line
    (``exam-`` + ``ple``); the joined word keeps the first part's info, with the lower ``conf``.
    Long dashes split words; punctuation-only words are dropped.
    """
    out: List[ReadWord] = []
    pending: Optional[ReadWord] = None
    for words, info in lines:
        pieces = [(m.group(), dict(info, **extra)) for w, extra in _with_info(words, info)
                  for m in _SPLIT.finditer(w)]
        pieces = [(w, i) for w, i in pieces if norm(w)]
        for k, (w, i) in enumerate(pieces):
            if pending is not None:
                joined = pending.text[:-1] + w
                conf = min(c for c in (pending.info.get("conf"), i.get("conf")) if c is not None) \
                    if pending.info.get("conf") is not None or i.get("conf") is not None else None
                info2 = dict(pending.info, conf=conf) if conf is not None else dict(pending.info)
                info2["joined"] = True
                out.append(ReadWord(joined, norm(joined), info2))
                pending = None
                continue
            if k == len(pieces) - 1 and re.search(r"\w-$", w):
                pending = ReadWord(w, norm(w), i)
            else:
                out.append(ReadWord(w, norm(w), i))
    if pending is not None:
        out.append(pending)
    return out


def _with_info(words: List[Any], info: Dict[str, Any]) -> Iterator[Tuple[str, Dict[str, Any]]]:
    """Words are plain strings or ``(word, per-word info)`` pairs."""
    for w in words:
        if isinstance(w, tuple):
            yield w[0], w[1]
        else:
            yield w, {}


def opcodes(read: List[ReadWord], chapter: List[TextWord]) -> List[Tuple[str, int, int, int, int]]:
    """difflib opcodes from the read words (``a``) to the chapter words (``b``)."""
    sm = difflib.SequenceMatcher(None, [w.norm for w in read], [w.norm for w in chapter], autojunk=False)
    return sm.get_opcodes()


def chapter_index(ops: List[Tuple[str, int, int, int, int]]) -> Dict[int, Tuple[int, int]]:
    """For every read word, the chapter word range ``[b1, b2)`` it stands for.

    Equal words map one to one; a replaced run maps every read word in it to the whole chapter
    run; read words with no chapter counterpart map to the empty range at that point.
    """
    where: Dict[int, Tuple[int, int]] = {}
    for op, a1, a2, b1, b2 in ops:
        for n in range(a1, a2):
            where[n] = (b1 + n - a1, b1 + n - a1 + 1) if op == "equal" else (b1, b2)
    return where
