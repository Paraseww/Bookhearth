"""PDF ingestion, book/chapter retrieval and Docling layout endpoints."""
import hashlib
import logging
import os
import re
import uuid
from typing import Annotated, List, Optional

from fastapi import APIRouter, File, HTTPException, Response, UploadFile
from starlette.concurrency import run_in_threadpool

from app import config
from app.config import AUDIO_DIR, UPLOAD_DIR
from app.deps import docling_service, pdf_service, resolve_book, resolve_book_chapter, store
from app.models import BookMetadata, BookStatusResponse, Chapter, EnhancedLayoutResponse, FixRequest, UploadResponse
from app.services.quality_check import FREE, find_issues, free_fix, split_blocks
from app.services.text_layer import pages_needing_ocr

logger = logging.getLogger("echo.api")

router = APIRouter(tags=["books"])

_CHUNK = 1024 * 1024
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def display_filename(raw: Optional[str]) -> str:
    """Client filename reduced to a harmless display name (never used as a path)."""
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = _CONTROL_CHARS.sub("", name).strip()
    return name[:200] or "book.pdf"


def _remove_quietly(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _ingest(saved_path: str, display_name: str, book_id: str):
    """Blocking part of upload: parse, register and start background prefetch."""
    book_meta, chapters = pdf_service.extract_book(saved_path, display_name, book_id=book_id)

    # Populate initial chapter extraction statuses, and mark chapters with scanned pages
    scanned = set(pages_needing_ocr(saved_path))
    if scanned:
        logger.info(f"{display_name}: {len(scanned)} scanned page(s) will be read with OCR.")
    for ch in chapters:
        ch.extraction_status = docling_service.get_chapter_status(book_meta.book_id, ch.id)
        ch.needs_ocr = any(p in scanned for p in range(ch.start_page, ch.end_page + 1))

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


@router.get("/api/books", response_model=List[BookMetadata])
def list_books():
    """Library: every uploaded book that is still on disk, newest first."""
    return store.list_books()


@router.post("/api/upload", response_model=UploadResponse)
async def upload_pdf(file: Annotated[UploadFile, File()]):
    """Ingests and parses PDF, extracting chapter segments and front matter.

    The file is stored content-addressed as ``<sha256[:16]>.pdf``; uploading the
    same bytes again returns the existing book.
    """
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Uploaded file must be a PDF")
    display_name = display_filename(file.filename)

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    part_path = os.path.join(UPLOAD_DIR, f"{uuid.uuid4().hex}.part")
    sha = hashlib.sha256()
    size = 0
    head = b""
    try:
        with open(part_path, "wb") as buffer:
            while chunk := await file.read(_CHUNK):
                size += len(chunk)
                if size > config.MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File too large (limit {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB)",
                    )
                if len(head) < 5:
                    head += chunk[: 5 - len(head)]
                sha.update(chunk)
                buffer.write(chunk)
        if head != b"%PDF-":
            raise HTTPException(status_code=400, detail="File is not a PDF")
    except BaseException:
        _remove_quietly(part_path)
        raise

    book_id = sha.hexdigest()[:16]

    existing = store.get_or_rehydrate(book_id)
    if existing is not None and os.path.isfile(existing.get("file_path") or ""):
        _remove_quietly(part_path)
        return UploadResponse(success=True, book=existing["metadata"], chapters=list(existing["chapters"].values()))

    final_path = os.path.join(UPLOAD_DIR, f"{book_id}.pdf")
    upload_root = os.path.realpath(UPLOAD_DIR) + os.sep
    if not os.path.realpath(final_path).startswith(upload_root):
        _remove_quietly(part_path)
        raise HTTPException(status_code=400, detail="Invalid upload path")
    os.replace(part_path, final_path)

    try:
        book_meta, chapters = await run_in_threadpool(_ingest, final_path, display_name, book_id)
    except Exception as e:
        logger.exception(f"Failed to extract uploaded PDF {display_name!r}")
        _remove_quietly(final_path)
        raise HTTPException(status_code=500, detail="Failed to read this PDF. It may be damaged or unsupported.") from e
    return UploadResponse(success=True, book=book_meta, chapters=chapters)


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
            title=chapter.title,
            start_marker=chapter.start_marker,
            end_marker=chapter.end_marker,
            kind=chapter.kind or "chapter",
        )
        # The cache holds the extraction; the reader gets it with any fixes applied.
        res["enhanced_layout_text"] = docling_service.get_cached_markdown(book_id, chapter.id) or res["enhanced_layout_text"]
        chapter.enhanced_layout_text = res["enhanced_layout_text"]
        chapter.extraction_status = "ready"
        _fill_quality(book_id, chapter)
        res.update(issues=chapter.issues, fixes=chapter.fixes, too_short=chapter.too_short)

        # Keep extracting in the background, starting with the chapter after this one
        docling_service.prefetch_remaining_chapters(
            book_id=book_id,
            chapters=list(entry["chapters"].values()),
            pdf_path=pdf_path,
            focus_chapter_id=chapter.id,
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


def _fill_quality(book_id: str, chapter: Chapter) -> None:
    """Sets the chapter's open issues, applied fixes and missing-text flag."""
    quality = docling_service.chapter_quality(book_id, chapter.id, chapter.word_count, chapter.kind or "chapter")
    chapter.issues, chapter.fixes, chapter.too_short = quality["issues"], quality["fixes"], quality["too_short"]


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
        _fill_quality(book_id, ch)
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
    _fill_quality(book_id, chapter)
    return chapter


def _text_changed(book_id: str, entry, chapter: Chapter, text: str) -> Chapter:
    """After a fix or undo: new text, so the old script and dialogue casting are dropped."""
    chapter.enhanced_layout_text = text
    chapter.clean_script = None
    entry.setdefault("cast_cache", {}).pop(chapter.id, None)
    _fill_quality(book_id, chapter)
    return chapter


@router.post("/api/books/{book_id}/chapters/{chapter_id}/fixes")
def apply_fixes(book_id: str, chapter_id: str, request: FixRequest):
    """Applies fixes for the given issues, or for all of them (``all``).

    Free fixes are made by rules right away. Issues that need AI are left
    open unless ``use_ai`` is set (AI fixes: see the AI routes).
    """
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    text = docling_service.get_cached_markdown(book_id, chapter.id)
    if text is None:
        raise HTTPException(status_code=409, detail="This chapter has not been extracted yet.")
    issues = {i["id"]: i for i in find_issues(text)}
    wanted = [i["id"] for i in issues.values() if i["kind"] == FREE] if request.all else list(request.issue_ids)
    missing = [i for i in wanted if i not in issues]
    if missing:
        raise HTTPException(status_code=404, detail="That problem is no longer in the chapter.")
    for issue_id in wanted:
        current = docling_service.get_cached_markdown(book_id, chapter.id) or ""
        issue = next((i for i in find_issues(current) if i["id"] == issue_id), None)
        if issue is None or issue["kind"] != FREE:
            continue  # gone after an earlier fix (two fixes on one block), or needs AI
        _, after = free_fix(issue, split_blocks(current))
        text = docling_service.apply_fix(book_id, chapter.id, issue_id, after, by=FREE)
    return _text_changed(book_id, entry, chapter, text)


@router.delete("/api/books/{book_id}/chapters/{chapter_id}/fixes/{fix_id}")
def undo_fix(book_id: str, chapter_id: str, fix_id: str):
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    try:
        text = docling_service.undo_fix(book_id, chapter.id, fix_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="That fix was not found.") from e
    return _text_changed(book_id, entry, chapter, text)


@router.delete("/api/books/{book_id}", status_code=204)
def delete_book(book_id: str):
    """Removes a book from the library with its PDF, extracted chapter texts and audio."""
    if not store.delete(book_id):
        raise HTTPException(status_code=404, detail="Book not found")
    prefix = f"audio_{book_id}_"
    try:
        names = os.listdir(AUDIO_DIR)
    except OSError:
        names = []
    for name in names:
        if name.startswith(prefix) and name.endswith(".mp3"):
            _remove_quietly(os.path.join(AUDIO_DIR, name))
    return Response(status_code=204)
