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


# ---- Saved 2-minute summaries (2026-12-06) ----

def _summary(n_words=10):
    return {"quick_summary": " ".join(["word"] * n_words) + ".", "key_takeaways": ["One.", "Two.", "Three.", "Four."],
            "discussion_question": "Why?", "ai_enhanced": True, "error": None}


def test_no_saved_summary_is_404(client, book):
    res = client.get(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary")
    assert res.status_code == 404


def test_summary_is_made_once_then_saved(client, book, monkeypatch):
    calls = []
    monkeypatch.setattr(deps.llm_service, "summarize_chapter", lambda *a: calls.append(a) or _summary(300))
    first = client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary")
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["key_takeaways"] == ["One.", "Two.", "Three."]
    again = client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary")
    assert again.json()["quick_summary"] == body["quick_summary"]
    assert len(calls) == 1
    shown = client.get(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary")
    assert shown.status_code == 200 and shown.json()["key_takeaways"] == ["One.", "Two.", "Three."]


def test_a_failed_summary_is_not_saved(client, book, monkeypatch):
    monkeypatch.setattr(deps.llm_service, "summarize_chapter", lambda *a: {
        "quick_summary": "", "key_takeaways": [], "discussion_question": "", "ai_enhanced": False, "error": "limit"})
    res = client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary")
    assert res.json()["error"] == "limit"
    assert client.get(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary").status_code == 404


def test_listen_to_the_saved_summary(client, book, monkeypatch):
    seen = {}

    async def fake_tts(**kw):
        seen.update(kw)
        return {"success": True, "cached": False, "filename": "f.mp3", "audio_url": "/api/audio/f.mp3",
                "words_url": None, "voice": kw["voice"], "speed": 1.0, "file_size_bytes": 1,
                "estimated_duration_seconds": 1.0, "chapter_id": kw["chapter_id"], "book_id": kw["book_id"]}

    monkeypatch.setattr(deps.tts_service, "synthesize_chapter", fake_tts)
    url = f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary/synthesize"
    assert client.post(url, json={}).status_code == 404
    monkeypatch.setattr(deps.llm_service, "summarize_chapter", lambda *a: _summary(5))
    client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary")
    res = client.post(url, json={})
    assert res.status_code == 200, res.text
    assert seen["chapter_id"] == f"{CHAPTER_ID}_summary"
    assert seen["text"] == "word word word word word.\n\nKey points.\n\nOne.\n\nTwo.\n\nThree."
    assert res.json()["audio_url"] == "/api/audio/f.mp3"


def test_a_summary_far_too_long_is_rewritten_shorter_once(client, book, monkeypatch):
    asked = []
    monkeypatch.setattr(deps.llm_service, "summarize_chapter", lambda *a: _summary(600))
    monkeypatch.setattr(deps.llm_service, "shorten_summary",
                        lambda title, text, words: asked.append((title, len(text.split()), words)) or "Short and whole. The end.")
    res = client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary")
    assert res.json()["quick_summary"] == "Short and whole. The end."
    assert asked == [("Chapter One", 600, 250)]
    assert client.get(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary").json()["quick_summary"] == "Short and whole. The end."


def test_if_shortening_fails_the_long_summary_is_kept_whole(client, book, monkeypatch):
    monkeypatch.setattr(deps.llm_service, "summarize_chapter", lambda *a: _summary(600))
    monkeypatch.setattr(deps.llm_service, "shorten_summary", lambda *a: None)
    res = client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary")
    assert len(res.json()["quick_summary"].split()) == 600


def test_a_summary_near_the_target_is_not_sent_back(client, book, monkeypatch):
    monkeypatch.setattr(deps.llm_service, "summarize_chapter", lambda *a: _summary(320))
    monkeypatch.setattr(deps.llm_service, "shorten_summary", lambda *a: (_ for _ in ()).throw(AssertionError("called")))
    assert client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary").status_code == 200


def test_summary_claude_call_is_labelled_for_the_chapter(client, book, monkeypatch):
    from app.services.usage_ledger import current_label

    seen = []
    monkeypatch.setattr(deps.llm_service, "summarize_chapter", lambda *a: seen.append(current_label()) or _summary(300))
    client.post(f"/api/books/{BOOK_ID}/chapters/{CHAPTER_ID}/summary")
    assert seen == [{"book_id": BOOK_ID, "chapter_id": CHAPTER_ID, "task": "summary"}]
