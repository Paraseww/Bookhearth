import os
import re
import hashlib
from typing import List, Dict, Any, Optional
from app.services.tts_service import TTSService, DEFAULT_VOICE, SUPPORTED_VOICES

# Voice casting pools categorized by gender and timbre
MALE_CAST_VOICES = [
    {"id": "en-US-GuyNeural", "name": "Guy (Modern Casual)", "locale": "en-US", "style": "Natural & Modern"},
    {"id": "en-GB-RyanNeural", "name": "Ryan (British Classic)", "locale": "en-GB", "style": "Refined British Classic"},
    {"id": "en-US-ChristopherNeural", "name": "Christopher (Authoritative)", "locale": "en-US", "style": "Deep & Authoritative"}
]

FEMALE_CAST_VOICES = [
    {"id": "en-US-JennyNeural", "name": "Jenny (Warm Storyteller)", "locale": "en-US", "style": "Warm & Expressive"},
    {"id": "en-GB-SoniaNeural", "name": "Sonia (British Narrator)", "locale": "en-GB", "style": "Eloquent British Female"}
]

NEUTRAL_CAST_VOICES = [
    {"id": "en-US-ChristopherNeural", "name": "Christopher (Authoritative)", "locale": "en-US", "style": "Authoritative Narrator"},
    {"id": "en-US-JennyNeural", "name": "Jenny (Warm Storyteller)", "locale": "en-US", "style": "Warm Narrator"}
]


