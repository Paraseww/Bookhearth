"""Scanned pages (pictures of text, no text inside): found at upload and read with OCR."""
import hashlib

import pytest

from app import deps
from app.routers import books as books_router
from app.services.text_layer import pages_needing_ocr
from app.store import BookStore
from conftest import TEST_USER


def _scanned_copy(src: str, out: str) -> str:
    """The same pages saved as pictures only: what a scanner produces."""
    import pypdfium2

    doc = pypdfium2.PdfDocument(src)
    try:
        images = [doc[i].render(scale=1.0).to_pil().convert("RGB") for i in range(len(doc))]
    finally:
        doc.close()
    images[0].save(out, "PDF", save_all=True, append_images=images[1:])
    return out


def _with_blank_page(src: str, out: str) -> str:
    import pymupdf

    doc = pymupdf.open(src)
    doc.new_page()  # empty: no text and no picture
    doc.save(out)
    return out


@pytest.fixture
def scanned_pdf(sample_pdf, tmp_path):
    return _scanned_copy(sample_pdf, str(tmp_path / "scanned.pdf"))


# ---------------------------------------------------------------------------
# Finding pages without text
# ---------------------------------------------------------------------------
def test_computer_made_pdf_needs_no_ocr(sample_pdf):
    assert pages_needing_ocr(sample_pdf) == []


def test_every_scanned_page_needs_ocr(scanned_pdf):
    import pypdfium2

    n = len(pypdfium2.PdfDocument(scanned_pdf))
    assert pages_needing_ocr(scanned_pdf) == list(range(1, n + 1))


def test_page_range_is_respected(scanned_pdf):
    assert pages_needing_ocr(scanned_pdf, first_page=2, last_page=3) == [2, 3]


def test_blank_page_needs_no_ocr(sample_pdf, tmp_path):
    """No text and no picture: nothing to recognise, so don't spend time on it."""
    pdf = _with_blank_page(sample_pdf, str(tmp_path / "blank.pdf"))
    import pypdfium2

    last = len(pypdfium2.PdfDocument(pdf))
    assert last not in pages_needing_ocr(pdf)


def test_unreadable_pdf_needs_no_ocr(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"%PDF-1.4 not really a pdf")
    assert pages_needing_ocr(str(bad)) == []


# ---------------------------------------------------------------------------
# Docling uses OCR only for chapters with scanned pages
# ---------------------------------------------------------------------------
class _Conv:
    def __init__(self, name, calls):
        self.name, self.calls = name, calls

    def convert(self, path, page_range):
        self.calls.append((self.name, page_range))
        doc = type("D", (), {"export_to_markdown": lambda self: "text", "iterate_items": lambda self, **kw: iter(()), "pages": {}})()
        return type("R", (), {"document": doc})()


def test_ocr_converter_only_for_ranges_with_scanned_pages(tmp_path, monkeypatch):
    from app.services import docling_service as ds

    svc = ds.DoclingService(storage_dir=str(tmp_path))
    calls = []
    monkeypatch.setattr(svc, "_get_converter", lambda ocr=False: _Conv("ocr" if ocr else "fast", calls))
    monkeypatch.setattr(ds, "pages_needing_ocr", lambda path, first_page=1, last_page=None:
                        [p for p in (5, 6) if first_page <= p <= (last_page or 99)])

    svc._docling_markdown("book.pdf", 1, 4)
    svc._docling_markdown("book.pdf", 4, 5)

    assert calls == [("fast", (1, 4)), ("ocr", (4, 5))]


# ---------------------------------------------------------------------------
# Upload marks chapters that will be read with OCR
# ---------------------------------------------------------------------------
@pytest.fixture
def upload_env(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    store = BookStore(deps.pdf_service, deps.docling_service, str(upload_dir))
    monkeypatch.setattr(deps, "store", store)
    monkeypatch.setattr(books_router, "store", store)
    monkeypatch.setattr(books_router, "UPLOAD_DIR", str(upload_dir))
    return store


def _upload(client, path):
    data = open(path, "rb").read()
    res = client.post("/api/upload", files={"file": ("b.pdf", data, "application/pdf")})
    assert res.status_code == 200
    return hashlib.sha256(f"{TEST_USER.id}:{hashlib.sha256(data).hexdigest()}".encode()).hexdigest()[:16]


def test_upload_marks_scanned_chapters(client, upload_env, scanned_pdf):
    book_id = _upload(client, scanned_pdf)

    chapters = client.get(f"/api/books/{book_id}").json()["chapters"]

    assert chapters and all(ch["needs_ocr"] for ch in chapters)


def test_upload_of_computer_made_pdf_marks_nothing(client, upload_env, sample_pdf):
    book_id = _upload(client, sample_pdf)

    chapters = client.get(f"/api/books/{book_id}").json()["chapters"]

    assert chapters and not any(ch["needs_ocr"] for ch in chapters)
