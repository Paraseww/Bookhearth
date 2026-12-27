import json
import threading

import pytest

from app.services import llm_service
from app.services.llm_service import (
    UniversalAIGateway,
    _normalize_cast,
    _normalize_metadata,
    _normalize_summary,
)

OPENAI_KEY = "sk-live-0123456789abcdef"

# Captured at import, before conftest's autouse no_network fixture replaces it.
_REAL_DISPATCH = UniversalAIGateway.__dict__["_dispatch_completion"]


@pytest.fixture
def gateway():
    return UniversalAIGateway()


@pytest.fixture
def configured(gateway):
    gateway.active_provider_id = "openai"
    gateway.active_model = "gpt-6-luna"
    gateway.active_base_url = "https://api.openai.com/v1"
    gateway.api_keys["openai"] = OPENAI_KEY
    return gateway


class FakeLLM:
    """Records prompts and answers via a responder(user_prompt, json_mode) callable."""

    def __init__(self, responder):
        self.responder = responder
        self.calls = []
        self._lock = threading.Lock()

    def __call__(self, gw_self, **kwargs):
        with self._lock:
            self.calls.append(kwargs)
        return self.responder(kwargs["user_prompt"], kwargs.get("json_mode", False))


def _install(monkeypatch, responder):
    fake = FakeLLM(responder)

    def _dispatch(self, **kwargs):
        return fake(self, **kwargs)

    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", _dispatch)
    return fake


