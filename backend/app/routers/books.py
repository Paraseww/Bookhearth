"""PDF ingestion, book/chapter retrieval and Docling layout endpoints."""
import hashlib
import logging
import os
import re
import uuid
from typing import Annotated, Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from app import config
from app.accounts import User
from app.auth import current_user
from app.config import AUDIO_DIR, UPLOAD_DIR
from app.deps import ai_for_user, book_agent, book_details, book_cast, character_voices_on, docling_service, narration_paragraphs_for, ensure_epub_text, is_epub, require_ai, pdf_service, resolve_book, resolve_book_chapter, store, voices_cast_path
from app.models import AgentState, BookMetadata, BookStatusResponse, Chapter, EnhancedLayoutResponse, FixRequest, UploadResponse
from app.services.body_text import body_x_height
from app.services import epub_ingest, formula_images
from app.services.dialogue import chapter_cast
from app.services.epub_book import EpubError
from app.services.finding import chapter as finding_chapter
from app.services.quality_check import AI, FREE, find_issues, free_fix, split_blocks
from app.services.text_layer import pages_needing_ocr

logger = logging.getLogger("echo.api")

router = APIRouter(tags=["books"])

_CHUNK = 1024 * 1024
NOT_READABLE_EPUB = "This file is not a readable EPUB."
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


def _ingest(saved_path: str, display_name: str, book_id: str, owner_id: str):
    """Blocking part of upload: parse, register and start background prefetch."""
    book_meta, chapters = pdf_service.extract_book(saved_path, display_name, book_id=book_id, llm=ai_for_user(owner_id))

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
    }, owner_id)

    # Trigger background Docling layout prefetching for chapters
    docling_service.prefetch_remaining_chapters(
        book_id=book_meta.book_id,
        chapters=chapters,
        pdf_path=saved_path,
    )
    # The author is only on the cover: Claude reads it in the background.
    book_details.start(book_meta.book_id)
    return book_meta, chapters


def _ingest_epub(saved_path: str, display_name: str, book_id: str, owner_id: str):
    """Blocking part of an EPUB upload: read it, write every chapter's text, register the book."""
    book_meta, chapters, texts = epub_ingest.build_book(saved_path, book_id, display_name)
    epub_ingest.write_texts(docling_service, book_id, chapters, texts, epub_path=saved_path)
    store.put(book_meta.book_id, {
        "metadata": book_meta,
        "chapters": {ch.id: ch for ch in chapters},
        "file_path": saved_path,
        "cast_cache": {},
    }, owner_id)
    if not book_meta.author or book_meta.author == "Unknown":
        book_details.start(book_meta.book_id)  # no author in the EPUB: Claude reads the first pages
    return book_meta, chapters


@router.get("/api/books", response_model=List[BookMetadata])
def list_books(later: BackgroundTasks, user: User = Depends(current_user)):  # noqa: B008
    """Library: the reader's books that are still on disk, newest first.

    Books whose author is still unknown get their cover read once in the background.
    """
    books = store.list_books(user.id)
    unknown = [m.book_id for m in books if not m.details_checked and (m.author or "Unknown") == "Unknown"]
    if unknown:  # after the answer: the AI may need seconds to say that it is there, and the shelf must not wait
        later.add_task(_read_covers, user.id, unknown)
    return books


def _read_covers(user_id: str, book_ids: List[str]) -> None:
    if ai_for_user(user_id).is_configured():
        for book_id in book_ids:
            book_details.start(book_id)


