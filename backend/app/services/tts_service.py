import os
import re
import uuid
import hashlib
import asyncio
import threading
import weakref
import json
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import numpy as np

from app import config
from app.services.kokoro.engine import SAMPLE_RATE, Speaker, load_speaker
from app.services.voices import ALL_VOICE_IDS, DEFAULT_VOICE, NARRATOR_VOICES, resolve_voice  # noqa: F401

# One spoken word for read-along highlighting: [start_ms, end_ms, text].
Word = List[Any]
# What the speech engine gives for one chunk: its samples (24 kHz mono float32) and its word timings.
SpokenChunk = Tuple[np.ndarray, List[Word]]
# Pauses (user, 2026-12-11): between paragraphs, after a heading line, between speakers' turns.
PARAGRAPH_GAP_S = 0.35
HEADING_GAP_S = 0.6
TURN_GAP_S = 0.25
# One data rate (64 kbps) all through: players jump by a straight line from time to bytes, so a varying rate lands
# seconds away from the words.
MP3_RATE = 0.63  # libsndfile: 0 = 160 kbps .. 1 = 8 kbps at 24 kHz
WORDS_VERSION = 2


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(SAMPLE_RATE * seconds), dtype=np.float32)


def encode_mp3(samples: np.ndarray) -> bytes:
    """One chapter's sound as MP3 bytes."""
    import io

    import soundfile as sf

    buf = io.BytesIO()
    sf.write(buf, np.clip(samples, -1.0, 1.0), SAMPLE_RATE, format="MP3", subtype="MPEG_LAYER_III",
             bitrate_mode="CONSTANT", compression_level=MP3_RATE)
    return buf.getvalue()


def words_path(audio_path: str) -> str:
    """The word-timings file kept next to an audio file."""
    return f"{audio_path}.words.json"

# Voices (Kokoro): narrators Female/Male for the voice list, every Kokoro voice accepted for synthesis.
SUPPORTED_VOICES: List[Dict[str, str]] = NARRATOR_VOICES
SUPPORTED_VOICE_IDS = ALL_VOICE_IDS
DEFAULT_TTS_CONCURRENCY = 1  # Kokoro uses every CPU core itself

# Markdown / HTML artefacts emitted by Docling that must never be read aloud.
_MD_FORMULA_RE = re.compile(r"<!-- echo:formula \S+\.png(?: (\S+))? -->")
_MD_HTML_COMMENT_RE = re.compile(r'<!--.*?-->', re.S)
_MD_IMAGE_RE = re.compile(r'!\[[^\]]*\]\([^)]*\)')
_MD_LINK_RE = re.compile(r'\[([^\]\n]+)\]\((?:https?://|/|#|\.)[^)\s]*\)')
_MD_HEADING_RE = re.compile(r'^[ \t]{0,3}#{1,6}[ \t]+', re.M)
# Marks a line that was a markdown heading while speech text is prepared: a heading is never joined to the paragraph
# after it ("Acknowledgments I thank my wife", 2026-12-17). Removed before the text is returned.
_HEADING_MARK = "\ue000"  # private use: not whitespace, so strip() keeps it
_MD_BOLD_STAR_RE = re.compile(r'\*\*(?=\S)(.+?)(?<=\S)\*\*')
# A caption (or any phrase) in italics, *like this*: the words stay, the asterisks go. Not "5 * 3".
_MD_ITALIC_STAR_RE = re.compile(r"(?<![*\w])\*(?![\s*])([^*\n]*?[^\s*])\*(?![*\w])")
_MD_BOLD_UNDERSCORE_RE = re.compile(r'(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)')
# Tags in a rebuilt contents block (services/contents_layout.py): titles are read, page numbers are not.
_MD_CONTENTS_TAG_RE = re.compile(r'[ \t]*\{\{(?:page:[^}\n]*|group|entry)\}\}')


