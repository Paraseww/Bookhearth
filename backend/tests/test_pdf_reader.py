"""Docling's PDF reader on machines that block docling-parse, and the one pdfium lock."""
import threading

import pytest


def test_docling_uses_echo_pdfium_lock():
    from app.services.finding import page_pictures
    from app.services.pdfium_lock import PDFIUM_LOCK

    pytest.importorskip("docling")
    import docling.backend.pypdfium2_backend as pdfium_backend
    import docling.utils.locks as docling_locks

    assert page_pictures._pdfium_lock is PDFIUM_LOCK
    assert docling_locks.pypdfium2_lock is PDFIUM_LOCK
    assert pdfium_backend.pypdfium2_lock is PDFIUM_LOCK


def test_shared_lock_is_reentrant():
    from app.services.pdfium_lock import PDFIUM_LOCK

    with PDFIUM_LOCK:
        assert PDFIUM_LOCK.acquire(timeout=1)
        PDFIUM_LOCK.release()


def test_share_patches_module_loaded_earlier(monkeypatch):
    from app.services.pdfium_lock import PDFIUM_LOCK, share_pdfium_lock

    pytest.importorskip("docling")
    import docling.backend.pypdfium2_backend as pdfium_backend

    monkeypatch.setattr(pdfium_backend, "pypdfium2_lock", threading.Lock())
    share_pdfium_lock()
    assert pdfium_backend.pypdfium2_lock is PDFIUM_LOCK


# --- Which PDF reader Docling uses -------------------------------------------------------------
import sys  # noqa: E402

from app.services import docling_service as ds  # noqa: E402
from app.services.docling_service import DoclingService, pdf_reader_backend  # noqa: E402

# conftest replaces _get_converter in every test; keep the real one to check what it builds.
_REAL_GET_CONVERTER = DoclingService.__dict__["_get_converter"]


@pytest.fixture
def fresh_reader(monkeypatch):
    monkeypatch.delenv("ECHO_PDF_READER", raising=False)
    pdf_reader_backend.cache_clear()
    yield
    pdf_reader_backend.cache_clear()


def _block_docling_parse(monkeypatch):
    # A None entry makes "import docling_parse.pdf_parsers" raise ImportError, as a blocked DLL does.
    monkeypatch.setitem(sys.modules, "docling_parse.pdf_parsers", None)


def test_reader_default_when_docling_parse_loads(fresh_reader):
    pytest.importorskip("docling_parse.pdf_parsers")
    assert pdf_reader_backend() is None


def test_reader_pdfium_when_blocked(fresh_reader, monkeypatch):
    from app.services.pdfium_reader import EchoPdfiumBackend as PyPdfiumDocumentBackend

    _block_docling_parse(monkeypatch)
    assert pdf_reader_backend() is PyPdfiumDocumentBackend


@pytest.mark.parametrize("value", ["pypdfium2", " PyPdfium2 "])
def test_reader_env_forces_pdfium(fresh_reader, monkeypatch, value):
    from app.services.pdfium_reader import EchoPdfiumBackend as PyPdfiumDocumentBackend

    monkeypatch.setenv("ECHO_PDF_READER", value)
    assert pdf_reader_backend() is PyPdfiumDocumentBackend


def test_reader_env_forces_docling_parse_even_when_blocked(fresh_reader, monkeypatch):
    _block_docling_parse(monkeypatch)
    monkeypatch.setenv("ECHO_PDF_READER", "docling-parse")
    assert pdf_reader_backend() is None


def test_reader_env_typo_is_ignored(fresh_reader, monkeypatch, caplog):
    pytest.importorskip("docling_parse.pdf_parsers")
    monkeypatch.setenv("ECHO_PDF_READER", "pdfium-typo")
    assert pdf_reader_backend() is None
    assert "ECHO_PDF_READER" in caplog.text


