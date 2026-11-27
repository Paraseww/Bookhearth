"""routers/ai.py: malformed LLM output is normalised or turned into a 502, and caches stay coherent."""
import json

import pytest

from app import deps
from app.models import BookMetadata, Chapter
from app.services.llm_service import UniversalAIGateway

BOOK_ID = "ai_router_book"
CHAPTER_ID = f"{BOOK_ID}_ch_1"
TEXT = "Narration here. \"Hello,\" said Carol."


@pytest.fixture
def book(books_db):
    chapter = Chapter(
        id=CHAPTER_ID,
        index=1,
        title="Chapter One",
        start_page=1,
        end_page=1,
        word_count=6,
        estimated_listening_minutes=1.0,
        preview_text=TEXT,
        text=TEXT,
        enhanced_layout_text=TEXT,
    )
    entry = {
        "metadata": BookMetadata(book_id=BOOK_ID, filename="b.pdf", title="B", total_pages=1, total_chapters=1),
        "chapters": {chapter.id: chapter},
        "file_path": None,
        "cast_cache": {},
        "owner_id": "test-user",
    }
    books_db[BOOK_ID] = entry
    return entry


@pytest.fixture
def configured(monkeypatch):
    g = deps.llm_service
    monkeypatch.setattr(g, "active_provider_id", "openai")
    monkeypatch.setattr(g, "active_model", "gpt-6-luna")
    monkeypatch.setattr(g, "active_base_url", "https://api.openai.com/v1")
    monkeypatch.setattr(g, "api_keys", {"openai": "sk-live-0123456789abcdef"})
    return g


def _llm_returns(monkeypatch, raw):
    calls = []

    def _dispatch(self, **kwargs):
        calls.append(kwargs)
        return raw

    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", _dispatch)
    return calls


def test_malformed_cast_returns_normalised_payload(client, book, configured, monkeypatch):
    _llm_returns(monkeypatch, json.dumps({
        "characters": [{"name": "Carol", "gender": "FEMALE"}, {"gender": "male"}, 7],
        "segments": [
            {"speaker": None, "text": "Narration here."},
            {"speaker": "Carol", "gender": "female", "text": {"bad": True}},
            {"speaker": "Carol", "gender": "female", "text": "Hello,"},
        ],
    }))
    res = client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/cast-dialogue")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["characters"] == [{"name": "Carol", "gender": "female"}]
    assert body["segments"] == [
        {"speaker": "narrator", "gender": "neutral", "text": "Narration here."},
        {"speaker": "Carol", "gender": "female", "text": "Hello,"},
    ]


def test_malformed_summary_returns_200(client, book, configured, monkeypatch):
    _llm_returns(monkeypatch, json.dumps({"quick_summary": "S", "key_takeaways": [1, None, "two"], "discussion_question": None}))
    res = client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary")
    assert res.status_code == 200, res.text
    assert res.json()["key_takeaways"] == ["1", "two"]
    assert res.json()["discussion_question"] == ""


def test_invalid_result_shape_is_502(client, book, monkeypatch):
    monkeypatch.setattr(deps.llm_service, "summarize_chapter", lambda *a: {"quick_summary": None, "key_takeaways": "x"})
    res = client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary")
    assert res.status_code == 502
    assert res.json()["detail"] == "Model returned malformed output"


def test_clean_script_invalidates_cast_cache(client, book, configured, monkeypatch):
    book["cast_cache"][CHAPTER_ID] = {"characters": [], "segments": [], "stale": True}
    _llm_returns(monkeypatch, "A freshly cleaned narration script for this chapter.")
    res = client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/clean-script")
    assert res.status_code == 200, res.text
    assert CHAPTER_ID not in book["cast_cache"]
    assert book["chapters"][CHAPTER_ID].clean_script.startswith("A freshly cleaned")


def test_refine_metadata_coerces_types(client, book, configured, monkeypatch):
    saves = []
    monkeypatch.setattr(deps.store, "save", lambda: saves.append(1))
    _llm_returns(monkeypatch, json.dumps({"title": "Real Title", "author": ["A", "B"], "genre": 3}))
    res = client.post(f"/api/books/{BOOK_ID}/refine-metadata")
    assert res.status_code == 200, res.text
    assert res.json()["author"] == "A, B"
    assert book["metadata"].title == "Real Title"
    assert book["metadata"].genre == "3"
    assert saves == [1]
