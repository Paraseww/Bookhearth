import hashlib
import os

import pytest

from app.services import pdf_service as pdf_mod
from app.services.pdf_service import PDFService

EXPECTED_TITLES = [
    "Introduction",
    "Chapter 1: The Cosmic Journey",
    "Chapter 2: Echoes of the Stars",
]


def _docling_parse_unavailable_reason():
    try:
        from docling.backend import docling_parse_backend as dpb
    except Exception as e:  # pragma: no cover - environment specific
        return f"docling backend import failed: {e}"
    if not getattr(dpb, "_DOCLING_PARSE_AVAILABLE", True):
        return f"docling-parse native extension unavailable: {getattr(dpb, '_DOCLING_PARSE_IMPORT_ERROR', '')}"
    return None


@pytest.fixture
def service(tmp_path):
    return PDFService(storage_dir=str(tmp_path / "storage"))


def _assert_sample_structure(book_meta, chapters):
    assert book_meta.total_pages == 3
    assert [c.title for c in chapters] == EXPECTED_TITLES
    assert [(c.start_page, c.end_page) for c in chapters] == [(1, 1), (2, 2), (3, 3)]
    for ch in chapters:
        assert ch.word_count > 0


def test_extract_sample_book_uses_the_fast_reader(sample_pdf, service):
    # A missing sample PDF is a real failure, never a silent pass.
    assert os.path.exists(sample_pdf), f"sample PDF missing: {sample_pdf}"

    opened = []
    service._open_docling_source = lambda p: opened.append(p)

    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")

    _assert_sample_structure(book_meta, chapters)
    assert opened == [], "pypdfium2 is available, the slow docling-parse reader must not be opened"


def test_extract_sample_book_falls_back_to_docling_parse(sample_pdf, service, monkeypatch):
    """pypdfium2 cannot open the file -> bookmarks are read through docling-parse."""
    reason = _docling_parse_unavailable_reason()
    if reason:
        pytest.skip(reason)

    monkeypatch.setattr(service, "_open_pdfium_source", lambda p: (_ for _ in ()).throw(RuntimeError("blocked")))

    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")

    _assert_sample_structure(book_meta, chapters)


def test_extract_works_when_docling_parse_is_blocked(sample_pdf, service, monkeypatch):
    """Simulates Windows Application Control blocking the docling-parse DLL."""

    def _blocked(path):
        raise ImportError("DLL load failed while importing pdf_parsers: An Application Control policy has blocked this file.")

    monkeypatch.setattr(service, "_open_docling_source", _blocked)

    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")

    _assert_sample_structure(book_meta, chapters)


def test_fallback_when_fast_reader_fails_mid_read(sample_pdf, service, monkeypatch):
    reason = _docling_parse_unavailable_reason()
    if reason:
        pytest.skip(reason)

    class _Broken:
        name = "pypdfium2"

        def page_count(self):
            raise RuntimeError("reader crashed")

        def close(self):
            pass

    monkeypatch.setattr(service, "_open_pdfium_source", lambda p: _Broken())
    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")
    _assert_sample_structure(book_meta, chapters)


def test_headings_are_detected_without_outline(sample_pdf, service, monkeypatch):
    """No bookmarks -> chapters come from the headings in the page text, with real previews."""
    monkeypatch.setattr(service, "_open_docling_source", lambda p: (_ for _ in ()).throw(ImportError("blocked")))
    monkeypatch.setattr(pdf_mod._PdfiumPageSource, "outline", lambda self: [])

    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")

    _assert_sample_structure(book_meta, chapters)
    assert book_meta.structure_method == "headings"
    assert chapters[0].preview_text.startswith("Welcome to The Art of Time and Space")
    assert [c.chapter_number for c in chapters] == [None, 1, 2]


def test_page_blocks_when_nothing_else_works(sample_pdf, service, monkeypatch):
    """No bookmarks, no headings, no AI -> fixed page blocks, still with a real preview."""
    monkeypatch.setattr(service, "_open_docling_source", lambda p: (_ for _ in ()).throw(ImportError("blocked")))
    monkeypatch.setattr(pdf_mod._PdfiumPageSource, "outline", lambda self: [])
    monkeypatch.setattr(pdf_mod.chapter_detector, "detect_sections", lambda pages, total: [])

    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")

    assert book_meta.total_pages == 3
    assert book_meta.structure_method == "page-blocks"
    assert len(chapters) == 1
    assert "Introduction" in chapters[0].preview_text


def test_bookmarks_win_and_get_markers(sample_pdf, service):
    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")
    assert book_meta.structure_method == "bookmarks"
    assert [c.kind for c in chapters] == ["chapter", "chapter", "chapter"]
    assert chapters[1].start_marker == "Chapter 1: The Cosmic Journey"
    assert chapters[1].end_marker is None


def test_default_book_id_is_content_hash(sample_pdf, service):
    with open(sample_pdf, "rb") as f:
        expected = hashlib.sha256(f.read()).hexdigest()[:16]
    book_meta, chapters = service.extract_book(sample_pdf, "whatever.pdf")
    assert book_meta.book_id == expected
    assert chapters[0].id == f"{expected}_ch_1"

    book_meta, _ = service.extract_book(sample_pdf, "whatever.pdf", book_id="abc123")
    assert book_meta.book_id == "abc123"


def test_cover_text_falls_back_to_pypdfium2(sample_pdf, service, monkeypatch):
    monkeypatch.setattr(service, "_open_docling_source", lambda p: (_ for _ in ()).throw(ImportError("blocked")))
    text = service.get_cover_text(sample_pdf, max_pages=2)
    assert "Introduction" in text
    assert "Cosmic Journey" in text
    assert "Echoes of the Stars" not in text


def test_dead_code_removed():
    assert not hasattr(PDFService, "clean_leading_chapter_title")
