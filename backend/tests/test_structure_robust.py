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


def _book_with_contents(offset=10, with_headings=True):
    """Front pages, a contents page whose numbers are the printed ones (PDF page - offset), then chapters."""
    toc = ["Contents", "Preface ........ 1", "Chapter 1 The Coin ........ 3", "1.1 Two sides ........ 4",
           "Chapter 2 The Qubit ........ 6", "Index ........ 9"]
    pages = [(1, ["My Book"]), (2, toc)] + [(p, [f"front text {p}"]) for p in range(3, offset + 1)]
    body = {1: "Preface", 3: "Chapter 1 The Coin", 4: "1.1 Two sides", 6: "Chapter 2 The Qubit", 9: "Index"}
    for printed in range(1, 11):
        heading = [body[printed]] if with_headings and printed in body else []
        pages.append((printed + offset, [str(printed)] + heading + [f"Body text of printed page {printed} goes on here."]))
    return pages, 10 + offset


def test_contents_page_gives_the_chapters_with_the_page_offset_learned():
    pages, total = _book_with_contents(offset=10)
    sections = chapter_detector.toc_sections(pages, total)
    starts = [(s["title"], s["start_page"]) for s in sections]
    assert ("Preface", 11) in starts and ("Chapter 1: The Coin", 13) in starts and ("Chapter 2: The Qubit", 16) in starts
    assert ("Index", 19) in starts
    assert not any(t.startswith("1.1") for t, _ in starts), "sub-sections stay inside their chapter"
    assert sections[0]["kind"] == "front" and sections[0]["start_page"] == 1


def test_contents_page_without_any_printed_heading_is_not_trusted():
    pages, total = _book_with_contents(offset=10, with_headings=False)
    assert chapter_detector.toc_sections(pages, total) == []


def test_upload_never_asks_claude_for_chapters(tmp_path, monkeypatch):
    from app.services import pdf_service as ps

    class Boom:
        def __init__(self, *a, **k):
            raise AssertionError("Claude must not be asked for the chapter list")

    import app.services.structure_agent as sa
    monkeypatch.setattr(sa, "DocumentStructureAgent", Boom)
    assert not hasattr(ps, "DocumentStructureAgent"), "upload no longer knows Claude's chapter guesser"
    service = PDFService(storage_dir=str(tmp_path))
    pages, total = _book_with_contents(offset=10)
    monkeypatch.setattr(ps.chapter_detector, "detect_sections", lambda *a, **k: [])  # the headings step finds nothing
    sections, method = service._detect_sections(pages, total, [], "b.pdf", llm=object())
    assert method == "contents" and len(sections) >= 3
    sections, method = service._detect_sections([(p, ["text"]) for p in range(1, 40)], 39, [], "b.pdf", llm=object())
    assert method == "page-blocks"


def test_a_short_last_contents_page_still_counts():
    pages, total = _book_with_contents(offset=10)
    # The contents runs over onto page 3 with just one more chapter on it.
    pages[2] = (3, ["Chapter 3 The Last One ........ 10"])
    pages[-1] = (20, ["10", "Chapter 3 The Last One", "Body text of printed page 10 goes on here."])
    titles = [s["title"] for s in chapter_detector.toc_sections(pages, total)]
    assert "Chapter 3: The Last One" in titles


def test_back_parts_the_contents_leaves_out_still_get_their_own_section():
    pages, total = _book_with_contents(offset=10)
    pages = [p for p in pages if p[0] != 20] + [(20, ["10", "References", "Smith, J. (2020). A book about coins."])]
    sections = chapter_detector.toc_sections(pages, total)
    refs = [s for s in sections if s["title"] == "References"]
    assert refs and refs[0]["start_page"] == 20 and refs[0]["kind"] == "back"
    index = next(s for s in sections if s["title"] == "Index")
    assert index["end_page"] == 19


def test_contents_numbers_from_another_edition_fall_back_to_finding_the_titles():
    # A re-typeset PDF: the contents lists the print edition's pages, each chapter a different distance away.
    toc = ["Contents:", "Chapter 1 Mars ........ 1", "Chapter 2 Venus ........ 4", "Chapter 3 Caves ........ 12"]
    pages = [(1, ["Cover"]), (2, toc)] + [(p, [f"intro text {p}"]) for p in range(3, 11)]
    starts = {11: "Chapter 1 Mars", 15: "Chapter 2 Venus", 24: "Chapter 3 Caves"}
    for p in range(11, 30):
        pages.append((p, ([starts[p]] if p in starts else []) + [f"Body text on page {p} keeps going on here."]))
    sections = chapter_detector.toc_sections(pages, 29)
    found = {s["title"]: s["start_page"] for s in sections}
    assert found["Chapter 1: Mars"] == 11 and found["Chapter 2: Venus"] == 15 and found["Chapter 3: Caves"] == 24


def test_a_title_mentioned_in_body_text_is_not_a_chapter_start():
    toc = ["Contents:", "Chapter 1 Mars ........ 1", "Chapter 2 Venus ........ 4", "Chapter 3 Caves ........ 12"]
    pages = [(1, ["Cover"]), (2, toc)]
    for p in range(3, 30):
        lines = [f"Body text on page {p} keeps going.", "A long paragraph line here.", "More text.", "Yet more.",
                 "As Chapter 2 Venus explains later on."]
        pages.append((p, (["Chapter 1 Mars"] if p == 11 else []) + lines))
    assert chapter_detector.toc_sections(pages, 29) == []  # only one listed title is printed as a heading


def test_roman_numbered_entries_are_found_by_title():
    toc = ["Contents:", "Introduction ........ i", "Chapter 1 Mars ........ 1", "Chapter 2 Venus ........ 4",
           "Chapter 3 Caves ........ 12"]
    pages = [(1, ["Cover"]), (2, toc), (3, ["Acknowledgments", "Thanks to all."]), (5, ["Introduction", "A week after."])]
    pages += [(p, [f"intro text {p}"]) for p in (4, 6, 7, 8, 9, 10)]
    starts = {11: "Chapter 1 Mars", 15: "Chapter 2 Venus", 24: "Chapter 3 Caves"}
    for p in range(11, 30):
        pages.append((p, ([starts[p]] if p in starts else []) + [f"Body text on page {p} keeps going on here."]))
    found = {s["title"]: s["start_page"] for s in chapter_detector.toc_sections(sorted(pages), 29)}
    assert found.get("Introduction") == 5 and found["Chapter 1: Mars"] == 11