class TTSService:
    """
    Speech for chapters, spoken on the user's own computer by Kokoro (services/kokoro).
    Features:
    - Female / Male narrator and character voices; word timings for read-along
    - Smart sentence and paragraph boundary chunking for long chapters
    - Deterministic audio caching with instant sub-millisecond retrieval
    """

    def __init__(self, audio_dir: str, concurrency: int = DEFAULT_TTS_CONCURRENCY):
        self.audio_dir = audio_dir
        os.makedirs(self.audio_dir, exist_ok=True)
        self.voices = SUPPORTED_VOICES
        self.voice_map = {vid: True for vid in ALL_VOICE_IDS}
        self.concurrency = max(1, int(concurrency))
        self._speaker: Optional[Speaker] = None
        self._speaker_lock = threading.Lock()
        # asyncio primitives belong to one event loop; keep one set per running loop
        # so the singleton works under uvicorn, TestClient portals and asyncio.run alike.
        self._locks_by_loop: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, Dict[str, asyncio.Lock]]" = (
            weakref.WeakKeyDictionary()
        )
        self._sems_by_loop: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = (
            weakref.WeakKeyDictionary()
        )

    @property
    def _locks(self) -> Dict[str, asyncio.Lock]:
        """Per-output-file locks for the running event loop."""
        loop = asyncio.get_running_loop()
        locks = self._locks_by_loop.get(loop)
        if locks is None:
            locks = {}
            self._locks_by_loop[loop] = locks
        return locks

    def lock_for(self, path: str) -> asyncio.Lock:
        """Returns the lock that serialises writers of ``path`` (one synthesis per cache file)."""
        return self._locks.setdefault(os.path.abspath(path), asyncio.Lock())

    @property
    def _sem(self) -> asyncio.Semaphore:
        """Bounds concurrent speech synthesis for the running event loop."""
        loop = asyncio.get_running_loop()
        sem = self._sems_by_loop.get(loop)
        if sem is None:
            sem = asyncio.Semaphore(self.concurrency)
            self._sems_by_loop[loop] = sem
        return sem

    def is_supported_voice(self, voice_id: Optional[str]) -> bool:
        return bool(voice_id) and voice_id in self.voice_map

    def get_supported_voices(self) -> List[Dict[str, str]]:
        """Returns the list of curated high-quality neural voices."""
        return self.voices

    LIGATURE_MAP = {
        '\ufb00': 'ff',
        '\ufb01': 'fi',
        '\ufb02': 'fl',
        '\ufb03': 'ffi',
        '\ufb04': 'ffl',
        '\ufb05': 'ft',
        '\ufb06': 'st',
        'œ': 'oe',
        'Œ': 'OE',
        'æ': 'ae',
        'Æ': 'AE',
    }

    ABBREVIATIONS = (
        'mr', 'mrs', 'ms', 'dr', 'prof', 'sr', 'jr', 'vs',
        'etc', 'e.g', 'i.e', 'fig', 'al', 'st', 'a.m', 'p.m',
        'jan', 'feb', 'mar', 'apr', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'
    )

    def _split_into_sentences(self, para: str) -> List[str]:
        """
        Splits a paragraph into natural sentences while protecting common abbreviations
        (Dr., Mr., Mrs., vs., e.g., etc.) from causing premature breaks.
        """
        protected = para
        for abbr in self.ABBREVIATIONS:
            escaped = re.escape(abbr)
            protected = re.sub(rf'\b({escaped})\.', r'\1@_DOT_@', protected, flags=re.I)

        raw_sentences = re.split(r"(?<=[.?!])[\"']?\s+", protected)
        sentences = [s.replace('@_DOT_@', '.').strip() for s in raw_sentences if s.strip()]
        return sentences if sentences else [para]

    def generate_cache_key(self, text: str, voice: str, speed: float) -> str:
        """Generates a deterministic SHA-256 hash key for content, voice, and speed."""
        normalized_text = re.sub(r"\s+", " ", text).strip()
        data = f"v7-kokoro:{voice}:{speed:.2f}:{normalized_text}".encode("utf-8")
        return hashlib.sha256(data).hexdigest()[:16]

    def get_cache_filepath(self, book_id: str, chapter_id: str, text: str, voice: str, speed: float) -> Tuple[str, str]:
        """Constructs safe filename and path for cached MP3 audio."""
        cache_key = self.generate_cache_key(text, voice, speed)
        safe_voice = voice.replace("-", "_")
        filename = f"audio_{book_id}_{chapter_id}_{safe_voice}_{cache_key}.mp3"
        filepath = os.path.join(self.audio_dir, filename)
        return filename, filepath

    @staticmethod
    def _is_subheading_line(text: str) -> bool:
        t = text.strip()
        if len(t) < 3 or len(t) > 130:
            return False
        if t.endswith(('.', '!', '?', ':', ';', ',')):
            return False
        if t.startswith(('"', "'", '[', '|')):
            return False
        # Letter closings/sign-offs (e.g. "Love, Samantha", "With love, Lesley")
        if re.match(r'^(?:Love|With love|Sincerely|Yours truly),\s+[A-Z]', t, re.I):
            return False
        # Explicit step headings (e.g. "Step 1: Motivation", "Step 2: Practice")
        if re.match(r'^Step\s+\d+:\s+[A-Za-z]', t, re.I):
            return True
        alpha = re.sub(r'[^a-zA-Z]', '', t)
        if len(alpha) >= 4 and alpha == alpha.upper():
            return True
        if re.match(r'^\d+\.\s+[A-Z]', t):
            words = t.split()[1:]
            if words and sum(1 for w in words if w and w[0].isupper()) >= len(words) * 0.45:
                return True
        words = t.split()
        if 2 <= len(words) <= 12:
            # Exclude short common English connectives / prepositions from capitalization requirement
            CONNECTIVES = {'a', 'an', 'the', 'and', 'but', 'or', 'for', 'nor', 'on', 'at', 'to', 'from', 'by', 'in', 'of', 'into', 'with', 'without'}
            content_words = [w for w in words if w.lower() not in CONNECTIVES]
            if content_words:
                cap_count = sum(1 for w in content_words if w and w[0].isupper())
                if cap_count >= len(content_words) * 0.7:
                    return True
            elif sum(1 for w in words if w and w[0].isupper()) >= len(words) * 0.55:
                return True
        return False

    @staticmethod
    def strip_markdown(text: str) -> str:
        """Removes Docling markdown artefacts (comments, images, heading markers, emphasis, link targets)."""
        # An equation shown as a picture (formula_images) is read as its number only.
        t = _MD_FORMULA_RE.sub(lambda m: f"Equation {m.group(1)}." if m.group(1) else '', text)
        t = _MD_HTML_COMMENT_RE.sub('', t)
        t = _MD_CONTENTS_TAG_RE.sub('', t)
        t = _MD_IMAGE_RE.sub('', t)
        t = _MD_LINK_RE.sub(r'\1', t)
        t = _MD_HEADING_RE.sub('', t)
        t = _MD_BOLD_STAR_RE.sub(r'\1', t)
        t = _MD_ITALIC_STAR_RE.sub(r'\1', t)
        t = _MD_BOLD_UNDERSCORE_RE.sub(r'\1', t)
        return t.replace('\ufffd', '')  # unreadable characters are marked in the reader, never spoken

    def prepare_text_for_speech(self, text: str) -> str:
        """
        Normalizes and prepares text specifically for natural neural TTS prosody.
        - Decomposes typographic ligatures (fi, fl, ffi, etc.).
        - Strips soft hyphens and invisible non-printing characters.
        - Normalizes unicode quotes, modifier primes, and non-breaking spaces.
        - Resolves hyphenated words broken across line wraps (e.g. 'differ-\\nences' -> 'differences').
        - Unwraps lines within paragraphs into continuous sentences so the narrator never pauses mid-sentence.
        - Preserves clean paragraph breaks with '\\n\\n' for natural cadence between paragraphs.
        - Transforms bracketed visual cues into natural spoken prose (e.g. '[Illustration: Map]' -> 'Illustration: Map.').
        """
        if not text:
            return ""

        # Headings keep a mark (and a paragraph of their own) through the clean-up below.
        text = _MD_HEADING_RE.sub(_HEADING_MARK, text)
        text = re.sub(f"^{_HEADING_MARK}(.*)$", f"\n{_HEADING_MARK}\\1\n", text, flags=re.M)
        text = self.strip_markdown(text)

        # Decompose typographic ligatures
        for lig, repl in self.LIGATURE_MAP.items():
            if lig in text:
                text = text.replace(lig, repl)

        # Strip invisible non-printing characters & soft hyphens
        t = re.sub(r'[\xad\u200b\u200c\u200d\u200e\u200f\ufeff]', '', text)

        # Normalize unicode whitespace & invisible characters
        t = re.sub(r'[\xa0\u202f\u0231]', ' ', t)
        # Normalize single quotes and apostrophes (including modifier prime \u02b9, \u02bc, \u02bd, \u2032\u2035)
        t = re.sub(r'[\u2018\u2019\u201a\u201b\u02b9\u02bc\u02bd\u2032\u2035\u0202\u0207\u0060\u00b4\u0027]', "'", t)
        t = re.sub(r"'+", "'", t)
        # Normalize curly quotes, double primes, modifier letter double primes, and guillemets
        t = re.sub(r'[\u201c\u201d\u201e\u201f\u02ba\u2033\u2036\u00ab\u00bb\u0208\u0203\u01f0]', '"', t)
        t = re.sub(r'"+', '"', t)
        # Normalize periods
        t = re.sub(r'[\u01ef\u022e]', '.', t)
        # Normalize replacement character (common PDF encoding glitch for dashes)
        t = t.replace('\ufffd', ' - ')
        # Normalize dashes/hyphens
        # A long dash (or typed --) is a pause between words, never a hyphen: it stays a long dash.
        t = re.sub(r'(?<=[^\s|-])--(?=[^\s|-])', '\u2014', t)
        t = re.sub(r'[\u2014\u2015]+', '\u2014', t)
        t = re.sub(r'[-\u2010\u2011\u2012\u2013\u2212]+', '-', t)
        # De-hyphenate line wraps: 'word-\nwrap' -> 'wordwrap'
        t = re.sub(r'(\b[a-zA-Z]+)-\s*\n\s*([a-zA-Z]+\b)', r'\1\2', t)

        # Transform bracketed visual captions to spoken text
        t = re.sub(r'\[(Figure|Illustration|Photo|Chart|Diagram|Table)\s*([^\]]+)\]', r'\1: \2.', t)

        # Split inlined list items that were flattened: e.g. "Sentence. 2. Next item"
        t = re.sub(r'([.?!]["\'”’]?)\s+(?=(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+[A-Z])', r'\1\n\n', t)

        # Standardize newlines
        t = t.replace('\r\n', '\n').replace('\r', '\n')

        # Split into potential paragraphs by double newlines or blank lines
        raw_paras = re.split(r'\n\s*\n+', t)
        cleaned_paras = []
        LIST_RE = re.compile(r'^\s*(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+')

        for p in raw_paras:
            lines = [ln.strip() for ln in p.split('\n') if ln.strip()]
            if not lines:
                continue

            # Handle Markdown table conversion to speech-friendly sentences
            if any(line.strip().startswith('|') for line in lines):
                speech_rows = []
                for line in lines:
                    if line.startswith('|') and line.endswith('|'):
                        cells = [c.strip() for c in line.strip('|').split('|') if c.strip()]
                        if cells:
                            row_text = '. '.join(c.rstrip('.') for c in cells) + '.'
                            speech_rows.append(row_text)
                    else:
                        speech_rows.append(line)
                table_speech = ' '.join(speech_rows)
                if table_speech:
                    cleaned_paras.append(table_speech)
                continue

            # Strip isolated page numbers
            if len(lines) == 1 and lines[0].isdigit():
                continue
            if lines and lines[0].isdigit() and len(lines[0]) <= 4:
                lines = lines[1:]
            if lines and lines[-1].isdigit() and len(lines[-1]) <= 4:
                lines = lines[:-1]
            if not lines:
                continue

            # Un-wrap lines within normal paragraph, but preserve list boundaries so numbered items never merge
            curr_lines = []
            for line in lines:
                if LIST_RE.match(line) and curr_lines:
                    joined = ' '.join(curr_lines).strip()
                    joined = re.sub(r'[ \t]+', ' ', joined)
                    if joined:
                        cleaned_paras.append(joined)
                    curr_lines = [line]
                else:
                    curr_lines.append(line)
            if curr_lines:
                joined = ' '.join(curr_lines).strip()
                joined = re.sub(r'[ \t]+', ' ', joined)
                if joined:
                    cleaned_paras.append(joined)

        headings = {i for i, p in enumerate(cleaned_paras) if p.startswith(_HEADING_MARK)}
        cleaned_paras = [p.replace(_HEADING_MARK, '').strip() for p in cleaned_paras]
        fused_paras = self._fuse_page_break_paragraphs(cleaned_paras, headings)
        return '\n\n'.join(p for p in fused_paras if p)

    @classmethod
    def _fuse_page_break_paragraphs(cls, paras: List[str], headings: Optional[Set[int]] = None) -> List[str]:
        """
        Fuses paragraphs and sentences that were artificially severed across PDF page breaks,
        guaranteeing continuous speech prosody without mid-sentence pauses.
        """
        if not paras:
            return []

        TERMINAL_PUNCTUATION = ('.', '!', '?', ':', '—', '–', '-', '...', '…')
        TERMINAL_QUOTE_SUFFIXES = ('."', '!"', '?"', ':"', '.\'', '!\'', '?"', '!"', '..."', '…"')

        headings = headings or set()
        fused: List[str] = []
        prev_was_heading = False
        for i, p in enumerate(paras):
            p_clean = p.strip()
            if not p_clean:
                continue

            # A heading (marked in the markdown) stands alone: nothing joins it, it joins nothing.
            is_heading = i in headings
            if not fused or is_heading or prev_was_heading:
                fused.append(p_clean)
                prev_was_heading = is_heading
                continue

            prev = fused[-1]

            is_prev_caption = prev.startswith('[') and prev.endswith(']')
            is_curr_caption = p_clean.startswith('[') and p_clean.endswith(']')
            is_prev_list = bool(re.match(r'^\s*(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+', prev))
            is_curr_list = bool(re.match(r'^\s*(?:\d{1,3}[\.)]|[a-zA-Z][\.)]|•|\*|-)\s+', p_clean))
            if is_prev_list or is_curr_list:
                fused.append(p_clean)
                continue
            is_prev_subheading = cls._is_subheading_line(prev)
            is_curr_subheading = cls._is_subheading_line(p_clean)

            ends_with_terminal = (
                prev.endswith(TERMINAL_PUNCTUATION) or
                prev.endswith(TERMINAL_QUOTE_SUFFIXES) or
                prev.endswith('."') or prev.endswith('?"') or prev.endswith('!"') or
                prev.endswith('.\'') or prev.endswith('?\'') or prev.endswith('!\'')
            )

            starts_with_lower = p_clean[0].islower() if p_clean else False
            hyphen_match = re.search(r'(\b[a-zA-Z]+)-$', prev)

            # Multi-line all-uppercase subheadings fusion across visual line breaks / page breaks
            is_prev_all_upper = (
                is_prev_subheading and
                len(re.sub(r'[^a-zA-Z]', '', prev)) >= 4 and
                re.sub(r'[^a-zA-Z]', '', prev).isupper() and
                not re.match(r'^\d+\.', prev) and
                not ends_with_terminal
            )
            is_curr_all_upper = (
                is_curr_subheading and
                len(re.sub(r'[^a-zA-Z]', '', p_clean)) >= 3 and
                re.sub(r'[^a-zA-Z]', '', p_clean).isupper() and
                not re.match(r'^\d+\.', p_clean) and
                not p_clean.endswith(('.', '!', '?', ':', ';'))
            )

            # Also fuse wrapped title-case subheadings across adjacent lines
            is_prev_title = (
                is_prev_subheading and
                not prev.replace(' ', '').isupper() and
                not re.match(r'^\d+\.', prev) and
                not ends_with_terminal
            )
            is_curr_title = (
                is_curr_subheading and
                not p_clean.replace(' ', '').isupper() and
                not re.match(r'^\d+\.', p_clean) and
                not p_clean.endswith(('.', '!', '?', ':', ';'))
            )

            if (is_prev_all_upper and is_curr_all_upper) or (is_prev_title and is_curr_title and len(prev) + len(p_clean) < 110):
                if hyphen_match:
                    fused[-1] = f"{prev[:-1]}{p_clean}"
                else:
                    fused[-1] = f"{prev} {p_clean}"
                continue

            # A speech going on in the next paragraph (a letter: '"My dear Harriet,' / '"You will laugh...'):
            # both open with the same quote mark. Never a sentence cut by a page; joined, the quotes pair wrongly.
            continues_speech = prev[:1] in ('"', "'") and p_clean[:1] == prev[:1]
            should_fuse = False
            if continues_speech:
                pass
            elif not is_prev_caption and not is_curr_caption and not is_curr_list and not is_prev_subheading and not is_curr_subheading:
                if hyphen_match:
                    fused[-1] = prev[:-1] + p_clean
                    continue
                elif starts_with_lower or not ends_with_terminal:
                    should_fuse = True

            if should_fuse:
                fused[-1] = f"{prev} {p_clean}"
            else:
                fused.append(p_clean)

        return fused

    def split_text_into_chunks(self, text: str, max_chunk_chars: int = 2500, *, prepared: bool = False) -> List[str]:
        """
        Splits chapter text into natural sentence and paragraph chunks.
        Guarantees that speech NEVER breaks mid-sentence and that sentences within
        a chunk flow naturally without artificial newline pauses.
        Uses abbreviation-aware sentence boundary protection (Dr., Mr., vs., etc.).
        Pass ``prepared=True`` when ``text`` already went through ``prepare_text_for_speech``.
        """
        clean_text = (text or "").strip() if prepared else self.prepare_text_for_speech(text)
        if not clean_text:
            return []
        if len(clean_text) <= max_chunk_chars:
            return [clean_text]

        chunks: List[str] = []
        paragraphs = [p.strip() for p in re.split(r'\n\s*\n+', clean_text) if p.strip()]
        current_chunk = ""

        for para in paragraphs:
            # Guarantee no internal newlines within a single paragraph
            para = re.sub(r'\s*\n\s*', ' ', para)
            para = re.sub(r'[ \t]+', ' ', para).strip()
            if not para:
                continue

            # If a single paragraph is longer than max_chunk_chars, split on protected sentence boundaries
            if len(para) > max_chunk_chars:
                sentences = self._split_into_sentences(para)
                for sentence in sentences:
                    if not sentence:
                        continue
                    if len(current_chunk) + len(sentence) + 1 > max_chunk_chars:
                        if current_chunk:
                            chunks.append(current_chunk.strip())
                        current_chunk = sentence
                    else:
                        current_chunk = f"{current_chunk} {sentence}".strip() if current_chunk else sentence
            else:
                if len(current_chunk) + len(para) + 2 > max_chunk_chars:
                    if current_chunk:
                        chunks.append(current_chunk.strip())
                    current_chunk = para
                else:
                    current_chunk = f"{current_chunk}\n\n{para}".strip() if current_chunk else para

        if current_chunk:
            chunks.append(current_chunk.strip())

        return chunks

    def _load_speaker(self) -> Speaker:
        """The Kokoro voices; raises VoicesNotReady when setup has not been run."""
        return load_speaker(config.KOKORO_DIR, config.espeak_path())

    @property
    def speaker(self) -> Speaker:
        with self._speaker_lock:
            if self._speaker is None:
                self._speaker = self._load_speaker()
            return self._speaker

    def speak_text(self, text: str, voice: str) -> SpokenChunk:
        """Speaks text paragraph by paragraph with the pauses between them. Blocking (CPU-bound)."""
        speaker = self.speaker
        parts: List[SpokenChunk] = []
        gap = 0.0
        for para in re.split(r"\n\s*\n", text):
            if not para.strip():
                continue
            samples, words = speaker.speak_paragraph(para, voice)
            if parts:
                parts.append((silence(gap), []))
            parts.append((samples, words))
            gap = HEADING_GAP_S if self._is_subheading_line(para) else PARAGRAPH_GAP_S
        if not parts:
            return np.zeros(0, dtype=np.float32), []
        return self.join_parts(parts, gap_s=0.0)

    async def synthesize_chunk(self, text: str, voice: str) -> SpokenChunk:
        """Speaks one chunk: its sound, and when each written word is spoken (for read-along)."""
        return await asyncio.to_thread(self.speak_text, text, voice)

    @staticmethod
    def join_parts(parts: List[SpokenChunk], gap_s: float) -> SpokenChunk:
        """All parts on one timeline, ``gap_s`` of silence between them; words shift by the real sample counts."""
        sounds: List[np.ndarray] = []
        words: List[Word] = []
        count = 0
        gap = silence(gap_s)
        for i, (samples, part_words) in enumerate(parts):
            if i and len(gap):
                sounds.append(gap)
                count += len(gap)
            shift = round(count * 1000 / SAMPLE_RATE)
            words.extend([start + shift, end + shift, text] for start, end, text in part_words)
            sounds.append(samples)
            count += len(samples)
        return (np.concatenate(sounds) if sounds else np.zeros(0, dtype=np.float32)), words

    async def synthesize_jobs(self, jobs: List[Tuple[str, str]]) -> List[SpokenChunk]:
        """
        Synthesizes ``(text, voice)`` jobs concurrently (bounded by the TTS semaphore).
        Results come back in job order; on the first failure the remaining jobs are cancelled.
        """
        sem = self._sem

        async def _run(text: str, voice: str) -> SpokenChunk:
            async with sem:
                return await self.synthesize_chunk(text, voice)

        tasks = [asyncio.ensure_future(_run(text, voice)) for text, voice in jobs]
        try:
            return list(await asyncio.gather(*tasks))
        except BaseException:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise

    async def write_atomically(self, filepath: str, chunks: Iterable[bytes]) -> None:
        """Writes ``chunks`` to a unique temp file next to ``filepath`` and moves it into place."""
        temp_filepath = f"{filepath}.{uuid.uuid4().hex}.tmp"

        def _write() -> None:
            try:
                with open(temp_filepath, "wb") as f_out:
                    for chunk in chunks:
                        if chunk:
                            f_out.write(chunk)
                os.replace(temp_filepath, filepath)
            except BaseException:
                try:
                    os.remove(temp_filepath)
                except OSError:
                    pass
                raise

        await asyncio.to_thread(_write)

    @staticmethod
    def is_cached(filepath: str) -> bool:
        """Ready audio: the file and its word timings (audio made before read-along is made again once)."""
        return os.path.isfile(filepath) and os.path.getsize(filepath) > 0 and os.path.isfile(words_path(filepath))

    async def write_words(self, filepath: str, words: List[Word]) -> None:
        """Writes the word timings next to the audio file (atomically)."""
        target = words_path(filepath)
        temp = f"{target}.{uuid.uuid4().hex}.tmp"

        def _write() -> None:
            try:
                with open(temp, "w", encoding="utf-8") as f:
                    json.dump({"v": WORDS_VERSION, "words": words}, f, ensure_ascii=False, separators=(",", ":"))
                os.replace(temp, target)
            except BaseException:
                try:
                    os.remove(temp)
                except OSError:
                    pass
                raise

        await asyncio.to_thread(_write)

    async def synthesize_and_store(self, filepath: str, jobs: List[Tuple[str, str]],
                                   gap_s: float = PARAGRAPH_GAP_S) -> bool:
        """
        Produces ``filepath`` from ``jobs`` unless it already exists. Concurrent callers for the
        same file wait on one lock and reuse the first caller's result.
        Returns True when the file was served from cache.
        """
        if self.is_cached(filepath):
            return True
        async with self.lock_for(filepath):
            if self.is_cached(filepath):
                return True
            parts = await self.synthesize_jobs(jobs)
            samples, words = self.join_parts(parts, gap_s)
            if not samples.any():
                raise ValueError("There are no words to read aloud here.")
            audio = await asyncio.to_thread(encode_mp3, samples)
            # Timings first: the audio file appearing is what marks the pair as ready. Old audio made before
            # read-along goes first, so new timings never end up beside it.
            if os.path.exists(filepath):
                os.remove(filepath)
            await self.write_words(filepath, words)
            await self.write_atomically(filepath, [audio])
            return False

    async def synthesize_chapter(
        self,
        book_id: str,
        chapter_id: str,
        text: str,
        voice: Optional[str] = None,
        speed: float = 1.0
    ) -> Dict[str, Any]:
        """
        Synthesizes entire chapter with sentence chunking, caching, and rate control.
        Returns metadata including playback URL, caching status, and file size.
        """
        if not text or not text.strip():
            raise ValueError("No text provided for audio synthesis.")

        # Prepare and reflow text for smooth, natural speech prosody
        prepared_text = self.prepare_text_for_speech(text)
        if not prepared_text.strip():
            raise ValueError("No text provided for audio synthesis.")

        selected_voice = resolve_voice(voice)

        filename, filepath = self.get_cache_filepath(book_id, chapter_id, prepared_text, selected_voice, speed)

        chunks = self.split_text_into_chunks(prepared_text, max_chunk_chars=2500, prepared=True) or [prepared_text]
        cached = await self.synthesize_and_store(filepath, [(chunk, selected_voice) for chunk in chunks])

        word_count = len(prepared_text.split())
        return {
            "success": True,
            "cached": cached,
            "filename": filename,
            "audio_url": f"/api/audio/{filename}",
            "words_url": f"/api/audio/{filename}/words",
            "voice": selected_voice,
            "speed": speed,
            "file_size_bytes": os.path.getsize(filepath),
            "estimated_duration_seconds": round((word_count / 150) * 60 / max(0.5, speed), 1),
            "chapter_id": chapter_id,
            "book_id": book_id
        }