class CinematicService:
    """
    Cinematic Multi-Voice Full-Cast Drama Engine (Chunk 5).
    Features:
    - Automatic Voice Casting Director matching characters by gender and role to distinct neural voices.
    - Multi-voice segment synthesis with dynamic turn pacing.
    - Deterministic audio caching of stitched multi-voice audio tracks.
    - Seamless switching between Classic Single-Narrator and Cinematic Full-Cast Audio.
    """

    def __init__(self, tts_service: TTSService):
        self.tts = tts_service
        self.audio_dir = tts_service.audio_dir

    def assign_character_voices(
        self,
        characters: List[Dict[str, Any]],
        narrator_voice: str = DEFAULT_VOICE,
        voice_overrides: Optional[Dict[str, str]] = None
    ) -> Dict[str, Dict[str, str]]:
        """
        Assigns distinct neural voices to all identified characters.
        Rotates through gender-specific voice pools so distinct characters sound unique.
        """
        voice_overrides = voice_overrides or {}
        assigned: Dict[str, Dict[str, str]] = {}

        male_idx = 0
        female_idx = 0
        neutral_idx = 0

        for char in characters:
            raw_name = char.get("name", "Unknown").strip()
            name_lower = raw_name.lower()
            gender = char.get("gender", "neutral").lower()

            # Check explicit manual user override first
            if raw_name in voice_overrides:
                override_id = voice_overrides[raw_name]
                assigned[raw_name] = {
                    "character_name": raw_name,
                    "gender": gender,
                    "voice_id": override_id,
                    "voice_name": self._resolve_voice_name(override_id)
                }
                continue

            # Special case: Narrator
            if name_lower in ["narrator", "narration", "speaker"]:
                assigned[raw_name] = {
                    "character_name": raw_name,
                    "gender": "neutral",
                    "voice_id": narrator_voice,
                    "voice_name": self._resolve_voice_name(narrator_voice)
                }
                continue

            # Rotate through gender pool
            if gender == "male":
                voice = MALE_CAST_VOICES[male_idx % len(MALE_CAST_VOICES)]
                male_idx += 1
            elif gender == "female":
                voice = FEMALE_CAST_VOICES[female_idx % len(FEMALE_CAST_VOICES)]
                female_idx += 1
            else:
                voice = NEUTRAL_CAST_VOICES[neutral_idx % len(NEUTRAL_CAST_VOICES)]
                neutral_idx += 1

            assigned[raw_name] = {
                "character_name": raw_name,
                "gender": gender,
                "voice_id": voice["id"],
                "voice_name": voice["name"]
            }

        return assigned

    def _resolve_voice_name(self, voice_id: str) -> str:
        for v in SUPPORTED_VOICES:
            if v["id"] == voice_id:
                return v["name"]
        return voice_id

    def generate_cinematic_cache_key(
        self,
        segments: List[Dict[str, Any]],
        voice_map: Dict[str, str],
        speed: float
    ) -> str:
        """Computes deterministic SHA-256 hash for multi-voice script, cast voice map, and speed."""
        content_parts = []
        for s in segments:
            speaker = s.get("speaker", "narrator")
            text = s.get("text", "")
            voice = voice_map.get(speaker, DEFAULT_VOICE)
            normalized_text = re.sub(r"\s+", " ", text).strip()
            content_parts.append(f"{speaker}:{voice}:{normalized_text}")

        raw_key = f"cinematic:v3:{speed:.2f}:" + "||".join(content_parts)
        return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:16]

    def get_cinematic_cache_filepath(
        self,
        book_id: str,
        chapter_id: str,
        segments: List[Dict[str, Any]],
        voice_map: Dict[str, str],
        speed: float
    ) -> tuple[str, str]:
        """Generates deterministic filename and absolute path for cinematic audiobook track."""
        cache_key = self.generate_cinematic_cache_key(segments, voice_map, speed)
        filename = f"audio_cinematic_{book_id}_{chapter_id}_{cache_key}.mp3"
        filepath = os.path.join(self.audio_dir, filename)
        return filename, filepath

    async def synthesize_cinematic_chapter(
        self,
        book_id: str,
        chapter_id: str,
        segments: List[Dict[str, Any]],
        character_voices: Dict[str, str],
        speed: float = 1.0
    ) -> Dict[str, Any]:
        """
        Synthesizes each dialogue segment with its character's assigned neural voice
        and stitches the segments into a seamless full-cast drama MP3 track.
        """
        if not segments:
            raise ValueError("No dialogue segments provided for cinematic synthesis.")

        filename, filepath = self.get_cinematic_cache_filepath(
            book_id, chapter_id, segments, character_voices, speed
        )

        total_words = sum(len(s.get("text", "").split()) for s in segments)
        estimated_duration = round((total_words / 150) * 60 / max(0.5, speed), 1)

        # 1. Deterministic Cache Check
        if os.path.exists(filepath) and os.path.getsize(filepath) > 0:
            return {
                "success": True,
                "cached": True,
                "filename": filename,
                "audio_url": f"/api/audio/{filename}",
                "mode": "cinematic",
                "speed": speed,
                "file_size_bytes": os.path.getsize(filepath),
                "estimated_duration_seconds": estimated_duration,
                "chapter_id": chapter_id,
                "book_id": book_id,
                "character_voices": character_voices,
                "total_dialogue_turns": len(segments),
                "characters_count": len(character_voices)
            }

        # 2. Synthesize Segments & Stitch Audio Stream
        rate_str = self.tts.speed_to_rate_str(speed)
        temp_filepath = filepath + ".tmp"

        try:
            with open(temp_filepath, "wb") as f_out:
                for seg in segments:
                    speaker = seg.get("speaker", "narrator")
                    text = seg.get("text", "").strip()
                    if not text:
                        continue

                    # Look up character voice or fall back to narrator
                    voice_id = character_voices.get(speaker, character_voices.get("narrator", DEFAULT_VOICE))

                    # Prepare and reflow text for smooth, natural speech prosody
                    clean_text = self.tts.prepare_text_for_speech(text)
                    if not clean_text:
                        continue

                    # Synthesize segment (chunking if unexpectedly long)
                    if len(clean_text) > 2500:
                        seg_chunks = self.tts.split_text_into_chunks(clean_text, max_chunk_chars=2500)
                        for sc in seg_chunks:
                            seg_bytes = await self.tts.synthesize_chunk(sc, voice_id, rate_str)
                            if seg_bytes:
                                f_out.write(seg_bytes)
                    else:
                        seg_bytes = await self.tts.synthesize_chunk(clean_text, voice_id, rate_str)
                        if seg_bytes:
                            f_out.write(seg_bytes)

            # Atomic rename once stitching completes
            if os.path.exists(filepath):
                os.remove(filepath)
            os.rename(temp_filepath, filepath)

            file_size = os.path.getsize(filepath)

            return {
                "success": True,
                "cached": False,
                "filename": filename,
                "audio_url": f"/api/audio/{filename}",
                "mode": "cinematic",
                "speed": speed,
                "file_size_bytes": file_size,
                "estimated_duration_seconds": estimated_duration,
                "chapter_id": chapter_id,
                "book_id": book_id,
                "character_voices": character_voices,
                "total_dialogue_turns": len(segments),
                "characters_count": len(character_voices)
            }
        except Exception as e:
            if os.path.exists(temp_filepath):
                os.remove(temp_filepath)
            raise e

