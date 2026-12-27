"""Grok as the third choice: only with a paid plan, never picked or switched to by Echo itself."""
import json
import os
import sys
import time

import pytest
from readers import add_reader

from app import deps
from app.services.ai_programs import RELEASES
from app.services.codex_engine import CodexError
from app.services.llm_service import CHATGPT, CLAUDE_CODE, GROK, UniversalAIGateway
from app.user_ai import UserAI

HERE = os.path.dirname(os.path.abspath(__file__))
REAL_DISPATCH = UniversalAIGateway._dispatch_completion  # before the autouse network guard replaces it
URL = "/api/settings/grok"
YES = {"confirm": True}


@pytest.fixture
def reader(tmp_path, monkeypatch, user_client):
    monkeypatch.setenv("FAKE_CLAUDE_STATE", str(tmp_path / "system-signed-in"))
    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", REAL_DISPATCH)

    def program(name):
        return [sys.executable, os.path.join(HERE, name)]

    def fresh():
        return UserAI(str(tmp_path / "claude_accounts"), deps.accounts, command=program("fake_claude.py"),
                      codex_command=program("fake_codex.py"), grok_command=program("fake_grok.py"), ledger=deps.user_ai.ledger)

    ua = fresh()
    monkeypatch.setattr(deps, "user_ai", ua)

    class Reader:
        pass

    r = Reader()
    r.client = user_client(f"{tmp_path.name}@example.com")
    r.user = add_reader(deps.accounts, f"{tmp_path.name}@example.com")
    r.gateway, r.fresh, r.ai = ua.gateway_for(r.user.id), fresh, ua
    r.grok = tmp_path / "grok_accounts" / r.user.id
    r.sign_in = lambda plan="SuperGrok": (r.grok / "auth.json").write_text(plan)
    r.sign_in_chatgpt = lambda: (tmp_path / "chatgpt_accounts" / r.user.id / "signed-in").write_text("")

    def finish():
        for _ in range(300):
            state = r.client.get(f"{URL}/login").json()
            if state["phase"] not in ("starting", "waiting"):
                return state
            time.sleep(0.02)
        raise AssertionError("the sign-in never ended")

    r.finish = finish
    yield r
    ua.close()


def test_signed_out(reader):
    assert reader.client.get(URL).json() == {"installed": True, "signed_in": False, "active": False, "refused": False, "plan": None}


def test_a_paid_sign_in_becomes_the_ai_in_use(reader):
    state = reader.client.post(f"{URL}/login", json=YES).json()
    assert state["phase"] == "waiting" and state["authorization_url"].startswith("https://accounts.x.ai/")
    (reader.grok / "approve").write_text("SuperGrok")
    assert reader.finish()["phase"] == "succeeded"
    assert reader.client.get(URL).json() == {"installed": True, "signed_in": True, "active": True, "refused": False, "plan": "SuperGrok"}
    status = reader.client.get("/api/llm/status").json()
    assert status["active_provider"] == GROK and status["configured"]
    again = reader.fresh().gateway_for(reader.user.id)
    assert again.active_provider_id == GROK and again.ai_name == "Grok" and again.active_model == "grok-4.7"


def test_a_free_account_is_never_used(reader):
    reader.client.post(f"{URL}/login", json=YES)
    (reader.grok / "approve").write_text("Free")
    assert reader.finish()["phase"] == "succeeded"
    status = reader.client.get(URL).json()
    assert status["signed_in"] and status["plan"] == "Free" and not status["active"]
    assert reader.gateway.active_provider_id == CLAUDE_CODE
    refused = reader.client.post(f"{URL}/use", json=YES)
    assert refused.status_code == 409 and "SuperGrok or SuperGrok Heavy" in refused.json()["detail"]


def test_a_plan_that_ends_stops_grok_but_keeps_the_books(reader):
    reader.sign_in()
    reader.gateway.use_grok()
    reader.sign_in("Free")
    reader.gateway.grok.status(force=True)
    assert not reader.gateway.works() and reader.gateway.may_use_echo()
    assert reader.gateway.resting()["reason"] == "account"
    assert reader.client.get(URL).json()["active"] is False
    assert reader.gateway.active_provider_id == GROK


