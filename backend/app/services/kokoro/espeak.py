"""Pronouncing words Kokoro's dictionaries don't know (names such as Dolittle, Puddleby).

espeak-ng is GPL software, so Echo never loads it into its own process: it runs ``espeak-ng`` as a separate
program, one word at a time, and turns the IPA it prints into Kokoro's phoneme letters (misaki's table,
Apache-2.0, see LICENSE-misaki.txt). When espeak-ng is missing or fails, the word is spelled out letter by
letter, so it is never skipped.
"""
import logging
import os
import re
import subprocess
from typing import Callable, Dict, Optional, Tuple

logger = logging.getLogger("echo.voices")

# misaki.espeak.EspeakFallback.E2M (misaki 0.9.4), longest first.
E2M = sorted({
    'ʔˌn̩': 'ʔn', 'ʔn̩': 'ʔn',
    'a^ɪ': 'I', 'a^ʊ': 'W',
    'd^ʒ': 'ʤ',
    'e^ɪ': 'A', 'e': 'A',
    't^ʃ': 'ʧ',
    'ɔ^ɪ': 'Y',
    'ə^l': 'ᵊl',
    'ʲo': 'jo', 'ʲə': 'jə', 'ʲ': '',
    'ɚ': 'əɹ',
    'r': 'ɹ',
    'x': 'k', 'ç': 'k',
    'ɐ': 'ə',
    'ɬ': 'l',
    '̃': '',
}.items(), key=lambda kv: -len(kv[0]))

# Letter names in Kokoro's phoneme letters, for spelling a word out.
LETTERS = {
    'a': 'ˈA', 'b': 'bˈi', 'c': 'sˈi', 'd': 'dˈi', 'e': 'ˈi', 'f': 'ˈɛf', 'g': 'ʤˈi', 'h': 'ˈAʧ',
    'i': 'ˈI', 'j': 'ʤˈA', 'k': 'kˈA', 'l': 'ˈɛl', 'm': 'ˈɛm', 'n': 'ˈɛn', 'o': 'ˈO', 'p': 'pˈi',
    'q': 'kjˈu', 'r': 'ˈɑɹ', 's': 'ˈɛs', 't': 'tˈi', 'u': 'jˈu', 'v': 'vˈi', 'w': 'dˈʌbᵊljˌu',
    'x': 'ˈɛks', 'y': 'wˈI', 'z': 'zˈi',
}

TIMEOUT_S = 5


def to_misaki(ipa: str) -> str:
    """espeak-ng's American IPA (with ``^`` ties) in Kokoro's phoneme letters, as misaki converts it."""
    ps = ipa.strip()
    for old, new in E2M:
        ps = ps.replace(old, new)
    ps = re.sub(r'(\S)̩', r'ᵊ\1', ps).replace(chr(809), '')
    ps = ps.replace('o^ʊ', 'O').replace('ɜːɹ', 'ɜɹ').replace('ɜː', 'ɜɹ').replace('ɪə', 'iə').replace('ː', '')
    ps = ps.replace('o', 'ɔ')  # for espeak < 1.52
    ps = ps.replace('ɾ', 'T').replace('ʔ', 't')
    return ps.replace('^', '')


def spell(word: str) -> Optional[str]:
    """The word spelled out letter by letter, or None when it has no letters."""
    names = [LETTERS[c] for c in word.lower() if c in LETTERS]
    return " ".join(names) or None


_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Windows: no black window of its own


class EspeakProgram:
    """misaki fallback: ``program(token) -> (phonemes, rating)`` for a token with ``.text``."""

    def __init__(self, path: Optional[str], run: Callable[..., subprocess.CompletedProcess] = subprocess.run):
        self.path = path
        self._run = run
        self._cache: Dict[str, Optional[str]] = {}
        self._warned = False

    def _env(self) -> Optional[Dict[str, str]]:
        data = os.path.join(os.path.dirname(self.path or ""), "espeak-ng-data")
        return {**os.environ, "ESPEAK_DATA_PATH": data} if self.path and os.path.isdir(data) else None

    def _warn(self, why: str) -> None:
        if not self._warned:
            self._warned = True
            logger.warning("espeak-ng %s: words Kokoro doesn't know are spelled out instead", why)

    def _ipa(self, word: str) -> Optional[str]:
        if not self.path:
            self._warn("is not installed")
            return None
        if word in self._cache:
            return self._cache[word]
        try:
            done = self._run([self.path, "-q", "--ipa", "--tie=^", "-v", "en-us", "--", word],
                             capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_S, env=self._env(),
                             creationflags=_NO_WINDOW)
            ipa = done.stdout.strip() if done.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError) as e:
            self._warn(f"failed ({e.__class__.__name__})")
            ipa = ""
        self._cache[word] = to_misaki(ipa) if ipa else None
        return self._cache[word]

    def __call__(self, token) -> Tuple[Optional[str], Optional[int]]:
        word = (token.text or "").replace("﻿", "").strip()
        phonemes = self._ipa(word)
        if phonemes:
            return phonemes, 2
        spelled = spell(word)
        return (spelled, 1) if spelled else (None, None)
