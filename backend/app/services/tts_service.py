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

    def generate_cache_key(self, text: str, voice: str, speed: float) -> str:
        """Generates a deterministic SHA-256 hash key for content, voice, and speed."""
        normalized_text = re.sub(r"\s+", " ", text).strip()
        data = f"{voice}:{speed:.2f}:{normalized_text}".encode("utf-8")
        return hashlib.sha256(data).hexdigest()[:16]

    def get_cache_filepath(self, book_id: str, chapter_id: str, text: str, voice: str, speed: float) -> str:
        """Constructs safe filename and path for cached MP3 audio."""
        cache_key = self.generate_cache_key(text, voice, speed)
        safe_voice = voice.replace("-", "_")
        filename = f"audio_{book_id}_{chapter_id}_{safe_voice}_{cache_key}.mp3"
        filepath = os.path.join(self.audio_dir, filename)
        return filename, filepath

    def split_text_into_chunks(self, text: str, max_chunk_chars: int = 2500) -> List[str]:
        """
        Splits chapter text into natural sentence/paragraph chunks.
        Never splits in the middle of words or sentences to maintain natural speech prosody.
        """
        text = text.strip()
        if not text:
            return []
        if len(text) <= max_chunk_chars:
            return [text]

        chunks: List[str] = []
        # Split on paragraph breaks first
        paragraphs = text.split("\n")
        current_chunk = ""

        for para in paragraphs:
            para = para.strip()
            if not para:
                continue

            # If a single paragraph is longer than max_chunk_chars, split on sentence boundaries
            if len(para) > max_chunk_chars:
                sentences = re.split(r"(?<=[.?!])\s+", para)
                for sentence in sentences:
                    sentence = sentence.strip()
                    if not sentence:
                        continue
                    if len(current_chunk) + len(sentence) + 1 > max_chunk_chars:
                        if current_chunk:
                            chunks.append(current_chunk.strip())
                        current_chunk = sentence
                    else:
                        current_chunk = f"{current_chunk} {sentence}".strip() if current_chunk else sentence
            else:
                if len(current_chunk) + len(para) + 1 > max_chunk_chars:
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

        selected_voice = voice if voice and voice in self.voice_map else DEFAULT_VOICE
        rate_str = self.speed_to_rate_str(speed)

        filename, filepath = self.get_cache_filepath(book_id, chapter_id, text, selected_voice, speed)

        # 1. Check Deterministic Cache Hit
        if os.path.exists(filepath) and os.path.getsize(filepath) > 0:
            file_size = os.path.getsize(filepath)
            word_count = len(text.split())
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
        chunks = self.split_text_into_chunks(text, max_chunk_chars=2500)
        if not chunks:
            chunks = [text]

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
            word_count = len(text.split())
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

