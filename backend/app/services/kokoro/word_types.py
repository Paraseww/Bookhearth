"""Splits a text into words and names each word's type (noun, past tense...), exactly as spaCy does with its small
English model, but in plain Python and NumPy.

misaki needs the types to choose between two sounds of one word ("I read it" / "I will read it"). spaCy's own
program files are not signed, and Windows (Smart App Control) blocks some of them: then Echo had no voice at all.
This reads the same model files, so the answers are the same. The steps are adapted from spaCy 3.8 and
thinc 8.3 (MIT, Copyright (C) 2016-2024 ExplosionAI GmbH and others, see LICENSE-spacy.txt).
"""
import json
import os
import re
import struct
from collections import defaultdict
from typing import Dict, List, NamedTuple, Optional, Tuple

import numpy as np

_ORTH, _NORM = 65, 67  # spaCy's numbers for "how it is written" and "its plain form"
_M64 = 0xFFFFFFFFFFFFFFFF

# Words spaCy has fixed numbers for (1, 2, 3...); every other word's number is a hash of its letters.
_SYMBOLS = {name: i for i, name in enumerate("""
IS_ALPHA IS_ASCII IS_DIGIT IS_LOWER IS_PUNCT IS_SPACE IS_TITLE IS_UPPER LIKE_URL LIKE_NUM LIKE_EMAIL IS_STOP
IS_OOV_DEPRECATED IS_BRACKET IS_QUOTE IS_LEFT_PUNCT IS_RIGHT_PUNCT IS_CURRENCY FLAG19 FLAG20 FLAG21 FLAG22 FLAG23
FLAG24 FLAG25 FLAG26 FLAG27 FLAG28 FLAG29 FLAG30 FLAG31 FLAG32 FLAG33 FLAG34 FLAG35 FLAG36 FLAG37 FLAG38 FLAG39
FLAG40 FLAG41 FLAG42 FLAG43 FLAG44 FLAG45 FLAG46 FLAG47 FLAG48 FLAG49 FLAG50 FLAG51 FLAG52 FLAG53 FLAG54 FLAG55
FLAG56 FLAG57 FLAG58 FLAG59 FLAG60 FLAG61 FLAG62 FLAG63 ID ORTH LOWER NORM SHAPE PREFIX SUFFIX LENGTH CLUSTER
LEMMA POS TAG DEP ENT_IOB ENT_TYPE HEAD SENT_START SPACY PROB LANG ADJ ADP ADV AUX CONJ CCONJ DET INTJ NOUN NUM
PART PRON PROPN PUNCT SCONJ SYM VERB X EOL SPACE DEPRECATED001 DEPRECATED002 DEPRECATED003 DEPRECATED004
DEPRECATED005 DEPRECATED006 DEPRECATED007 DEPRECATED008 DEPRECATED009 DEPRECATED010 DEPRECATED011 DEPRECATED012
DEPRECATED013 DEPRECATED014 DEPRECATED015 DEPRECATED016 DEPRECATED017 DEPRECATED018 DEPRECATED019 DEPRECATED020
DEPRECATED021 DEPRECATED022 DEPRECATED023 DEPRECATED024 DEPRECATED025 DEPRECATED026 DEPRECATED027 DEPRECATED028
DEPRECATED029 DEPRECATED030 DEPRECATED031 DEPRECATED032 DEPRECATED033 DEPRECATED034 DEPRECATED035 DEPRECATED036
DEPRECATED037 DEPRECATED038 DEPRECATED039 DEPRECATED040 DEPRECATED041 DEPRECATED042 DEPRECATED043 DEPRECATED044
DEPRECATED045 DEPRECATED046 DEPRECATED047 DEPRECATED048 DEPRECATED049 DEPRECATED050 DEPRECATED051 DEPRECATED052
DEPRECATED053 DEPRECATED054 DEPRECATED055 DEPRECATED056 DEPRECATED057 DEPRECATED058 DEPRECATED059 DEPRECATED060
DEPRECATED061 DEPRECATED062 DEPRECATED063 DEPRECATED064 DEPRECATED065 DEPRECATED066 DEPRECATED067 DEPRECATED068
DEPRECATED069 DEPRECATED070 DEPRECATED071 DEPRECATED072 DEPRECATED073 DEPRECATED074 DEPRECATED075 DEPRECATED076
DEPRECATED077 DEPRECATED078 DEPRECATED079 DEPRECATED080 DEPRECATED081 DEPRECATED082 DEPRECATED083 DEPRECATED084
DEPRECATED085 DEPRECATED086 DEPRECATED087 DEPRECATED088 DEPRECATED089 DEPRECATED090 DEPRECATED091 DEPRECATED092
DEPRECATED093 DEPRECATED094 DEPRECATED095 DEPRECATED096 DEPRECATED097 DEPRECATED098 DEPRECATED099 DEPRECATED100
DEPRECATED101 DEPRECATED102 DEPRECATED103 DEPRECATED104 DEPRECATED105 DEPRECATED106 DEPRECATED107 DEPRECATED108
DEPRECATED109 DEPRECATED110 DEPRECATED111 DEPRECATED112 DEPRECATED113 DEPRECATED114 DEPRECATED115 DEPRECATED116
DEPRECATED117 DEPRECATED118 DEPRECATED119 DEPRECATED120 DEPRECATED121 DEPRECATED122 DEPRECATED123 DEPRECATED124
DEPRECATED125 DEPRECATED126 DEPRECATED127 DEPRECATED128 DEPRECATED129 DEPRECATED130 DEPRECATED131 DEPRECATED132
DEPRECATED133 DEPRECATED134 DEPRECATED135 DEPRECATED136 DEPRECATED137 DEPRECATED138 DEPRECATED139 DEPRECATED140
DEPRECATED141 DEPRECATED142 DEPRECATED143 DEPRECATED144 DEPRECATED145 DEPRECATED146 DEPRECATED147 DEPRECATED148
DEPRECATED149 DEPRECATED150 DEPRECATED151 DEPRECATED152 DEPRECATED153 DEPRECATED154 DEPRECATED155 DEPRECATED156
DEPRECATED157 DEPRECATED158 DEPRECATED159 DEPRECATED160 DEPRECATED161 DEPRECATED162 DEPRECATED163 DEPRECATED164
DEPRECATED165 DEPRECATED166 DEPRECATED167 DEPRECATED168 DEPRECATED169 DEPRECATED170 DEPRECATED171 DEPRECATED172
DEPRECATED173 DEPRECATED174 DEPRECATED175 DEPRECATED176 DEPRECATED177 DEPRECATED178 DEPRECATED179 DEPRECATED180
DEPRECATED181 DEPRECATED182 DEPRECATED183 DEPRECATED184 DEPRECATED185 DEPRECATED186 DEPRECATED187 DEPRECATED188
DEPRECATED189 DEPRECATED190 DEPRECATED191 DEPRECATED192 DEPRECATED193 DEPRECATED194 DEPRECATED195 DEPRECATED196
DEPRECATED197 DEPRECATED198 DEPRECATED199 DEPRECATED200 DEPRECATED201 DEPRECATED202 DEPRECATED203 DEPRECATED204
DEPRECATED205 DEPRECATED206 DEPRECATED207 DEPRECATED208 DEPRECATED209 DEPRECATED210 DEPRECATED211 DEPRECATED212
DEPRECATED213 DEPRECATED214 DEPRECATED215 DEPRECATED216 DEPRECATED217 DEPRECATED218 DEPRECATED219 DEPRECATED220
DEPRECATED221 DEPRECATED222 DEPRECATED223 DEPRECATED224 DEPRECATED225 DEPRECATED226 DEPRECATED227 DEPRECATED228
DEPRECATED229 DEPRECATED230 DEPRECATED231 DEPRECATED232 DEPRECATED233 DEPRECATED234 DEPRECATED235 DEPRECATED236
DEPRECATED237 DEPRECATED238 DEPRECATED239 DEPRECATED240 DEPRECATED241 DEPRECATED242 DEPRECATED243 DEPRECATED244
DEPRECATED245 DEPRECATED246 DEPRECATED247 DEPRECATED248 DEPRECATED249 DEPRECATED250 DEPRECATED251 DEPRECATED252
DEPRECATED253 DEPRECATED254 DEPRECATED255 DEPRECATED256 DEPRECATED257 DEPRECATED258 DEPRECATED259 DEPRECATED260
DEPRECATED261 DEPRECATED262 DEPRECATED263 DEPRECATED264 DEPRECATED265 DEPRECATED266 DEPRECATED267 DEPRECATED268
DEPRECATED269 DEPRECATED270 DEPRECATED271 DEPRECATED272 DEPRECATED273 DEPRECATED274 DEPRECATED275 DEPRECATED276
PERSON NORP FACILITY ORG GPE LOC PRODUCT EVENT WORK_OF_ART LANGUAGE LAW DATE TIME PERCENT MONEY QUANTITY ORDINAL
CARDINAL acomp advcl advmod agent amod appos attr aux auxpass cc ccomp complm conj cop csubj csubjpass dep det
dobj expl hmod hyph infmod intj iobj mark meta neg nmod nn npadvmod nsubj nsubjpass num number oprd obj obl
parataxis partmod pcomp pobj poss possessive preconj prep prt punct quantmod relcl rcmod root xcomp acl ENT_KB_ID
MORPH ENT_ID IDX _
""".split(), 1)}

