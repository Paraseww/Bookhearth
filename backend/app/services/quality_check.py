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
from typing import Any, Dict, List, Tuple

from app.services.text_layer import SCRAMBLED_CHARS

FREE = "free"
AI = "ai"
KIND = {"garbled": AI, "glued_words": AI, "missing_space": FREE, "broken_lines": FREE}
NAMES = {
    "garbled": "Broken characters",
    "glued_words": "Words run together",
    "missing_space": "Missing space",
    "broken_lines": "Sentence split in two",
    "too_short": "Missing text",
}

# too_short: only chapters expected to hold at least this many words, with less than this share.
SHORT_MIN_EXPECTED = 150
SHORT_RATIO = 0.5
# broken_lines: the anchor is the end of the first paragraph, at most this many words.
ANCHOR_WORDS = 8

# Broken characters: replacement char, control codes, private-use glyphs, UTF-8 read as Latin-1,
# and the rare letters a broken font map puts in place of punctuation (``itǯ``).
_BAD_CHAR = re.compile(f"[{SCRAMBLED_CHARS}]|[�\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f-]|Ã|â€|Â")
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


def _issue(code: str, block: int, anchor: str, block_text: str, nth: int = 0) -> Dict[str, Any]:
    """``nth``: which occurrence of the same anchor in the block (keeps ids unique)."""
    key = f"{code}\x00{anchor}\x00{nth}\x00{block_text}"
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
    return {"id": digest, "code": code, "kind": KIND[code], "block": block, "anchor": anchor, "prepared": False}


def _word_issues(index: int, block: str, word_counts: Counter) -> List[Dict[str, Any]]:
    found = []
    seen: Counter = Counter()
    for word in block.split():
        if _BAD_CHAR.search(word):
            code = "garbled"
        elif any(mark in word for mark in _NOT_PROSE):
            continue
        elif _MISSING_SPACE.search(word):
            code = "missing_space"
        elif word[:1].islower() and _GLUED.search(word) and word_counts[_bare(word)] < 2:
            # A camel-case word used twice is a name or brand ("sendMoney"), not an OCR slip.
            code = "glued_words"
        else:
            continue
        found.append(_issue(code, index, word, block, seen[(code, word)]))
        seen[(code, word)] += 1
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


_SPACE_AFTER = re.compile(r"([a-z]{2}[.?!])([A-Z][a-z])|([a-z]{2}[,;:])([a-z]{2})")
_HYPHEN_END = re.compile(r"[A-Za-z]-$")


def free_fix(issue: Dict[str, Any], blocks: List[str]) -> Tuple[int, List[str]]:
    """The rule-based fix for a ``"free"`` issue: ``(blocks replaced, new blocks)``.

    ``blocks`` is ``split_blocks`` of the text the issue was found in.
    Raises ``ValueError`` for issues that need AI.
    """
    i, code = issue["block"], issue["code"]
    if code == "missing_space":
        fixed_anchor = _SPACE_AFTER.sub(lambda m: " ".join(g for g in m.groups() if g), issue["anchor"])
        return 1, [blocks[i].replace(issue["anchor"], fixed_anchor, 1)]
    if code == "broken_lines":
        first, second = blocks[i], blocks[i + 1]
        joined = first[:-1] + second if _HYPHEN_END.search(first) else f"{first} {second}"
        return 2, [joined]
    raise ValueError(f"{code} needs AI")
