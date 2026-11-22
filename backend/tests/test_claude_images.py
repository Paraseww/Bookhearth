"""Page images travel to Claude Code as stream-json (fake program, no real AI)."""
import base64
import json
import os
import sys

import pytest

from app.services.claude_code import ClaudeCodeEngine
from app.services.llm_service import UniversalAIGateway

FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_claude.py")
REAL_DISPATCH = UniversalAIGateway._dispatch_completion


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_STATE", str(tmp_path / "signed-in"))
    (tmp_path / "signed-in").touch()
    monkeypatch.setenv("FAKE_CLAUDE_STDIN", str(tmp_path / "stdin.txt"))
    return ClaudeCodeEngine(command=[sys.executable, FAKE], workdir=str(tmp_path / "run"), account="system")


def test_images_sent_as_stream_json(engine, tmp_path):
    out = engine.complete("sys", "what text?", images=[b"one", b"two"])
    assert out == "images=2"
    line = (tmp_path / "stdin.txt").read_text()
    assert line.count("\n") == 1
    event = json.loads(line)
    assert event["type"] == "user" and event["message"]["role"] == "user"
    blocks = event["message"]["content"]
    assert [b["type"] for b in blocks] == ["image", "image", "text"]
    src = blocks[0]["source"]
    assert src["type"] == "base64" and src["media_type"] == "image/jpeg"
    assert base64.b64decode(src["data"]) == b"one"
    assert "what text?" in blocks[2]["text"]
    assert engine.last_usage["input_tokens"] == 10
    assert engine.last_usage["total_cost_usd"] == 0.01 and engine.last_usage["duration_ms"] == 5


def test_images_flag_present(engine, monkeypatch):
    seen = {}
    real = engine._run

    def spy(args, **kw):
        seen["args"] = args
        return real(args, **kw)

    monkeypatch.setattr(engine, "_run", spy)
    engine.complete("sys", "u", images=[b"x"])
    assert seen["args"][seen["args"].index("--input-format") + 1] == "stream-json"
    assert seen["args"][seen["args"].index("--output-format") + 1] == "stream-json"


def test_no_images_keeps_plain_stdin(engine, tmp_path, monkeypatch):
    seen = {}
    real = engine._run

    def spy(args, **kw):
        seen["args"] = args
        return real(args, **kw)

    monkeypatch.setattr(engine, "_run", spy)
    out = engine.complete("sys", "hello")
    assert "--input-format" not in seen["args"]
    assert "hello" in json.loads(out)["prompt"]
    assert (tmp_path / "stdin.txt").read_text().startswith("sys\n\nhello")
    assert engine.last_usage["output_tokens"] == 3


def test_errors_mapped_on_image_path(engine):
    from app.services.claude_code import ClaudeCodeError
    with pytest.raises(ClaudeCodeError, match="usage limit"):
        engine.complete("sys", "FAIL-LIMIT", images=[b"x"])


def test_key_based_provider_rejects_images():
    gw = UniversalAIGateway()
    with pytest.raises(ValueError, match="Page images need Claude."):
        REAL_DISPATCH(gw, provider_id="openai", model="m", api_key="k", base_url="",
                      system_prompt="s", user_prompt="u", images=[b"x"])


def test_last_usage_is_per_thread(engine):
    import threading
    seen = {}

    def run(n):
        engine.complete("sys", f"USAGE-{n}", images=[b"x"])
        seen[n] = engine.last_usage["input_tokens"]

    threads = [threading.Thread(target=run, args=(n,)) for n in (111, 222)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert seen == {111: 111, 222: 222}
    assert engine.last_usage is None  # this thread made no call


def test_last_usage_reset_when_no_result(engine):
    from app.services.claude_code import ClaudeCodeError
    engine.complete("sys", "ok")
    assert engine.last_usage is not None
    with pytest.raises(ClaudeCodeError):
        engine.complete("sys", "NO-RESULT", images=[b"x"])
    assert engine.last_usage is None


def test_error_detail_falls_back_to_stderr_then_last_line(engine):
    from app.services.claude_code import ClaudeCodeError
    with pytest.raises(ClaudeCodeError, match="boom from stderr"):
        engine.complete("sys", "NO-RESULT STDERR", images=[b"x"])
    with pytest.raises(ClaudeCodeError, match=r"returned an error: .*init"):
        engine.complete("sys", "NO-RESULT", images=[b"x"])


def test_content_filter_block_has_its_own_error(engine):
    from app.services.claude_code import ContentFilterBlocked

    with pytest.raises(ContentFilterBlocked, match="content filter"):
        engine.complete("sys", "FILTER-BLOCK please")
