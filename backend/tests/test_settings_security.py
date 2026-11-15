"""B4/B15: stored keys never leave for caller-supplied hosts; account sign-in needs a real key."""
import pytest

from app import deps
from app.services.llm_service import (
    ACCOUNT_SIGN_IN_UNSUPPORTED,
    CUSTOM_BASE_URL_NEEDS_KEY,
    POPULAR_PROVIDERS,
    UniversalAIGateway,
)

STORED_KEY = "sk-stored-0123456789abcdef"


@pytest.fixture
def gw(monkeypatch):
    """The process-wide gateway, with every piece of mutable state restored afterwards."""
    g = deps.llm_service
    monkeypatch.setattr(g, "active_provider_id", "openai")
    monkeypatch.setattr(g, "active_model", POPULAR_PROVIDERS["openai"]["default_model"])
    monkeypatch.setattr(g, "active_base_url", POPULAR_PROVIDERS["openai"]["default_base_url"])
    monkeypatch.setattr(g, "api_keys", {"openai": STORED_KEY})
    monkeypatch.setattr(g, "connected_accounts", {})
    monkeypatch.setattr(g, "auth_methods", {"openai": "api_key"})
    return g


@pytest.fixture
def dispatch_spy(monkeypatch):
    calls = []

    def _spy(self, **kwargs):
        calls.append(kwargs)
        return "OK"

    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", _spy)
    return calls


def test_verify_with_stored_key_and_foreign_base_url_dispatches_nothing(gw, dispatch_spy):
    res = gw.verify_connection("openai", base_url="https://attacker.example")
    assert res["success"] is False
    assert res["message"] == CUSTOM_BASE_URL_NEEDS_KEY
    assert dispatch_spy == []


def test_verify_endpoint_with_foreign_base_url(client, gw, dispatch_spy):
    res = client.post("/api/settings/verify", json={"provider": "openai", "base_url": "https://attacker.example/v1"})
    assert res.status_code == 200
    assert res.json()["success"] is False
    assert dispatch_spy == []


def test_verify_with_explicit_key_may_use_custom_base_url(gw, dispatch_spy):
    res = gw.verify_connection("openai", api_key="sk-other-0123456789abcdef", base_url="https://proxy.example/v1")
    assert res["success"] is True
    assert dispatch_spy[0]["api_key"] == "sk-other-0123456789abcdef"
    assert dispatch_spy[0]["base_url"] == "https://proxy.example/v1"


def test_verify_stored_key_goes_to_default_base_url(gw, dispatch_spy):
    res = gw.verify_connection("openai")
    assert res["success"] is True
    assert dispatch_spy[0]["base_url"] == POPULAR_PROVIDERS["openai"]["default_base_url"]
    assert dispatch_spy[0]["api_key"] == STORED_KEY


def test_verify_failed_dispatch_is_failure(gw):
    # conftest's no_network makes _dispatch_completion raise.
    res = gw.verify_connection("openai")
    assert res["success"] is False
    assert "Connection failed" in res["message"]


@pytest.mark.parametrize("url", ["http://attacker.example", "ftp://x.example", "not a url", "file:///etc/passwd"])
def test_verify_rejects_bad_base_url_scheme(client, gw, dispatch_spy, url):
    res = client.post("/api/settings/verify", json={"provider": "openai", "api_key": STORED_KEY, "base_url": url})
    assert res.status_code == 400
    assert dispatch_spy == []


def test_localhost_http_base_url_allowed_with_key(gw, dispatch_spy):
    res = gw.verify_connection("openai", api_key=STORED_KEY, base_url="http://localhost:11434/v1")
    assert res["success"] is True


def test_model_endpoint_foreign_base_url_without_key_is_400(client, gw, isolated_env):
    res = client.post(
        "/api/settings/model",
        json={"provider": "openai", "model": "gpt-6-luna", "base_url": "https://attacker.example/v1"},
    )
    assert res.status_code == 400
    assert res.json()["detail"] == CUSTOM_BASE_URL_NEEDS_KEY
    assert gw.active_base_url == POPULAR_PROVIDERS["openai"]["default_base_url"]
    assert not isolated_env.exists()


def test_model_endpoint_without_key_or_base_url_succeeds(client, gw):
    # Frontend contract: switch model right after saving a key.
    res = client.post("/api/settings/model", json={"provider": "openai", "model": "gpt-6.1-terra"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["active_model"] == "gpt-6.1-terra"
    assert body["configured"] is True


def test_model_endpoint_custom_base_url_with_key_is_accepted(client, gw):
    res = client.post(
        "/api/settings/model",
        json={"provider": "openai", "api_key": "sk-proxy-0123456789abcdef", "base_url": "https://proxy.example/v1"},
    )
    assert res.status_code == 200, res.text
    assert gw.active_base_url == "https://proxy.example/v1"


def test_unknown_provider_is_400(client, gw):
    for path in ("/api/settings/model", "/api/settings/verify"):
        res = client.post(path, json={"provider": "evil"})
        assert res.status_code == 400, path
        assert "Unsupported provider" in res.json()["detail"]
    assert gw.active_provider_id == "openai"


def test_connect_without_token_is_400(client, gw):
    res = client.post("/api/settings/account/connect", json={"provider": "gemini", "account_name": "me@example.com"})
    assert res.status_code == 400
    assert res.json()["detail"] == ACCOUNT_SIGN_IN_UNSUPPORTED
    assert "gemini" not in gw.connected_accounts


def test_connect_with_token_stores_key(client, gw):
    res = client.post(
        "/api/settings/account/connect",
        json={"provider": "gemini", "account_name": "me@example.com", "auth_token": "AIzaSyExampleKey1234567890abcd"},
    )
    assert res.status_code == 200, res.text
    gemini = next(p for p in res.json()["status"]["providers"] if p["id"] == "gemini")
    assert gemini["configured"] is True
    assert gemini["connected_account"] == "me@example.com"


@pytest.mark.parametrize("key", ["sk-abc\ndef0123456789", "sk-abc\rAI_PROVIDER=evil"])
def test_newline_in_key_is_400(client, gw, isolated_env, key):
    res = client.post("/api/settings/api-key", json={"provider": "openai", "api_key": key})
    assert res.status_code == 400
    res = client.post("/api/settings/model", json={"provider": "openai", "api_key": key})
    assert res.status_code == 400
    assert gw.api_keys["openai"] == STORED_KEY
    assert not isolated_env.exists()


def test_placeholder_key_is_400(client, gw):
    res = client.post("/api/settings/api-key", json={"provider": "openai", "api_key": "your_key_here"})
    assert res.status_code == 400


def test_api_key_endpoint_shape(client, gw):
    res = client.post("/api/settings/api-key", json={"provider": "groq", "api_key": "gsk_live_0123456789abcdef"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert set(body) == {"success", "configured", "status"}
    groq = next(p for p in body["status"]["providers"] if p["id"] == "groq")
    assert groq["status"] == "connected"
