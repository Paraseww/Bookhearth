"""Detector 4: words that are not words, and typical OCR slips.

General rules only (no book-specific wording):

- ``non_word``: a lowercase word that is very rare in English (wordfreq ``zipf < 1.5``).
  Capitalised words (names) and words the chapter uses at least twice are left alone.
- ``glued``: a rare lowercase word that splits into two common words (``understandingin``).
- ``pronoun_i``: ``1``, ``l`` or ``T`` read in place of the pronoun ``I`` (``1 am``, ``T'm``, ``lt``, ``lf``).
  Beyond the fixed ``I_FOLLOWERS`` list, ``1`` before any verb-like word (a past form: ``-ed`` on a
  real stem or a common irregular past or base form; or a regular base form whose past form is common and at least as
  common as its ``-s`` form, so nouns like ``point`` or ``book`` don't count), unless a number is
  near, and only where a clause can start: after punctuation, a word like ``and``/``when``/``then``
  (``I_CONTEXT``), or a short phrase opening the sentence with a preposition (``After lunch 1 walked``), never after a label that stands before another number too (``Phase 2`` ... ``Phase 1``).
- ``garbled_run``: three or more letter fragments in a row (1-2 letters, or up to 4 without a vowel),
  at least two of them, and at least half, not real short words (``wh e e e a e``, ``WH M O EN``).
  Initials (``J.``), short words (``I am a``) and, in a mixed-case block, ALL-CAPS acronyms (``TV``,
  ``DVD``) don't count; a run whose junk is only distinct single letters is a letter list (``W A S D``,
  ``x y z``). One spot for the run.
- ``letter_swap``: a rare word that becomes a common one after undoing one typical OCR letter
  confusion (``rnore`` -> ``more``, ``het`` -> ``her``, ``clay`` is safe because it is common).
- ``digit_in_word``: a digit inside a lowercase word (``he1p``), not ordinals or units (``2nd``, ``5km``).
- ``glued`` also covers a common lowercase word glued to a capitalised one (``theHarbour``), when the
  whole token is not a known word (``YouTube``, ``iPhone`` and ``McDonald`` are left alone).
- ``apostrophe``: a lost apostrophe (``dont``, ``Im``, ``theyre``): the form with an apostrophe
  before a final ``m``/``t``/``s``/``d``/``ll``/``re``/``ve`` is over 10x more common.
- ``unreadable``: a token holding U+FFFD, a glyph the PDF has no letter for (math subscripts set in a font
  with a broken letter map: ``𝑞�``, ``𝛣��``). Only the page picture can say what it is.
"""
import re
from collections import Counter
from typing import Any, Dict, Iterator, List, Optional, Tuple

from wordfreq import zipf_frequency

from app.services.finding.spots import WORD, Spot, blocks_with_spans, combine, spot

NAME = "text_rules"

# wordfreq zipf = log10 of uses per billion words (7 = "the", 3 = once per million, 0 = unseen).
RARE_ZIPF = 1.5  # below this a word is treated as not English (about 1 use in 30 million words)
COMMON_ZIPF = 3.0  # both halves of a glued word must be everyday words, so rare pieces don't make a split
SWAP_MAX_ZIPF = 3.5  # letter_swap only looks at uncommon words; everyday words are left alone...
SWAP_MIN_ZIPF = 5.0  # ...whose corrected form is a very common word (top few thousand)...
SWAP_GAIN = 2.5  # ...and over 300x more common than the word as read, so real rare words survive
# The apostrophe form must be this much more common (1.0 = 10x): "dont" / "don't" differ by 1.5, while
# real words that also have an apostrophe form stay below it ("its" / "it's" 0.2, "lets" / "let's" 0.7).
APOSTROPHE_GAIN = 1.0
APOSTROPHE_ENDINGS = ("ll", "re", "ve", "m", "t", "s", "d")

