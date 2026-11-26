"""The agent's find step: sidecar, skipping, reruns, ownership, and the spots route."""
import json
import os
import threading

import pytest

from app import deps
from app.models import BookMetadata, Chapter
from app.services.book_agent import BookAgent
from app.services.finding import chapter as fc

TEXT = "# One\n\nSome extracted text.\n"
RESULT = {"spots": [{"start": 0, "end": 3, "kind": "word", "detector": "d", "reason": "r"}],
          "pages": [{"page": 1, "jumbled": False, "reason": "", "start": 0, "end": 3}]}


@pytest.fixture
def book(books_db, tmp_path, monkeypatch):
    pdf = tmp_path / "b.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    chapter = Chapter(id="bk_ch_1", index=1, title="One", start_page=2, end_page=3, word_count=4,
                      estimated_listening_minutes=1.0, preview_text="p")
    meta = BookMetadata(book_id="bk", filename="a.pdf", title="A", total_pages=3, total_chapters=1)
    books_db["bk"] = {"metadata": meta, "chapters": {chapter.id: chapter}, "file_path": str(pdf)}
    cache = deps.docling_service.cache_dir
    with open(deps.docling_service._cache_path("bk", "bk_ch_1"), "w", encoding="utf-8") as f:
        f.write(TEXT)
    calls = []

    def fake(text, pdf_path, pages):
        calls.append((text, pages))
        return RESULT

    monkeypatch.setattr(deps, "find_chapter", fake)
    sidecar = os.path.join(cache, "bk_bk_ch_1.spots.json")
    yield calls, sidecar, chapter
    for name in os.listdir(cache):
        if name.startswith("bk_"):
            os.remove(os.path.join(cache, name))


def test_find_step_writes_sidecar(book):
    calls, sidecar, _ = book
    deps._find_step("bk", "bk_ch_1")
    data = json.load(open(sidecar, encoding="utf-8"))
    assert data["version"] == fc.FIND_VERSION
    assert data["spots"] == RESULT["spots"] and data["pages"] == RESULT["pages"]
    assert calls == [(TEXT, [2, 3])]


def test_find_step_skips_when_current(book):
    calls, _, _ = book
    deps._find_step("bk", "bk_ch_1")
    deps._find_step("bk", "bk_ch_1")
    assert len(calls) == 1


def test_find_step_reruns_when_text_changes(book):
    calls, _, _ = book
    deps._find_step("bk", "bk_ch_1")
    with open(deps.docling_service._cache_path("bk", "bk_ch_1"), "w", encoding="utf-8") as f:
        f.write(TEXT + "\nMore.\n")
    deps._find_step("bk", "bk_ch_1")
    assert len(calls) == 2


def test_find_step_reruns_when_version_changes(book, monkeypatch):
    calls, _, _ = book
    deps._find_step("bk", "bk_ch_1")
    monkeypatch.setattr(fc, "FIND_VERSION", fc.FIND_VERSION + 1)
    deps._find_step("bk", "bk_ch_1")
    assert len(calls) == 2


def test_no_write_after_stop(book, monkeypatch, tmp_path):
    _, sidecar, _ = book
    started, release = threading.Event(), threading.Event()

    def slow(text, pdf_path, pages):
        started.set()
        assert release.wait(5)
        return RESULT

    monkeypatch.setattr(deps, "find_chapter", slow)
    rules = tmp_path / "rules.md"
    rules.write_text("## General\nx\n", encoding="utf-8")
    monkeypatch.setenv("ECHO_RULES_PATH", str(rules))
    agent = BookAgent({"extract": lambda b, c: None, "layout": lambda b, c: None, "guide": lambda b, c: None, "find": deps._find_step}, deps.docling_service.cache_dir)
    monkeypatch.setattr(deps, "book_agent", agent)

    agent.focus("bk", ["bk_ch_1"])
    assert started.wait(5)
    agent.stop("bk")
    release.set()
    assert agent.wait_idle("bk", timeout=5)
    assert not os.path.exists(sidecar)


def test_find_step_reruns_when_page_range_changes(book):
    calls, _, chapter = book
    deps._find_step("bk", "bk_ch_1")
    chapter.end_page = 4
    deps._find_step("bk", "bk_ch_1")
    assert [pages for _, pages in calls] == [[2, 3], [2, 3, 4]]


def test_spots_route(client, book):
    calls, sidecar, _ = book
    assert client.get("/api/books/bk/chapters/bk_ch_1/spots").status_code == 404
    deps._find_step("bk", "bk_ch_1")
    res = client.get("/api/books/bk/chapters/bk_ch_1/spots")
    assert res.status_code == 200
    assert res.json()["spots"] == RESULT["spots"]
    assert res.json()["stale"] is False


def test_spots_route_flags_stale_sidecar(client, book):
    deps._find_step("bk", "bk_ch_1")
    with open(deps.docling_service._cache_path("bk", "bk_ch_1"), "w", encoding="utf-8") as f:
        f.write(TEXT + "\nChanged.\n")
    res = client.get("/api/books/bk/chapters/bk_ch_1/spots")
    assert res.status_code == 200 and res.json()["stale"] is True
