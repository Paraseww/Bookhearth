"""Neural voice synthesis and HTTP Range audio streaming endpoints."""
import os
import re
from typing import Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.auth import current_user, owns_audio_file, owns_path_book
from app.config import AUDIO_DIR
from app.deps import docling_service, get_chapter_source_text, require_ai, resolve_book_chapter, tts_service
from app.models import SynthesizeRequest, SynthesizeResponse, VoicesResponse
from app.services import summary_store
from app.services.tts_service import words_path
from app.services.kokoro.engine import VoicesNotReady
from app.services.voices import DEFAULT_VOICE, resolve_voice

router = APIRouter(tags=["audio"])

_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


def stream_file_range(filepath: str, start: int, end: int, chunk_size: int = 64 * 1024):
    """Yields byte chunks for HTTP Range partial content streaming."""
    with open(filepath, "rb") as f:
        f.seek(start)
        remaining = (end - start) + 1
        while remaining > 0:
            read_size = min(chunk_size, remaining)
            data = f.read(read_size)
            if not data:
                break
            remaining -= len(data)
            yield data


def parse_range_header(range_header: str, file_size: int) -> Optional[Tuple[int, int]]:
    """
    Parses a single-range ``Range`` header into an inclusive ``(start, end)`` pair.

    Supports ``bytes=N-M``, open-ended ``bytes=N-`` and suffix ``bytes=-N`` (last N bytes).
    An end past EOF is clamped to the last byte. Returns None when the header is malformed
    or the range is unsatisfiable (the caller answers 416).
    """
    match = _RANGE_RE.fullmatch(range_header.strip())
    if not match or file_size <= 0:
        return None
    start_str, end_str = match.groups()

    if not start_str:
        if not end_str:
            return None
        suffix_length = int(end_str)
        if suffix_length == 0:
            return None
        return max(0, file_size - suffix_length), file_size - 1

    start = int(start_str)
    end = int(end_str) if end_str else file_size - 1
    if start >= file_size or start > end:
        return None
    return start, min(end, file_size - 1)


@router.get("/api/voices", response_model=VoicesResponse)
def get_supported_voices():
    """Returns curated list of high-quality neural voices."""
    return VoicesResponse(
        voices=tts_service.get_supported_voices(),
        default_voice=DEFAULT_VOICE,
    )


def _synthesis_text(book_id: str, chapter_id: str, use_clean_script: bool):
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    if use_clean_script and chapter.clean_script:
        return chapter, chapter.clean_script
    return chapter, get_chapter_source_text(book_id, entry, chapter)


@router.post("/api/books/{book_id}/chapters/{chapter_id}/synthesize", response_model=SynthesizeResponse, dependencies=[Depends(current_user), Depends(owns_path_book), Depends(require_ai)])
async def synthesize_chapter_audio(
    book_id: str,
    chapter_id: str,
    req: Optional[SynthesizeRequest] = None,
):
    """
    Speaks the chapter with the Kokoro voices on this computer.
    Prioritizes AI clean script if available, falls back to the full chapter text.
    Uses deterministic caching in storage/audio/ for instant re-listening.
    """
    request_data = req or SynthesizeRequest()
    voice = resolve_voice(request_data.voice)

    chapter, text_to_speak = await run_in_threadpool(
        _synthesis_text, book_id, chapter_id, bool(request_data.use_clean_script)
    )

    if not text_to_speak.strip():
        raise HTTPException(status_code=400, detail="Chapter has no readable text to synthesize")

    try:
        result = await tts_service.synthesize_chapter(
            book_id=book_id,
            chapter_id=chapter.id,
            text=text_to_speak,
            voice=voice,
            speed=request_data.speed or 1.0,
        )
        return SynthesizeResponse(**result)
    except VoicesNotReady as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Voice synthesis error: {str(e)}") from e


@router.post("/api/books/{book_id}/chapters/{chapter_id}/summary/synthesize", response_model=SynthesizeResponse, dependencies=[Depends(current_user), Depends(owns_path_book)])
async def synthesize_summary_audio(book_id: str, chapter_id: str, req: Optional[SynthesizeRequest] = None):
    """The narrator reads the chapter's saved summary and its key points (cached like chapter audio)."""
    request_data = req or SynthesizeRequest()
    voice = resolve_voice(request_data.voice)
    _, chapter = await run_in_threadpool(resolve_book_chapter, book_id, chapter_id)
    saved = summary_store.read_summary(summary_store.summary_path(docling_service.cache_dir, book_id, chapter.id))
    if not saved:
        raise HTTPException(status_code=404, detail="No summary yet")
    try:
        result = await tts_service.synthesize_chapter(
            book_id=book_id, chapter_id=f"{chapter.id}_summary", text=summary_store.spoken_summary(saved),
            voice=voice, speed=request_data.speed or 1.0,
        )
        return SynthesizeResponse(**result)
    except VoicesNotReady as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Voice synthesis error: {str(e)}") from e


@router.get("/api/audio/{filename}/words", dependencies=[Depends(owns_audio_file)])
async def audio_word_timings(filename: str):
    """When each word of this audio is spoken (for read-along highlighting): {"v": 1, "words": [[start_ms, end_ms, text]]}."""
    safe_filename = os.path.basename(filename)
    path = words_path(os.path.join(AUDIO_DIR, safe_filename))
    if not safe_filename.endswith(".mp3") or not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Word timings not found")
    return FileResponse(path, media_type="application/json")


@router.get("/api/audio/{filename}", dependencies=[Depends(owns_audio_file)])
async def stream_audio_file(filename: str, request: Request):
    """
    HTTP Range partial-content streaming endpoint for neural audiobook MP3s.
    Enables seeking, scrubbing, and fast browser audio playback.
    """
    safe_filename = os.path.basename(filename)
    filepath = os.path.join(AUDIO_DIR, safe_filename)

    if not safe_filename or not os.path.isfile(filepath):
        raise HTTPException(status_code=404, detail="Audio file not found")

    file_size = os.path.getsize(filepath)
    range_header = request.headers.get("range")

    if range_header:
        byte_range = parse_range_header(range_header, file_size)
        if byte_range is None:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})

        start, end = byte_range
        headers = {
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str((end - start) + 1),
            "Content-Type": "audio/mpeg",
        }
        return StreamingResponse(
            stream_file_range(filepath, start, end),
            status_code=206,
            headers=headers,
        )

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(file_size),
        "Content-Type": "audio/mpeg",
    }
    return StreamingResponse(
        stream_file_range(filepath, 0, file_size - 1),
        status_code=200,
        headers=headers,
    )