# Typical OCR letter confusions: (as read, meant).
LETTER_SWAPS = (
    ("rn", "m"), ("m", "rn"), ("cl", "d"), ("vv", "w"), ("li", "h"), ("ii", "u"),
    ("t", "r"), ("r", "t"), ("b", "h"), ("h", "b"), ("c", "e"), ("e", "c"),
    ("l", "i"), ("i", "l"), ("n", "u"), ("u", "n"), ("f", "t"), ("t", "f"),
)
# Words that commonly follow the pronoun "I" (English grammar, not any one book).
I_FOLLOWERS = frozenset(
    """am was have had will would can could should shall may might must do did don't didn't can't
    won't wouldn't couldn't shouldn't haven't hadn't wasn't think thought know knew want wanted feel felt
    need needed said say see saw love loved like liked just really also never always still guess mean
    hope wish believe remember get got go went tried try told asked""".split()
)
# Common irregular past forms (English grammar). Forms that are also common nouns or count words after
# a number ("set", "cut", "hit", "shot", "left", "saw", "lay", "won"...) are left out on purpose.
IRREGULAR_PAST = frozenset(
    """arose awoke became began bent bit blew broke brought built bought caught chose came crept dealt dug
    drew drank drove ate fell fed fought found fled flew forgot forgave froze gave grew heard hid held kept knelt
    laid led lent made meant met paid rode rang rose ran sought sold sent shook sang sank sat slept slid spoke
    spent stood stole stuck struck swore swept swam swung took taught tore thought threw understood woke
    wore wept wrote""".split()
)
# Base forms of common irregular verbs, which the "-ed" test can't see; again without the ones that are
# also everyday nouns after a number ("run", "drink", "drive", "draw", "sleep", "fall", "cost"...).
IRREGULAR_BASE = frozenset(
    """arise become begin bring build buy choose come creep dig eat feed fight find flee forget forgive
    freeze give grow hear hide keep kneel lend make mean meet pay seek sell send shake sing sit speak
    spend stand steal swear take teach tell think throw understand weep write""".split()
)
VERB_PAST_ZIPF = 3.0  # a base form counts as a verb when its past form is at least this common...
# ...and at least as common as its "-s" form ("demonstrated" 4.2 >= "demonstrates" 3.9; "pointed" 4.5
# < "points" 5.2, so "1 point" stays a number).
NUMBER_NEAR = 3  # no other number within this many words before, or two after
# Words after which a clause, and so the pronoun "I", can start ("and 1 gave", "when 1 walked",
# "Yesterday 1 met"). Mid-sentence, "1" is flagged only after one of these (or after punctuation), so
# "Phase 1 began", "Group 1 learned" and "won 1 match" keep their number.
I_CONTEXT = frozenset(
    """and but so that when if because then where while which who what how now today yesterday tomorrow
    later soon once finally first also sometimes often""".split()
)
# Prepositions that open a sentence with a short phrase before its subject ("After lunch I walked").
OPENING_PREPOSITIONS = frozenset(
    """in after for at on during before since with from by over through within without throughout until
    across among around behind beside between beyond inside outside under""".split()
)
# Nouns that stand before a number ("on page 1", "in step 1"): an opening phrase ending in one keeps "1".
NUMBER_NEIGHBOURS = frozenset(
    """page chapter step part day week year level verse line version figure table item rule point grade size
    number""".split()
)
OPENING_MAX_WORDS = 4  # the opening phrase, preposition included, is at most this many words

