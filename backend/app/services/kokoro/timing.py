"""Kokoro chunks and word times, adapted from kokoro's KPipeline (Apache-2.0, see LICENSE-misaki.txt).

Kokoro takes at most 510 phonemes per call and returns one duration (in frames) per input id; the ids are the
chunk's phoneme string with a 0 at each end. ``word_times`` turns those durations back into when each written
word starts and ends, exactly as KPipeline.join_timestamps does.
"""
from dataclasses import dataclass
from typing import List, Sequence, Tuple

LIMIT = 510
# Where a too-long chunk may be cut, best first (KPipeline.waterfall_last).
WATERFALL = ("!.?…", ":;", ",—")
BUMPS = (")", "”")
MAGIC_DIVISOR = 80  # half-frames per second: durations count frames of 600 samples at 24 kHz


@dataclass
class Token:
    text: str
    phonemes: str
    whitespace: bool


def phonemes_of(tokens: List[Token]) -> str:
    """The phoneme string Kokoro reads for these tokens (KPipeline.tokens_to_ps)."""
    return "".join(t.phonemes + (" " if t.whitespace else "") for t in tokens).strip()


def _length(tokens: List[Token]) -> int:
    """Phonemes and spaces, the space after the last token included: more text will follow it."""
    return sum(len(t.phonemes) + (1 if t.whitespace else 0) for t in tokens)


def _cut(tokens: List[Token], next_count: int, limit: int) -> int:
    for marks in WATERFALL:
        z = next((i for i, t in reversed(list(enumerate(tokens))) if t.phonemes and t.phonemes in marks), None)
        if z is None:
            continue
        z += 1
        if z < len(tokens) and tokens[z].phonemes in BUMPS:
            z += 1
        if next_count - _length(tokens[:z]) <= limit:
            return z
    return len(tokens)


def chunk_tokens(tokens: List[Token], limit: int = LIMIT) -> List[List[Token]]:
    """Tokens in order, cut into chunks whose phonemes fit ``limit`` (KPipeline.en_tokenize): after a sentence end,
    else a colon/semicolon, else a comma or dash, else before the word that would not fit. A single token longer
    than ``limit`` is cut short."""
    chunks: List[List[Token]] = []
    tks: List[Token] = []
    count = 0
    for t in tokens:
        if len(t.phonemes) > limit:
            t = Token(t.text, t.phonemes[:limit], t.whitespace)
        nxt = t.phonemes + (" " if t.whitespace else "")
        next_count = count + len(nxt.rstrip())
        if next_count > limit and tks:
            z = _cut(tks, next_count, limit)
            chunks.append(tks[:z])
            tks = tks[z:]
            count = _length(tks)
        tks.append(t)
        count += len(nxt)
    if tks:
        chunks.append(tks)
    return chunks


def first_chunk_size(tokens: List[Token], limit: int) -> int:
    """How many tokens a quick first chunk takes: up to the first sentence end when it fits ``limit``
    phonemes, else the usual cut at ``limit``. 0 means "chunk as usual" (a single token too long to cut short)."""
    for i, t in enumerate(tokens):
        if t.phonemes and t.phonemes in WATERFALL[0]:
            z = i + 1
            if z < len(tokens) and tokens[z].phonemes in BUMPS:
                z += 1
            if len(phonemes_of(tokens[:z])) <= limit:
                return z
            break
    if not tokens:
        return 0
    n = len(chunk_tokens(tokens, limit)[0])
    return 0 if n == 1 and len(tokens[0].phonemes) > limit else n


def word_times(chunk: List[Token], durations: Sequence[int]) -> List[Tuple[str, float, float]]:
    """(written word, start s, end s) for every word with letters or digits (KPipeline.join_timestamps)."""
    pred = [int(d) for d in durations]
    out: List[Tuple[str, float, float]] = []
    if not chunk or len(pred) < 3:
        return out
    left = right = 2 * max(0, pred[0] - 3)
    i = 1
    for t in chunk:
        if i >= len(pred) - 1:
            break
        if not t.phonemes:
            if t.whitespace:
                i += 1
                left = right + pred[i]
                right = left + pred[i]
                i += 1
            continue
        j = i + len(t.phonemes)
        if j >= len(pred):
            break
        start = left / MAGIC_DIVISOR
        token_dur = sum(pred[i:j])
        space_dur = pred[j] if t.whitespace else 0
        left = right + (2 * token_dur) + space_dur
        end = left / MAGIC_DIVISOR
        right = left + space_dur
        i = j + (1 if t.whitespace else 0)
        if any(c.isalnum() for c in t.text):
            out.append((t.text, start, end))
    return out
