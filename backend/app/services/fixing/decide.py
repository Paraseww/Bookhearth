"""Deciding a fix: proof or guess.

Claude proposes ``{wrong, right, proof, alternatives, sure}`` (``llm_service.propose``). ``guess_check`` is
the safety net, pure code: Claude saying "sure" never skips a rule. Each rule is a small helper:

- ``lacks_proof``: no proof, no other possible words, or not sure -> picture.
- ``is_layout_or_quote``: a layout or page spot, quotes, a heading or list or table -> picture.
- ``changes_word_count``: words added or dropped (a lost or extra space is fine) -> picture.
- ``touches_number``: a number on either side -> picture.
- ``unknown_name``: a new capitalised word that is not in the guide's names or terms and not the first
  word of a sentence -> picture.
- ``new_words_known``: a new word that is in no chapter text, guide or dictionary -> picture.
- ``typical_slip``: l<->I, 1<->I, 0<->O, rn<->m, cl<->d, vv<->w, one letter changed, added or removed,
  a lost or extra space; anything else -> blind check.

``blind_decision`` compares Claude's blind answer (the proposal is never shown) with the proposal;
``picture_outcome`` reads the picture reply. Outcomes: ``apply``, ``blind``, ``picture``, ``unsure``.
"""
import re
from typing import Any, Dict, List, Optional, Set

from wordfreq import zipf_frequency

APPLY, BLIND, PICTURE, UNSURE, KEEP = "apply", "blind", "picture", "unsure", "keep"
DICT_MIN_ZIPF = 1.5  # the same line text_rules uses for "not a word"
NEAR = 20  # characters around the spot where ``wrong`` may stand
_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*")
_QUOTES = re.compile(r"[\"“”„«»]|(?:^|\s)['‘’]|['‘’](?:\s|$)")
_NUMBER = re.compile(r"^\d[\d.,]*$")
_PAIRS = [("l", "I"), ("1", "I"), ("0", "O"), ("rn", "m"), ("cl", "d"), ("vv", "w"), ("1", "l"), ("0", "o")]


def _words(text: str) -> List[str]:
    return _WORD.findall(text or "")


def _changed(wrong: str, right: str) -> List[str]:
    """The words of ``right`` that ``wrong`` does not have."""
    have = set(_words(wrong))
    return [w for w in _words(right) if w not in have]


def _guide_words(guide: Dict[str, Any]) -> Set[str]:
    out: Set[str] = set()
    for key in ("names", "terms"):
        for entry in guide.get(key) or []:
            out.update(w.lower() for w in _words(str(entry)))
    return out


def lacks_proof(proposal: Dict[str, Any]) -> bool:
    return (not str(proposal.get("proof") or "").strip()
            or not proposal.get("alternatives")
            or proposal.get("sure") is not True)


def is_layout_or_quote(spot: Dict[str, Any], proposal: Dict[str, Any]) -> bool:
    if spot.get("kind") == "layout" or spot.get("page") is not None:
        return True
    for side in (proposal.get("wrong") or "", proposal.get("right") or ""):
        if _QUOTES.search(side) or "#" in side or "\n" in side or "|" in side:
            return True
    return False


def changes_word_count(proposal: Dict[str, Any]) -> bool:
    wrong, right = proposal.get("wrong") or "", proposal.get("right") or ""
    if len(_words(wrong)) == len(_words(right)):
        return False
    return "".join(wrong.split()) != "".join(right.split())  # a lost or extra space is a slip


def touches_number(proposal: Dict[str, Any]) -> bool:
    for side in (proposal.get("wrong") or "", proposal.get("right") or ""):
        if any(_NUMBER.match(token.strip(".,;:!?()")) for token in side.split()):
            return True
    return False


def _sentence_start(text: str, start: int) -> bool:
    before = text[:start].rstrip(" \t")
    return not before or before[-1] in ".!?:\n\"“‘'"


def unknown_name(proposal: Dict[str, Any], spot: Dict[str, Any], guide: Dict[str, Any], text: str) -> bool:
    known = _guide_words(guide)
    right = proposal.get("right") or ""
    first = _words(right)[:1]
    for word in _changed(proposal.get("wrong") or "", right):
        if not word[0].isupper() or word.lower() in known:
            continue
        if [word] == first and _sentence_start(text, spot.get("start", 0)):
            continue
        return True
    return False