# Real English words of one or two letters, and short words / abbreviations without a vowel.
SHORT_WORDS = frozenset(
    """a i o am an as at be by do go he hi if in is it me my no of oh ok on or ox so to up us we ah eh ha
    ye yo ma pa ax lo ow uh um hm mm hmm shh mr mrs ms dr st jr sr vs mph pp""".split()
)
GARBLED_RUN_MIN = 3  # tokens in a run of letter fragments...
GARBLED_JUNK_MIN = 2  # ...of which at least this many (and at least half) are not real short words
_INITIAL = re.compile(r"[A-Z]\.")
_I_LOOKALIKE = re.compile(r"[lT1|][’'](?:m|ll|ve|d)|[lT][ftm]")
_DIGIT_IN_WORD = re.compile(r"[a-z]\d|\d[a-z]")
_ORDINAL_OR_UNIT = re.compile(r"\d+(?:st|nd|rd|th|s|am|pm|km|kg|cm|mm|ml|lb|lbs|k|m|g|x|d|h|min)", re.I)
_EDGE = "\"'“”‘’()[]{}<>*_.,;:!?…—–-·•"
_NOT_PROSE = ("http", "www.", "@", "/", "\\", "{{")
_MARKER = re.compile(r"#{1,6}|[-*+>|]|\d+[.)]")


def _zipf(word: str) -> float:
    return zipf_frequency(word.lower(), "en")


def _words(text: str) -> Iterator[Tuple[int, int, str]]:
    """``(start, end, core word)`` for every word of the prose, punctuation stripped."""
    for b_start, _, block in blocks_with_spans(text):
        if block.startswith("<!--") or block.startswith("|"):
            continue  # Echo's markers and tables
        for m in re.finditer(r"\S+", block):
            raw = m.group()
            if _MARKER.fullmatch(raw) or any(mark in raw for mark in _NOT_PROSE):
                continue
            core = raw.strip(_EDGE)
            if not core:
                continue
            start = b_start + m.start() + raw.index(core)
            yield start, start + len(core), core


def _bare(word: str) -> str:
    """Lowercase, curly apostrophe made straight, possessive dropped."""
    word = word.lower().replace("’", "'")
    return word[:-2] if word.endswith("'s") else word


def _is_lower_word(word: str) -> bool:
    return bool(re.fullmatch(r"[a-z]+(?:['’][a-z]+)?", word))


def _glued_split(word: str) -> Optional[Tuple[str, str]]:
    best, best_score = None, 0.0
    for i in range(1, len(word)):
        left, right = word[:i], word[i:]
        if min(len(left), len(right)) < 2 and "a" not in (left, right):
            continue
        low = min(_zipf(left), _zipf(right))
        if low >= COMMON_ZIPF and low > best_score:
            best, best_score = (left, right), low
    return best


def _letter_swap(word: str) -> Optional[str]:
    here = _zipf(word)
    if here >= SWAP_MAX_ZIPF:
        return None
    for read, meant in LETTER_SWAPS:
        for m in re.finditer(re.escape(read), word):
            candidate = word[: m.start()] + meant + word[m.end():]
            there = _zipf(candidate)
            if there >= SWAP_MIN_ZIPF and there >= here + SWAP_GAIN:
                return candidate
    return None


def _apostrophe(word: str) -> Optional[str]:
    """The word with its lost apostrophe put back, when that form is far more common."""
    if not word.isalpha():
        return None
    here = _zipf(word)
    for ending in APOSTROPHE_ENDINGS:
        if len(word) > len(ending) and word.lower().endswith(ending):
            candidate = f"{word[: -len(ending)]}'{word[-len(ending):]}"
            if _zipf(candidate) >= here + APOSTROPHE_GAIN:
                return candidate
    return None


def _capital_glued(word: str) -> Optional[Tuple[str, str]]:
    """``theHarbour`` -> (``the``, ``Harbour``): a common lowercase word glued to a capitalised one."""
    m = re.fullmatch(r"([a-z]+)([A-Z][a-z]+)", word)
    if not m or _zipf(word) >= RARE_ZIPF:
        return None
    left, right = m.groups()
    if _zipf(left) >= COMMON_ZIPF and (len(left) >= 2 or left == "a"):
        return left, right
    return None