_BASE_NORMS = {
    "'s": "'s", "'S": "'s", "’s": "'s", "’S": "'s", "’": "'", "‘": "'", "´": "'", "`": "'",
    "”": '"', "“": '"', "''": '"', "``": '"', "´´": '"', "„": '"', "»": '"', "«": '"', "‘‘": '"', "’’": '"',
    "？": "?", "！": "!", "，": ",", "；": ";", "：": ":", "。": ".", "।": ".", "…": "...",
    "—": "-", "–": "-", "--": "-", "---": "-", "——": "-",
    "€": "$", "£": "$", "¥": "$", "฿": "$", "US$": "$", "C$": "$", "A$": "$", "₺": "$", "₹": "$", "৳": "$",
    "₩": "$", "Mex$": "$", "₣": "$", "E£": "$",
}


class Word(NamedTuple):
    text: str
    tag_: str
    whitespace_: str


def unpack(data: bytes):
    """Reads msgpack, the format of the model's files."""
    at = 0

    def take(n):
        nonlocal at
        at += n
        return data[at - n:at]

    def number(fmt):
        return struct.unpack(">" + fmt, take(struct.calcsize(fmt)))[0]

    def text(n):
        return take(n).decode("utf-8")

    def items(n):
        return [value() for _ in range(n)]

    def pairs(n):
        return {value(): value() for _ in range(n)}

    kinds = {
        0xC0: lambda: None, 0xC2: lambda: False, 0xC3: lambda: True,
        0xC4: lambda: take(number("B")), 0xC5: lambda: take(number("H")), 0xC6: lambda: take(number("I")),
        0xCA: lambda: number("f"), 0xCB: lambda: number("d"),
        0xCC: lambda: number("B"), 0xCD: lambda: number("H"), 0xCE: lambda: number("I"), 0xCF: lambda: number("Q"),
        0xD0: lambda: number("b"), 0xD1: lambda: number("h"), 0xD2: lambda: number("i"), 0xD3: lambda: number("q"),
        0xD9: lambda: text(number("B")), 0xDA: lambda: text(number("H")), 0xDB: lambda: text(number("I")),
        0xDC: lambda: items(number("H")), 0xDD: lambda: items(number("I")),
        0xDE: lambda: pairs(number("H")), 0xDF: lambda: pairs(number("I")),
    }

    def value():
        kind = take(1)[0]
        if kind < 0x80:
            return kind
        if kind < 0x90:
            return pairs(kind & 15)
        if kind < 0xA0:
            return items(kind & 15)
        if kind < 0xC0:
            return text(kind & 31)
        if kind >= 0xE0:
            return kind - 256
        return kinds[kind]()

    return value()


