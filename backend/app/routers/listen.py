"""Listening sessions: start one at a paragraph, then fetch its audio part by part."""
import os
from typing import Callable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from app import deps
from app.auth import current_user, owns_path_book
from app.deps import require_ai, tts_service
from app.accounts import User
from app.models import ListenRequest, ListenResponse, PartInfo
from app.routers.audio import _synthesis_text
from app.services.kokoro.engine import VoicesNotReady
from app.services.listening.sessions import VOICES_WAIT_S
from app.services.listening.script import (Unit, find_start, narration_paragraphs, narrator_units,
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


def _recast_when_ready(book_id: str, chapter_id: str, voice: str) -> Callable[[], Optional[List[Unit]]]:
    """The session's 5 s check for the characters' voices: the whole chapter is read again only when its cast file
    appeared or changed (looking at the file's time costs nothing)."""
    seen: List[Optional[float]] = [None]

    def check() -> Optional[List[Unit]]:
        try:
            changed = os.path.getmtime(deps.voices_cast_path(book_id, chapter_id))
        except OSError:
            return None
        if changed == seen[0]:
            return None
        seen[0] = changed
        return _cast_units(book_id, chapter_id, voice)

    return check


def _listen_units(book_id: str, chapter_id: str, voice: str, characters: bool) -> List[Unit]:
    if characters:
        units = _cast_units(book_id, chapter_id, voice)
        if units is not None:
            return units
    return _narrator_units(book_id, chapter_id, voice)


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
    characters = deps.accounts.get_prefs(user.id)["character_voices"]
    cast = await run_in_threadpool(_cast_units, book_id, chapter_id, voice) if characters else None
    units = cast if cast is not None else await run_in_threadpool(_narrator_units, book_id, chapter_id, voice)
    wait = False
    if characters and cast is None:
        # The characters' voices join when the agent has cast the chapter. While that cast is on its way nothing is
        # read (a man's lines never in a woman's narrator voice); else the narrator starts now.
        check = _recast_when_ready(book_id, chapter_id, voice)
        wait = await run_in_threadpool(deps.character_voices_coming, book_id, chapter_id)

        def recast() -> Optional[List[Unit]]:
            fresh = check()  # cut where the session starts, like ``units`` below
            return start_at_sentence(fresh, start, req.from_sentence) if fresh is not None else None
    next_chapter = None
    if req.next_chapter_id:
        nxt = req.next_chapter_id
        # The worker calls this off the event loop (asyncio.to_thread), so it may read files.
        next_chapter: Callable[[], List[Unit]] = lambda: _listen_units(book_id, nxt, voice, characters)  # noqa: E731
    if not units:
        raise HTTPException(status_code=400, detail=NO_TEXT)

    start = find_start(units, req.from_snippet, req.from_fraction)
    units = start_at_sentence(units, start, req.from_sentence)
    eta = await run_in_threadpool(deps.voices_eta_s, book_id, chapter_id) if wait else None
    # No ``await`` from here on: the worker would read the first words before it knows that it has to wait.
    session = deps.listening.start(user.id, book_id, chapter_id, units, start, next_chapter)
    session.recast = recast
    if wait:
        session.wait_for_cast = lambda: deps.character_voices_coming(book_id, chapter_id)
        session.wait_until = deps.listening.clock() + VOICES_WAIT_S
    return ListenResponse(session_id=session.id, start_unit=start, unit_count=len(units),
                          start_fraction=_start_fraction(units, start), waiting_for_voices=wait,
                          voices_eta_s=eta)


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


@router.get("/api/books/{book_id}/characters", dependencies=[Depends(owns_path_book)])
def book_characters(book_id: str):
    """The book's characters that have a voice of their own, most heard first (the Voices panel)."""
    from app.services.voices import voice_name

    cast = deps.book_cast(book_id)
    chars = [{"name": n, "gender": c["gender"], "voice": c["voice"], "voice_name": voice_name(c["voice"]),
              "lines": c["lines"]} for n, c in cast["characters"].items() if c.get("voice")]
    return sorted(chars, key=lambda c: -c["lines"])