def test_grok_is_never_picked_by_itself_and_needs_a_sign_in(reader):
    with pytest.raises(CodexError, match="not signed in"):
        reader.gateway.use_grok()
    reader.sign_in()
    assert reader.gateway.active_provider_id == CLAUDE_CODE


def test_it_does_the_same_jobs_with_the_same_extra_lines_as_chatgpt(reader):
    reader.sign_in()
    reader.gateway.use_grok()
    raw, usage = reader.gateway._ask("voices", "RULES", "x", images=[b"page"])
    assert "crowd" in json.loads(raw)["prompt"] and json.loads(raw)["images"] == ["page"]
    assert usage["output_tokens"] == 7
    assert reader.client.get("/api/settings/ai/usage?ai=grok").json()["today"]["calls"] == 1
    assert reader.client.get("/api/settings/ai/usage?ai=chatgpt").json()["today"]["calls"] == 0
    assert reader.gateway._not_configured_error().startswith("Grok")


def test_a_limit_waits_and_never_switches(reader):
    reader.sign_in()
    reader.sign_in_chatgpt()
    reader.gateway.use_grok()
    with pytest.raises(CodexError, match="limit"):
        reader.gateway._ask("guide", "s", "FAIL-LIMIT")
    assert reader.gateway.active_provider_id == GROK and reader.gateway.resting()["ai"] == "Grok"


def test_one_sign_in_at_a_time_among_three(reader):
    reader.client.post(f"{URL}/login", json=YES)
    reader.client.post("/api/settings/chatgpt/login", json=YES)
    assert reader.client.get(f"{URL}/login").json()["phase"] == "cancelled"
    reader.client.post("/api/settings/claude/login", json=YES)
    assert reader.client.get("/api/settings/chatgpt/login").json()["phase"] == "cancelled"
    reader.client.post(f"{URL}/login", json=YES)
    assert reader.client.get("/api/settings/claude/login").json()["phase"] == "cancelled"
    assert reader.client.post(f"{URL}/login/cancel", json=YES).json()["phase"] == "cancelled"


def test_signing_out_leaves_the_other_ais_alone(reader):
    reader.sign_in()
    reader.sign_in_chatgpt()
    reader.gateway.use_grok()
    assert reader.client.post(f"{URL}/logout", json={"confirm": False}).status_code == 400
    assert reader.client.post(f"{URL}/logout", json=YES).json()["signed_in"] is False
    assert reader.gateway.active_provider_id == GROK and not reader.gateway.may_use_echo()
    assert reader.gateway.codex.is_ready()
    assert reader.client.post("/api/settings/chatgpt/use", json=YES).json()["active"]
    assert reader.gateway.active_provider_id == CHATGPT


def test_an_open_sign_in_ends_with_echo(reader):
    reader.gateway.grok.start_login()
    process = reader.gateway.grok._flow.process
    reader.ai.close()
    assert process.wait(5) is not None


def test_the_program_comes_from_xai_only():
    release = RELEASES[("win32", "AMD64")]["grok"]
    assert release.url.startswith("https://x.ai/cli/") and release.version in release.url and release.hosts == ("x.ai",)
    assert release.signer == "X Corp." and len(release.sha256) == 64


@pytest.mark.parametrize("ai", ["grok", "claude"])
def test_another_account_does_not_open_echo_to_someone_new(reader, ai):
    """A free account was the first try: the choice of AI stays on the screen, not an empty shelf."""
    reader.sign_in("Free")
    assert not reader.gateway.may_use_echo()
    reader.client.post(f"/api/settings/{ai}/logout", json={"confirm": True, "again": True})
    assert not reader.gateway.may_use_echo()


def test_another_account_keeps_the_shelf_open_for_a_reader(reader):
    reader.sign_in()
    reader.gateway.use_grok()
    reader.client.post(f"{URL}/logout", json={"confirm": True, "again": True})
    assert reader.gateway.may_use_echo() and not reader.gateway.works()