def _past_forms(word: str) -> List[str]:
    forms = [word + "ed", word + "d" if word.endswith("e") else "", word + word[-1] + "ed"]
    if word.endswith("y") and word[-2:-1] not in "aeiou":
        forms.append(word[:-1] + "ied")
    return [f for f in forms if f]


def _verb_like(word: str) -> bool:
    """A lowercase word that reads as a verb form after the pronoun ``I``."""
    if not re.fullmatch(r"[a-z]+", word):
        return False
    if word in I_FOLLOWERS or word in IRREGULAR_PAST or word in IRREGULAR_BASE:
        return True
    if word.endswith("ed") and len(word) >= 4 and _zipf(word) >= COMMON_ZIPF:
        stems = (word[:-2], word[:-1], word[:-3], word[:-3] + "y")
        return any(len(stem) >= 3 and _zipf(stem) >= COMMON_ZIPF for stem in stems)
    past = max(_zipf(form) for form in _past_forms(word))
    return past >= VERB_PAST_ZIPF and past >= _zipf(word + "s")


def _after_opening_phrase(text: str, words: List[Tuple[int, int, str]], i: int) -> bool:
    """Word ``i`` follows a short phrase opening its sentence with a preposition ("For many years 1 ..."):
    at most ``OPENING_MAX_WORDS`` words, no punctuation, no verb-like word, not ending in a capitalised
    word (``In Room 1``) or a number-neighbour noun (``On page 1``): those are numbers."""
    j = i - 1
    while j > 0 and not text[words[j - 1][1]:words[j][0]].strip():
        j -= 1
    if j > 0 and not re.search(r"[.!?]|\n\s*\n", text[words[j - 1][1]:words[j][0]]):
        return False  # the phrase must open a sentence (or a block)
    phrase = [w for _, _, w in words[j:i]]
    return (len(phrase) <= OPENING_MAX_WORDS and phrase[0].lower() in OPENING_PREPOSITIONS
            and not phrase[-1][:1].isupper() and phrase[-1].lower() not in NUMBER_NEIGHBOURS and not any(_verb_like(w.lower()) for w in phrase[1:]))


def _number_labels(words: List[Tuple[int, int, str]]) -> Counter:
    """Capitalised words standing before a number (``Phase 2``), with how often they do."""
    return Counter(w for (_, _, w), (_, _, n) in zip(words, words[1:], strict=False)
                   if w[:1].isupper() and n.isdigit())


def _pronoun_one(text: str, words: List[Tuple[int, int, str]], i: int, labels: Counter) -> Optional[str]:
    """``1`` read for ``I`` before a verb-like word, where a clause can start and no number is near."""
    if words[i][2] != "1" or i + 1 >= len(words) or text[words[i][1]:words[i + 1][0]] != " ":
        return None
    nxt = words[i + 1][2]
    if not _verb_like(nxt):
        return None
    near = words[max(0, i - NUMBER_NEAR):i] + words[i + 1:i + 3]
    if any(re.search(r"\d", w) for _, _, w in near):
        return None
    if i > 0 and text[words[i - 1][1]:words[i][0]].strip() == "":
        prev = words[i - 1][2]
        if labels[prev] > 1:
            return None  # "Phase" is a label when it stands before another number elsewhere
        if prev.lower() not in I_CONTEXT and not _after_opening_phrase(text, words, i):
            return None
    return f"pronoun_i: '1' where 'I' fits (before '{nxt}')"


def _is_fragment(core: str) -> bool:
    return core.isalpha() and (len(core) <= 2 or (len(core) <= 4 and not re.search(r"[aeiouyAEIOUY]", core)))


