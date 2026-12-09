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
