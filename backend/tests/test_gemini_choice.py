"""Gemini as the fourth choice: any Google account, never picked or switched to by Echo itself."""
import json
import os
import sys

import pytest
from readers import add_reader

from app import deps
from app.services.ai_programs import RELEASES
from app.services.codex_engine import CodexError
from app.services.llm_service import CHATGPT, CLAUDE_CODE, GOOGLE, UniversalAIGateway
from app.user_ai import UserAI

HERE = os.path.dirname(os.path.abspath(__file__))
REAL_DISPATCH = UniversalAIGateway._dispatch_completion  # before the autouse network guard replaces it
URL = "/api/settings/google"
YES = {"confirm": True}


@pytest.fixture
def reader(tmp_path, monkeypatch, user_client):
    monkeypatch.setenv("FAKE_CLAUDE_STATE", str(tmp_path / "system-signed-in"))
    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", REAL_DISPATCH)

    def program(name):
        return [sys.executable, os.path.join(HERE, name)]

    def fresh():
        return UserAI(str(tmp_path / "claude_accounts"), deps.accounts, command=program("fake_claude.py"),
                      codex_command=program("fake_codex.py"), grok_command=program("fake_grok.py"),
                      gemini_command=program("fake_gemini.py"), ledger=deps.user_ai.ledger)

    ua = fresh()
    monkeypatch.setattr(deps, "user_ai", ua)

    class Reader:
        pass

    r = Reader()
    r.client = user_client(f"{tmp_path.name}@example.com")
    r.user = add_reader(deps.accounts, f"{tmp_path.name}@example.com")
    r.gateway, r.fresh, r.ai = ua.gateway_for(r.user.id), fresh, ua
    data = tmp_path / "google_accounts" / r.user.id / ".gemini" / "antigravity-cli"

    def sign_in():
        data.mkdir(parents=True, exist_ok=True)
        (data / "antigravity-oauth-token").write_text("secret")

    r.sign_in = sign_in
    r.sign_in_chatgpt = lambda: (tmp_path / "chatgpt_accounts" / r.user.id / "signed-in").write_text("")
    yield r
    ua.close()


def test_signed_out(reader):
    assert reader.client.get(URL).json() == {"installed": True, "signed_in": False, "active": False, "refused": False}


def test_a_sign_in_becomes_the_ai_in_use(reader):
    state = reader.client.post(f"{URL}/login", json=YES).json()
    assert state["phase"] == "waiting" and state["authorization_url"].startswith("https://accounts.google.com/")
    assert reader.client.post(f"{URL}/login/code", json={"code": "4/good-code"}).json()["phase"] == "succeeded"
    assert reader.client.get(URL).json() == {"installed": True, "signed_in": True, "active": True, "refused": False}
    status = reader.client.get("/api/llm/status").json()
    assert status["active_provider"] == GOOGLE and status["configured"]
    again = reader.fresh().gateway_for(reader.user.id)
    assert again.active_provider_id == GOOGLE and again.ai_name == "Gemini" and again.active_model == "gemini-helium-low"


def test_a_code_that_cannot_be_one_is_refused_in_words(reader):
    reader.client.post(f"{URL}/login", json=YES)
    answer = reader.client.post(f"{URL}/login/code", json={"code": "not a code at all"})
    assert answer.status_code == 409 and "Google’s page" in answer.json()["detail"]


def test_only_gemini_takes_a_code_here(reader):
    assert reader.client.post("/api/settings/grok/login/code", json={"code": "4/good-code"}).status_code in (404, 405)


def test_gemini_is_never_picked_by_itself_and_needs_a_sign_in(reader):
    with pytest.raises(CodexError, match="not signed in"):
        reader.gateway.use_google()
    reader.sign_in()
    assert reader.gateway.active_provider_id == CLAUDE_CODE


def test_it_does_the_same_jobs_with_the_same_extra_lines_as_chatgpt(reader):
    reader.sign_in()
    reader.gateway.use_google()
    raw, usage = reader.gateway._ask("voices", "RULES", "x", images=[b"page"])
    assert "crowd" in json.loads(raw)["prompt"] and json.loads(raw)["images"] == ["page"]
    assert usage["output_tokens"] == 7
    assert reader.client.get("/api/settings/ai/usage?ai=google").json()["today"]["calls"] == 1
    assert reader.client.get("/api/settings/ai/usage?ai=chatgpt").json()["today"]["calls"] == 0
    assert reader.gateway._not_configured_error().startswith("Gemini")


