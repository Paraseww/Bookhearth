"""The "Choose your AI" screen's routes: ChatGPT's sign-in, the choice, and each AI's own use."""
import os
import sys
import time

import pytest

from app import deps
from app.services.llm_service import CHATGPT, CLAUDE_CODE
from app.user_ai import UserAI

HERE = os.path.dirname(os.path.abspath(__file__))
CHATGPT_URL, CLAUDE_URL = "/api/settings/chatgpt", "/api/settings/claude"
YES = {"confirm": True}


@pytest.fixture
def reader(tmp_path, monkeypatch, user_client):
    monkeypatch.setenv("FAKE_CLAUDE_STATE", str(tmp_path / "system-signed-in"))
    ua = UserAI(str(tmp_path / "claude_accounts"), deps.accounts, command=[sys.executable, os.path.join(HERE, "fake_claude.py")],
                codex_command=[sys.executable, os.path.join(HERE, "fake_codex.py")], ledger=deps.user_ai.ledger)
    monkeypatch.setattr(deps, "user_ai", ua)
    client = user_client(f"{tmp_path.name}@example.com")
    user = deps.accounts.upsert_google_user(f"sub-{tmp_path.name}@example.com", f"{tmp_path.name}@example.com", "r", "", True)

    class Reader:
        pass

    r = Reader()
    r.client, r.user, r.gateway = client, user, ua.gateway_for(user.id)
    r.chatgpt = tmp_path / "chatgpt_accounts" / user.id
    r.claude = tmp_path / "claude_accounts" / user.id

    def finish(url):
        for _ in range(200):
            state = client.get(url).json()
            if state["phase"] not in ("starting", "waiting"):
                return state
            time.sleep(0.02)
        raise AssertionError("the sign-in never ended")

    r.finish = finish
    yield r
    ua.close()


def test_chatgpt_status_when_signed_out(reader):
    assert reader.client.get(CHATGPT_URL).json() == {"installed": True, "signed_in": False, "active": False, "refused": False}


def test_a_finished_chatgpt_sign_in_becomes_the_ai_in_use(reader):
    state = reader.client.post(f"{CHATGPT_URL}/login", json=YES).json()
    assert state["phase"] == "waiting" and state["user_code"] is None
    assert state["authorization_url"].startswith("https://auth.openai.com/")
    (reader.chatgpt / "approve").write_text("")
    assert reader.finish(f"{CHATGPT_URL}/login")["phase"] == "succeeded"
    assert reader.client.get(CHATGPT_URL).json() == {"installed": True, "signed_in": True, "active": True, "refused": False}
    status = reader.client.get("/api/llm/status").json()
    assert status["active_provider"] == CHATGPT and status["configured"]


def test_the_code_way_shows_a_code(reader):
    state = reader.client.post(f"{CHATGPT_URL}/login", json={"confirm": True, "device": True}).json()
    assert state["user_code"] == "ABCD-EFGHJ" and state["expires_at"]
    assert reader.client.post(f"{CHATGPT_URL}/login/cancel", json=YES).json()["phase"] == "cancelled"


def test_choosing_chatgpt_needs_a_sign_in(reader):
    r = reader.client.post(f"{CHATGPT_URL}/use", json=YES)
    assert r.status_code == 409 and "not signed in" in r.json()["detail"]


def test_an_old_finished_sign_in_never_undoes_a_later_choice(reader):
    reader.client.post(f"{CHATGPT_URL}/login", json=YES)
    (reader.chatgpt / "approve").write_text("")
    reader.finish(f"{CHATGPT_URL}/login")
    (reader.claude / "signed-in").write_text("")
    assert reader.client.post(f"{CLAUDE_URL}/use", json={"account": "app"}).json()["active"]
    reader.client.get(f"{CHATGPT_URL}/login")  # the window opens again and asks how the sign-in went
    assert reader.gateway.active_provider_id == CLAUDE_CODE


def test_claudes_old_sign_in_never_undoes_chatgpt(reader, monkeypatch):
    done = {"phase": "succeeded", "flow_id": "f1", "authorization_url": None, "expires_at": None, "message": ""}
    monkeypatch.setattr(reader.gateway.claude_code, "login_state", lambda: done)
    (reader.claude / "signed-in").write_text("")
    (reader.chatgpt / "signed-in").write_text("")
    reader.client.get(f"{CLAUDE_URL}/login")
    assert reader.gateway.active_provider_id == CLAUDE_CODE and reader.gateway.is_configured()
    assert reader.client.post(f"{CHATGPT_URL}/use", json=YES).json()["active"]
    reader.client.get(f"{CLAUDE_URL}/login")
    assert reader.gateway.active_provider_id == CHATGPT


def test_starting_one_sign_in_ends_the_others(reader):
    reader.client.post(f"{CHATGPT_URL}/login", json=YES)
    reader.client.post(f"{CLAUDE_URL}/login", json=YES)
    assert reader.client.get(f"{CHATGPT_URL}/login").json()["phase"] == "cancelled"
    reader.client.post(f"{CHATGPT_URL}/login", json=YES)
    assert reader.client.get(f"{CLAUDE_URL}/login").json()["phase"] == "cancelled"


def test_signing_out_never_switches_to_the_other_ai(reader):
    (reader.claude / "signed-in").write_text("")
    (reader.chatgpt / "signed-in").write_text("")
    reader.client.post(f"{CHATGPT_URL}/use", json=YES)
    assert reader.client.post(f"{CHATGPT_URL}/logout", json={"confirm": False}).status_code == 400
    assert reader.client.post(f"{CHATGPT_URL}/logout", json=YES).json() == {
        "installed": True, "signed_in": False, "active": False, "refused": False}
    status = reader.client.get("/api/llm/status").json()
    assert status["active_provider"] == CHATGPT and not status["configured"]


def test_each_ai_has_its_own_use(reader):
    usage = {"input_tokens": 10, "output_tokens": 1}
    reader.gateway.claude_code.on_usage(usage)
    reader.gateway.codex.on_usage(usage)
    reader.gateway.codex.on_usage(usage)
    deps.user_ai.ledger.record(reader.user.id, usage)  # a line from before ChatGPT: it was Claude's

    def today(ai):
        return reader.client.get("/api/settings/ai/usage", params={"ai": ai}).json()["today"]["calls"]

    assert (today(CLAUDE_CODE), today(CHATGPT)) == (2, 2)
