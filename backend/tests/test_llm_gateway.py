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
    # The subscription sign-in comes first; the API-key providers follow.
    assert provider_ids == ["claude_code", "gemini", "anthropic", "openai", "groq", "deepseek"]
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
    assert "not configured" in gateway.clean_audio_script("Sample", "Chapter 1")["error"]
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


def test_script_doctor_runs_every_chunk_in_order(configured, monkeypatch):
    text = _long_text(6, 5000)
    fake = _install(monkeypatch, lambda prompt, _: "CLEAN " + prompt.split("RAW TEXT:\n", 1)[1].split()[0] + " " + "x" * 30)
    res = configured.clean_audio_script(text, "Ch")
    assert len(fake.calls) == 6
    assert [line.split()[1] for line in res["clean_script"].split("\n\n")] == [f"P{i}" for i in range(6)]
    assert res["ai_enhanced"] is True


# ---------------------------------------------------------------- casting


def test_cast_long_chapter_is_chunked_and_merged(configured, monkeypatch):
    text = _long_text(4, 9000)  # ~36k chars -> 4 chunks of <=10k
    assert len(text) > 30000

    def responder(prompt, json_mode):
        tag = prompt.split("TEXT:\n", 1)[1].split()[0]
        return json.dumps({
            "characters": [{"name": "Alice", "gender": "female"}, {"name": "ALICE", "gender": "male"}, {"name": tag, "gender": "male"}],
            "segments": [{"speaker": tag, "gender": "male", "text": f"line from {tag}"}],
        })

    fake = _install(monkeypatch, responder)
    res = configured.cast_dialogue_segments(text)
    assert len(fake.calls) == 4
    # Nothing past 12k chars is dropped any more
    assert all(len(c["user_prompt"]) < 11000 for c in fake.calls)
    assert [s["text"] for s in res["segments"]] == [f"line from P{i}" for i in range(4)]
    names = [c["name"] for c in res["characters"]]
    assert names == ["Alice", "P0", "P1", "P2", "P3"]
    assert res["characters"][0]["gender"] == "female"  # first gender wins
    assert res["ai_enhanced"] is True
    assert res["error"] is None


def test_cast_failed_chunk_falls_back_to_narrator(configured, monkeypatch):
    text = _long_text(3, 9000)

    def responder(prompt, json_mode):
        tag = prompt.split("TEXT:\n", 1)[1].split()[0]
        if tag == "P1":
            raise RuntimeError("boom")
        return json.dumps({"characters": [], "segments": [{"speaker": "Bob", "gender": "male", "text": tag}]})

    _install(monkeypatch, responder)
    res = configured.cast_dialogue_segments(text)
    assert [s["speaker"] for s in res["segments"]] == ["Bob", "narrator", "Bob"]
    assert res["segments"][1]["text"].startswith("P1 ")
    assert res["ai_enhanced"] is False
    assert res["error"] == "boom"


def test_cast_malformed_json_is_normalised(configured, monkeypatch):
    payload = {
        "characters": ["Carol", {"name": 5, "gender": "MALE"}, {"gender": "female"}, None],
        "segments": [
            {"speaker": None, "gender": "robot", "text": "Narration."},
            {"speaker": "Carol", "gender": "female", "text": ["not", "a", "string"]},
            {"speaker": "Carol", "text": ""},
            "junk",
            {"speaker": "Carol", "gender": "Female", "text": "Hello."},
        ],
    }
    _install(monkeypatch, lambda *_: "```json\n" + json.dumps(payload) + "\n```")
    res = configured.cast_dialogue_segments("Narration. \"Hello.\"")
    assert res["characters"] == [{"name": "Carol", "gender": "neutral"}, {"name": "5", "gender": "male"}]
    assert res["segments"][0] == {"speaker": "narrator", "gender": "neutral", "text": "Narration."}
    assert res["segments"][-1] == {"speaker": "Carol", "gender": "female", "text": "Hello."}
    assert all(isinstance(s["text"], str) and s["text"] for s in res["segments"])


def test_cast_unparseable_output_falls_back(configured, monkeypatch):
    _install(monkeypatch, lambda *_: "I cannot do that")
    res = configured.cast_dialogue_segments("Some text.")
    assert res["segments"] == [{"speaker": "narrator", "gender": "neutral", "text": "Some text."}]
    assert res["ai_enhanced"] is False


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


def test_long_summary_map_reduce(configured, monkeypatch):
    text = _long_text(4, 14000)  # ~56k chars -> 4 map chunks
    assert len(text) > 20000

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