def _array(packed: dict) -> np.ndarray:
    packed = {k.decode() if isinstance(k, bytes) else k: v for k, v in packed.items()}
    kind = packed["type"]
    return np.frombuffer(packed["data"], dtype=kind.decode() if isinstance(kind, bytes) else kind).reshape(
        packed["shape"])


def word_id(word: str) -> int:
    """spaCy's number for a word (MurmurHash64A of its UTF-8 letters, seed 1)."""
    if not word:
        return 0
    if word in _SYMBOLS:
        return _SYMBOLS[word]
    data = word.encode("utf-8", "surrogatepass")
    m = 0xC6A4A7935BD1E995
    h = 1 ^ (len(data) * m & _M64)
    whole = len(data) & ~7
    for (k,) in struct.iter_unpack("<Q", data[:whole]):
        k = k * m & _M64
        k = (k ^ k >> 47) * m & _M64
        h = (h ^ k) * m & _M64
    if len(data) > whole:
        h = (h ^ int.from_bytes(data[whole:], "little")) * m & _M64
    h = (h ^ h >> 47) * m & _M64
    return h ^ h >> 47


def _rows(ids: np.ndarray, seed: int, size: int) -> np.ndarray:
    """The four table rows of every number in ``ids`` (thinc's MurmurHash3 for one 64-bit number)."""
    u = np.uint64

    def mix(h):
        h = (h ^ h >> u(33)) * u(0xFF51AFD7ED558CCD)
        h = (h ^ h >> u(33)) * u(0xC4CEB9FE1A85EC53)
        return h ^ h >> u(33)

    h1 = ids * u(0x87C37B91114253D5)
    h1 = (h1 << u(31) | h1 >> u(33)) * u(0x4CF5AD432745937F)
    h1 = h1 ^ u(seed) ^ u(8)
    h2 = np.full_like(ids, seed ^ 8)
    h1 = h1 + h2
    h2 = h2 + h1
    h1, h2 = mix(h1), mix(h2)
    h1 = h1 + h2
    h2 = h2 + h1
    low = u(0xFFFFFFFF)
    return np.stack([h1 & low, h1 >> u(32), h2 & low, h2 >> u(32)], axis=1) % u(size)


