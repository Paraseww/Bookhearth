"""Shared service singletons and request helpers used by every router."""
import json
import logging
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

from fastapi import Depends, HTTPException

from app.agent.rules import rules_version
from app import config
from app.config import AUDIO_DIR, SESSIONS_DIR, STORAGE_DIR, TTS_CONCURRENCY, UNITS_DIR, UPLOAD_DIR, ensure_dirs
from app.accounts import AccountStore, User
from app.models import Chapter
from app.services.usage_ledger import UsageLedger
from app.services.book_agent import BookAgent
from app.services.book_details import BookDetails
from app.services import epub_ingest
from app.services.docling_service import DoclingService
from app.services.listening.sessions import SessionManager
from app.services.listening.units import UnitStore
from app.services.finding import chapter as finding_chapter
from app.services import guide as guide_service
from app.services.finding import summary_check
from app.services.fixing import step as fix_step
from app.services.fixing.page_layout import chapter_layout
from app.services.finding.chapter import find_chapter
from app.services.llm_service import UniversalAIGateway, add_usage
from app.services.pdf_service import PDFService
from app.services.quality_check import FREE, find_issues, free_fix, split_blocks
from app.services.tts_service import TTSService
from app.store import BookStore
from app.services.ai_programs import AiPrograms
from app.user_ai import UserAI

logger = logging.getLogger("echo.api")

ensure_dirs()

pdf_service = PDFService(storage_dir=STORAGE_DIR)
tts_service = TTSService(audio_dir=AUDIO_DIR, concurrency=TTS_CONCURRENCY)


def _speak_chunks(text: str, voice: str, first_limit: Optional[int]):
    """Kokoro chunk by chunk. The voices load on the first chunk (in the worker's thread), so a missing setup
    (VoicesNotReady) stops only that listening session."""
    yield from tts_service.speaker.speak_chunks(text, voice, first_limit)


# One listening-session worker for the process (started in main.py's lifespan).
listening = SessionManager(UnitStore(UNITS_DIR), _speak_chunks, SESSIONS_DIR)
docling_service = DoclingService(storage_dir=STORAGE_DIR)
store = BookStore(pdf_service, docling_service, UPLOAD_DIR)
accounts = AccountStore(os.path.join(STORAGE_DIR, "accounts.db"))
# Each user's own Claude (gateway + Claude Code folder); there is no shared one.
ai_programs = AiPrograms(os.path.join(STORAGE_DIR, "programs"))
user_ai = UserAI(os.path.join(STORAGE_DIR, "claude_accounts"), accounts,
                 ledger=UsageLedger(os.path.join(STORAGE_DIR, "usage")), programs=ai_programs)

from app.auth import current_user  # noqa: E402  (auth reads deps only at call time)


def ai_for_user(user_id: str) -> UniversalAIGateway:
    """The reader's own AI gateway."""
    return user_ai.gateway_for(user_id)


def ai_for_book(book_id: str) -> UniversalAIGateway:
    """The book owner's AI gateway: AI work on a book only ever runs on its owner's Claude."""
    owner = store.owner_of(book_id)
    if not owner:
        raise RuntimeError("This book has no owner.")
    return user_ai.gateway_for(owner)


book_details = BookDetails(store, pdf_service, ai_for_book)


def require_ai(user: User = Depends(current_user)) -> None:  # noqa: B008
    """Dependency for every route that needs AI: Echo does nothing until the user's own AI (Claude, ChatGPT, Grok or Gemini) is connected."""
    if not ai_for_user(user.id).may_use_echo():
        raise HTTPException(status_code=409, detail="Choose your AI to use Bookhearth.")


def require_working_ai(user: User = Depends(current_user), _chosen: None = Depends(require_ai)) -> None:  # noqa: B008
    """For what only an AI can do (a summary): the account must work right now."""
    llm = ai_for_user(user.id)
    if not llm.is_configured():
        raise HTTPException(status_code=409, detail=f"Bookhearth can't use your {llm.ai_name} account right now. Open your profile to check it.")