@router.post("/api/upload", response_model=UploadResponse, dependencies=[Depends(require_ai)])
async def upload_pdf(file: Annotated[UploadFile, File()], user: User = Depends(current_user)):  # noqa: B008
    """Ingests and parses PDF, extracting chapter segments and front matter.

    The file is stored content-addressed as ``<sha256[:16]>.pdf``, and book ids are
    per owner: the same person uploading the same PDF again gets the existing book,
    while another person gets their own.
    """
    name = (file.filename or "").lower()
    if not name.endswith((".pdf", ".epub")):
        raise HTTPException(status_code=400, detail="Bookhearth reads PDF and EPUB files.")
    is_book_epub = name.endswith(".epub")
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
        if is_book_epub:
            if not head.startswith(b"PK\x03\x04"):
                raise HTTPException(status_code=400, detail=NOT_READABLE_EPUB)
        elif head != b"%PDF-":
            raise HTTPException(status_code=400, detail="File is not a PDF")
    except BaseException:
        _remove_quietly(part_path)
        raise

    pdf_hex = sha.hexdigest()
    # Books made before accounts used the PDF's own hash; reuse one this user owns.
    legacy_id = pdf_hex[:16]
    book_id = legacy_id if store.owner_of(legacy_id) == user.id else hashlib.sha256(f"{user.id}:{pdf_hex}".encode()).hexdigest()[:16]

    existing = store.get_or_rehydrate(book_id) if store.owner_of(book_id) == user.id else None
    if existing is not None and os.path.isfile(existing.get("file_path") or ""):
        _remove_quietly(part_path)
        return UploadResponse(success=True, book=existing["metadata"], chapters=list(existing["chapters"].values()))

    final_path = os.path.join(UPLOAD_DIR, f"{book_id}.{'epub' if is_book_epub else 'pdf'}")
    upload_root = os.path.realpath(UPLOAD_DIR) + os.sep
    if not os.path.realpath(final_path).startswith(upload_root):
        _remove_quietly(part_path)
        raise HTTPException(status_code=400, detail="Invalid upload path")
    os.replace(part_path, final_path)

    try:
        ingest = _ingest_epub if is_book_epub else _ingest
        book_meta, chapters = await run_in_threadpool(ingest, final_path, display_name, book_id, user.id)
    except EpubError as e:
        _remove_quietly(final_path)
        docling_service.purge_book(book_id)
        raise HTTPException(status_code=400, detail=e.message) from e
    except Exception as e:
        if is_book_epub:
            logger.exception(f"Failed to ingest uploaded EPUB {display_name!r}")
            _remove_quietly(final_path)
            docling_service.purge_book(book_id)
            raise HTTPException(status_code=500, detail="Failed to read this EPUB.") from e
        logger.exception(f"Failed to extract uploaded PDF {display_name!r}")
        _remove_quietly(final_path)
        raise HTTPException(status_code=500, detail="Failed to read this PDF. It may be damaged or unsupported.") from e
    return UploadResponse(success=True, book=book_meta, chapters=chapters)


@router.post("/api/books/{book_id}/chapters/{chapter_id}/enhance-layout", response_model=EnhancedLayoutResponse, dependencies=[Depends(require_ai)])
def enhance_chapter_layout(book_id: str, chapter_id: str):
    """Pillar 5: AI Layout Engine (Docling) - Parses active chapter on demand into structured markdown."""
    entry, chapter = resolve_book_chapter(book_id, chapter_id)

    if is_epub(entry):
        text = chapter.enhanced_layout_text or ensure_epub_text(book_id, entry, chapter)
        if not text:
            raise HTTPException(status_code=404, detail="Source EPUB file not found")
        chapter.enhanced_layout_text = text
        chapter.extraction_status = "ready"
        _fill_quality(book_id, chapter)
        return EnhancedLayoutResponse(chapter_id=chapter.id, enhanced_layout_text=text, cached=True,
                                      engine="EPUB", issues=[], fixes=[], too_short=False,
                                      html_blocks=epub_ingest.read_html(docling_service, book_id, chapter.id))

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

        return EnhancedLayoutResponse(**res, body_x_pt=body_x_height(pdf_path, chapter.start_page, chapter.end_page))
    except Exception as e:
        logger.exception("Layout enhancement failed")
        raise HTTPException(status_code=500, detail=f"Failed to enhance layout: {str(e)}") from e


@router.get("/api/books/{book_id}/status", response_model=BookStatusResponse, dependencies=[Depends(require_ai)])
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


NOT_NEEDED_EPUB = "Not needed for EPUB books."


def _refuse_epub(entry) -> None:
    """PDF-only routes: an EPUB's text is exact, so there is nothing to find, fix or read again."""
    if is_epub(entry):
        raise HTTPException(status_code=409, detail=NOT_NEEDED_EPUB)


def is_epub_book(book_id: str) -> bool:
    entry = store.get_or_rehydrate(book_id)
    return entry is not None and is_epub(entry)


def _fill_quality(book_id: str, chapter: Chapter) -> None:
    """Sets the chapter's open issues, applied fixes and missing-text flag (none for EPUB books)."""
    if is_epub_book(book_id):
        chapter.issues, chapter.fixes, chapter.too_short = [], [], False
        return
    quality = docling_service.chapter_quality(book_id, chapter.id, chapter.word_count, chapter.kind or "chapter")
    chapter.issues, chapter.fixes, chapter.too_short = quality["issues"], quality["fixes"], quality["too_short"]