def _garbled_runs(text: str) -> List[Tuple[int, int]]:
    """``(start, end)`` of each run of letter fragments that is not made of real short words."""
    runs = []
    for b_start, _, block in blocks_with_spans(text):
        if block.startswith("<!--") or block.startswith("|"):
            continue
        mixed_case = bool(re.search(r"[a-z]", block))
        run: List[Tuple[int, int, bool]] = []
        for m in [*re.finditer(r"\S+", block), None]:
            core = m.group().strip(_EDGE) if m else ""
            if m and core and _is_fragment(core):
                acronym = mixed_case and len(core) >= 2 and core.isupper()  # TV, DVD; not in a caps heading
                junk = core.lower() not in SHORT_WORDS and not _INITIAL.fullmatch(m.group()) and not acronym
                start = b_start + m.start() + m.group().index(core)
                run.append((start, start + len(core), junk))
                continue
            if m and _MARKER.fullmatch(m.group()) and not run:
                continue  # a heading or list marker before the run
            while run and not run[0][2]:
                run.pop(0)  # real short words at the edges belong to the sentence
            while run and not run[-1][2]:
                run.pop()
            junk = sum(j for _, _, j in run)
            junk_tokens = [text[a:b].lower() for a, b, j in run if j]
            letter_list = all(len(t) == 1 for t in junk_tokens) and len(set(junk_tokens)) == len(junk_tokens)
            if not letter_list and len(run) >= GARBLED_RUN_MIN and junk >= GARBLED_JUNK_MIN and 2 * junk >= len(run):
                runs.append((run[0][0], run[-1][1]))
            run = []
    return runs


def _check(word: str, next_word: str, seen: int) -> Optional[str]:
    """The reason ``word`` looks wrong, or ``None``."""
    if word == "1" and next_word.lower() in I_FOLLOWERS:
        return f"pronoun_i: '1' where 'I' fits (before '{next_word}')"
    if _I_LOOKALIKE.fullmatch(word):
        return f"pronoun_i: '{word}' looks like 'I' misread"
    if _DIGIT_IN_WORD.search(word) and not _ORDINAL_OR_UNIT.fullmatch(word) and word == word.lower():
        return f"digit_in_word: digit inside '{word}'"
    restored = _apostrophe(word)
    if restored:
        return f"apostrophe: '{word}' may be '{restored}'"
    if seen >= 2:
        return None
    split = _capital_glued(word)
    if split:
        return f"glued: '{word}' looks like '{split[0]} {split[1]}'"
    if not _is_lower_word(word):
        return None
    rare = _zipf(word) < RARE_ZIPF
    # One OCR letter slip is a more specific explanation than two glued words ("rnore": "more", not "rn ore").
    swap = _letter_swap(word)
    if swap:
        return f"letter_swap: '{word}' may be '{swap}'"
    if rare:
        split = _glued_split(word)
        if split:
            return f"glued: '{word}' looks like '{split[0]} {split[1]}'"
        return f"non_word: '{word}' is not a known word"
    return None


_UNREADABLE = re.compile(r"[^\s\ufffd]*\ufffd[^\s]*")


def find(text: str, context: Dict[str, Any]) -> List[Spot]:
    """Word-level suspects in ``text`` (chapter markdown). ``context`` is unused."""
    words = list(_words(text))
    counts = Counter(_bare(w) for _, _, w in words)
    runs = _garbled_runs(text)
    labels = _number_labels(words)
    spots = [spot(s, e, WORD, NAME, f"garbled_run: letter fragments '{text[s:e]}'") for s, e in runs]
    spots += [spot(m.start(), m.end(), WORD, NAME, f"unreadable: '{m.group()}' holds a character the PDF could not name")
              for m in _UNREADABLE.finditer(text)]
    for i, (start, end, word) in enumerate(words):
        if any(s <= start and end <= e for s, e in runs):
            continue  # one spot for the whole run
        next_word = words[i + 1][2] if i + 1 < len(words) else ""
        reason = _check(word, next_word, counts[_bare(word)]) or _pronoun_one(text, words, i, labels)
        if reason:
            spots.append(spot(start, end, WORD, NAME, reason))
    return combine(spots)
