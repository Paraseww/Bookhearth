"""Sanity checks that the conftest isolation is actually in force."""
import os
import socket

import httpx
import pytest

from app.services.llm_service import UniversalAIGateway


def test_dotenv_loading_disabled_and_keys_scrubbed():
    assert os.environ.get("ECHO_LOAD_DOTENV") == "0"
    for var in ("GEMINI_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GROQ_API_KEY", "DEEPSEEK_API_KEY"):
        assert var not in os.environ


def test_llm_dispatch_blocked():
    gw = UniversalAIGateway()
    res = gw.verify_connection("openai", api_key="sk-example-0123456789abcdef")
    assert res["success"] is False
    assert "network disabled" in res["message"]


def test_httpx_and_sockets_blocked():
    with pytest.raises(RuntimeError, match="network disabled"):
        httpx.get("https://example.com")
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="network disabled"):
            s.connect(("93.184.216.34", 443))
    finally:
        s.close()


def test_real_voices_blocked(tmp_path):
    from app.services.tts_service import TTSService

    with pytest.raises(RuntimeError, match="real voices disabled"):
        _ = TTSService(audio_dir=str(tmp_path)).speaker
