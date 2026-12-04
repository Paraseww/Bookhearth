import builtins
import threading

import pytest

from app.models import BookStatusResponse
from app.services import docling_service as docling_mod
from app.services.docling_service import (
    PLAIN_TEXT_ENGINE,
    DoclingService,
    post_process_docling_markdown,
)

TEST_BOOK = "book_test_123"
TEST_CH = "ch_test_456"


@pytest.fixture
def docling_service(tmp_path):
    return DoclingService(storage_dir=str(tmp_path))


def test_chapter_status_lifecycle(docling_service):
    # 1. Initially queued
    assert docling_service.get_chapter_status(TEST_BOOK, TEST_CH) == "queued"

    # 2. Extracting
    docling_service._active_extractions.add((TEST_BOOK, TEST_CH))
    assert docling_service.get_chapter_status(TEST_BOOK, TEST_CH) == "extracting"

    # 3. Ready
    docling_service._active_extractions.discard((TEST_BOOK, TEST_CH))
    cache_file = docling_service._cache_path(TEST_BOOK, TEST_CH)
    with open(cache_file, "w", encoding="utf-8") as f:
        f.write("# Chapter Test Content")

    assert docling_service.get_chapter_status(TEST_BOOK, TEST_CH) == "ready"


def test_status_does_not_open_cache_file(docling_service, monkeypatch):
    with open(docling_service._cache_path(TEST_BOOK, TEST_CH), "w", encoding="utf-8") as f:
        f.write("x" * 10000)

    def _no_open(*args, **kwargs):
        raise AssertionError("status must not read the cache file")

    monkeypatch.setattr(builtins, "open", _no_open)
    assert docling_service.get_chapter_status(TEST_BOOK, TEST_CH) == "ready"
    assert docling_service.get_chapter_status(TEST_BOOK, "other") == "queued"


def test_book_status_model():
    status_resp = BookStatusResponse(
        book_id=TEST_BOOK,
        total_chapters=3,
        ready_chapters=1,
        is_complete=False,
        chapters_status={
            "ch_1": "ready",
            "ch_2": "extracting",
            "ch_3": "queued",
        },
    )
    assert status_resp.total_chapters == 3
    assert status_resp.ready_chapters == 1
    assert not status_resp.is_complete
    assert status_resp.chapters_status["ch_2"] == "extracting"


@pytest.mark.parametrize("text", ["hen", "When he said", "the oman and the eel", "Make it so"])
def test_post_process_keeps_real_words(text):
    """B18: no hardcoded word 'fixes' rewriting legitimate text."""
    assert post_process_docling_markdown(text) == text


def test_post_process_still_decodes_shifted_font():
    shifted = "".join(chr(ord(c) + 41) for c in "hello") + chr(561) + "x"
    assert post_process_docling_markdown(shifted) == "hello x"


def test_concurrent_prefetch_starts_one_worker(monkeypatch, tmp_path):
    # conftest stubs the public prefetch method; the real logic lives in _start_prefetch.
    svc = DoclingService(storage_dir=str(tmp_path))
    started = []

    class _FakeThread:
        def __init__(self, target, daemon, name):
            self.target = target
            self.name = name

        def start(self):
            started.append(self)

    barrier = threading.Barrier(8)

    def _call():
        barrier.wait()
        svc._start_prefetch("book1", [], "nowhere.pdf")

    callers = [threading.Thread(target=_call) for _ in range(8)]
    monkeypatch.setattr(docling_mod.threading, "Thread", _FakeThread)
    for t in callers:
        t.start()
    for t in callers:
        t.join()
    assert len(started) == 1

    # Once the worker finishes, a new prefetch for that book is allowed again.
    monkeypatch.setattr(docling_mod.time, "sleep", lambda s: None)
    started[0].target()
    svc._start_prefetch("book1", [], "nowhere.pdf")
    assert len(started) == 2


def test_enhance_falls_back_to_plain_text(docling_service, sample_pdf):
    # conftest makes _get_converter raise, i.e. Docling cannot run.
    res = docling_service.enhance_chapter(TEST_BOOK, TEST_CH, sample_pdf, 2, 2)
    assert res["engine"] == PLAIN_TEXT_ENGINE
    assert "Cosmic Journey" in res["enhanced_layout_text"]
    assert "Echoes of the Stars" not in res["enhanced_layout_text"]
    assert docling_service.get_chapter_status(TEST_BOOK, TEST_CH) == "ready"
    assert docling_service.get_cached_markdown(TEST_BOOK, TEST_CH) == res["enhanced_layout_text"]
    assert (TEST_BOOK, TEST_CH) not in docling_service._active_extractions

    again = docling_service.enhance_chapter(TEST_BOOK, TEST_CH, sample_pdf, 2, 2)
    assert again["cached"] is True


def test_blocked_docling_dll_is_not_retried(docling_service, sample_pdf, monkeypatch):
    calls = []

    def _blocked(self, ocr=False):
        calls.append(1)
        raise ImportError("DLL load failed while importing pdf_parsers: An Application Control policy has blocked this file.")

    monkeypatch.setattr(DoclingService, "_get_converter", _blocked)
    first = docling_service.enhance_chapter(TEST_BOOK, "a", sample_pdf, 1, 1)
    second = docling_service.enhance_chapter(TEST_BOOK, "b", sample_pdf, 3, 3)
    assert first["engine"] == second["engine"] == PLAIN_TEXT_ENGINE
    assert "Introduction" in first["enhanced_layout_text"]
    assert len(calls) == 1


def test_docling_result_is_preferred_and_cached(docling_service, sample_pdf, monkeypatch):
    from docling_core.types.doc import DocItemLabel, DoclingDocument

    def _Doc():
        doc = DoclingDocument(name="t")
        doc.add_title("Heading")
        doc.add_text(label=DocItemLabel.TEXT, text="Body")
        return doc

    class _Conv:
        def __init__(self):
            self.n = 0

        def convert(self, path, page_range):
            self.n += 1
            return type("R", (), {"document": _Doc()})()

    conv = _Conv()
    monkeypatch.setattr(DoclingService, "_get_converter", lambda self, ocr=False: conv)
    # The fake Docling text is not the sample PDF's; the completeness guard would rightly put the page back.
    from app.services import page_words
    monkeypatch.setattr(page_words, "page_lines", lambda *a, **k: [])
    res = docling_service.enhance_chapter(TEST_BOOK, TEST_CH, sample_pdf, 1, 1)
    assert res["engine"] == "Docling Layout Engine"
    assert res["enhanced_layout_text"] == "# Heading\n\nBody"
    assert docling_service.enhance_chapter(TEST_BOOK, TEST_CH, sample_pdf, 1, 1)["cached"] is True
    assert conv.n == 1


def test_enhance_missing_pdf_raises(docling_service, tmp_path):
    with pytest.raises(FileNotFoundError):
        docling_service.enhance_chapter(TEST_BOOK, TEST_CH, str(tmp_path / "missing.pdf"), 1, 1)


def test_dead_code_removed():
    assert not hasattr(DoclingService, "get_cover_text")
