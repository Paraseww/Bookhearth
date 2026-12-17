"""LLM "cognitive pillar" endpoints: metadata, script doctor, summary, casting.

Handlers are plain ``def`` so the blocking LLM calls run in FastAPI's threadpool.
"""
import logging
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from app.services import epub_ingest
from app.deps import (
    docling_service,
    get_chapter_source_text,
    get_or_create_cast,
    ai_for_user,
    pdf_service,
    require_ai,
    resolve_book,
    resolve_book_chapter,
    store,
)
from app.accounts import User
from app.auth import current_user
from app.services import summary_store
from app.services.usage_ledger import label as usage_label
from app.models import (
    CastingResponse,
    ChapterSummaryResponse,
    CleanScriptResponse,
    RefineMetadataResponse,
)

logger = logging.getLogger("echo.api")

router = APIRouter(tags=["ai"])


def _build(response_cls, result):
    """Validates LLM-derived output; a schema mismatch is the model's fault, not the client's."""
    try:
        return response_cls(**result)
    except ValidationError:
        raise HTTPException(status_code=502, detail="Model returned malformed output") from None


@router.post("/api/books/{book_id}/refine-metadata", response_model=RefineMetadataResponse, dependencies=[Depends(require_ai)])
def refine_metadata(book_id: str, user: User = Depends(current_user)):  # noqa: B008
    """Pillar 1: Metadata Detective - Recovers Title, Subtitle, Author, and Genre."""
    entry = resolve_book(book_id)
    file_path = entry.get("file_path")

    cover_text = ""
    if file_path and os.path.exists(file_path):
        if entry["metadata"].format == "epub":
            try:
                cover_text = epub_ingest.cover_text(file_path)
            except ValueError:  # the EPUB can't be read now: refine from the stored title only
                cover_text = ""
        else:
            cover_text = pdf_service.get_cover_text(file_path, max_pages=4)

    metadata = entry["metadata"]
    result = ai_for_user(user.id).refine_book_metadata(
        cover_text,
        default_title=metadata.title,
        default_author=metadata.author,
    )

    if result.get("title"):
        metadata.title = result["title"]
    if result.get("subtitle"):
        metadata.subtitle = result["subtitle"]
    if result.get("author") and result["author"] != "Unknown":
        metadata.author = result["author"]
    if result.get("genre"):
        metadata.genre = result["genre"]
    if result.get("one_sentence_description"):
        metadata.description = result["one_sentence_description"]

    if result.get("ai_enhanced"):
        try:
            store.save()
        except Exception as e:
            logger.warning(f"Could not persist refined metadata for {book_id}: {e}")

    return _build(RefineMetadataResponse, result)


@router.post("/api/books/{book_id}/chapters/{chapter_id}/clean-script", response_model=CleanScriptResponse, dependencies=[Depends(require_ai)])
def clean_script(book_id: str, chapter_id: str, user: User = Depends(current_user)):  # noqa: B008
    """Pillar 2: Audio Script Doctor - Rewrites print text into spoken narration with selected LLM."""
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    raw_text = get_chapter_source_text(book_id, entry, chapter)
    result = ai_for_user(user.id).clean_audio_script(raw_text, chapter.title)

    chapter.clean_script = result["clean_script"]
    # The cast is derived from the clean script, so a new script invalidates it.
    entry.setdefault("cast_cache", {}).pop(chapter.id, None)
    return _build(CleanScriptResponse, result)


@router.post("/api/books/{book_id}/chapters/{chapter_id}/summary", response_model=ChapterSummaryResponse, dependencies=[Depends(require_ai)])
def chapter_summary(book_id: str, chapter_id: str, user: User = Depends(current_user)):  # noqa: B008
    """The chapter's 2-minute summary: the saved one, else made once with Claude, trimmed to about two minutes and
    saved (a failed one is not saved)."""
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    path = summary_store.summary_path(docling_service.cache_dir, book_id, chapter.id)
    saved = summary_store.read_summary(path)
    if saved:
        return ChapterSummaryResponse(**saved, ai_enhanced=True)
    text_to_summarize = chapter.clean_script or get_chapter_source_text(book_id, entry, chapter)
    ai = ai_for_user(user.id)
    with usage_label(book_id, chapter.id, "summary"):
        response = _summary_with_claude(ai, chapter.title, text_to_summarize)
    if response.quick_summary and not response.error:
        summary_store.write_summary(path, response.model_dump())
    return response


def _summary_with_claude(ai, title: str, text: str) -> ChapterSummaryResponse:
    """A chapter summary from Claude, shortened once with Claude when far over two minutes."""
    response = _build(ChapterSummaryResponse, ai.summarize_chapter(title, text))
    if response.quick_summary and not response.error:
        fitted = summary_store.fit_summary(response.model_dump())
        if summary_store.needs_shortening(fitted):
            # Far over two minutes: Claude rewrites it shorter once; if that fails, the long one is kept whole.
            shorter = ai.shorten_summary(title, fitted["quick_summary"], summary_store.SUMMARY_TARGET_WORDS)
            if shorter and len(shorter.split()) < len(fitted["quick_summary"].split()):
                fitted["quick_summary"] = shorter
        response = ChapterSummaryResponse(**fitted)
    return response


@router.get("/api/books/{book_id}/chapters/{chapter_id}/summary", response_model=ChapterSummaryResponse)
def saved_chapter_summary(book_id: str, chapter_id: str):
    """The chapter's saved summary (no Claude); 404 when none was made yet."""
    _, chapter = resolve_book_chapter(book_id, chapter_id)
    saved = summary_store.read_summary(summary_store.summary_path(docling_service.cache_dir, book_id, chapter.id))
    if not saved:
        raise HTTPException(status_code=404, detail="No summary yet")
    return ChapterSummaryResponse(**saved, ai_enhanced=True)


@router.post("/api/books/{book_id}/chapters/{chapter_id}/cast-dialogue", response_model=CastingResponse, dependencies=[Depends(require_ai)])
def cast_dialogue(book_id: str, chapter_id: str):
    """Pillar 3: Casting Director - Identifies character dialogue turns with selected LLM."""
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    result = get_or_create_cast(book_id, entry, chapter)
    return _build(CastingResponse, result)
