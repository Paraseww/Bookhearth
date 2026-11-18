"""Finds broken spots in extracted chapter text, without AI.

PDF extraction (Docling, and OCR for scanned pages) is good but not perfect.
These rules mark the typical mistakes so the reader can underline them and
offer a fix:

- ``garbled``: a word with broken characters (``cafÃ©``, ``stor�y``);
- ``missing_space``: no space after punctuation (``together.Though``, ``telescopes,discovered``);
- ``glued_words``: OCR lost a space between two words (``fromVenus``);
- ``broken_lines``: a sentence split into two paragraphs.

Each issue is anchored to the exact text it covers (``anchor``) inside one
block (paragraph) of the chapter, so the reader can find and underline it.
``missing_space`` and ``broken_lines`` can be fixed by rules (``kind ==
"free"``); the others need AI (``kind == "ai"``).
"""
import hashlib
import re
from collections import Counter
from typing import Any, Dict, List

FREE = "free"
AI = "ai"
KIND = {"garbled": AI, "glued_words": AI, "missing_space": FREE, "broken_lines": FREE}

# too_short: only chapters expected to hold at least this many words, with less than this share.
SHORT_MIN_EXPECTED = 150
SHORT_RATIO = 0.5
# broken_lines: the anchor is the end of the first paragraph, at most this many words.
ANCHOR_WORDS = 8

# Broken characters: replacement char, control codes, private-use glyphs, UTF-8 read as Latin-1.
_BAD_CHAR = re.compile("[�\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f-]|Ã|â€|Â")
# "together.Though" / "telescopes,discovered": punctuation between two words, no space after it.
_MISSING_SPACE = re.compile(r"[a-z]{2}[.?!][A-Z][a-z]|[a-z]{2}[,;:][a-z]{2}")
# "fromVenus": a lowercase word directly followed by a capitalised one.
_GLUED = re.compile(r"[a-z]{3}[A-Z][a-z]{2}")
_NOT_PROSE = ("http", "www.", "@", "/", "\\")
# Blocks that are not plain prose paragraphs.
_STRUCTURED = re.compile(r"^(?:#|\||-|\*|>|\$|```|<!--|\d+[.)]\s)")
_OPEN_END = re.compile(r"[a-z,;-]$")
_LOWER_START = re.compile(r"^[a-z]")


def split_blocks(text: str) -> List[str]:
    """The chapter's blocks (paragraphs, headings, lists, tables), in order."""
    return [b.strip() for b in re.split(r"\n\s*\n", text or "") if b.strip()]


def is_too_short(text: str, expected_words: int, kind: str = "chapter") -> bool:
    """Much less text than the chapter's pages should hold (text was lost in extraction)."""
    if kind != "chapter" or expected_words < SHORT_MIN_EXPECTED:
        return False
    return len((text or "").split()) < SHORT_RATIO * expected_words


def _issue(code: str, block: int, anchor: str, block_text: str) -> Dict[str, Any]:
    digest = hashlib.sha1(f"{code}\x00{anchor}\x00{block_text}".encode("utf-8")).hexdigest()[:12]
    return {"id": digest, "code": code, "kind": KIND[code], "block": block, "anchor": anchor, "prepared": False}


def _word_issues(index: int, block: str, word_counts: Counter) -> List[Dict[str, Any]]:
    found = []
    for word in block.split():
        if _BAD_CHAR.search(word):
            found.append(_issue("garbled", index, word, block))
        elif any(mark in word for mark in _NOT_PROSE):
            continue
        elif _MISSING_SPACE.search(word):
            found.append(_issue("missing_space", index, word, block))
        elif word[:1].islower() and _GLUED.search(word) and word_counts[_bare(word)] < 2:
            # A camel-case word used twice is a name or brand ("sendMoney"), not an OCR slip.
            found.append(_issue("glued_words", index, word, block))
    return found


def _bare(word: str) -> str:
    return word.strip(".,;:!?\"'()[]")


def _is_prose(block: str) -> bool:
    return not _STRUCTURED.match(block)


def find_issues(text: str) -> List[Dict[str, Any]]:
    """Every issue in ``text``, in reading order. ``[]`` for clean text."""
    blocks = split_blocks(text)
    word_counts = Counter(_bare(w) for b in blocks for w in b.split())
    issues: List[Dict[str, Any]] = []
    for index, block in enumerate(blocks):
        if block.startswith("<!--"):
            continue  # Echo's own markers (contents grid)
        issues.extend(_word_issues(index, block, word_counts))
        if index + 1 < len(blocks):
            nxt = blocks[index + 1]
            if _is_prose(block) and _is_prose(nxt) and _OPEN_END.search(block) and _LOWER_START.match(nxt):
                anchor = " ".join(block.split()[-ANCHOR_WORDS:])
                issues.append(_issue("broken_lines", index, anchor, block))
    return issues