def _long_text(paragraphs, size):
    return "\n\n".join(f"P{i} " + ("word " * (size // 5)) for i in range(paragraphs))


# ---------------------------------------------------------------- directory


def test_popular_cloud_providers_directory(gateway):
    status = gateway.get_status()
    provider_ids = [p["id"] for p in status["providers"]]
    # The subscription sign-ins come first; the API-key providers follow.
    assert provider_ids == ["claude_code", "chatgpt", "grok", "google", "gemini", "anthropic", "openai", "groq", "deepseek"]
    assert "local" not in provider_ids


def test_model_switching_and_configuration(gateway):
    gateway.update_model_config(provider="groq", model="llama-3.3-70b-versatile", api_key="gsk_live_0123456789abcdef")
    assert gateway.active_provider_id == "groq"
    assert gateway.active_model == "llama-3.3-70b-versatile"
    assert "api.groq.com" in gateway.active_base_url

    gateway.update_model_config(provider="anthropic", model="claude-sonnet-5-5")
    assert gateway.active_provider_id == "anthropic"
    assert gateway.active_model == "claude-sonnet-5-5"

    gateway.update_model_config(provider="gemini")
    assert gateway.active_provider_id == "gemini"
    assert gateway.active_model == "gemini-3.8-flash"


def test_unknown_provider_raises(gateway):
    with pytest.raises(ValueError, match="Unsupported provider"):
        gateway.update_model_config(provider="nope")
    with pytest.raises(ValueError):
        gateway.verify_connection(provider="nope")
    with pytest.raises(ValueError):
        gateway.set_api_key(OPENAI_KEY, "nope")


def test_connection_verification_missing_key(gateway):
    res = gateway.verify_connection(provider="openai", api_key="")
    assert res["success"] is False
    assert "missing" in res["message"].lower()


def test_unconfigured_provider_error_handling(gateway):
    gateway.api_keys["openai"] = ""
    gateway.set_provider("openai")
    assert "not configured" in gateway.summarize_chapter("Chapter 1", "Sample")["error"]
    meta = gateway.refine_book_metadata("Sample cover text", default_title="My Book")
    assert meta["ai_enhanced"] is False
    assert "not configured" in meta["error"]


def test_dead_code_removed():
    assert not hasattr(UniversalAIGateway, "extract_table_of_contents")
    assert not hasattr(llm_service, "LLMService")


# ---------------------------------------------------------------- chunking


def test_smart_chunking_large_text(gateway):
    full_text = _long_text(12, 2600)
    chunks = gateway._chunk_text(full_text, max_chunk_chars=4000)
    assert len(chunks) > 2
    assert all(len(c) <= 4000 for c in chunks)


def test_single_huge_paragraph_is_split(gateway):
    text = "A sentence that goes on. " * 2000  # one paragraph, ~50k chars
    chunks = gateway._chunk_text(text, max_chunk_chars=10000)
    assert len(chunks) >= 5
    assert all(len(c) <= 10000 for c in chunks)
    assert "".join("".join(chunks).split()) == "".join(text.split())


def test_normalize_cast_without_segments_uses_fallback():
    chars, segs = _normalize_cast({"characters": "nope", "segments": {"a": 1}}, fallback_text="T")
    assert chars == []
    assert segs == [{"speaker": "narrator", "gender": "neutral", "text": "T"}]


# ---------------------------------------------------------------- summary


def test_short_summary_single_call(configured, monkeypatch):
    fake = _install(monkeypatch, lambda *_: json.dumps({"quick_summary": "S", "key_takeaways": ["a"], "discussion_question": "Q"}))
    res = configured.summarize_chapter("Ch", "short text")
    assert len(fake.calls) == 1
    assert res["quick_summary"] == "S"
    assert res["ai_enhanced"] is True


def test_a_long_chapter_is_read_whole_in_one_call(configured, monkeypatch):
    text = _long_text(15, 13000)  # ~195k chars, longer than any real chapter seen (147k)
    fake = _install(monkeypatch, lambda *_: json.dumps({"quick_summary": "S", "key_takeaways": ["a"], "discussion_question": "Q"}))
    assert configured.summarize_chapter("Ch", text)["quick_summary"] == "S"
    assert len(fake.calls) == 1
    assert all(f"P{i}" in fake.calls[0]["user_prompt"] for i in range(15))


def test_huge_chapter_summary_map_reduce(configured, monkeypatch):
    text = _long_text(4, 70000)  # ~280k chars -> 4 map chunks
    assert len(text) > llm_service.SUMMARY_SINGLE_PASS_CHARS

    def responder(prompt, json_mode):
        if not json_mode:
            return "NOTES " + prompt.split("TEXT:\n", 1)[1].split()[0]
        assert "NOTES P0" in prompt and "NOTES P3" in prompt
        assert "word word" not in prompt  # reduce sees notes, not raw text
        return json.dumps({"quick_summary": "Whole", "key_takeaways": "one string", "discussion_question": 42})

    fake = _install(monkeypatch, responder)
    res = configured.summarize_chapter("Ch", text)
    assert len(fake.calls) == 5
    assert sum(1 for c in fake.calls if not c["json_mode"]) == 4
    assert res["quick_summary"] == "Whole"
    assert res["key_takeaways"] == ["one string"]
    assert res["discussion_question"] == "42"


def test_normalize_summary():
    assert _normalize_summary({"quick_summary": ""}) is None
    assert _normalize_summary(["x"]) is None
    out = _normalize_summary({"quick_summary": "s", "key_takeaways": ["a", 3, None, {"x": 1}, " "]})
    assert out == {"quick_summary": "s", "key_takeaways": ["a", "3"], "discussion_question": ""}


# ---------------------------------------------------------------- metadata


def test_normalize_metadata_string_fields_only():
    out = _normalize_metadata(
        {"title": "", "author": ["A", "B"], "genre": None, "subtitle": {"x": 1}, "one_sentence_description": 7},
        "Default", "Unknown",
    )
    assert out == {
        "title": "Default",
        "subtitle": "",
        "author": "A, B",
        "genre": "General",
        "one_sentence_description": "7",
    }
    assert _normalize_metadata({"no_title": 1}, "D", "U") is None


def test_refine_metadata_normalises(configured, monkeypatch):
    _install(monkeypatch, lambda *_: json.dumps({"title": "Real", "author": ["X"], "subtitle": None}))
    res = configured.refine_book_metadata("cover", default_title="D")
    assert res["title"] == "Real"
    assert res["author"] == "X"
    assert res["subtitle"] == ""
    assert res["ai_enhanced"] is True


# ---------------------------------------------------------------- dispatch


def test_anthropic_dispatch_sends_no_temperature(monkeypatch):
    sent = {}

    class _Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"content": [{"type": "text", "text": " hi "}]}

    def _post(url, headers=None, json=None):
        sent.update(url=url, headers=headers, body=json)
        return _Resp()

    monkeypatch.setattr(llm_service._HTTP_CLIENT, "post", _post)
    # Bypass conftest's block to exercise the real dispatcher (HTTP client is faked above).
    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", _REAL_DISPATCH)
    out = UniversalAIGateway()._dispatch_completion(
        provider_id="anthropic", model="claude-opus-5-5", api_key="k" * 20,
        base_url="https://api.anthropic.com/v1/", system_prompt="s", user_prompt="u",
    )
    assert out == "hi"
    assert sent["url"] == "https://api.anthropic.com/v1/messages"
    assert "temperature" not in sent["body"]
    assert sent["headers"]["anthropic-version"] == "2023-06-01"


def test_summary_prompt_asks_for_about_250_words(configured, monkeypatch):
    fake = _install(monkeypatch, lambda *_: json.dumps({"quick_summary": "S", "key_takeaways": [], "discussion_question": ""}))
    configured.summarize_chapter("Ch", "short text")
    assert "about 250 words" in fake.calls[0]["user_prompt"]


def test_shorten_summary_keeps_the_ending_and_returns_plain_text(configured, monkeypatch):
    fake = _install(monkeypatch, lambda *_: "  A shorter whole summary.  ")
    assert configured.shorten_summary("Ch", "long " * 600, 250) == "A shorter whole summary."
    prompt = fake.calls[0]["user_prompt"]
    assert "about 250 words" in prompt and "ending" in prompt
    assert fake.calls[0].get("json_mode") is False


def test_shorten_summary_failure_gives_none(configured, monkeypatch):
    def boom(*_):
        raise RuntimeError("limit")
    _install(monkeypatch, boom)
    assert configured.shorten_summary("Ch", "long text", 250) is None
    _install(monkeypatch, lambda *_: "   ")
    assert configured.shorten_summary("Ch", "long text", 250) is None