def test_converter_gets_pdfium_backend_when_blocked(fresh_reader, monkeypatch, tmp_path):
    from app.services.pdfium_reader import EchoPdfiumBackend as PyPdfiumDocumentBackend
    from docling.datamodel.base_models import InputFormat
    import docling.document_converter  # noqa: F401  (loaded before the block: Docling remembers a failed import)

    _block_docling_parse(monkeypatch)
    svc = DoclingService(storage_dir=str(tmp_path))
    for kwargs in ({}, {"ocr": True}, {"ocr": True, "full_page": True}):
        converter = _REAL_GET_CONVERTER(svc, **kwargs)
        assert converter.format_to_options[InputFormat.PDF].backend is PyPdfiumDocumentBackend


def test_converter_keeps_docling_default_when_it_loads(fresh_reader, tmp_path):
    from app.services.pdfium_reader import EchoPdfiumBackend as PyPdfiumDocumentBackend
    from docling.datamodel.base_models import InputFormat

    pytest.importorskip("docling_parse.pdf_parsers")
    converter = _REAL_GET_CONVERTER(DoclingService(storage_dir=str(tmp_path)))
    assert converter.format_to_options[InputFormat.PDF].backend is not PyPdfiumDocumentBackend
    assert ds.pdf_reader_backend() is None


def _waits_for_pdfium_lock(work) -> bool:
    """True when ``work()`` cannot finish while another thread holds the shared pdfium lock."""
    import threading

    from app.services.pdfium_lock import PDFIUM_LOCK

    held, release, done = threading.Event(), threading.Event(), threading.Event()

    def holder():
        with PDFIUM_LOCK:
            held.set()
            release.wait(5)

    t = threading.Thread(target=holder)
    t.start()
    held.wait(5)
    w = threading.Thread(target=lambda: (work(), done.set()))
    w.start()
    finished_early = done.wait(0.5)
    release.set()
    t.join(5)
    w.join(5)
    return not finished_early and done.is_set()


def _one_page_pdf(tmp_path):
    import pymupdf

    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Hello heading", fontsize=14)
    path = tmp_path / "one.pdf"
    doc.save(str(path))
    return str(path)


def test_heading_check_reads_the_pdf_under_the_shared_lock(tmp_path):
    """pdfium is not thread-safe: on Windows Docling reads with pdfium in other threads at the same time,
    and an unlocked read crashed the library (0xc000001d), after which every chapter failed to open."""
    from app.services.heading_check import _Pdf

    path = _one_page_pdf(tmp_path)

    def work():
        pdf = _Pdf(path)
        pdf.chars(1)
        pdf.top_lines(1)
        pdf.close()

    assert _waits_for_pdfium_lock(work)


def test_ocr_piece_reader_renders_under_the_shared_lock(tmp_path):
    from app.services.ocr_patch import PieceReader

    path = _one_page_pdf(tmp_path)

    def work():
        reader = PieceReader(path)
        reader._render(1)
        reader.close()

    assert _waits_for_pdfium_lock(work)


def test_text_layer_checks_read_the_pdf_under_the_shared_lock(tmp_path):
    from app.services.text_layer import pages_needing_ocr, pages_with_broken_text

    path = _one_page_pdf(tmp_path)
    assert _waits_for_pdfium_lock(lambda: pages_with_broken_text(path))
    assert _waits_for_pdfium_lock(lambda: pages_needing_ocr(path))


def test_scanned_page_render_is_under_the_shared_lock(tmp_path):
    import pypdfium2

    from app.services.scanned_layout import _render

    pdf = pypdfium2.PdfDocument(_one_page_pdf(tmp_path))
    try:
        assert _waits_for_pdfium_lock(lambda: _render(pdf, 1, 1.0))
    finally:
        pdf.close()


def test_reader_pdfium_when_docling_cannot_use_docling_parse(fresh_reader, monkeypatch):
    # The desktop copy (2026-12-21): docling-parse 5.6 loads, but docling 2.157 needs a newer one
    # ("cannot import name 'ContentConfig'"), so every PDF fell back to plain text.
    from docling.backend import docling_parse_backend
    from app.services.pdfium_reader import EchoPdfiumBackend

    monkeypatch.setattr(docling_parse_backend, "_DOCLING_PARSE_IMPORT_ERROR",
                        ImportError("cannot import name 'ContentConfig'"), raising=False)
    assert pdf_reader_backend() is EchoPdfiumBackend
