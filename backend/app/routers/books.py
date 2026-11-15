"""PDF ingestion, book/chapter retrieval and Docling layout endpoints."""
import logging
import os
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app.config import UPLOAD_DIR
from app.deps import docling_service, pdf_service, resolve_book, resolve_book_chapter, store
from app.models import BookStatusResponse, EnhancedLayoutResponse, UploadResponse

logger = logging.getLogger("echo.api")

router = APIRouter(tags=["books"])


def _ingest(saved_path: str, original_filename: str):
    """Blocking part of upload: parse, register and start background prefetch."""
    book_meta, chapters = pdf_service.extract_book(saved_path, original_filename)

    # Populate initial chapter extraction statuses
    for ch in chapters:
        ch.extraction_status = docling_service.get_chapter_status(book_meta.book_id, ch.id)

    store.put(book_meta.book_id, {
        "metadata": book_meta,
        "chapters": {ch.id: ch for ch in chapters},
        "file_path": saved_path,
        "cast_cache": {},
    })

    # Trigger background Docling layout prefetching for chapters
    docling_service.prefetch_remaining_chapters(
        book_id=book_meta.book_id,
        chapters=chapters,
        pdf_path=saved_path,
    )
    return book_meta, chapters


@router.post("/api/upload", response_model=UploadResponse)
async def upload_pdf(file: Annotated[UploadFile, File()]):
    """Ingests and parses PDF, extracting chapter segments and front matter."""
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Uploaded file must be a PDF")

    safe_filename = file.filename.replace(" ", "_")
    saved_path = os.path.join(UPLOAD_DIR, safe_filename)

    with open(saved_path, "wb") as buffer:
        while chunk := await file.read(1024 * 1024):
            buffer.write(chunk)

    try:
        book_meta, chapters = await run_in_threadpool(_ingest, saved_path, file.filename)
        return UploadResponse(success=True, book=book_meta, chapters=chapters)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to extract PDF: {str(e)}") from e


@router.post("/api/books/{book_id}/chapters/{chapter_id}/enhance-layout", response_model=EnhancedLayoutResponse)
def enhance_chapter_layout(book_id: str, chapter_id: str):
    """Pillar 5: AI Layout Engine (Docling) - Parses active chapter on demand into structured markdown."""
    entry, chapter = resolve_book_chapter(book_id, chapter_id)

    pdf_path = entry.get("file_path")
    if not pdf_path or not os.path.exists(pdf_path):
        raise HTTPException(status_code=404, detail="Source PDF file not found")

    try:
        res = docling_service.enhance_chapter(
            book_id=book_id,
            chapter_id=chapter.id,
            pdf_path=pdf_path,
            start_page=chapter.start_page,
            end_page=chapter.end_page,
        )
        chapter.enhanced_layout_text = res["enhanced_layout_text"]
        chapter.extraction_status = "ready"

        # Trigger background prefetch for uncached sibling chapters
        docling_service.prefetch_remaining_chapters(
            book_id=book_id,
            chapters=list(entry["chapters"].values()),
            pdf_path=pdf_path,
        )

        return EnhancedLayoutResponse(**res)
    except Exception as e:
        logger.exception("Layout enhancement failed")
        raise HTTPException(status_code=500, detail=f"Failed to enhance layout: {str(e)}") from e


@router.get("/api/books/{book_id}/status", response_model=BookStatusResponse)
def get_book_status(book_id: str):
    """Real-time extraction status for all chapters of a book."""
    chapters = resolve_book(book_id)["chapters"]
    status_map = {}
    ready_count = 0
    for cid in chapters.keys():
        st = docling_service.get_chapter_status(book_id, cid)
        status_map[cid] = st
        if st == "ready":
            ready_count += 1

    return BookStatusResponse(
        book_id=book_id,
        total_chapters=len(chapters),
        ready_chapters=ready_count,
        is_complete=(ready_count == len(chapters) and len(chapters) > 0),
        chapters_status=status_map,
    )


@router.get("/api/books/{book_id}")
def get_book(book_id: str):
    entry = resolve_book(book_id)
    chapters_list = list(entry["chapters"].values())
    for ch in chapters_list:
        if not ch.enhanced_layout_text:
            cached = docling_service.get_cached_markdown(book_id, ch.id)
            if cached:
                ch.enhanced_layout_text = cached
        ch.extraction_status = docling_service.get_chapter_status(book_id, ch.id)
    return {
        "book": entry["metadata"],
        "chapters": chapters_list,
    }


@router.get("/api/books/{book_id}/chapters/{chapter_id}")
def get_chapter(book_id: str, chapter_id: str):
    _, chapter = resolve_book_chapter(book_id, chapter_id)
    if not chapter.enhanced_layout_text:
        cached = docling_service.get_cached_markdown(book_id, chapter.id)
        if cached:
            chapter.enhanced_layout_text = cached
    chapter.extraction_status = docling_service.get_chapter_status(book_id, chapter.id)
    return chapter
