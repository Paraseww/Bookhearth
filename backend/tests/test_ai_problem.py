"""Why the AI in use cannot help now: each problem has its own name, so the reader gets the right hint."""
import time

import pytest

from app.services.claude_code import AccountRefused
from app.services.codex_engine import CodexError
from app.services.llm_service import CHATGPT, GROK, UniversalAIGateway

from tests.test_grok_choice import REAL_DISPATCH, URL, YES, reader  # noqa: F401 - a fixture


def state(reader):  # noqa: F811
    found = reader.client.get("/api/settings/ai/state").json()
    config = reader.client.get("/api/llm/status").json()
    assert (config["problem"], config["until"], config["configured"]) == (found["problem"], found["until"], found["configured"])
    return found["problem"]


@pytest.fixture
def grok(reader):  # noqa: F811
    reader.sign_in()
    assert reader.client.post(f"{URL}/use", json=YES).status_code == 200
    assert state(reader) is None
    return reader


def test_signed_out(grok):
    (grok.grok / "auth.json").unlink()
    assert state(grok) == "signed-out"


def test_the_paid_plan_ended(grok):
    grok.sign_in("Free")
    grok.gateway.grok.status(force=True)
    assert state(grok) == "no-plan"


def test_the_program_is_gone(grok, monkeypatch):
    monkeypatch.setattr(grok.gateway.grok, "command", lambda: None)
    assert state(grok) == "missing"


def test_no_internet_is_never_called_signed_out_or_refused(grok):
    (grok.grok / "offline").write_text("")
    with pytest.raises(CodexError, match="internet") as e:
        grok.gateway._ask("voices", "s", "FAIL-NET")
    assert not isinstance(e.value, AccountRefused)
    assert state(grok) == "unreachable" and grok.gateway.resting()["reason"] == "unreachable"
    (grok.grok / "offline").unlink()
    grok.gateway.grok.status(force=True)
    assert state(grok) is None  # back by itself, without a new sign-in


def test_no_internet_when_echo_starts(grok):
    (grok.grok / "offline").write_text("")
    started = grok.fresh()
    gateway = started.gateway_for(grok.user.id)
    assert gateway.problem() == ("unreachable", None)
    started.close()


def test_the_company_says_signed_out_while_the_sign_in_is_still_here(grok):
    grok.gateway._refused[GROK] = "signed-out"
    assert state(grok) == "signed-out"
    grok.gateway._refused[GROK] = "refused"
    assert state(grok) == "refused"
    grok.gateway._ask("voices", "s", "hello")
    assert state(grok) is None


def test_a_used_up_plan_says_until_when_and_still_counts_as_connected(grok):
    until = time.time() + 3600
    grok.gateway._rests[GROK] = (until, True, "limit")
    assert grok.gateway.problem() == ("limit", until) and grok.gateway.works()
    grok.gateway._rests[GROK] = (until, False, "limit")
    assert grok.gateway.problem() == ("limit", None)  # a guess is not told as a time
    grok.gateway._rests[GROK] = (time.time() - 1, True, "limit")
    assert grok.gateway.problem() == (None, None)
    grok.gateway.grok._full_until = until  # the program itself knows, before Echo asked anything
    assert grok.gateway.problem() == ("limit", until)


def test_chatgpt_that_gave_no_answer_is_not_called_signed_out(reader, monkeypatch):  # noqa: F811
    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", REAL_DISPATCH)
    reader.sign_in_chatgpt()
    reader.client.post("/api/settings/chatgpt/use", json=YES)
    assert reader.gateway.active_provider_id == CHATGPT and state(reader) is None

    def broken(*_a, **_k):
        raise CodexError("ChatGPT took too long to answer.")

    monkeypatch.setattr(reader.gateway.codex, "_run", broken)
    reader.gateway.codex._forget_status()
    assert state(reader) == "unreachable"
