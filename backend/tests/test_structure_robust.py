"""Chapter detection holds up: page text read safely, AI page guesses checked against the real headings."""
import threading
import time

from app.services import chapter_detector
from app.services.docling_service import pdfium_page_texts
from app.services.finding.page_pictures import _pdfium_lock
from app.services.pdf_service import PDFService

TOC = ["Table of Contents", "Preface ........ 15", "Introduction ........ 17", "Chapter 1 Elements ........ 19"]


def test_page_text_waits_for_the_pdf_lock(sample_pdf):
    done = []
    with _pdfium_lock:
        worker = threading.Thread(target=lambda: done.append(pdfium_page_texts(sample_pdf)))
        worker.start()
        time.sleep(0.3)
        assert done == [], "pdfium must not be used while another task holds the lock"
    worker.join(10)
    assert done and len(done[0]) == 3


def test_ai_named_opener_with_a_contents_page_is_contents(tmp_path):
    service = PDFService(storage_dir=str(tmp_path))
    pages = [(1, ["My Book"]), (2, TOC), (3, ["Preface", "Text"])]
    sections = [{"title": "Title page", "start_page": 1, "end_page": 2, "kind": "front"},
                {"title": "Preface", "start_page": 3, "end_page": 3, "kind": "chapter"}]
    assert service._build_chapters("b", sections, pages, 3)[0].title == "Contents"


def test_ai_start_pages_snap_to_where_the_heading_is_printed():
    pages = [(p, ["Some front text here"]) for p in range(1, 12)] + [(12, TOC), (13, TOC[1:]), (14, [])] + [
        (15, ["Quantum Computing 15", "Preface", "The subject of this book is quantum computing."]),
        (16, ["more preface text"]),
        (17, ["Quantum Computing 17", "Introduction", "A quantum game: the captain faces a choice."]),
        (18, []),
        (19, ["Chapter 1 Elements", "Summary text."]),
    ]
    # Claude guessed the pages three too early (12 and 15 instead of 15 and 17).
    guessed = [{"title": "Preface", "start_page": 12}, {"title": "Introduction", "start_page": 18},
               {"title": "Chapter 1: Elements", "start_page": 19}]
    refined = chapter_detector.refine_sections(guessed, pages, 19)
    starts = {s["title"]: s["start_page"] for s in refined}
    assert starts["Preface"] == 15 and starts["Introduction"] == 17 and starts["Chapter 1: Elements"] == 19
    preface = next(s for s in refined if s["title"] == "Preface")
    assert preface["end_page"] == 16


def _stored_ai_book(tmp_path, sample_pdf):
    import json
    import shutil

    from app.services.docling_service import DoclingService
    from app.services.pdf_service import STRUCTURE_VERSION
    storage = tmp_path / "storage"
    uploads = storage / "uploads"
    uploads.mkdir(parents=True)
    shutil.copy(sample_pdf, uploads / "abc.pdf")
    chapters = [{"id": "abc_ch_1", "index": 1, "title": "Title page", "kind": "front", "start_page": 1, "end_page": 2,
                 "word_count": 10, "estimated_listening_minutes": 0.1, "preview_text": "p"},
                {"id": "abc_ch_2", "index": 2, "title": "Chapter 2", "kind": "chapter", "start_page": 3, "end_page": 3,
                 "word_count": 10, "estimated_listening_minutes": 0.1, "preview_text": "p"}]
    (storage / "library.json").write_text(json.dumps({"abc": {
        "metadata": {"book_id": "abc", "filename": "sample_book.pdf", "title": "My Title", "author": "A. Writer",
                     "total_pages": 3, "total_chapters": 1, "structure_method": "ai"},
        "chapters": chapters, "file_name": "abc.pdf", "added_at": 1.0, "structure_version": STRUCTURE_VERSION}}))
    return storage, uploads, PDFService(storage_dir=str(storage)), DoclingService(storage_dir=str(storage))


def test_book_cut_by_claude_is_cut_again_when_the_rules_work(tmp_path, sample_pdf):
    from app.store import BookStore
    storage, uploads, pdf_service, docling = _stored_ai_book(tmp_path, sample_pdf)
    entry = BookStore(pdf_service, docling, str(uploads)).get_or_rehydrate("abc")
    titles = [c.title for c in entry["chapters"].values()]
    assert titles == ["Introduction", "Chapter 1: The Cosmic Journey", "Chapter 2: Echoes of the Stars"]
    assert entry["metadata"].structure_method == "bookmarks" and entry["metadata"].title == "My Title"


def test_book_cut_by_claude_is_kept_when_the_rules_fail(tmp_path, sample_pdf, monkeypatch):
    from app.models import BookMetadata
    from app.store import BookStore
    storage, uploads, pdf_service, docling = _stored_ai_book(tmp_path, sample_pdf)
    calls = []

    def blocks(*a, **k):
        calls.append(1)
        return BookMetadata(book_id="abc", filename="x", title="x", total_pages=3, total_chapters=1,
                            structure_method="page-blocks"), []
    monkeypatch.setattr(pdf_service, "extract_book", blocks)
    entry = BookStore(pdf_service, docling, str(uploads)).get_or_rehydrate("abc")
    assert [c.title for c in entry["chapters"].values()] == ["Title page", "Chapter 2"]
    assert entry["metadata"].structure_method == "ai-checked"
    BookStore(pdf_service, docling, str(uploads)).get_or_rehydrate("abc")
    assert calls == [1], "tried once only"