@router.get("/api/books/{book_id}", dependencies=[Depends(require_ai)])
def get_book(book_id: str):
    entry = resolve_book(book_id)
    chapters_list = list(entry["chapters"].values())
    if is_epub(entry):
        lost = next((ch for ch in chapters_list if not ch.enhanced_layout_text
                     and docling_service.get_chapter_status(book_id, ch.id) != "ready"), None)
        if lost is not None:
            ensure_epub_text(book_id, entry, lost)  # a lost text file: all are made again from the EPUB, once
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


@router.get("/api/books/{book_id}/chapters/{chapter_id}", dependencies=[Depends(require_ai)])
def get_chapter(book_id: str, chapter_id: str):
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    if is_epub(entry) and not chapter.enhanced_layout_text:
        ensure_epub_text(book_id, entry, chapter)
    if not chapter.enhanced_layout_text:
        cached = docling_service.get_cached_markdown(book_id, chapter.id)
        if cached:
            chapter.enhanced_layout_text = cached
    chapter.extraction_status = docling_service.get_chapter_status(book_id, chapter.id)
    _fill_quality(book_id, chapter)
    if is_epub(entry):
        chapter.html_blocks = epub_ingest.read_html(docling_service, book_id, chapter.id)
    elif entry.get("file_path"):
        chapter.body_x_pt = body_x_height(entry["file_path"], chapter.start_page, chapter.end_page)
    return chapter


def _text_changed(book_id: str, entry, chapter: Chapter, text: str) -> Chapter:
    """After a fix or undo: new text, so the old script and dialogue casting are dropped."""
    chapter.enhanced_layout_text = text
    chapter.clean_script = None
    entry.setdefault("cast_cache", {}).pop(chapter.id, None)
    _fill_quality(book_id, chapter)
    return chapter


CONNECT_AI = "Connect AI to fix this."


def _ai_repairs(llm, chapter: Chapter, text: str, issues: List[dict]) -> Tuple[Dict[str, List[str]], Optional[str]]:
    """Asks AI to fix the paragraphs of ``issues`` (AI kind). Returns issue id -> new block, error.

    Only those paragraphs are sent, each with its neighbours as read-only context.
    """
    blocks = split_blocks(text)
    by_block: Dict[int, List[dict]] = {}
    for issue in issues:
        by_block.setdefault(issue["block"], []).append(issue)
    order = sorted(by_block)
    result = llm.repair_blocks(
        [blocks[b] for b in order],
        [(blocks[b - 1] if b > 0 else "", blocks[b + 1] if b + 1 < len(blocks) else "") for b in order],
        chapter.title,
        [sorted({i["code"] for i in by_block[b]}) for b in order],
    )
    repaired: Dict[str, List[str]] = {}
    for b, new in zip(order, result["blocks"], strict=True):
        if new != blocks[b]:
            for issue in by_block[b]:
                repaired[issue["id"]] = [new]
    return repaired, result.get("error")


AI_UNSURE = "AI couldn't work out what belongs there, so it is still marked."


@router.post("/api/books/{book_id}/chapters/{chapter_id}/fixes", dependencies=[Depends(require_ai)])
def apply_fixes(book_id: str, chapter_id: str, request: FixRequest, user: User = Depends(current_user)):  # noqa: B008
    """Applies fixes for the given issues, or for all of them (``all``).

    Free fixes are made by rules right away. Issues that need AI are fixed only
    with ``use_ai``: from a fix prepared ahead when there is one, else by
    asking AI now. Without AI connected that is a 409 (``Connect AI to fix this.``).
    """
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    _refuse_epub(entry)
    text = docling_service.get_cached_markdown(book_id, chapter.id)
    if text is None:
        raise HTTPException(status_code=409, detail="This chapter has not been extracted yet.")
    issues = {i["id"]: i for i in find_issues(text)}
    if request.all:
        wanted = [i for i, v in issues.items() if v["kind"] == FREE or request.use_ai]
    else:
        wanted = list(request.issue_ids)
    if any(i not in issues for i in wanted):
        raise HTTPException(status_code=404, detail="That problem is no longer in the chapter.")
    ai_wanted = [issues[i] for i in wanted if issues[i]["kind"] == AI]
    if ai_wanted and not request.use_ai:
        ai_wanted = []
    prepared = docling_service.prepared_fixes(book_id, chapter.id)
    to_ask = [i for i in ai_wanted if i["id"] not in prepared]
    llm = ai_for_user(user.id)
    if to_ask and not llm.is_configured():
        raise HTTPException(status_code=409, detail=CONNECT_AI)

    error = None
    if to_ask:
        repaired, error = _ai_repairs(llm, chapter, text, to_ask)
        prepared = {**prepared, **repaired}

    unfixed = False
    # Free fixes first, then AI ones; each looked up again in the current text,
    # because an earlier fix may have changed or removed its paragraph.
    for issue_id in [i for i in wanted if issues[i]["kind"] == FREE] + [i["id"] for i in ai_wanted]:
        current = docling_service.get_cached_markdown(book_id, chapter.id) or ""
        issue = next((i for i in find_issues(current) if i["id"] == issue_id), None)
        if issue is None:
            continue
        if issue["kind"] == FREE:
            _, after = free_fix(issue, split_blocks(current))
            by = FREE
        elif issue_id in prepared:
            after, by = prepared[issue_id], AI
        else:
            unfixed = True  # AI could not fix it; the issue stays open
            continue
        text = docling_service.apply_fix(book_id, chapter.id, issue_id, after, by=by)
    if unfixed and not error:
        error = AI_UNSURE
    chapter = _text_changed(book_id, entry, chapter, docling_service.get_cached_markdown(book_id, chapter.id) or text)
    return {**chapter.model_dump(), "fix_error": error}


