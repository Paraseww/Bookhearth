import pytest

from app.services.llm_service import UniversalAIGateway

GEMINI_KEY = "AIzaSyExampleKey1234567890abcd"


@pytest.fixture
def gateway():
    return UniversalAIGateway()


def _info(status, pid):
    return next(p for p in status["providers"] if p["id"] == pid)


def test_account_without_key_is_rejected_and_not_configured(gateway):
    with pytest.raises(ValueError):
        gateway.connect_account("gemini", account_name="user@example.com")
    gemini = _info(gateway.get_status(), "gemini")
    assert gemini["configured"] is False
    assert gemini["status"] == "sign_in_required"
    assert gemini["connected_account"] is None


def test_account_label_from_env_does_not_authenticate(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_ACCOUNT", "user@example.com")
    gw = UniversalAIGateway()
    assert gw.is_configured() is False
    gemini = _info(gw.get_status(), "gemini")
    assert gemini["configured"] is False
    assert gemini["connected_account"] is None

    res = gw.verify_connection("gemini")
    assert res["success"] is False


def test_account_with_key_is_configured_and_labelled(gateway):
    status = gateway.connect_account("gemini", account_name="user@example.com", auth_token=GEMINI_KEY)
    gemini = _info(status, "gemini")
    assert gemini["status"] == "connected"
    assert gemini["configured"] is True
    assert gemini["connected_account"] == "user@example.com"

    # Disconnect drops only the label; the key still works.
    gemini_after = _info(gateway.disconnect_account("gemini"), "gemini")
    assert gemini_after["connected_account"] is None
    assert gemini_after["configured"] is True


def test_api_key_path(gateway):
    gateway.set_api_key(GEMINI_KEY, "gemini")
    gemini = _info(gateway.get_status(), "gemini")
    assert gemini["status"] == "connected"
    assert gemini["auth_method"] == "api_key"
    assert gemini["configured"] is True