def _shape(word: str) -> str:
    """"Apple's" -> "Xxxxx'x": capitals, small letters and digits, at most four of a kind in a row."""
    if len(word) >= 100:
        return "LONG"
    out, last, seq = [], "", 0
    for c in word:
        kind = ("X" if c.isupper() else "x") if c.isalpha() else "d" if c.isdigit() else c
        seq = seq + 1 if kind == last else 0
        last = kind
        if seq < 4:
            out.append(kind)
    return "".join(out)


class _Splitter:
    """spaCy's tokenizer: (written, plain form or None) for every word, and whether a space follows."""

    def __init__(self, rules: dict):
        self._prefix = re.compile(rules["prefix_search"]).search
        self._suffix = re.compile(rules["suffix_search"]).search
        self._infix = re.compile(rules["infix_finditer"]).finditer
        self._url = re.compile(rules["url_match"]).match
        self._special = {text: [(p[_ORTH], p.get(_NORM)) for p in parts]
                         for text, parts in rules["exceptions"].items()}
        self._found: Dict[str, list] = {}
        # Special words that the rules cut into pieces, like ":)" -> ":" ")", put together again afterwards.
        self._pieces: Dict[str, List[Tuple[str, ...]]] = defaultdict(list)
        for text in self._special:
            if " " in text or self._prefix(text) or self._suffix(text) or next(self._infix(text), None):
                pieces = tuple(w for (w, _), _ in self._cut(text, False))
                if pieces:
                    self._pieces[pieces[0]].append(pieces)

    def __call__(self, text: str) -> list:
        return self._join_specials(self._cut(text, True))

    def _cut(self, text: str, specials: bool) -> list:
        out: list = []
        if not text:
            return out
        start, in_space = 0, text[0].isspace()
        for i, c in enumerate(text):
            if c.isspace() == in_space:
                continue
            if start < i:
                out.extend([w, False] for w in self._chunk(text[start:i], specials))
            if c == " ":
                if out:
                    out[-1][1] = True
                start = i + 1
            else:
                start = i
            in_space = not in_space
        if start < len(text):
            out.extend([w, False] for w in self._chunk(text[start:], specials))
            out[-1][1] = text[-1] == " " and not in_space
        return out

    def _chunk(self, chunk: str, specials: bool) -> list:
        if not specials:
            return self._split(chunk, False)
        if chunk in self._special:
            return self._special[chunk]
        if chunk not in self._found:
            if len(self._found) > 20000:
                self._found.clear()
            self._found[chunk] = self._split(chunk, True)
        return self._found[chunk]

    def _split(self, s: str, specials: bool) -> list:
        special = self._special if specials else {}
        before, after = [], []
        size = 0
        while s and len(s) != size:
            if s in special:
                break
            size = len(s)
            found = self._prefix(s)
            pre = found.end() - found.start() if found else 0
            if pre and s[pre:] in special:
                before.append(s[:pre])
                s = s[pre:]
                break
            found = self._suffix(s[pre:])
            suf = found.end() - found.start() if found else 0
            if suf and s[:-suf] in special:
                after.append(s[-suf:])
                s = s[:-suf]
                break
            if pre and suf and pre + suf <= len(s):
                before.append(s[:pre])
                after.append(s[-suf:])
                s = s[pre:-suf]
            elif pre:
                before.append(s[:pre])
                s = s[pre:]
            elif suf:
                after.append(s[-suf:])
                s = s[:-suf]
        middle: list = []
        if s in special:
            middle = special[s]
        elif s and self._url(s):
            middle = [(s, None)]
        elif s:
            start = 0
            for m in self._infix(s):
                if m.start() == 0:
                    continue
                if m.start() != start:
                    middle.append((s[start:m.start()], None))
                if m.start() != m.end():
                    middle.append((m.group(), None))
                start = m.end()
            if s[start:]:
                middle.append((s[start:], None))
        return [(w, None) for w in before] + middle + [(w, None) for w in reversed(after)]

    def _join_specials(self, words: list) -> list:
        spans = []
        for i, ((first, _), _) in enumerate(words):
            for pieces in self._pieces.get(first, ()):
                end = i + len(pieces)
                if end <= len(words) and all(words[i + k][0][0] == p for k, p in enumerate(pieces)):
                    spans.append((i, end))
        if not spans:
            return words
        seen: set = set()
        chosen = {}
        for start, end in sorted(set(spans), key=lambda s: (s[0] - s[1], s[0])):  # the longest first
            if start not in seen and end - 1 not in seen:
                chosen[start] = end
            seen.update(range(start, end))
        out, i = [], 0
        while i < len(words):
            end = chosen.get(i, i + 1)
            part = words[i:end]
            written = "".join(w + (" " if space else "") for (w, _), space in part[:-1]) + part[-1][0][0]
            if i in chosen and written in self._special:
                part = [[w, False] for w in self._special[written]]
                part[-1][1] = words[end - 1][1]
            out.extend(part)
            i = end
        return out


