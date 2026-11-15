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


def test_extract_sample_book_with_docling_parse(sample_pdf, service):
    # A missing sample PDF is a real failure, never a silent pass.
    assert os.path.exists(sample_pdf), f"sample PDF missing: {sample_pdf}"
    reason = _docling_parse_unavailable_reason()
    if reason:
        pytest.skip(reason)

    opened = []
    real_open = service._open_pdfium_source
    service._open_pdfium_source = lambda p: opened.append(p) or real_open(p)

    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")

    _assert_sample_structure(book_meta, chapters)
    assert opened == [], "docling-parse is available, the pypdfium2 fallback must not be used"


def test_extract_sample_book_falls_back_to_pypdfium2(sample_pdf, service, monkeypatch):
    """Simulates Windows Application Control blocking the docling-parse DLL."""

    def _blocked(path):
        raise ImportError("DLL load failed while importing pdf_parsers: An Application Control policy has blocked this file.")

    monkeypatch.setattr(service, "_open_docling_source", _blocked)

    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")

    _assert_sample_structure(book_meta, chapters)


def test_fallback_when_docling_fails_mid_read(sample_pdf, service, monkeypatch):
    class _Broken:
        name = "docling-parse"

        def page_count(self):
            raise RuntimeError("native parser crashed")

        def close(self):
            pass

    monkeypatch.setattr(service, "_open_docling_source", lambda p: _Broken())
    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")
    _assert_sample_structure(book_meta, chapters)


def test_fallback_page_texts_without_outline(sample_pdf, service, monkeypatch):
    """No outline -> page texts are read (via pypdfium2) and chunking gives one section with a real preview."""
    monkeypatch.setattr(service, "_open_docling_source", lambda p: (_ for _ in ()).throw(ImportError("blocked")))
    monkeypatch.setattr(pdf_mod._PdfiumPageSource, "outline", lambda self: [])

    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")

    assert book_meta.total_pages == 3
    assert len(chapters) == 1
    assert "Introduction" in chapters[0].preview_text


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
