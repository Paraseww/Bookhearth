"""Plans and their limits: a free Claude plan is refused, and a reached limit makes Bookhearth rest and go on by itself."""
import json
import os
import sys
import threading
import time
from datetime import datetime

import pytest
from fastapi import HTTPException

from app import deps
from app.services.book_agent import ORDER, BookAgent
from app.services.claude_code import AccountRefused, ClaudeCodeEngine, ClaudeCodeError, UsageLimitReached, limit_reached, reset_time
from app.services.codex_engine import CodexEngine
from app.services.llm_service import CHATGPT, CLAUDE_CODE, UniversalAIGateway

from tests.test_choose_ai_routes import CHATGPT_URL, CLAUDE_URL, YES, reader  # noqa: F401 - a fixture

REAL_DISPATCH = UniversalAIGateway._dispatch_completion  # before the autouse network guard replaces it
HERE = os.path.dirname(os.path.abspath(__file__))
NOW = datetime(2026, 12, 26, 14, 0).timestamp()  # a Saturday


@pytest.mark.parametrize("text", [
    "You've hit your session limit · resets 3:45pm", "You've hit your weekly limit · resets Mon 12:00am",
    "You've hit your Sonnet limit · resets 3:45pm", "Usage limit reached. Resets at 5pm.", "Claude AI usage limit reached|1798300000",
    "You've hit your monthly spend limit · raise it at https://claude.ai/settings/usage"])
def test_claudes_limit_messages_are_known(text):
    assert limit_reached(text)


@pytest.mark.parametrize("text", [
    "API Error: Server is temporarily limiting requests (not your usage limit)", "something odd", "The limits of the text"])
def test_other_messages_are_not_limits(text):
    assert not limit_reached(text)


@pytest.mark.parametrize("text,expected", [
    ("resets 3:45pm", datetime(2026, 12, 26, 15, 45)), ("Resets at 5pm.", datetime(2026, 12, 26, 17, 0)),
    ("resets 9am", datetime(2026, 12, 27, 9, 0)), ("resets Mon 12:00am", datetime(2026, 12, 28, 0, 0)),
    ("resets Sat 1pm", datetime(2027, 1, 2, 13, 0))])
def test_reset_times(text, expected):
    assert reset_time(text, NOW) == expected.timestamp()


def test_reset_time_as_a_number_and_unknown():
    assert reset_time("usage limit reached|1798300000", NOW) == 1798300000
    assert reset_time("resets 3:45pm (America/New_York)", NOW) is None  # another clock: not guessed
    assert reset_time("resets 29:99pm", NOW) is None and reset_time("no time", NOW) is None