def resolve_book(book_id: str) -> Dict[str, Any]:
    """Returns the store entry for ``book_id`` or raises 404."""
    entry = store.get_or_rehydrate(book_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Book not found")
    return entry


def _find_chapter(chapters: Dict[str, Chapter], chapter_id: str) -> Optional[Chapter]:
    chapter = chapters.get(chapter_id)
    if chapter is not None:
        return chapter
    for ch in chapters.values():
        if ch.id == chapter_id or ch.id.endswith(f"_{chapter_id}") or chapter_id.endswith(f"_{ch.id}"):
            return ch
    return None


def resolve_book_chapter(book_id: str, chapter_id: str) -> Tuple[Dict[str, Any], Chapter]:
    """Single lookup path for every chapter endpoint: store/rehydrate, exact id, then fuzzy id."""
    entry = resolve_book(book_id)
    chapter = _find_chapter(entry["chapters"], chapter_id)
    if chapter is None:
        raise HTTPException(status_code=404, detail="Chapter not found")
    return entry, chapter


def is_epub(entry: Dict[str, Any]) -> bool:
    return entry["metadata"].format == "epub"


def ensure_epub_text(book_id: str, entry: Dict[str, Any], chapter: Chapter) -> Optional[str]:
    """The chapter's text of an EPUB book. When the cache file is gone, every chapter's text is
    made again from the EPUB (no Docling). ``None`` when the EPUB can't be read."""
    cached = docling_service.get_cached_markdown(book_id, chapter.id)
    if cached:
        return cached
    path = entry.get("file_path")
    if not path or not os.path.exists(path):
        return None
    try:
        _, chapters, texts = epub_ingest.build_book(path, book_id, entry["metadata"].filename,
                                                    tidy=not entry.get("epub_old_cut"))
    except Exception as e:
        logger.warning(f"Could not read EPUB text for {book_id}: {e}")
        return None
    if store.get(book_id) is None:
        return None  # the book was deleted while its text was being made: write nothing
    epub_ingest.write_texts(docling_service, book_id, chapters, texts, epub_path=path)
    return docling_service.get_cached_markdown(book_id, chapter.id)


def get_chapter_source_text(book_id: str, entry: Dict[str, Any], chapter: Chapter, *, enhance: bool = True) -> str:
    """Best available full text of a chapter. Blocking: call from a threadpool.

    ``chapter.text`` is only the extraction preview, so the Docling layout text
    (memory, then disk cache, then an on-demand conversion) is preferred.
    """
    if chapter.enhanced_layout_text:
        return chapter.enhanced_layout_text

    cached = docling_service.get_cached_markdown(book_id, chapter.id)
    if cached:
        chapter.enhanced_layout_text = cached
        return cached

    if is_epub(entry):
        text = ensure_epub_text(book_id, entry, chapter)
        if text:
            chapter.enhanced_layout_text = text
            chapter.extraction_status = "ready"
            return text
        return chapter.text or chapter.preview_text or chapter.title or ""

    pdf_path = entry.get("file_path")
    if enhance and pdf_path and os.path.exists(pdf_path):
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
            text = res.get("enhanced_layout_text") or ""
            if text.strip():
                chapter.enhanced_layout_text = text
                chapter.extraction_status = "ready"
                return text
        except Exception as e:
            logger.warning(f"Full-text extraction failed for {book_id}/{chapter.id}, using preview text: {e}")

    return chapter.text or chapter.preview_text or chapter.title or ""


def _extract_step(book_id: str, chapter_id: str) -> None:
    """Agent step ``extract``: the chapter's Docling text (a cache hit when prefetch already made it)."""
    entry = store.get_or_rehydrate(book_id)
    if entry is None:
        raise RuntimeError("This book is no longer in the library.")
    chapter = _find_chapter(entry["chapters"], chapter_id)
    if chapter is None:
        raise RuntimeError("This chapter is no longer in the book.")
    if is_epub(entry):
        text = ensure_epub_text(book_id, entry, chapter)
        if not text:
            raise RuntimeError("The EPUB file of this book is missing.")
        chapter.enhanced_layout_text = text
        chapter.extraction_status = "ready"
        return
    pdf_path = entry.get("file_path")
    if not pdf_path or not os.path.exists(pdf_path):
        raise RuntimeError("The PDF file of this book is missing.")
    docling_service.enhance_chapter(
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
    text = docling_service.get_cached_markdown(book_id, chapter.id)
    if text:
        chapter.enhanced_layout_text = text
        chapter.extraction_status = "ready"


FREE_FIXES_MAX = 500  # a guard: each fix removes its problem, so a chapter never needs this many


def _apply_free_fixes(book_id: str, chapter_id: str) -> Optional[int]:
    """Applies every rule-based fix the reader used to offer as a button (a missing space after a full
    stop, a sentence cut in two whose second part starts in lower case), one at a time on the current
    text, through the fix store (Undo works). Returns how many, or ``None`` when the agent lost the book."""
    done, seen = 0, set()
    for _ in range(FREE_FIXES_MAX):
        current = docling_service.get_cached_markdown(book_id, chapter_id) or ""
        issue = next((i for i in find_issues(current) if i["kind"] == FREE and i["id"] not in seen), None)
        if issue is None:
            break
        seen.add(issue["id"])
        _, after = free_fix(issue, split_blocks(current))
        owned = book_agent.write_if_owned(
            book_id, lambda issue_id=issue["id"], blocks=after: docling_service.apply_fix(book_id, chapter_id, issue_id, blocks, by=FREE))
        if not owned:
            return None
        done += 1
    return done


def _layout_step(book_id: str, chapter_id: str) -> None:
    """Agent step ``layout`` (free, before any Claude step): finds the chapter's layout spots and fixes
    the ones the real page confirms, through the fix store (Undo works). Logged in
    ``<book>_<chapter>.layout-log.json``; runs once per extraction (an Undo is never redone). Never
    stops the chain over the page: when it can't be read the log keeps the error, the next steps run
    (the fix step decides layout spots again), and a later run tries again."""
    entry = store.get_or_rehydrate(book_id)
    if entry is None:
        raise RuntimeError("This book is no longer in the library.")
    if is_epub(entry):
        return  # EPUB text is exact: nothing to check or fix
    chapter = _find_chapter(entry["chapters"], chapter_id)
    if chapter is None:
        raise RuntimeError("This chapter is no longer in the book.")
    base = docling_service._extracted_text(book_id, chapter.id)
    text = docling_service.get_cached_markdown(book_id, chapter.id)
    if not base or not text:
        raise RuntimeError("This chapter has no extracted text yet.")
    path = fix_step.layout_log_path(docling_service.cache_dir, book_id, chapter.id)
    earlier = fix_step.read_log(path)
    base_hash = finding_chapter.text_hash(base)
    if earlier and earlier.get("version") == fix_step.LAYOUT_VERSION and earlier.get("base_hash") == base_hash \
            and not earlier.get("error"):
        return
    pdf_path = entry.get("file_path")
    pages = list(range(chapter.start_page, chapter.end_page + 1))
    log: Dict[str, Any] = {"version": fix_step.LAYOUT_VERSION, "base_hash": base_hash, "spots": [], "error": None,
                           "free_fixes": 0}
    try:
        if not pdf_path or not os.path.exists(pdf_path):
            raise RuntimeError("The PDF file of this book is missing.")
        spots = find_chapter(text, pdf_path, pages)["spots"]

        def apply_edit(edit: Dict[str, Any], fix_id: str) -> Optional[bool]:
            done: list = []
            owned = book_agent.write_if_owned(
                book_id, lambda: done.append(docling_service.apply_edit(book_id, chapter.id, edit, fix_id)))
            return done[0] if owned else None

        recs = fix_step.run_layout(text=text, spots=spots, layout=lambda: chapter_layout(text, pdf_path, pages),
                                   apply_edit=apply_edit)
        if recs is None:
            return  # the agent lost the book: write nothing
        log["spots"] = recs
        fixed = _apply_free_fixes(book_id, chapter.id)
        if fixed is None:
            return
        log["free_fixes"] = fixed
    except Exception as e:  # the free fixes are a bonus: never stop the Claude steps after it
        logger.warning(f"Layout step failed for {book_id}/{chapter_id}", exc_info=True)
        log["error"] = f"{type(e).__name__}: {e}"
    book_agent.write_if_owned(book_id, lambda: fix_step.write_log(path, log))


def _find_step(book_id: str, chapter_id: str) -> None:
    """Agent step ``find``: spots and jumbled pages of the chapter, kept in ``<book>_<chapter>.spots.json``.

    Skipped when the sidecar is current (same ``FIND_VERSION``, same text). The sidecar is written
    only while the agent still owns the book, so nothing appears after the book was deleted."""
    entry = store.get_or_rehydrate(book_id)
    if entry is None:
        raise RuntimeError("This book is no longer in the library.")
    if is_epub(entry):
        return  # EPUB text is exact: nothing to find
    chapter = _find_chapter(entry["chapters"], chapter_id)
    if chapter is None:
        raise RuntimeError("This chapter is no longer in the book.")
    text = docling_service.get_cached_markdown(book_id, chapter.id)
    if not text:
        raise RuntimeError("This chapter has no extracted text yet.")
    path = finding_chapter.spots_path(docling_service.cache_dir, book_id, chapter.id)
    pages = list(range(chapter.start_page, chapter.end_page + 1))
    guide = guide_service.read_guide(guide_service.guide_path(docling_service.cache_dir, book_id, chapter.id))
    use_check = bool(config.SUMMARY_FINDER and guide)
    check_key = {"guide": guide_service.guide_hash(guide), "rules": rules_version()}
    sidecar = finding_chapter.read_sidecar(path)
    # With the finder off the sidecar must carry no check; with it on, the check must match.
    if finding_chapter.is_current(sidecar, text, pages, check_key if use_check else None) \
            and (use_check or not (sidecar or {}).get("check")):
        return
    pdf_path = entry.get("file_path")
    if not pdf_path or not os.path.exists(pdf_path):
        raise RuntimeError("The PDF file of this book is missing.")
    result = find_chapter(text, pdf_path, pages)
    check = {"key": check_key} if use_check else None
    if use_check:  # the summary check (ECHO_SUMMARY_FINDER): Claude reads the text against the guide
        found = summary_check.run_check(text, guide, ai_for_book(book_id).check_against_guide, result["spots"])
        result = {**result, "spots": summary_check.merge(result["spots"], found["spots"])}
        check.update(pieces=found["pieces"], skipped=found["skipped"], usage=found["usage"])
    result = {**result, "check": check}
    book_agent.write_if_owned(book_id, lambda: finding_chapter.write_sidecar(path, text, pages, result))


def _previous_line(book_id: str, entry: Dict[str, Any], chapter: Chapter) -> Optional[str]:
    """The previous chapter's guide summary in one line, when that guide exists."""
    ordered = sorted(entry["chapters"].values(), key=lambda c: c.index)
    before = [c for c in ordered if c.index < chapter.index]
    if not before:
        return None
    return guide_service.one_line(
        guide_service.read_guide(guide_service.guide_path(docling_service.cache_dir, book_id, before[-1].id)))


def _epub_guide(book_id: str, entry: Dict[str, Any], chapter: Chapter) -> None:
    """The guide of an EPUB chapter, made from the chapter's own text (never pictures)."""
    path = guide_service.guide_path(docling_service.cache_dir, book_id, chapter.id)
    pages = [chapter.start_page]
    rules = rules_version()
    if guide_service.is_current(guide_service.read_guide(path), rules, pages):
        return
    text = ensure_epub_text(book_id, entry, chapter)
    if not text:
        raise RuntimeError("The EPUB file of this book is missing.")
    llm = ai_for_book(book_id)
    built = guide_service.build_guide_from_text(text, chapter.title, pages, llm.make_guide, llm.join_guides, add_usage)
    previous = _previous_line(book_id, entry, chapter)
    book_agent.write_if_owned(book_id, lambda: guide_service.write_guide(path, rules, pages, previous, built))


def _guide_step(book_id: str, chapter_id: str) -> None:
    """Agent step ``guide``: a short summary of the chapter made by Claude from the real PDF
    (pictures of scanned pages, the PDF's own stored text for computer-made pages), kept in
    ``<book>_<chapter>.guide.json``. Skipped when the sidecar is current."""
    from app.services.text_layer import pages_needing_ocr

    entry = store.get_or_rehydrate(book_id)
    if entry is None:
        raise RuntimeError("This book is no longer in the library.")
    chapter = _find_chapter(entry["chapters"], chapter_id)
    if chapter is None:
        raise RuntimeError("This chapter is no longer in the book.")
    if is_epub(entry):
        _epub_guide(book_id, entry, chapter)
        return
    pdf_path = entry.get("file_path")
    if not pdf_path or not os.path.exists(pdf_path):
        raise RuntimeError("The PDF file of this book is missing.")
    path = guide_service.guide_path(docling_service.cache_dir, book_id, chapter.id)
    pages = list(range(chapter.start_page, chapter.end_page + 1))
    rules = rules_version()
    if guide_service.is_current(guide_service.read_guide(path), rules, pages):
        return
    scanned = pages_needing_ocr(pdf_path, chapter.start_page, chapter.end_page)
    llm = ai_for_book(book_id)
    built = guide_service.build_guide(pdf_path, pages, chapter.title, scanned,
                                      llm.make_guide, llm.join_guides, add_usage)
    previous = _previous_line(book_id, entry, chapter)
    book_agent.write_if_owned(book_id, lambda: guide_service.write_guide(path, rules, pages, previous, built))


def _fix_step(book_id: str, chapter_id: str) -> None:
    """Agent step ``fix``: corrects the spots of the find sidecar (proof-or-guess, blind check, per-page
    pictures), applied through the fix store (Undo works), logged in ``<book>_<chapter>.fixes-log.json``.
    Skipped when that log is current. Stops with Claude's message on a usage-limit or sign-in error."""
    entry = store.get_or_rehydrate(book_id)
    if entry is None:
        raise RuntimeError("This book is no longer in the library.")
    if is_epub(entry):
        return  # EPUB text is exact: nothing to fix
    chapter = _find_chapter(entry["chapters"], chapter_id)
    if chapter is None:
        raise RuntimeError("This chapter is no longer in the book.")
    cache = docling_service.cache_dir
    guide = guide_service.read_guide(guide_service.guide_path(cache, book_id, chapter.id))
    if not guide:
        raise RuntimeError("This chapter has no guide yet; the guide step must run before fixing.")
    sidecar = finding_chapter.read_sidecar(finding_chapter.spots_path(cache, book_id, chapter.id))
    if not sidecar or sidecar.get("version") != finding_chapter.FIND_VERSION:
        raise RuntimeError("This chapter has no list of spots yet; the find step must run before fixing.")
    rules = rules_version()
    path = fix_step.log_path(cache, book_id, chapter.id)
    if fix_step.log_is_current(fix_step.read_log(path), sidecar.get("text_hash"), rules):
        return
    text = docling_service.get_cached_markdown(book_id, chapter.id)
    if not text:
        raise RuntimeError("This chapter has no extracted text yet.")
    prior = None
    if sidecar.get("text_hash") != finding_chapter.text_hash(text):
        # An unfinished earlier run already applied some fixes: its offsets belong to the unfixed text.
        base = docling_service._extracted_text(book_id, chapter.id) or ""
        earlier = fix_step.read_log(path)
        if earlier and earlier.get("complete") is False and sidecar.get("text_hash") == finding_chapter.text_hash(base) \
                and earlier.get("text_hash_before") == sidecar.get("text_hash"):
            text, prior = base, earlier.get("spots")
        else:
            # The text changed since the spots were found (the free layout step, or a resumed run after
            # layout fixes): make a fresh list on the current text. Fixes already applied are in the
            # text, so they are simply not found again.
            _find_step(book_id, chapter.id)
            sidecar = finding_chapter.read_sidecar(finding_chapter.spots_path(cache, book_id, chapter.id)) or {}
            if sidecar.get("text_hash") != finding_chapter.text_hash(text):
                raise RuntimeError("The text changed since the spots were found; find them again.")
            if fix_step.log_is_current(fix_step.read_log(path), sidecar.get("text_hash"), rules):
                return
    pdf_path = entry.get("file_path")
    if not pdf_path or not os.path.exists(pdf_path):
        raise RuntimeError("The PDF file of this book is missing.")
    pages = list(range(chapter.start_page, chapter.end_page + 1))

    def apply(start: int, end: int, wrong: str, right: str) -> Optional[bool]:
        done: list = []
        owned = book_agent.write_if_owned(
            book_id, lambda: done.append(docling_service.apply_correction(book_id, chapter.id, text, start, end, wrong, right, "ai")))
        return done[0] if owned else None

    def apply_edit(edit: Dict[str, Any], fix_id: str) -> Optional[bool]:
        done: list = []
        owned = book_agent.write_if_owned(
            book_id, lambda: done.append(docling_service.apply_edit(book_id, chapter.id, edit, fix_id)))
        return done[0] if owned else None

    def save(log: Dict[str, Any]) -> None:
        book_agent.write_if_owned(book_id, lambda: fix_step.write_log(path, log))

    fix_step.run_fix(text=text, spots=sidecar.get("spots") or [], pdf_path=pdf_path, pages=pages, guide=guide,
                     llm=ai_for_book(book_id), apply=apply, apply_edit=apply_edit,
                     layout=lambda: chapter_layout(text, pdf_path, pages), save_log=save, rules=rules or "", add_usage=add_usage, prior=prior)


# ---------------------------------------------------------------- character voices (2026-12-17)
def narration_paragraphs(entry: Dict[str, Any], book_id: str, chapter: Chapter) -> List[str]:
    """The chapter's narration paragraphs (what the voice reads, in order). Blocking."""
    from app.services.listening.script import narration_paragraphs as paragraphs

    text = chapter.clean_script or get_chapter_source_text(book_id, entry, chapter)
    return paragraphs(tts_service.prepare_text_for_speech(text))


def narration_paragraphs_for(book_id: str, chapter_id: str) -> List[str]:
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    return narration_paragraphs(entry, book_id, chapter)


def voices_cast_path(book_id: str, chapter_id: str) -> str:
    return os.path.join(docling_service.cache_dir, f"{book_id}_{chapter_id}.cast.json")


def _book_cast_path(book_id: str) -> str:
    return os.path.join(docling_service.cache_dir, f"{book_id}_book.cast.json")


def book_cast(book_id: str) -> Dict[str, Any]:
    """The book's characters and their voices (one cast for the whole book)."""
    from app.services.dialogue.cast import new_cast

    try:
        with open(_book_cast_path(book_id), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) and isinstance(data.get("characters"), dict) else new_cast()
    except (OSError, ValueError):
        return new_cast()


def _save_book_cast(book_id: str, cast: Dict[str, Any]) -> None:
    path = _book_cast_path(book_id)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cast, f, ensure_ascii=False)
    os.replace(tmp, path)


def character_voices_on(book_id: str) -> bool:
    owner = store.owner_of(book_id)
    return bool(owner) and accounts.get_prefs(owner)["character_voices"]


_cast_locks: Dict[str, threading.Lock] = {}
_cast_locks_guard = threading.Lock()


def _cast_lock_for(book_id: str) -> threading.Lock:
    """A book's cast file is read, grown and written by one of its chapters at a time; other books never wait."""
    with _cast_locks_guard:
        return _cast_locks.setdefault(book_id, threading.Lock())


def _guide_for_casting(book_id: str, chapter_id: str) -> Tuple[str, List[Dict[str, str]]]:
    """``(summary, characters)`` from the chapter's saved guide, made first when there is none (the voices step can
    run again on its own). A saved guide is used even when the rules file changed since: the guide step (before
    voices) remakes it when the Guide rules change, and an edit to other rules must not pay for a new guide."""
    from app.services.dialogue.cast import clean_characters

    path = guide_service.guide_path(docling_service.cache_dir, book_id, chapter_id)
    guide = guide_service.read_guide(path)
    if guide is None:
        _guide_step(book_id, chapter_id)
        guide = guide_service.read_guide(path) or {}
    return str(guide.get("summary") or ""), clean_characters(guide.get("characters"))


def _voices_step(book_id: str, chapter_id: str) -> None:
    """Agent step ``voices``: who speaks each quote (Claude answers names only), saved for the chapter; new
    characters join the book's cast with a voice of their own. Nothing is spent while character voices are off."""
    from app.services.dialogue import chapter_cast
    from app.services.dialogue.quotes import find_quotes
    from app.services.dialogue.step import cast_chapter, skips_claude
    from app.services.voices import character_pool, voice_descriptions

    if not character_voices_on(book_id):
        return
    entry, chapter = resolve_book_chapter(book_id, chapter_id)
    paragraphs = narration_paragraphs(entry, book_id, chapter)
    path = voices_cast_path(book_id, chapter.id)
    if chapter_cast.read(path, paragraphs) is not None and not (
            chapter_cast.was_skipped(path) and book_cast(book_id)["characters"]):
        return  # cast already (a chapter skipped while the book had no characters is cast once it has some)
    summary, characters = _guide_for_casting(book_id, chapter.id)
    llm = ai_for_book(book_id)
    with _cast_lock_for(book_id):
        cast = book_cast(book_id)
        skipped = skips_claude(len(find_quotes(paragraphs)), cast)
        who, _usage = cast_chapter(paragraphs, chapter.title, chapter.id, cast, llm.cast_quotes,
                                   character_pool("Female"), character_pool("Male"), add_usage,
                                   summary=summary, characters=characters, voice_notes=voice_descriptions(),
                                   choose=llm.choose_voice)

        def save() -> None:
            _save_book_cast(book_id, cast)
            chapter_cast.write(voices_cast_path(book_id, chapter.id), paragraphs, who, skipped=skipped)

        book_agent.write_if_owned(book_id, save)


def _plan_rest(book_id: str) -> Optional[Dict[str, Any]]:
    """Why and how long the AI work on this book waits (``UniversalAIGateway.resting``); None when it can go on."""
    try:
        return ai_for_book(book_id).resting()
    except RuntimeError:  # the book has just been deleted
        return None


def agent_rest(book_id: str, chapter_id: str) -> Optional[Dict[str, Any]]:
    """The same, only when this chapter's AI work waits for it: what the reader is told."""
    return _plan_rest(book_id) if book_agent.sleeps(book_id, chapter_id) else None


def character_voices_coming(book_id: str, chapter_id: str) -> bool:
    """The agent will cast this chapter soon: its voices step is waiting or running, no step before it failed (the
    chain stops there), and Claude may prepare on its own (else nothing runs until the reader asks)."""
    steps = book_agent.state(book_id, chapter_id)["steps"]
    status = steps["voices"]["status"]
    if status == "running":
        return True
    if status != "waiting" or any(s["status"] == "failed" for s in steps.values()):
        return False
    if _plan_rest(book_id):
        return False  # hours away, maybe: the narrator reads meanwhile
    return _owner_lets_claude_prepare(book_id)


def voices_eta_s(book_id: str, chapter_id: str) -> int:
    """Roughly how many seconds until this chapter's character voices are ready (the reader's waiting note)."""
    from app.services.voices_eta import estimate_voices_wait

    steps = {name: s["status"] for name, s in book_agent.state(book_id, chapter_id)["steps"].items()}
    try:
        _entry, chapter = resolve_book_chapter(book_id, chapter_id)
        words = chapter.word_count or 0
    except Exception:  # noqa: BLE001 - an estimate only
        words = 0
    return estimate_voices_wait(steps, words, book_agent.dwell_left(book_id, chapter_id))


# One agent for the whole process.
# Claude care (2026-12-17): Claude steps start only after a chapter has been open this long (flipping through
# chapters spends nothing), and only when the book's owner lets Echo prepare automatically.
AGENT_DWELL_S = 30.0


def _owner_lets_claude_prepare(book_id: str) -> bool:
    owner = store.owner_of(book_id)
    return bool(owner) and accounts.get_prefs(owner)["ai_auto"]


book_agent = BookAgent(steps={"extract": _extract_step, "layout": _layout_step, "guide": _guide_step, "find": _find_step, "fix": _fix_step, "voices": _voices_step}, storage_dir=docling_service.cache_dir,
                       dwell_s=AGENT_DWELL_S, ai_allowed=_owner_lets_claude_prepare,
                       ai_rest=_plan_rest)


