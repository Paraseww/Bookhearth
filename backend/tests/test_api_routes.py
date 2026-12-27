"""Guards the WP1 router split and the cross-cutting helpers in app.deps."""
import os
from unittest.mock import AsyncMock

import pytest

from app import deps
from app.main import app
from app.models import BookMetadata, Chapter

# (method, path) for every API route declared in main.py at b7dbb0a, minus /legacy-ui.
PRE_SPLIT_ROUTES = {
    ("GET", "/api/llm/status"),
    ("POST", "/api/settings/model"),
    ("POST", "/api/settings/verify"),
    # Removed with per-user Claude (accounts Task 4): /api/settings/provider, /api/settings/api-key,
    # /api/settings/account/connect, /api/settings/account/disconnect (they wrote keys into the shared .env).
    ("POST", "/api/upload"),
    ("POST", "/api/books/{book_id}/refine-metadata"),
    ("POST", "/api/books/{book_id}/chapters/{chapter_id}/summary"),
    ("POST", "/api/books/{book_id}/chapters/{chapter_id}/enhance-layout"),
    ("GET", "/api/books/{book_id}/status"),
    ("GET", "/api/books/{book_id}"),
    ("GET", "/api/books/{book_id}/chapters/{chapter_id}"),
    ("GET", "/api/voices"),
    ("POST", "/api/books/{book_id}/chapters/{chapter_id}/synthesize"),
    ("GET", "/api/audio/{filename}"),
    ("GET", "/api/audio/{filename}/words"),
}

# Routes later work packages are planned to add (see plan.md). Keep this list explicit.
PLANNED_ADDITIONS = {
    # Listening sessions: audio made in parts
    ("POST", "/api/books/{book_id}/chapters/{chapter_id}/listen"),
    ("GET", "/api/listen/{session_id}/parts/{n}"),
    ("GET", "/api/listen/{session_id}/parts/{n}/audio"),
    # Book agent: progress, focus on the open chapter, retry a failed step
    ("GET", "/api/books/{book_id}/chapters/{chapter_id}/agent"),
    ("POST", "/api/books/{book_id}/chapters/{chapter_id}/agent/focus"),
    ("POST", "/api/books/{book_id}/chapters/{chapter_id}/agent/retry"),
    ("POST", "/api/books/{book_id}/chapters/{chapter_id}/agent/prepare"),
    ("GET", "/api/settings/ai/state"),
    ("GET", "/api/settings/ai/program"),
    ("POST", "/api/settings/ai/program/start"),
    ("POST", "/api/settings/ai/program/cancel"),
    ("GET", "/api/settings/ai/usage"),
    ("GET", "/api/settings/chatgpt"),
    ("POST", "/api/settings/chatgpt/use"),
    ("GET", "/api/settings/chatgpt/login"),
    ("POST", "/api/settings/chatgpt/login"),
    ("POST", "/api/settings/chatgpt/login/cancel"),
    ("POST", "/api/settings/chatgpt/logout"),
    ("GET", "/api/settings/grok"),
    ("POST", "/api/settings/grok/use"),
    ("GET", "/api/settings/grok/login"),
    ("POST", "/api/settings/grok/login"),
    ("POST", "/api/settings/grok/login/cancel"),
    ("POST", "/api/settings/grok/logout"),
    ("GET", "/api/settings/google"),
    ("POST", "/api/settings/google/use"),
    ("GET", "/api/settings/google/login"),
    ("POST", "/api/settings/google/login"),
    ("POST", "/api/settings/google/login/code"),
    ("POST", "/api/settings/google/login/cancel"),
    ("POST", "/api/settings/google/logout"),
    ("GET", "/api/settings/echo"),
    ("GET", "/api/books/{book_id}/characters"),
    ("PUT", "/api/settings/echo"),
    # The reader's profile (2026-12-27)
    ("GET", "/api/profile"),
    ("PUT", "/api/profile"),
    ("POST", "/api/profile/listened"),
    ("GET", "/api/profile/achievements"),
    ("POST", "/api/profile/achievements/seen"),
    ("PUT", "/api/profile/favourites/{book_id}"),
    ("GET", "/api/profile/chapters"),
    ("GET", "/api/storage/voices"),
    ("DELETE", "/api/storage/voices"),
    # The find step's spots and jumbled pages
    ("GET", "/api/books/{book_id}/chapters/{chapter_id}/spots"),
    # Remove a book from the library
    ("DELETE", "/api/books/{book_id}"),
    # Where each reader stopped, saved on the account (2026-12-04).
    ("POST", "/api/reading/sync"),
    ("PUT", "/api/reading/{book_id}"),
    # Sign in with a Claude subscription through the Claude Code program
    ("GET", "/api/settings/claude"),
    ("POST", "/api/settings/claude/use"),
    ("GET", "/api/settings/claude/login"),
    ("POST", "/api/settings/claude/login"),
    ("POST", "/api/settings/claude/login/code"),
    ("POST", "/api/settings/claude/login/cancel"),
    ("POST", "/api/settings/claude/logout"),
    ("POST", "/api/settings/claude/forget"),
    ("GET", "/api/books"),  # WP3: library listing
    # Fix extraction problems in a chapter, and undo a fix
    ("POST", "/api/books/{book_id}/chapters/{chapter_id}/fixes"),
    ("DELETE", "/api/books/{book_id}/chapters/{chapter_id}/fixes/{fix_id}"),
    ("POST", "/api/books/{book_id}/chapters/{chapter_id}/fixes/prepare"),
    ("GET", "/api/books/{book_id}/formulas/{name}"),
    ("POST", "/api/books/{book_id}/chapters/{chapter_id}/extract-again"),
    # Saved 2-minute summaries and their narration (2026-12-06)
    ("GET", "/api/books/{book_id}/chapters/{chapter_id}/summary"),
    ("POST", "/api/books/{book_id}/chapters/{chapter_id}/summary/synthesize"),
}