def new_words_known(wrong: str, right: str, guide: Dict[str, Any], chapter_text: str) -> bool:
    chapter = {w.lower() for w in _words(chapter_text)}
    guide_words = _guide_words(guide)
    for word in _changed(wrong, right):
        low = word.lower()
        if low in chapter or low in guide_words or zipf_frequency(low, "en") >= DICT_MIN_ZIPF:
            continue
        return False
    return True


def _one_edit(a: str, b: str) -> bool:
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    short, long_ = sorted((a, b), key=len)
    return any(long_[:i] + long_[i + 1:] == short for i in range(len(long_)))


def _pair_slip(a: str, b: str) -> bool:
    for x, y in _PAIRS:
        for src, dst in ((x, y), (y, x)):
            for i in (m.start() for m in re.finditer(re.escape(src), a)):
                if a[:i] + dst + a[i + len(src):] == b:
                    return True
    return False


def typical_slip(wrong: str, right: str) -> bool:
    if "".join(wrong.split()) == "".join(right.split()):
        return wrong != right  # only a space lost or added
    old, new = _words(wrong), _words(right)
    if len(old) != len(new):
        return False
    diff = [(a, b) for a, b in zip(old, new, strict=True) if a != b]
    if len(diff) != 1:
        return False
    a, b = diff[0]
    return _one_edit(a, b) or _one_edit(a.lower(), b.lower()) or _pair_slip(a, b) or _pair_slip(a.lower(), b.lower())


def guess_check(proposal: Dict[str, Any], spot: Dict[str, Any], guide: Dict[str, Any], chapter_text: str) -> str:
    """``"apply"``, ``"blind"``, ``"picture"`` or ``"keep"`` (proven fine, no change) for one proposal. Every rule runs, sure or not."""
    wrong, right = (proposal.get("wrong") or "").strip(), (proposal.get("right") or "").strip()
    start, end = spot.get("start", 0), spot.get("end", 0)
    window = chapter_text[max(0, start - NEAR):end + NEAR]
    if not wrong or not right or wrong not in window:
        return PICTURE
    if wrong == right:  # exactly unchanged: "the text is fine": kept only when the proof says why
        proven = (str(proposal.get("proof") or "").strip() and proposal.get("sure") is True
                  and spot.get("kind") != "layout" and spot.get("page") is None)
        return KEEP if proven else PICTURE
    clean = {**proposal, "wrong": wrong, "right": right}
    if (lacks_proof(clean) or is_layout_or_quote(spot, clean) or changes_word_count(clean)
            or touches_number(clean) or unknown_name(clean, spot, guide, chapter_text)
            or not new_words_known(wrong, right, guide, chapter_text)):
        return PICTURE
    return APPLY if typical_slip(wrong, right) else BLIND


def sentence_with_blank(text: str, spot: Dict[str, Any], wrong: str) -> str:
    """The sentence around the spot with the suspect word replaced by ``___``."""
    start, end = spot.get("start", 0), spot.get("end", 0)
    found = text[start:end].find(wrong) if wrong else -1
    if found >= 0:
        start, end = start + found, start + found + len(wrong)
    left = max((text.rfind(c, 0, start) for c in ".!?\n"), default=-1) + 1
    stops = [i for i in (text.find(c, end) for c in ".!?\n") if i >= 0]
    right = min(stops) + 1 if stops else len(text)
    return " ".join((text[left:start] + "___" + text[end:right]).split())


def _norm(word: Optional[str]) -> str:
    return re.sub(r"[\W_]+", "", (word or "").casefold())


def blind_decision(right: str, blind_word: Optional[str]) -> str:
    """``apply`` when Claude, never shown the proposal, found the same word; else ``picture``."""
    return APPLY if _norm(blind_word) and _norm(blind_word) == _norm(right) else PICTURE


def picture_outcome(reply: Dict[str, Any]) -> str:
    """``apply`` for a sure, clear picture answer with a real change; else ``unsure`` (keep the original)."""
    if reply.get("unclear") or reply.get("sure") is not True:
        return UNSURE
    wrong, right = str(reply.get("wrong") or "").strip(), str(reply.get("right") or "").strip()
    return APPLY if wrong and right and wrong != right else UNSURE