def test_claude_limit_error_carries_the_reset(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_STATE", str(tmp_path / "in"))
    (tmp_path / "in").write_text("")
    engine = ClaudeCodeEngine(command=[sys.executable, os.path.join(HERE, "fake_claude.py")])
    engine.select_account("system")
    with pytest.raises(ClaudeCodeError) as e:
        engine.complete("s", "FAIL-LIMIT")
    assert isinstance(e.value, UsageLimitReached) and e.value.resets_at > time.time()


def codex(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / "signed-in").write_text("")
    return home, CodexEngine(command=[sys.executable, os.path.join(HERE, "fake_codex.py")], config_dir=str(home), workdir=str(tmp_path / "w"))


def test_chatgpt_limit_asks_its_program_for_the_reset(tmp_path):
    home, engine = codex(tmp_path)
    (home / "limits").write_text(json.dumps({"primary": {"usedPercent": 100, "resetsAt": 1900000000},
                                             "secondary": {"usedPercent": 40, "resetsAt": 1950000000}}))
    with pytest.raises(UsageLimitReached) as e:
        engine.complete("s", "FAIL-LIMIT")
    assert e.value.resets_at == 1900000000


def test_chatgpt_limit_without_a_reset_is_still_a_limit(tmp_path):
    _home, engine = codex(tmp_path)
    with pytest.raises(UsageLimitReached) as e:
        engine.complete("s", "FAIL-LIMIT")
    assert e.value.resets_at is None


# -- a free Claude plan ---------------------------------------------------------------------------------
def test_a_free_claude_plan_is_not_used(reader, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", "free")
    (reader.claude / "signed-in").write_text("")
    r = reader.client.post(f"{CLAUDE_URL}/use", json={"account": "app"})
    assert r.status_code == 409 and "paid plan" in r.json()["detail"]
    assert reader.client.get(CLAUDE_URL).json()["app"]["plan"] == "free"
    assert not reader.client.get("/api/llm/status").json()["configured"]


@pytest.mark.parametrize("plan", ["none", "FREE"])
def test_only_an_account_with_a_named_paid_plan_is_used(reader, monkeypatch, plan):  # noqa: F811
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", plan)
    (reader.claude / "signed-in").write_text("")
    assert reader.client.post(f"{CLAUDE_URL}/use", json={"account": "app"}).status_code == 409
    assert not reader.gateway.is_configured()


@pytest.mark.parametrize("plan", ["pro", "max", "ultra", "team"])
def test_paid_plans_are_used(reader, monkeypatch, plan):  # noqa: F811
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", plan)
    (reader.claude / "signed-in").write_text("")
    assert reader.client.post(f"{CLAUDE_URL}/use", json={"account": "app"}).status_code == 200


def test_a_plan_that_became_free_is_not_ready(reader, monkeypatch):  # noqa: F811
    (reader.claude / "signed-in").write_text("")
    assert reader.client.post(f"{CLAUDE_URL}/use", json={"account": "app"}).status_code == 200
    assert reader.gateway.is_configured()
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", "free")
    reader.gateway.claude_code.overview(force=True)
    assert not reader.gateway.is_configured()


# -- the gateway remembers -------------------------------------------------------------------------------
def test_the_gateway_rests_until_the_reset(reader, monkeypatch):  # noqa: F811
    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", REAL_DISPATCH)
    (reader.chatgpt / "signed-in").write_text("")
    (reader.chatgpt / "limits").write_text(json.dumps({"primary": {"usedPercent": 100, "resetsAt": time.time() + 900}}))
    reader.client.post(f"{CHATGPT_URL}/use", json=YES)
    llm = reader.gateway
    assert llm.resting() is None
    with pytest.raises(UsageLimitReached):
        llm._ask("voices", "s", "FAIL-LIMIT")
    rest = llm.resting()
    assert rest["ai"] == "ChatGPT" and rest["known"] and 800 < rest["until"] - time.time() <= 900
    (reader.claude / "signed-in").write_text("")
    reader.client.post(f"{CLAUDE_URL}/use", json={"account": "app"})
    assert llm.active_provider_id == CLAUDE_CODE and llm.resting() is None  # the other AI is not tired
    reader.client.post(f"{CHATGPT_URL}/use", json=YES)
    assert llm.active_provider_id == CHATGPT and llm.resting() is None  # chosen again: it may be another account


def test_an_answer_ends_the_rest_and_an_unknown_reset_is_tried_again(reader, monkeypatch):  # noqa: F811
    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", REAL_DISPATCH)
    (reader.chatgpt / "signed-in").write_text("")
    reader.client.post(f"{CHATGPT_URL}/use", json=YES)
    with pytest.raises(UsageLimitReached):
        reader.gateway._ask("voices", "s", "FAIL-LIMIT")
    rest = reader.gateway.resting()
    assert not rest["known"] and rest["until"] > time.time() + 60
    reader.gateway._ask("voices", "s", "hello")
    assert reader.gateway.resting() is None


def test_choosing_an_ai_wakes_the_agent(reader, monkeypatch):  # noqa: F811
    woken = []
    monkeypatch.setattr(deps.book_agent, "wake", lambda: woken.append(1))
    (reader.chatgpt / "signed-in").write_text("")
    reader.client.post(f"{CHATGPT_URL}/use", json=YES)
    assert woken


# -- the account stops working ---------------------------------------------------------------------------------
def use(reader, ai):  # noqa: F811
    home, url, body = ((reader.chatgpt, CHATGPT_URL, YES) if ai == CHATGPT else (reader.claude, CLAUDE_URL, {"account": "app"}))
    (home / "signed-in").write_text("")
    assert reader.client.post(f"{url}/use", json=body).status_code == 200
    return home


def test_books_stay_open_when_the_claude_plan_ends(reader, monkeypatch):  # noqa: F811
    with pytest.raises(HTTPException) as new:
        deps.require_ai(reader.user)
    assert new.value.detail == "Choose your AI to use Bookhearth."
    use(reader, CLAUDE_CODE)
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", "free")
    reader.gateway.claude_code.overview(force=True)
    status = reader.client.get("/api/llm/status").json()
    assert status["set_up"] and not status["configured"]
    deps.require_ai(reader.user)  # let in
    with pytest.raises(HTTPException) as needs_ai:
        deps.require_working_ai(reader.user)
    assert needs_ai.value.status_code == 409 and "can't use your Claude account" in needs_ai.value.detail
    rest = reader.gateway.resting()
    assert rest["reason"] == "account" and rest["ai"] == "Claude" and not rest["known"]


def test_it_is_remembered_after_a_restart_and_for_older_records(reader):  # noqa: F811
    use(reader, CHATGPT)
    saved = deps.accounts.get_ai_settings(reader.user.id)
    assert saved["set_up"]
    del saved["set_up"]
    for record in (saved, {"claude_account": "app"}):
        assert UniversalAIGateway(saved=record, save=lambda s: None)._set_up
    assert not UniversalAIGateway(saved={}, save=lambda s: None)._set_up


@pytest.mark.parametrize("ai", [CHATGPT, CLAUDE_CODE])
def test_signing_out_in_echo_asks_to_choose_again(reader, ai):  # noqa: F811
    use(reader, ai)
    reader.client.post(f"{CHATGPT_URL if ai == CHATGPT else CLAUDE_URL}/logout", json=YES)
    assert not reader.client.get("/api/llm/status").json()["set_up"]
    assert not deps.accounts.get_ai_settings(reader.user.id)["set_up"]


def test_signing_the_unused_ai_out_changes_nothing(reader):  # noqa: F811
    use(reader, CLAUDE_CODE)
    use(reader, CHATGPT)
    reader.client.post(f"{CLAUDE_URL}/logout", json=YES)
    status = reader.client.get("/api/llm/status").json()
    assert status["set_up"] and status["configured"] and status["active_provider"] == CHATGPT
    assert deps.accounts.get_ai_settings(reader.user.id)["provider"] == CHATGPT


@pytest.mark.parametrize("text", [
    "Your account does not have access to Claude. Please login again or contact your administrator.",
    "Failed to authenticate: OAuth token revoked. Please log in again or contact your administrator.",
    "Login expired · Please run /login", "Not logged in · Please run /login",
    "Your organization has disabled Claude subscription access for Claude Code"])
def test_claude_refusing_the_account_is_known(text):
    import subprocess
    answer = subprocess.CompletedProcess([], 1, json.dumps({"type": "result", "is_error": True, "result": text}), "")
    with pytest.raises(AccountRefused):
        ClaudeCodeEngine(command=["x"])._read_result(answer, "app")


def test_a_refused_account_rests_and_unknown_words_make_echo_look(reader, monkeypatch):  # noqa: F811
    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", REAL_DISPATCH)
    home = use(reader, CHATGPT)
    with pytest.raises(AccountRefused):
        reader.gateway._ask("voices", "s", "FAIL-AUTH")
    assert reader.gateway.resting()["reason"] == "account"
    use(reader, CHATGPT)
    with pytest.raises(RuntimeError) as e:
        reader.gateway._ask("voices", "s", "FAIL-OTHER")
    assert not isinstance(e.value, AccountRefused) and reader.gateway.resting() is None  # the account is fine
    (home / "signed-in").write_text("Logged in using an API key")
    with pytest.raises(AccountRefused):
        reader.gateway._ask("voices", "s", "FAIL-OTHER")


# -- Echo never says an AI is connected when it is not ----------------------------------------------------------
@pytest.mark.parametrize("ai,url", [(CHATGPT, CHATGPT_URL), (CLAUDE_CODE, CLAUDE_URL)])
def test_a_refused_account_is_not_called_connected(reader, monkeypatch, ai, url):  # noqa: F811
    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", REAL_DISPATCH)
    use(reader, ai)
    state = lambda: {k: v for k, v in reader.client.get("/api/settings/ai/state").json().items() if k in ("configured", "set_up")}  # noqa: E731
    assert state() == {"configured": True, "set_up": True}
    with pytest.raises(AccountRefused):
        reader.gateway._ask("voices", "s", "FAIL-AUTH")
    assert state() == {"configured": False, "set_up": True}
    assert not reader.client.get("/api/llm/status").json()["configured"]
    assert reader.client.get(url).json()["refused"]
    reader.gateway._rests.clear()  # the wait is over: it may be tried again, but is still not called connected
    assert reader.gateway.resting() is None and not state()["configured"]
    reader.gateway._ask("voices", "s", "hello")
    assert state()["configured"] and not reader.client.get(url).json()["refused"]


@pytest.mark.parametrize("ai,name", [(CHATGPT, "auth.json"), (CLAUDE_CODE, ".credentials.json")])
def test_a_sign_in_that_disappears_is_seen_at_once(reader, ai, name):  # noqa: F811
    home = reader.chatgpt if ai == CHATGPT else reader.claude
    (home / name).write_text("never read")
    use(reader, ai)
    state = lambda: reader.client.get("/api/settings/ai/state").json()["configured"]  # noqa: E731
    assert state()
    (home / name).unlink()
    (home / "signed-in").unlink()
    assert not state()
    (home / name).write_text("never read either")
    (home / "signed-in").write_text("")
    assert state()  # and one that comes back too


@pytest.mark.parametrize("ai,name", [(CHATGPT, "auth.json"), (CLAUDE_CODE, ".credentials.json")])
def test_a_sign_in_that_disappears_during_the_check_is_seen_at_the_next_look(reader, monkeypatch, ai, name):  # noqa: F811
    home = reader.chatgpt if ai == CHATGPT else reader.claude
    (home / name).write_text("never read")
    use(reader, ai)
    engine = reader.gateway._cli_engine(ai)
    real = engine._run

    def gone_right_after(*a, **k):
        answer = real(*a, **k)
        (home / name).unlink(missing_ok=True)
        (home / "signed-in").unlink(missing_ok=True)
        return answer

    monkeypatch.setattr(engine, "_run", gone_right_after)
    engine._forget_status()
    state = lambda: reader.client.get("/api/settings/ai/state").json()["configured"]  # noqa: E731
    state()
    assert not state()


@pytest.mark.parametrize("ai", [CHATGPT, CLAUDE_CODE])
def test_looking_often_does_not_start_the_program_often(reader, monkeypatch, ai):  # noqa: F811
    use(reader, ai)
    engine = reader.gateway._cli_engine(ai)
    runs, real = [], engine._run
    monkeypatch.setattr(engine, "_run", lambda *a, **k: runs.append(1) or real(*a, **k))
    for _ in range(10):
        reader.client.get("/api/settings/ai/state")
    assert not runs


@pytest.mark.parametrize("ai,url", [(CHATGPT, CHATGPT_URL), (CLAUDE_CODE, CLAUDE_URL)])
def test_signing_in_again_keeps_the_books_open(reader, ai, url):  # noqa: F811
    use(reader, ai)
    reader.client.post(f"{url}/logout", json={"confirm": True, "again": True})
    assert reader.client.get("/api/settings/ai/state").json() == {
        "configured": False, "set_up": True, "problem": "signed-out", "until": None}
    assert deps.accounts.get_ai_settings(reader.user.id)["set_up"]


# -- the book agent rests and goes on ---------------------------------------------------------------------
class Plan:
    """Steps on a plan that is at its limit until ``ready``."""

    def __init__(self, tmp_path, **kw):
        self.calls, self.until, self.tired = [], None, True
        self.agent = BookAgent({n: self.step(n) for n in ORDER}, str(tmp_path), ai_rest=lambda _b: self.until, **kw)

    def step(self, name):
        def run(_book, chapter):
            self.calls.append((chapter, name))
            if name == "guide" and self.tired:
                self.until = time.time() + 60
                raise UsageLimitReached("limit", self.until)
        return run

    def statuses(self, chapter="c1"):
        return {k: v["status"] for k, v in self.agent.state("b1", chapter)["steps"].items()}

    def rested(self):
        self.tired, self.until = False, None


@pytest.fixture
def plan(tmp_path):
    p = Plan(tmp_path)
    yield p
    p.agent.stop("b1")


def test_a_limit_is_not_a_failure(plan):
    plan.agent.focus("b1", ["c1", "c2"])
    assert plan.agent.wait_idle("b1", 5)
    assert plan.statuses()["guide"] == "waiting" and plan.statuses("c2")["guide"] == "waiting"
    assert plan.statuses("c2")["layout"] == "done"  # free steps go on
    assert plan.calls.count(("c1", "guide")) == 1 and ("c2", "guide") not in plan.calls  # the limit is not tried again


def test_a_refused_account_is_not_a_failure(tmp_path):
    def refused(_b, _c):
        raise AccountRefused("no")

    agent = BookAgent({**{n: lambda b, c: None for n in ORDER}, "guide": refused}, str(tmp_path))
    agent.focus("b1", ["c1"])
    assert agent.wait_idle("b1", 5)
    assert agent.state("b1", "c1")["steps"]["guide"]["status"] == "waiting" and agent.sleeps("b1", "c1")
    agent.stop("b1")


def test_waking_finishes_both_chapters(plan):
    plan.agent.focus("b1", ["c1", "c2"])
    assert plan.agent.wait_idle("b1", 5)
    plan.agent.wake()  # still resting: nothing is asked
    assert plan.agent.wait_idle("b1", 5) and plan.statuses()["guide"] == "waiting"
    plan.rested()
    plan.agent.wake()
    assert plan.agent.wait_idle("b1", 5)
    assert set(plan.statuses().values()) == {"done"} == set(plan.statuses("c2").values())


def test_it_goes_on_by_itself_when_the_plan_is_ready(tmp_path):
    p = Plan(tmp_path, rest_check_s=0.05)
    p.agent.focus("b1", ["c1"])
    assert p.agent.wait_idle("b1", 5)
    p.rested()
    for _ in range(100):
        if set(p.statuses().values()) == {"done"}:
            break
        time.sleep(0.05)
    assert set(p.statuses().values()) == {"done"}


def test_a_deleted_book_is_never_woken(plan):
    plan.agent.focus("b1", ["c1"])
    assert plan.agent.wait_idle("b1", 5)
    plan.agent.stop("b1")
    plan.rested()
    before = list(plan.calls)
    plan.agent.wake()
    time.sleep(0.1)
    assert plan.calls == before and not any(t.name.startswith("book-agent-b1") for t in threading.enumerate())


def test_a_chapter_stopped_by_an_old_limit_is_done_again(tmp_path):
    p = Plan(tmp_path)
    p.tired = False
    state = p.agent.state("b1", "c1")
    state["steps"]["extract"]["status"] = state["steps"]["layout"]["status"] = "done"
    state["steps"]["guide"] = {"status": "failed", "error": "Your Claude plan's usage limit was reached. x"}
    (tmp_path / "b1_c1.agent.json").write_text(json.dumps(state))
    p.agent.stop("b1")
    p.agent.focus("b1", ["c1"])
    assert p.agent.wait_idle("b1", 5)
    assert set(p.statuses().values()) == {"done"}


# -- what the reader sees ----------------------------------------------------------------------------------
class Tired:
    def __init__(self, rest):
        self.rest = rest

    def resting(self):
        return self.rest


def test_voices_are_not_waited_for_while_the_plan_rests(monkeypatch):
    steps = {n: {"status": "waiting", "error": None} for n in ORDER}
    monkeypatch.setattr(deps.book_agent, "state", lambda *_: {"steps": steps})
    monkeypatch.setattr(deps, "_owner_lets_claude_prepare", lambda _b: True)
    monkeypatch.setattr(deps, "ai_for_book", lambda _b: Tired(None))
    assert deps.character_voices_coming("b", "c")
    monkeypatch.setattr(deps, "ai_for_book", lambda _b: Tired({"ai": "Claude", "until": time.time() + 60, "known": True}))
    assert not deps.character_voices_coming("b", "c")


def test_the_reader_is_told_only_when_ai_work_waits(monkeypatch):
    rest = {"ai": "Claude", "until": 1.0, "known": True}
    monkeypatch.setattr(deps, "ai_for_book", lambda _b: Tired(rest))
    monkeypatch.setattr(deps.book_agent, "sleeps", lambda _b, c: c == "c1")
    assert deps.agent_rest("b", "c1") == rest and deps.agent_rest("b", "c2") is None
