"""Cinematic multi-voice drama endpoints."""
from typing import Optional

from fastapi import APIRouter, HTTPException
from starlette.concurrency import run_in_threadpool

from app.deps import cinematic_service, get_chapter_source_text, get_or_create_cast, resolve_book_chapter
from app.models import CinematicSynthesizeRequest, CinematicSynthesizeResponse
from app.services.tts_service import DEFAULT_VOICE, SUPPORTED_VOICES

router = APIRouter(tags=["cinematic"])


@router.get("/api/books/{book_id}/chapters/{chapter_id}/cast-assignment")
def get_chapter_cast_assignment(
    book_id: str,
    chapter_id: str,
    narrator_voice: Optional[str] = DEFAULT_VOICE,
):
    """
    Returns detected characters with automatic gender-based voice assignments.
    Provides candidate voices for user customization in the UI.
    """
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    cast = get_or_create_cast(book_id, entry, chapter)

    voice_map = cinematic_service.assign_character_voices(
        cast.get("characters", []),
        narrator_voice=narrator_voice or DEFAULT_VOICE,
    )

    return {
        "chapter_id": chapter.id,
        "book_id": book_id,
        "narrator_voice": narrator_voice or DEFAULT_VOICE,
        "total_segments": len(cast.get("segments", [])),
        "characters": list(voice_map.values()),
        "available_voices": SUPPORTED_VOICES,
    }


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
    narrator_voice = req.narrator_voice or DEFAULT_VOICE

    chapter, segments, characters = await run_in_threadpool(_cast_with_fallback, book_id, chapter_id)

    voice_dict = cinematic_service.assign_character_voices(
        characters=characters,
        narrator_voice=narrator_voice,
        voice_overrides=req.voice_overrides,
    )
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
        )
        return CinematicSynthesizeResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Cinematic multi-voice synthesis failed: {str(e)}") from e