@router.post("/api/books/{book_id}/chapters/{chapter_id}/fixes/prepare", dependencies=[Depends(require_ai)])
def prepare_fixes(book_id: str, chapter_id: str, user: User = Depends(current_user)):  # noqa: B008
    """Asks AI for fixes of the chapter's AI issues now and keeps them, without applying.

    A later click applies a prepared fix at once. Issues already prepared are skipped.
    """
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    _refuse_epub(entry)
    llm = ai_for_user(user.id)
    if not llm.is_configured():
        raise HTTPException(status_code=409, detail=CONNECT_AI)
    text = docling_service.get_cached_markdown(book_id, chapter.id)
    if text is None:
        raise HTTPException(status_code=409, detail="This chapter has not been extracted yet.")
    prepared = docling_service.prepared_fixes(book_id, chapter.id)
    to_ask = [i for i in find_issues(text) if i["kind"] == AI and i["id"] not in prepared]
    error = None
    if to_ask:
        repaired, error = _ai_repairs(llm, chapter, text, to_ask)
        if repaired:
            docling_service.save_prepared(book_id, chapter.id, repaired)
    chapter.enhanced_layout_text = text
    _fill_quality(book_id, chapter)
    return {**chapter.model_dump(), "fix_error": error}


@router.post("/api/books/{book_id}/chapters/{chapter_id}/extract-again", dependencies=[Depends(require_ai)])
def extract_again(book_id: str, chapter_id: str):
    """For a chapter with missing text: tries the other extraction methods, keeps the fullest."""
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    _refuse_epub(entry)
    pdf_path = entry.get("file_path")
    if not pdf_path or not os.path.exists(pdf_path):
        raise HTTPException(status_code=404, detail="Source PDF file not found")
    result = docling_service.extract_again(
        book_id=book_id,
        chapter_id=chapter.id,
        pdf_path=pdf_path,
        start_page=chapter.start_page,
        end_page=chapter.end_page,
        title=chapter.title,
        start_marker=chapter.start_marker,
        end_marker=chapter.end_marker,
        kind=chapter.kind or "chapter",
        expected_words=chapter.word_count,
    )
    if result["improved"]:
        chapter = _text_changed(book_id, entry, chapter, result["enhanced_layout_text"])
    else:
        chapter.enhanced_layout_text = result["enhanced_layout_text"] or chapter.enhanced_layout_text
        _fill_quality(book_id, chapter)
    return {**chapter.model_dump(), "extract_improved": result["improved"], "extract_engine": result["engine"]}


@router.delete("/api/books/{book_id}/chapters/{chapter_id}/fixes/{fix_id}", dependencies=[Depends(require_ai)])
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
    book_agent.stop(book_id)  # before the purge, so no agent sidecar is written afterwards
    if not store.delete(book_id):
        raise HTTPException(status_code=404, detail="Book not found")
    from app import deps
    deps.accounts.delete_reading(book_id)  # its saved marks go with it
    deps.accounts.forget_favourite(book_id)
    prefixes = (f"audio_{book_id}_", f"audio_cinematic_{book_id}_")
    try:
        names = os.listdir(AUDIO_DIR)
    except OSError:
        names = []
    for name in names:
        if name.startswith(prefixes) and name.endswith((".mp3", ".mp3.words.json")):
            _remove_quietly(os.path.join(AUDIO_DIR, name))
    return Response(status_code=204)


