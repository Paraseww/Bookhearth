"""Text to Kokoro phonemes with misaki (Apache-2.0), American English.

misaki's own G2P would download spaCy's model at first use; Echo loads it from its models folder instead
(setup puts it there), so speaking needs no internet. Unknown words go to ``fallback`` (espeak-ng as a separate
program, see espeak.py). Never imports ``misaki.espeak`` (it would load GPL code into Echo).
"""
import glob
import os
import re
from typing import Callable, List, Optional

from app.services.kokoro.spoken import respell
from app.services.kokoro.timing import Token


def spacy_model_dir(kokoro_dir: str) -> Optional[str]:
    """The unpacked en_core_web_sm folder inside Echo's Kokoro folder (the one holding config.cfg), or None."""
    hits = sorted(glob.glob(os.path.join(kokoro_dir, "spacy", "**", "config.cfg"), recursive=True))
    return os.path.dirname(hits[0]) if hits else None


class Phonemizer:
    """``tokens(text)``: the written tokens of one paragraph with their phonemes."""

    def __init__(self, spacy_model: str, fallback: Optional[Callable] = None):
        import spacy
        from misaki import en

        g2p = en.G2P.__new__(en.G2P)
        # en.G2P.__init__ (misaki 0.9.4), with spaCy loaded from a folder: version None, American, unk "".
        g2p.version = None
        g2p.british = False
        g2p.nlp = spacy.load(spacy_model, enable=["tok2vec", "tagger"])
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