def test_a_limit_waits_and_never_switches(reader):
    reader.sign_in()
    reader.sign_in_chatgpt()
    reader.gateway.use_google()
    with pytest.raises(CodexError, match="limit"):
        reader.gateway._ask("guide", "s", "FAIL-LIMIT")
    assert reader.gateway.active_provider_id == GOOGLE and reader.gateway.resting()["ai"] == "Gemini"


def test_one_sign_in_at_a_time(reader):
    reader.client.post(f"{URL}/login", json=YES)
    reader.client.post("/api/settings/grok/login", json=YES)
    assert reader.client.get(f"{URL}/login").json()["phase"] == "cancelled"
    reader.client.post(f"{URL}/login", json=YES)
    assert reader.client.get("/api/settings/grok/login").json()["phase"] == "cancelled"
    assert reader.client.post(f"{URL}/login/cancel", json=YES).json()["phase"] == "cancelled"


def test_signing_out_leaves_the_other_ais_alone(reader):
    reader.sign_in()
    reader.sign_in_chatgpt()
    reader.gateway.use_google()
    assert reader.client.post(f"{URL}/logout", json=YES).json()["signed_in"] is False
    assert reader.gateway.active_provider_id == GOOGLE and not reader.gateway.may_use_echo()
    assert reader.client.post("/api/settings/chatgpt/use", json=YES).json()["active"]
    assert reader.gateway.active_provider_id == CHATGPT


def test_an_open_sign_in_ends_with_echo(reader):
    reader.gateway.google.start_login()
    process = reader.gateway.google._flow.process
    reader.ai.close()
    assert process.wait(5) is not None


def test_the_program_comes_from_google_only():
    release = RELEASES[("win32", "AMD64")]["google"]
    assert release.url.startswith("https://storage.googleapis.com/antigravity-public/antigravity-cli/")
    assert release.version in release.url and release.hosts == ("storage.googleapis.com",)
    assert release.signer == "Google LLC" and len(release.sha256) == 64


def _summary_calls(reader, monkeypatch, text):
    sent = []

    def answer(system_prompt, user_prompt, **_):
        sent.append(len(f"{system_prompt}\n\n{user_prompt}".encode()))
        return '{"quick_summary": "s", "key_takeaways": [], "discussion_question": "q"}'

    reader.sign_in()
    reader.gateway.use_google()
    monkeypatch.setattr(reader.gateway.google, "complete", answer)
    assert reader.gateway.summarize_chapter("T", text)["error"] is None
    return sent


PARAGRAPH = "“A plain sentence of the story,” said Tom — and went on. " * 12 + "\n\n"


def test_a_long_chapter_is_one_request(reader, monkeypatch):
    text = PARAGRAPH * (170_000 // len(PARAGRAPH.encode()))
    assert len(_summary_calls(reader, monkeypatch, text)) == 1


@pytest.mark.parametrize("text", [PARAGRAPH * (190_000 // len(PARAGRAPH)), ("एक वाक्य कहानी का। " * 40 + "\n\n") * 180],
                         ids=["quotes and dashes", "Hindi"])
def test_a_chapter_google_would_cut_is_split_before(reader, monkeypatch, text):
    """Under 200,000 letters, but over what Google's program takes (it counts bytes)."""
    assert len(text) < 200_000 and len(text.encode()) > 192_000
    sent = _summary_calls(reader, monkeypatch, text)
    assert len(sent) > 1 and max(sent) < 190_000


def test_the_first_screen_does_not_wait_for_the_ai(reader, monkeypatch):
    assert reader.client.get("/api/llm/status?quick=true").json()["set_up"] is False  # a new reader: the welcome
    reader.sign_in()
    reader.gateway.use_google()
    later = reader.fresh().gateway_for(reader.user.id)

    def never(*_args, **_options):
        raise AssertionError("the first screen asked an AI program")

    for engine in (later.claude_code, later.codex, later.grok, later.google):
        monkeypatch.setattr(engine, "status", never)
    now = later.get_status(quick=True)
    assert now["set_up"] and now["configured"] and now["problem"] is None and now["active_provider"] == GOOGLE
    assert [p["id"] for p in now["providers"] if p["configured"] and p["auth_method"] == "cli"] == [GOOGLE]
