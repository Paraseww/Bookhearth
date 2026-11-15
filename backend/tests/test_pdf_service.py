import os

import pytest

from app.services.pdf_service import PDFService


def _docling_parse_unavailable_reason():
    try:
        from docling.backend import docling_parse_backend as dpb
    except Exception as e:  # pragma: no cover - environment specific
        return f"docling backend import failed: {e}"
    if not getattr(dpb, "_DOCLING_PARSE_AVAILABLE", True):
        return f"docling-parse native extension unavailable: {getattr(dpb, '_DOCLING_PARSE_IMPORT_ERROR', '')}"
    return None


def test_extract_sample_book_chapters(sample_pdf, tmp_path):
    # A missing sample PDF is a real failure, never a silent pass.
    assert os.path.exists(sample_pdf), f"sample PDF missing: {sample_pdf}"

    reason = _docling_parse_unavailable_reason()
    if reason:
        pytest.skip(reason)

    service = PDFService(storage_dir=str(tmp_path / "storage"))
    book_meta, chapters = service.extract_book(sample_pdf, "sample_book.pdf")

    assert book_meta.total_pages == 3
    assert len(chapters) == 3, f"Expected 3 chapters, got {len(chapters)}: {[c.title for c in chapters]}"
    for ch in chapters:
        assert ch.title
        assert ch.word_count > 0
