"""Text to Kokoro phonemes with misaki (Apache-2.0), American English.

misaki's own G2P would load spaCy; Echo reads spaCy's model itself instead (word_types.py), from its models folder
(setup puts it there), so speaking needs no internet and no program file that Windows may block. Unknown words go to ``fallback`` (espeak-ng as a separate
program, see espeak.py). Never imports ``misaki.espeak`` (it would load GPL code into Echo).
"""
import glob
import os
import re
import sys
from types import ModuleType, SimpleNamespace
from typing import Callable, List, Optional

import numpy as np

from app.services.kokoro.spoken import respell
from app.services.kokoro.timing import Token
from app.services.kokoro.word_types import WordTypes, align


def spacy_model_dir(kokoro_dir: str) -> Optional[str]:
    """The unpacked en_core_web_sm folder inside Echo's Kokoro folder (the one holding config.cfg), or None."""
    hits = sorted(glob.glob(os.path.join(kokoro_dir, "spacy", "**", "config.cfg"), recursive=True))
    return os.path.dirname(hits[0]) if hits else None


def _aligned(ours, theirs):
    rows = align(ours, theirs)
    return SimpleNamespace(y2x=SimpleNamespace(data=np.array([i for row in rows for i in row], dtype=int)))


def _misaki():
    """misaki.en names spaCy at its top but needs it only for what Echo does itself: it gets a stand-in."""
    if "misaki.en" not in sys.modules:
        stand_in = ModuleType("spacy")
        stand_in.training = SimpleNamespace(Alignment=SimpleNamespace(from_strings=_aligned))
        before = sys.modules.get("spacy", stand_in)
        sys.modules["spacy"] = stand_in
        try:
            import misaki.en  # noqa: F401
        finally:
            if before is stand_in:
                del sys.modules["spacy"]
            else:
                sys.modules["spacy"] = before
    return sys.modules["misaki.en"]


class Phonemizer:
    """``tokens(text)``: the written tokens of one paragraph with their phonemes."""

    def __init__(self, spacy_model: str, fallback: Optional[Callable] = None):
        en = _misaki()
        g2p = en.G2P.__new__(en.G2P)
        # en.G2P.__init__ (misaki 0.9.4), with Echo's own word types: version None, American, unk "".
        g2p.version = None
        g2p.british = False
        g2p.nlp = WordTypes(spacy_model)
        g2p.lexicon = en.Lexicon(False)
        g2p.fallback = fallback
        g2p.unk = ""
        self._g2p = g2p

    def tokens(self, text: str) -> List[Token]:
        text = text.replace("﻿", "").strip()
        if not text:
            return []
        # spaCy leaves a long dash glued between a quote mark and a word (yet?'—in): spaced, it always splits.
        text = re.sub(r"\s*\u2014\s*", " \u2014 ", text).strip()
        _, tokens = self._g2p(text)
        out = [Token(t.text, t.phonemes or "", bool(t.whitespace)) for t in tokens]
        for token, said in zip(out, respell([t.text for t in out]), strict=True):
            if said is not None:  # the sound changes, the written word stays (see spoken.py)
                _, parts = self._g2p(said)
                token.phonemes = " ".join(p.phonemes for p in parts if p.phonemes)
        return out