BOOK_ID = "routes_book"
CHAPTER_ID = f"{BOOK_ID}_ch_1"
PREVIEW = "Short preview only."
FULL_TEXT = "# Chapter One\n\n" + ("The whole chapter body, sentence after sentence. " * 40)


def _api_routes():
    # The OpenAPI schema is the public route table (included routers are nested in app.routes).
    pairs = set()
    for path, operations in app.openapi()["paths"].items():
        for method in operations:
            pairs.add((method.upper(), path))
    return pairs


def test_route_table_matches_pre_split():
    actual = _api_routes()
    assert PRE_SPLIT_ROUTES <= actual, f"missing routes: {sorted(PRE_SPLIT_ROUTES - actual)}"
    unexpected = actual - PRE_SPLIT_ROUTES - PLANNED_ADDITIONS
    assert not unexpected, f"unexpected routes: {sorted(unexpected)}"


def test_legacy_ui_removed(client):
    assert "/legacy-ui" not in app.openapi()["paths"]
    assert "Universal AI Gateway Dashboard" not in client.get("/legacy-ui").text


@pytest.fixture
def store_book(books_db):
    """A book that exists only in the store (no PDF on disk, nothing to rehydrate from)."""
    chapter = Chapter(
        id=CHAPTER_ID,
        index=1,
        title="Chapter One",
        start_page=1,
        end_page=3,
        word_count=400,
        estimated_listening_minutes=2.0,
        preview_text=PREVIEW,
        text=PREVIEW,
    )
    entry = {
        "metadata": BookMetadata(
            book_id=BOOK_ID,
            filename="routes.pdf",
            title="Routes",
            total_pages=3,
            total_chapters=1,
        ),
        "chapters": {chapter.id: chapter},
        "file_path": None,
        "cast_cache": {},
    }
    books_db[BOOK_ID] = entry
    yield entry


@pytest.fixture
def cached_markdown():
    path = deps.docling_service._cache_path(BOOK_ID, CHAPTER_ID)
    with open(path, "w", encoding="utf-8") as f:
        f.write(FULL_TEXT)
    yield path
    os.remove(path)


def _fake_synthesis(**kwargs):
    return {
        "success": True,
        "audio_url": "/api/audio/x.mp3",
        "filename": "x.mp3",
        "cached": False,
        "voice": kwargs["voice"],
        "speed": kwargs["speed"],
        "file_size_bytes": 1,
        "estimated_duration_seconds": 1.0,
        "chapter_id": kwargs["chapter_id"],
        "book_id": kwargs["book_id"],
    }


def test_store_only_book_resolves_through_synthesize(client, store_book, monkeypatch):
    mock = AsyncMock(side_effect=_fake_synthesis)
    monkeypatch.setattr(deps.tts_service, "synthesize_chapter", mock)

    # Exact id and the short-id form both resolve through deps.resolve_book_chapter.
    for cid in (CHAPTER_ID, "ch_1"):
        res = client.post(f"/api/books/{BOOK_ID}/chapters/{cid}/synthesize", json={"use_clean_script": False})
        assert res.status_code == 200, res.text
        assert res.json()["chapter_id"] == CHAPTER_ID
    assert mock.await_count == 2

    assert client.post(f"/api/books/{BOOK_ID}/chapters/nope/synthesize").json()["detail"] == "Chapter not found"
    assert client.post("/api/books/nope/chapters/ch_1/synthesize").json()["detail"] == "Book not found"


def test_source_text_prefers_cached_markdown_over_preview(store_book, cached_markdown):
    chapter = store_book["chapters"][CHAPTER_ID]
    text = deps.get_chapter_source_text(BOOK_ID, store_book, chapter)
    assert text == FULL_TEXT
    assert chapter.enhanced_layout_text == FULL_TEXT


def test_source_text_falls_back_to_preview(store_book):
    chapter = store_book["chapters"][CHAPTER_ID]
    assert deps.get_chapter_source_text(BOOK_ID, store_book, chapter) == PREVIEW


def test_summary_receives_full_text(client, store_book, cached_markdown, monkeypatch):
    seen = {}

    def spy(title, text):
        seen["text"] = text
        return {"quick_summary": "s", "key_takeaways": ["k"], "discussion_question": "q"}

    monkeypatch.setattr(deps.llm_service, "summarize_chapter", spy)
    res = client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary")
    assert res.status_code == 200, res.text
    assert seen["text"] == FULL_TEXT


def test_cors_rejects_foreign_origin(client):
    headers = {"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"}
    res = client.options("/api/settings/verify", headers=headers)
    assert "access-control-allow-origin" not in res.headers


def test_cors_allows_local_frontend(client):
    headers = {"Origin": "http://localhost:3000", "Access-Control-Request-Method": "POST"}
    res = client.options("/api/settings/verify", headers=headers)
    assert res.headers.get("access-control-allow-origin") == "http://localhost:3000"