_AGENT = "/api/books/{book_id}/chapters/{chapter_id}/agent"


def _agent_state(book_id: str, chapter_id: str) -> Dict[str, Any]:
    from app import deps
    return {**book_agent.state(book_id, chapter_id), "resting": deps.agent_rest(book_id, chapter_id)}


@router.get(_AGENT, response_model=AgentState, dependencies=[Depends(require_ai)])
def get_agent_state(book_id: str, chapter_id: str):
    """The book agent's progress on this chapter."""
    _, chapter = resolve_book_chapter(book_id, chapter_id)
    return _agent_state(book_id, chapter.id)


@router.post(f"{_AGENT}/focus", response_model=AgentState, dependencies=[Depends(require_ai)])
def focus_agent(book_id: str, chapter_id: str):
    """The reader opened this chapter: the agent prepares it and the next one in reading order."""
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    order = list(entry["chapters"].values())
    pos = next(i for i, ch in enumerate(order) if ch.id == chapter.id)
    chosen = [ch.id for ch in order[pos : pos + 2]]
    if character_voices_on(book_id):
        # Character voices were off when these chapters were prepared: cast them now.
        for cid in chosen:
            # Cast never made (voices were off) or made for older text (a fix changed it): cast again. Only for
            # chapters whose voices step is done, so their text is there (no extraction starts here).
            if book_agent.state(book_id, cid)["steps"]["voices"]["status"] != "done":
                continue
            try:
                path = voices_cast_path(book_id, cid)
                stale = chapter_cast.read(path, narration_paragraphs_for(book_id, cid)) is None
                # Left to the narrator while the book had no characters; now it has some: ask Claude after all.
                stale = stale or (chapter_cast.was_skipped(path) and bool(book_cast(book_id)["characters"]))
            except Exception as e:  # opening a chapter never fails on this
                logger.warning(f"Could not check the character voices of {book_id}/{cid}: {e}")
                continue
            if stale:
                book_agent.redo(book_id, cid, "voices")
    book_agent.focus(book_id, chosen)
    return _agent_state(book_id, chapter.id)


@router.post(f"{_AGENT}/prepare", response_model=AgentState, dependencies=[Depends(require_ai)])
def prepare_with_claude(book_id: str, chapter_id: str):
    """The reader asked: prepare this chapter with Claude now (summary and character voices), no wait."""
    _, chapter = resolve_book_chapter(book_id, chapter_id)
    return book_agent.prepare(book_id, chapter.id)


@router.post(f"{_AGENT}/retry", response_model=AgentState, dependencies=[Depends(require_ai)])
def retry_agent(book_id: str, chapter_id: str):
    """Runs this chapter's failed step again (the agent never retries on its own)."""
    _, chapter = resolve_book_chapter(book_id, chapter_id)
    return book_agent.retry(book_id, chapter.id)


@router.get("/api/books/{book_id}/chapters/{chapter_id}/spots", dependencies=[Depends(require_ai)])
def get_chapter_spots(book_id: str, chapter_id: str):
    """The find step's spots and jumbled pages for this chapter (404 until the step has run); ``stale`` is true when the chapter text changed since."""
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    _refuse_epub(entry)
    data = finding_chapter.read_sidecar(finding_chapter.spots_path(docling_service.cache_dir, book_id, chapter.id))
    if data is None:
        raise HTTPException(status_code=404, detail="No spots found for this chapter yet")
    # The text may have changed since (an applied fix, a new extraction): the spots then point at old offsets.
    text = docling_service.get_cached_markdown(book_id, chapter.id)
    stale = text is None or data.get("text_hash") != finding_chapter.text_hash(text)
    return {**data, "stale": stale}

@router.get("/api/books/{book_id}/formulas/{name}")
def formula_picture(book_id: str, name: str):
    """An equation, figure or table of the book, cut from its page (see ``formula_images``). Owner only."""
    if not formula_images.NAME.match(name) or not name.startswith(f"{book_id}_"):
        raise HTTPException(status_code=404, detail="Not found")
    path = os.path.join(docling_service.cache_dir, name)
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail="Not found")
    ext = name.rsplit(".", 1)[-1]
    headers = {"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"}
    if ext == "svg":  # an EPUB's own drawing: opened on its own, nothing in it may run or load
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"
    return FileResponse(path, media_type=_PICTURE_TYPES[ext], headers=headers)


_PICTURE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp", "svg": "image/svg+xml"}
