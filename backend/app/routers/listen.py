"""Listening sessions: start one at a paragraph, then fetch its audio part by part."""
import os
from typing import Callable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from app import deps
from app.auth import current_user, owns_path_book
from app.deps import cinematic_service, require_ai, tts_service
from app.accounts import User
from app.models import ListenRequest, ListenResponse, PartInfo
from app.routers.audio import _synthesis_text
from app.routers.cinematic import NARRATOR_ALIASES, _cast_with_fallback, _validate_overrides
from app.services.kokoro.engine import VoicesNotReady
from app.services.listening.script import (Unit, cinematic_units, find_start, narration_paragraphs, narrator_units,
                                           start_at_sentence, with_cast)
from app.services.voices import DEFAULT_VOICE, resolve_voice

router = APIRouter(tags=["listen"])

NO_TEXT = "Chapter has no readable text to listen to"


def _narrator_units(book_id: str, chapter_id: str, voice: str) -> List[Unit]:
    """Blocking: the chapter's text, prepared for speech, as script units."""
    _, text = _synthesis_text(book_id, chapter_id, True)
    return narrator_units(tts_service.prepare_text_for_speech(text), voice)


def _cast_units(book_id: str, chapter_id: str, voice: str) -> Optional[List[Unit]]:
    """Blocking: the chapter's units with quotes in the characters' voices; None while the chapter has no cast
    for its current text (the agent's voices step has not run yet)."""
    from app.services.dialogue import chapter_cast
    from app.services.dialogue.cast import voice_of
    from app.services.dialogue.quotes import find_quotes

    _, text = _synthesis_text(book_id, chapter_id, True)
    prepared = tts_service.prepare_text_for_speech(text)
    paras = narration_paragraphs(prepared)
    who = chapter_cast.read(deps.voices_cast_path(book_id, chapter_id), paras)
    if who is None:
        return None
    cast = deps.book_cast(book_id)
    return with_cast(narrator_units(prepared, voice), paras, find_quotes(paras), who,
                     lambda speaker: voice_of(cast, speaker, voice))


def _listen_units(book_id: str, chapter_id: str, voice: str, characters: bool) -> List[Unit]:
    if characters:
        units = _cast_units(book_id, chapter_id, voice)
        if units is not None:
            return units
    return _narrator_units(book_id, chapter_id, voice)


def _cinematic_units(book_id: str, chapter_id: str, narrator: str, overrides) -> List[Unit]:
    """Blocking: the chapter's cast turns as script units, each in its character's voice."""
    _, segments, characters = _cast_with_fallback(book_id, chapter_id)
    voice_dict = cinematic_service.assign_character_voices(
        characters=characters, narrator_voice=narrator, voice_overrides=overrides)
    by_speaker = {name: data["voice_id"] for name, data in voice_dict.items()}

    def voice_of(speaker: str) -> str:
        if speaker.strip().lower() in NARRATOR_ALIASES:
            return narrator
        return by_speaker.get(speaker, narrator)

    prepared = [{**seg, "text": tts_service.prepare_text_for_speech(seg.get("text") or "")} for seg in segments]
    return cinematic_units(prepared, voice_of)


def _start_fraction(units: List[Unit], start: int) -> float:
    total = sum(len(u.text.split()) for u in units)
    return sum(len(u.text.split()) for u in units[:start]) / total if total else 0.0


@router.post(
    "/api/books/{book_id}/chapters/{chapter_id}/listen",
    response_model=ListenResponse,
    dependencies=[Depends(owns_path_book), Depends(require_ai)],
)
async def start_listening(book_id: str, chapter_id: str, req: ListenRequest, user: User = Depends(current_user)):  # noqa: B008
    voice = resolve_voice(req.voice or DEFAULT_VOICE)
    recast: Optional[Callable[[], Optional[List[Unit]]]] = None
    if req.mode == "cinematic":
        overrides = _validate_overrides(req.voice_overrides)
        units = await run_in_threadpool(_cinematic_units, book_id, chapter_id, voice, overrides)
        next_chapter = None
    else:
        characters = deps.accounts.get_prefs(user.id)["character_voices"]
        cast = await run_in_threadpool(_cast_units, book_id, chapter_id, voice) if characters else None
        units = cast if cast is not None else await run_in_threadpool(_narrator_units, book_id, chapter_id, voice)
        if characters and cast is None:
            # The narrator starts now; the characters' voices join when the agent has cast the chapter.
            recast = lambda: _cast_units(book_id, chapter_id, voice)  # noqa: E731
        next_chapter = None
        if req.next_chapter_id:
            nxt = req.next_chapter_id
            # The worker calls this off the event loop (asyncio.to_thread), so it may read files.
            next_chapter: Callable[[], List[Unit]] = lambda: _listen_units(book_id, nxt, voice, characters)  # noqa: E731
    if not units:
        raise HTTPException(status_code=400, detail=NO_TEXT)

    start = find_start(units, req.from_snippet, req.from_fraction)
    units = start_at_sentence(units, start, req.from_sentence)
    session = deps.listening.start(user.id, book_id, chapter_id, units, start, next_chapter)
    session.recast = recast
    return ListenResponse(session_id=session.id, start_unit=start, unit_count=len(units),
                          start_fraction=_start_fraction(units, start))


def _own_session(session_id: str, user: User):
    session = deps.listening.sessions.get(session_id)
    if session is None or session.user != user.id:
        raise HTTPException(status_code=404, detail="Listening session not found")
    return session


@router.get("/api/listen/{session_id}/parts/{n}", response_model=PartInfo)
async def get_part(session_id: str, n: int = Path(ge=0), heard_ms: int = 0, user: User = Depends(current_user)):  # noqa: B008
    session = _own_session(session_id, user)
    try:
        part = await deps.listening.wait_part(session_id, n, heard_ms)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="Listening session not found") from e
    except VoicesNotReady as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    if part is None:
        if session.done and n >= len(session.parts):
            raise HTTPException(status_code=404, detail="No such part")
        return Response(status_code=204)
    return PartInfo(n=part.n, audio_url=f"/api/listen/{session_id}/parts/{n}/audio", words=part.words,
                    start_ms=part.start_ms, duration_ms=part.duration_ms, last=part.last)


@router.get("/api/listen/{session_id}/parts/{n}/audio")
async def get_part_audio(session_id: str, n: int = Path(ge=0), user: User = Depends(current_user)):  # noqa: B008
    session = _own_session(session_id, user)
    if n < 0 or n >= len(session.parts) or not os.path.exists(session.parts[n].path):
        raise HTTPException(status_code=404, detail="No such part")
    return FileResponse(session.parts[n].path, media_type="audio/mpeg")
