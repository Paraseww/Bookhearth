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
