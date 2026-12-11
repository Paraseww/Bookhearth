"""Cinematic multi-voice drama endpoints."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from starlette.concurrency import run_in_threadpool

from app.deps import cinematic_service, require_ai, get_chapter_source_text, get_or_create_cast, resolve_book_chapter
from app.models import (
    CastAssignmentResponse,
    CastCharacterAssignment,
    CinematicSynthesizeRequest,
    CinematicSynthesizeResponse,
    DialogueSegment,
    VoiceInfo,
)
from app.services.kokoro.engine import VoicesNotReady
from app.services.voices import ALL_VOICES, ALL_VOICE_IDS, DEFAULT_VOICE, resolve_voice

router = APIRouter(tags=["cinematic"])

MAX_VOICE_OVERRIDES = 50
MAX_OVERRIDE_NAME_CHARS = 100
SAMPLE_LINE_MAX_CHARS = 140
NARRATOR_ALIASES = ("narrator", "narration", "speaker")


def _require_supported_voice(voice_id: Optional[str]) -> str:
    """Any requested narrator becomes a Kokoro voice (old Edge ids by gender), never a 400."""
    return resolve_voice(voice_id)


def _validate_overrides(overrides: Optional[Dict[str, str]]) -> Dict[str, str]:
    overrides = overrides or {}
    if len(overrides) > MAX_VOICE_OVERRIDES:
        raise HTTPException(status_code=400, detail=f"Too many voice overrides (max {MAX_VOICE_OVERRIDES})")
    for name in overrides:
        if len(name) > MAX_OVERRIDE_NAME_CHARS:
            raise HTTPException(
                status_code=400,
                detail=f"Character name too long in voice overrides (max {MAX_OVERRIDE_NAME_CHARS} characters)",
            )
    # Overrides naming a voice Echo no longer has (old Edge ids) are dropped: that character is cast automatically.
    return {name: vid for name, vid in overrides.items() if vid in ALL_VOICE_IDS}


def _clean_segments(raw_segments: Any) -> List[Dict[str, str]]:
    """Normalises LLM-produced segments so malformed entries cannot 500 the response model."""
    cleaned: List[Dict[str, str]] = []
    for seg in raw_segments or []:
        if not isinstance(seg, dict):
            continue
        cleaned.append({
            "speaker": str(seg.get("speaker") or "Narrator").strip() or "Narrator",
            "gender": str(seg.get("gender") or "neutral"),
            "text": str(seg.get("text") or ""),
        })
    return cleaned


def _sample_line(text: str) -> str:
    text = " ".join(text.split())
    if len(text) <= SAMPLE_LINE_MAX_CHARS:
        return text
    return text[: SAMPLE_LINE_MAX_CHARS - 1].rstrip() + "\u2026"


def _speaker_stats(segments: List[Dict[str, str]]) -> Dict[str, Dict[str, Any]]:
    """Per-speaker (case-insensitive) line count and first non-empty line."""
    stats: Dict[str, Dict[str, Any]] = {}
    for seg in segments:
        key = seg["speaker"].strip().lower()
        entry = stats.setdefault(key, {"line_count": 0, "sample_line": None})
        entry["line_count"] += 1
        if entry["sample_line"] is None and seg["text"].strip():
            entry["sample_line"] = _sample_line(seg["text"])
    return stats


@router.get(
    "/api/books/{book_id}/chapters/{chapter_id}/cast-assignment",
    response_model=CastAssignmentResponse,
    dependencies=[Depends(require_ai)],
)
def get_chapter_cast_assignment(
    book_id: str,
    chapter_id: str,
    narrator_voice: Optional[str] = DEFAULT_VOICE,
):
    """
    Returns detected characters with automatic gender-based voice assignments,
    per-character line counts and sample lines, the dialogue segments,
    and the candidate voices for user customization in the UI.
    """
    narrator_voice = _require_supported_voice(narrator_voice or DEFAULT_VOICE)

    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    cast = get_or_create_cast(book_id, entry, chapter)
    segments = _clean_segments(cast.get("segments"))

    voice_map = cinematic_service.assign_character_voices(
        cast.get("characters") or [],
        narrator_voice=narrator_voice,
    )
    stats = _speaker_stats(segments)

    characters = []
    for name, assignment in voice_map.items():
        speaker_stats = stats.get(name.strip().lower(), {})
        characters.append(CastCharacterAssignment(
            **assignment,
            line_count=speaker_stats.get("line_count", 0),
            sample_line=speaker_stats.get("sample_line"),
        ))

    return CastAssignmentResponse(
        book_id=book_id,
        chapter_id=chapter.id,
        narrator_voice=narrator_voice,
        total_segments=len(segments),
        characters=characters,
        segments=[DialogueSegment(**seg) for seg in segments],
        available_voices=[VoiceInfo(**v) for v in ALL_VOICES],
    )


def _cast_with_fallback(book_id: str, chapter_id: str):
    """Blocking: resolves the chapter, its cast, and a narrator-only fallback if no turns were found."""
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    cast = get_or_create_cast(book_id, entry, chapter)
    segments = cast.get("segments", [])
    characters = cast.get("characters", [])

    if not segments:
        text_to_read = chapter.clean_script or get_chapter_source_text(book_id, entry, chapter)
        segments = [{"speaker": "Narrator", "gender": "neutral", "text": text_to_read}]
        characters = [{"name": "Narrator", "gender": "neutral"}]
    return chapter, segments, characters


@router.post(
    "/api/books/{book_id}/chapters/{chapter_id}/cinematic-synthesize",
    response_model=CinematicSynthesizeResponse,
    dependencies=[Depends(require_ai)],
)
async def synthesize_cinematic_chapter_audio(
    book_id: str,
    chapter_id: str,
    req: Optional[CinematicSynthesizeRequest] = None,
):
    """
    Synthesizes full-cast cinematic drama audiobook track.
    Identifies characters, casts distinct male/female neural voices,
    and stitches individual dialogue turns into a seamless audio production.
    """
    req = req or CinematicSynthesizeRequest()
    narrator_voice = _require_supported_voice(req.narrator_voice or DEFAULT_VOICE)
    voice_overrides = _validate_overrides(req.voice_overrides)

    chapter, segments, characters = await run_in_threadpool(_cast_with_fallback, book_id, chapter_id)

    voice_dict = cinematic_service.assign_character_voices(
        characters=characters,
        narrator_voice=narrator_voice,
        voice_overrides=voice_overrides,
    )
    # The narrator voices every un-attributed segment, so it is always part of the cast (counted once).
    if not any(name.strip().lower() in NARRATOR_ALIASES for name in voice_dict):
        voice_dict["Narrator"] = {"voice_id": narrator_voice}
    characters_count = len(voice_dict)

    speaker_to_voice = {name: data["voice_id"] for name, data in voice_dict.items()}
    speaker_to_voice["narrator"] = narrator_voice
    speaker_to_voice["Narrator"] = narrator_voice

    try:
        result = await cinematic_service.synthesize_cinematic_chapter(
            book_id=book_id,
            chapter_id=chapter.id,
            segments=segments,
            character_voices=speaker_to_voice,
            speed=req.speed or 1.0,
            characters_count=characters_count,
        )
        return CinematicSynthesizeResponse(**result)
    except VoicesNotReady as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Cinematic multi-voice synthesis failed: {str(e)}") from e
