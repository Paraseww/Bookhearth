"""Page size for the fixing step's batching, read without PyMuPDF (AGPL, not shipped)."""
import sys

import pytest


@pytest.fixture
def pdf_300x400(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")  # only makes the test file
    path = tmp_path / "page.pdf"
    doc = pymupdf.open()
    doc.new_page(width=300, height=400)
    doc.new_page(width=500, height=200)
    doc.save(str(path))
    doc.close()
    return str(path)


def test_page_area_reads_with_pdfium(pdf_300x400, monkeypatch):
    from app.services.fixing.batching import _page_area

    monkeypatch.setitem(sys.modules, "pymupdf", None)  # importing it now fails, as in a clean install
    assert _page_area(pdf_300x400, 1) == pytest.approx(120000.0)
    assert _page_area(pdf_300x400, 2) == pytest.approx(100000.0)
