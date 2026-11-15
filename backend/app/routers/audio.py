"""Neural voice synthesis and HTTP Range audio streaming endpoints."""
import os
import re
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.config import AUDIO_DIR
from app.deps import get_chapter_source_text, resolve_book_chapter, tts_service
from app.models import SynthesizeRequest, SynthesizeResponse, VoicesResponse
from app.services.tts_service import DEFAULT_VOICE

router = APIRouter(tags=["audio"])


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


@router.post("/api/books/{book_id}/chapters/{chapter_id}/synthesize", response_model=SynthesizeResponse)
async def synthesize_chapter_audio(
    book_id: str,
    chapter_id: str,
    req: Optional[SynthesizeRequest] = None,
):
    """
    Synthesizes speech for the chapter using edge-tts.
    Prioritizes AI clean script if available, falls back to the full chapter text.
    Uses deterministic caching in storage/audio/ for instant re-listening.
    """
    request_data = req or SynthesizeRequest()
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
            voice=request_data.voice or DEFAULT_VOICE,
            speed=request_data.speed or 1.0,
        )
        return SynthesizeResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Voice synthesis error: {str(e)}") from e


@router.get("/api/audio/{filename}")
async def stream_audio_file(filename: str, request: Request):
    """
    HTTP Range partial-content streaming endpoint for neural audiobook MP3s.
    Enables seeking, scrubbing, and fast browser audio playback.
    """
    safe_filename = os.path.basename(filename)
    filepath = os.path.join(AUDIO_DIR, safe_filename)

    if not os.path.exists(filepath) or not os.path.isfile(filepath):
        raise HTTPException(status_code=404, detail="Audio file not found")

    file_size = os.path.getsize(filepath)
    range_header = request.headers.get("range")

    if range_header:
        # Range header format: bytes=start-end
        range_match = re.match(r"bytes=(\d+)-(\d*)", range_header.strip())
        if not range_match:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})

        start_str, end_str = range_match.groups()
        start = int(start_str)
        end = int(end_str) if end_str else file_size - 1

        if start >= file_size or end >= file_size or start > end:
            return Response(
                status_code=416,
                headers={"Content-Range": f"bytes */{file_size}"},
            )

        content_length = (end - start) + 1
        headers = {
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(content_length),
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
