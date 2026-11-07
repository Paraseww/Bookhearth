import os
import re
import hashlib
import asyncio
from typing import List, Dict, Any, Optional
import edge_tts

# Supported Neural Voices matching PRD specifications
SUPPORTED_VOICES: List[Dict[str, str]] = [
    {
        "id": "en-US-ChristopherNeural",
        "name": "Christopher (Authoritative)",
        "gender": "Male",
        "locale": "en-US",
        "style": "Deep & Authoritative",
        "description": "Deep, calm, and authoritative — ideal for non-fiction, textbooks, academic papers, and essays."
    },
    {
        "id": "en-US-JennyNeural",
        "name": "Jenny (Warm Storyteller)",
        "gender": "Female",
        "locale": "en-US",
        "style": "Warm & Expressive",
        "description": "Warm, engaging, and expressive — ideal for fiction, memoirs, and descriptive narratives."
    },
    {
        "id": "en-US-GuyNeural",
        "name": "Guy (Modern Casual)",
        "gender": "Male",
        "locale": "en-US",
        "style": "Natural & Modern",
        "description": "Clear, friendly, and natural conversational delivery — great for contemporary books and articles."
    },
    {
        "id": "en-GB-RyanNeural",
        "name": "Ryan (British Classic)",
        "gender": "Male",
        "locale": "en-GB",
        "style": "Refined British Classic",
        "description": "Refined British accent with classic audiobook cadence and dignified delivery."
    },
    {
        "id": "en-GB-SoniaNeural",
        "name": "Sonia (British Narrator)",
        "gender": "Female",
        "locale": "en-GB",
        "style": "Eloquent British Female",
        "description": "Eloquent, crisp British female voice suited for literary fiction, classics, and history."
    }
]

DEFAULT_VOICE = "en-US-ChristopherNeural"


class TTSService:
    """
    High-Fidelity Neural Speech Synthesis Service (edge-tts).
    Features:
    - High-quality Microsoft Neural Voices (Christopher, Jenny, Guy, Ryan, Sonia)
    - Smart sentence and paragraph boundary chunking for long chapters
    - Deterministic audio caching with instant sub-millisecond retrieval
    - Speed/rate scaling (-50% to +100%)
    """

    def __init__(self, audio_dir: str):
        self.audio_dir = audio_dir
        os.makedirs(self.audio_dir, exist_ok=True)
        self.voices = SUPPORTED_VOICES
        self.voice_map = {v["id"]: v for v in SUPPORTED_VOICES}

    def get_supported_voices(self) -> List[Dict[str, str]]:
        """Returns the list of curated high-quality neural voices."""
        return self.voices

    @staticmethod
    def speed_to_rate_str(speed: float) -> str:
        """Converts float speed (0.75, 1.0, 1.25, etc.) to edge-tts rate format (e.g., '+25%')."""
        clamped = max(0.5, min(2.5, float(speed)))
        percentage = round((clamped - 1.0) * 100)
        return f"+{percentage}%" if percentage >= 0 else f"{percentage}%"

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
        data = f"v4:{voice}:{speed:.2f}:{normalized_text}".encode("utf-8")
        return hashlib.sha256(data).hexdigest()[:16]

    def get_cache_filepath(self, book_id: str, chapter_id: str, text: str, voice: str, speed: float) -> str:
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
        t = re.sub(r'[-\u2010\u2011\u2012\u2013\u2014\u2015\u2212]+', '-', t)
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
            lines = [l.strip() for l in p.split('\n') if l.strip()]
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

        fused_paras = self._fuse_page_break_paragraphs(cleaned_paras)
        return '\n\n'.join(fused_paras)

    @classmethod
    def _fuse_page_break_paragraphs(cls, paras: List[str]) -> List[str]:
        """
        Fuses paragraphs and sentences that were artificially severed across PDF page breaks,
        guaranteeing continuous speech prosody without mid-sentence pauses.
        """
        if not paras:
            return []

        TERMINAL_PUNCTUATION = ('.', '!', '?', ':', '—', '–', '-', '...', '…')
        TERMINAL_QUOTE_SUFFIXES = ('."', '!"', '?"', ':"', '.\'', '!\'', '?"', '!"', '..."', '…"')

        fused: List[str] = []
        for p in paras:
            p_clean = p.strip()
            if not p_clean:
                continue

            if not fused:
                fused.append(p_clean)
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

            should_fuse = False
            if not is_prev_caption and not is_curr_caption and not is_curr_list and not is_prev_subheading and not is_curr_subheading:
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

    def split_text_into_chunks(self, text: str, max_chunk_chars: int = 2500) -> List[str]:
        """
        Splits chapter text into natural sentence and paragraph chunks.
        Guarantees that speech NEVER breaks mid-sentence and that sentences within
        a chunk flow naturally without artificial newline pauses.
        Uses abbreviation-aware sentence boundary protection (Dr., Mr., vs., etc.).
        """
        clean_text = self.prepare_text_for_speech(text)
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

    async def synthesize_chunk(self, text: str, voice: str, rate: str) -> bytes:
        """Synthesizes a single chunk of text using edge-tts Communicate stream."""
        communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
        audio_bytes = bytearray()
        async for message in communicate.stream():
            if message["type"] == "audio":
                audio_bytes.extend(message["data"])
        return bytes(audio_bytes)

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

        selected_voice = voice if voice and voice in self.voice_map else DEFAULT_VOICE
        rate_str = self.speed_to_rate_str(speed)

        filename, filepath = self.get_cache_filepath(book_id, chapter_id, prepared_text, selected_voice, speed)

        # 1. Check Deterministic Cache Hit
        if os.path.exists(filepath) and os.path.getsize(filepath) > 0:
            file_size = os.path.getsize(filepath)
            word_count = len(prepared_text.split())
            estimated_duration = round((word_count / 150) * 60 / max(0.5, speed), 1)

            return {
                "success": True,
                "cached": True,
                "filename": filename,
                "audio_url": f"/api/audio/{filename}",
                "voice": selected_voice,
                "speed": speed,
                "file_size_bytes": file_size,
                "estimated_duration_seconds": estimated_duration,
                "chapter_id": chapter_id,
                "book_id": book_id
            }

        # 2. Smart Chunking for Long Chapters
        chunks = self.split_text_into_chunks(prepared_text, max_chunk_chars=2500)
        if not chunks:
            chunks = [prepared_text]

        # 3. Synthesize Chunks and Stream into Cache File
        temp_filepath = filepath + ".tmp"
        try:
            with open(temp_filepath, "wb") as f_out:
                for chunk in chunks:
                    chunk_bytes = await self.synthesize_chunk(chunk, selected_voice, rate_str)
                    if chunk_bytes:
                        f_out.write(chunk_bytes)

            # Atomic rename once complete
            if os.path.exists(filepath):
                os.remove(filepath)
            os.rename(temp_filepath, filepath)

            file_size = os.path.getsize(filepath)
            word_count = len(prepared_text.split())
            estimated_duration = round((word_count / 150) * 60 / max(0.5, speed), 1)

            return {
                "success": True,
                "cached": False,
                "filename": filename,
                "audio_url": f"/api/audio/{filename}",
                "voice": selected_voice,
                "speed": speed,
                "file_size_bytes": file_size,
                "estimated_duration_seconds": estimated_duration,
                "chapter_id": chapter_id,
                "book_id": book_id
            }
        except Exception as e:
            if os.path.exists(temp_filepath):
                os.remove(temp_filepath)
            raise e