class WordTypes:
    """``WordTypes(folder)(text)`` -> the text's words with their types. ``folder``: the unpacked en_core_web_sm."""

    def __init__(self, folder: str):
        def read(*name):
            with open(os.path.join(folder, *name), "rb") as f:
                return f.read()

        self._split = _Splitter(unpack(read("tokenizer")))
        self._norms = unpack(read("vocab", "lookups.bin"))["lexeme_norm"]
        self._labels = json.loads(read("tagger", "cfg"))["labels"]
        layers = self._layers(unpack(read("tok2vec", "model")))
        self._tables = [(a["seed"], p["E"]) for name, a, p in layers if name == "hashembed"]
        maxouts = [p for name, _, p in layers if name == "maxout"]
        norms = [p for name, _, p in layers if name == "layernorm"]
        self._mix, *self._windows = [
            (m["W"].reshape(-1, m["W"].shape[2]).T, m["b"].ravel(), n["G"], n["b"])
            for m, n in zip(maxouts, norms, strict=True)]
        last = next(p for name, _, p in self._layers(unpack(read("tagger", "model"))) if name == "softmax")
        self._out = last["W"].T, last["b"]
        if len(self._tables) != 6 or len(self._windows) != 4 or len(self._labels) != len(last["b"]):
            raise ValueError("not the word model Bookhearth knows")
        self._known: Dict[Tuple[str, Optional[str]], Tuple[int, ...]] = {}

    @staticmethod
    def _layers(model: dict) -> list:
        return [(node["name"], {k: unpack(v) for k, v in attrs.items()},
                 {k: _array(v) for k, v in params.items() if v is not None})
                for node, attrs, params in zip(model["nodes"], model["attrs"], model["params"], strict=True)]

    def _features(self, word: str, plain: Optional[str]) -> Tuple[int, ...]:
        found = self._known.get((word, plain))
        if found is None:
            norm = plain or self._norms.get(word_id(word)) or _BASE_NORMS.get(word) or word.lower()
            found = (word_id(norm), word_id(word[0]), word_id(word[-3:]), word_id(_shape(word)), int(word.isspace()))
            if len(self._known) > 50000:
                self._known.clear()
            self._known[word, plain] = found
        return found

    @staticmethod
    def _layer(x: np.ndarray, weights) -> np.ndarray:
        w, b, scale, shift = weights
        y = (x @ w + b).reshape(len(x), len(scale), -1).max(axis=2)
        spread = y.var(axis=1, keepdims=True) + np.float32(1e-08)
        return (y - y.mean(axis=1, keepdims=True)) * spread ** np.float32(-0.5) * scale + shift

    def __call__(self, text: str) -> List[Word]:
        words = self._split(text)
        if not words:
            return []
        ids = np.array([(n, p, s, shape, int(space), blank)
                        for (word, plain), space in words
                        for n, p, s, shape, blank in (self._features(word, plain),)], dtype=np.uint64)
        x = np.concatenate([table[_rows(ids[:, i], seed, len(table))].sum(axis=1)
                            for i, (seed, table) in enumerate(self._tables)], axis=1)
        x = self._layer(x, self._mix)
        edge = np.zeros((4, x.shape[1]), dtype=x.dtype)  # each of the four steps looks one word to both sides
        x = np.concatenate([edge, x, edge])
        side = edge[:1]
        for weights in self._windows:
            x = x + self._layer(np.concatenate([np.concatenate([side, x[:-1]]), x, np.concatenate([x[1:], side])],
                                               axis=1), weights)
        w, b = self._out
        best = (x[4:-4] @ w + b).argmax(axis=1)
        return [Word(word, self._labels[k], " " if space else "")
                for ((word, _), space), k in zip(words, best, strict=True)]


def align(ours: List[str], theirs: List[str]) -> List[List[int]]:
    """For every word of ``theirs``, which words of ``ours`` it holds letters of (both are the same text)."""
    owner = [i for i, word in enumerate(ours) for c in word if not c.isspace()]
    out, at = [], 0
    for word in theirs:
        size = sum(not c.isspace() for c in word)
        out.append(sorted(set(owner[at:at + size])))
        at += size
    return out
