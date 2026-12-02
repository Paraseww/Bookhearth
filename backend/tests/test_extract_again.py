"""Extract again: for chapters with missing text, try the other extraction methods."""
import os

import pytest

from app import deps
from app.models import BookMetadata, Chapter
from app.services.docling_service import DoclingService

SHORT = "# Chapter One\n\nOnly a few words survived."
PLAIN = "# Chapter One\n\n" + "Plain text found these words. " * 60
OCR = "# Chapter One\n\n" + "OCR read every page of this chapter carefully. " * 80


@pytest.fixture
def svc(tmp_path):
    service = DoclingService(storage_dir=str(tmp_path))
    with open(service._cache_path("b", "b_ch_1"), "w", encoding="utf-8") as f:
        f.write(SHORT)
    return service


def _fake(svc, monkeypatch, plain=PLAIN, ocr=OCR):
    calls = []

    def fake_plain(pdf_path, p_from, p_to):
        calls.append("plain")
        return plain

    def fake_docling(pdf_path, p_from, p_to, force_ocr=False, book_id=None):
        calls.append("ocr" if force_ocr else "docling")
        return ocr, ocr

    monkeypatch.setattr(svc, "_plain_text", fake_plain)
    monkeypatch.setattr(svc, "_docling_markdown", fake_docling)
    return calls


def _again(svc, expected_words=500):
    return svc.extract_again("b", "b_ch_1", "book.pdf", 1, 2, title="Chapter One", expected_words=expected_words)


def test_plain_text_is_used_when_it_finds_enough(svc, monkeypatch):
    calls = _fake(svc, monkeypatch)
    result = _again(svc, expected_words=300)
    assert calls == ["plain"]  # enough text: no slow OCR
    assert result["improved"] is True and result["engine"] == "plain"
    assert "Plain text found these words." in svc.get_cached_markdown("b", "b_ch_1")


def test_ocr_is_tried_when_plain_text_is_still_short(svc, monkeypatch):
    calls = _fake(svc, monkeypatch, plain=SHORT + " A few more.")
    result = _again(svc, expected_words=700)
    assert calls == ["plain", "ocr"]
    assert result["improved"] is True and result["engine"] == "ocr"
    assert "OCR read every page" in svc.get_cached_markdown("b", "b_ch_1")


def test_the_version_with_most_words_wins(svc, monkeypatch):
    _fake(svc, monkeypatch, plain=PLAIN, ocr="# Chapter One\n\nOCR got less.")
    result = _again(svc, expected_words=5000)
    assert result["engine"] == "plain"


def test_nothing_better_keeps_the_text(svc, monkeypatch):
    _fake(svc, monkeypatch, plain="# Chapter One", ocr="# Chapter One")
    result = _again(svc)
    assert result["improved"] is False
    assert svc.get_cached_markdown("b", "b_ch_1") == SHORT


def test_failures_keep_the_text(svc, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("engine down")

    monkeypatch.setattr(svc, "_plain_text", boom)
    monkeypatch.setattr(svc, "_docling_markdown", boom)
    assert _again(svc)["improved"] is False
    assert svc.get_cached_markdown("b", "b_ch_1") == SHORT


def test_new_text_clears_old_fixes_and_plain_cache(svc, monkeypatch):
    _fake(svc, monkeypatch)
    for path in (svc._fixes_path("b", "b_ch_1"), svc._plain_cache_path("b", "b_ch_1")):
        with open(path, "w", encoding="utf-8") as f:
            f.write("{}")
    _again(svc, expected_words=300)
    assert not os.path.exists(svc._fixes_path("b", "b_ch_1"))
    assert not os.path.exists(svc._plain_cache_path("b", "b_ch_1"))


def test_chapter_edges_still_apply(svc, monkeypatch):
    text = "End of the previous chapter.\n\nChapter One\n\n" + "Real words of this chapter. " * 60
    _fake(svc, monkeypatch, plain=text)
    svc.extract_again("b", "b_ch_1", "book.pdf", 1, 2, title="Chapter One", start_marker="Chapter One",
                      expected_words=300)
    assert "previous chapter" not in svc.get_cached_markdown("b", "b_ch_1")


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
BOOK_ID = "again_book"
CH = f"{BOOK_ID}_ch_1"


@pytest.fixture
def book(books_db, tmp_path, monkeypatch):
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"%PDF-1.4 stub")
    chapter = Chapter(id=CH, index=1, title="Chapter One", start_page=1, end_page=2, word_count=400,
                      estimated_listening_minutes=2.0, preview_text="x", text="x", clean_script="old")
    books_db[BOOK_ID] = {
        "metadata": BookMetadata(book_id=BOOK_ID, filename="b.pdf", title="B", total_pages=2, total_chapters=1),
        "chapters": {CH: chapter}, "file_path": str(pdf), "cast_cache": {CH: {}},
    }
    with open(deps.docling_service._cache_path(BOOK_ID, CH), "w", encoding="utf-8") as f:
        f.write(SHORT)
    _fake(deps.docling_service, monkeypatch)
    yield books_db[BOOK_ID]
    deps.docling_service.purge_book(BOOK_ID)


def test_extract_again_route(client, book):
    r = client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/extract-again")
    assert r.status_code == 200
    body = r.json()
    assert body["too_short"] is False and body["extract_improved"] is True
    assert "Plain text found these words." in body["enhanced_layout_text"]
    assert book["chapters"][CH].clean_script is None and CH not in book["cast_cache"]


def test_extract_again_route_without_pdf(client, book):
    book["file_path"] = "/nope/book.pdf"
    assert client.post(f"/api/books/{BOOK_ID}/chapters/{CH}/extract-again").status_code == 404
