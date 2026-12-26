"""A reader may choose ChatGPT instead of Claude; Echo never chooses or switches by itself."""
import json
import os
import sys

import pytest
from readers import add_reader

from app.accounts import AccountStore
from app.services.codex_engine import CodexError
from app.services.llm_service import CHATGPT, CLAUDE_CODE, UniversalAIGateway
from app.user_ai import UserAI

HERE = os.path.dirname(os.path.abspath(__file__))
REAL_DISPATCH = UniversalAIGateway._dispatch_completion  # before the autouse network guard replaces it


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_STATE", str(tmp_path / "system-signed-in"))
    monkeypatch.setattr(UniversalAIGateway, "_dispatch_completion", REAL_DISPATCH)
    accounts = AccountStore(str(tmp_path / "a.db"))
    user = add_reader(accounts, "a@example.com")

    def fresh():
        return UserAI(str(tmp_path / "claude_accounts"), accounts, command=[sys.executable, os.path.join(HERE, "fake_claude.py")],
                      codex_command=[sys.executable, os.path.join(HERE, "fake_codex.py")])

    ua = fresh()
    gateway = ua.gateway_for(user.id)

    class World:
        pass

    w = World()
    w.ai, w.user, w.accounts, w.gateway, w.fresh, w.root = ua, user, accounts, gateway, fresh, tmp_path
    w.sign_in_chatgpt = lambda: (tmp_path / "chatgpt_accounts" / user.id / "signed-in").write_text("")
    w.sign_in_claude = lambda: (tmp_path / "claude_accounts" / user.id / "signed-in").write_text("")
    return w


def test_a_chatgpt_sign_in_is_never_picked_automatically(world):
    world.sign_in_chatgpt()
    assert world.gateway.active_provider_id == CLAUDE_CODE and not world.gateway.is_configured()


def test_choosing_chatgpt_needs_a_sign_in(world):
    with pytest.raises(CodexError, match="not signed in"):
        world.gateway.use_chatgpt()
    assert world.gateway.active_provider_id == CLAUDE_CODE


def test_the_choice_is_remembered_and_each_ai_gets_its_own_jobs(world):
    world.sign_in_chatgpt()
    world.sign_in_claude()
    world.gateway.use_claude_subscription("app")
    world.gateway.update_model_config(CLAUDE_CODE, model="haiku")
    world.gateway.use_chatgpt()
    again = world.fresh().gateway_for(world.user.id)
    assert again.active_provider_id == CHATGPT and again.is_configured() and again.ai_name == "ChatGPT"
    answer = json.loads(again._complete(again.resolve_model_for_task("guide"), "s", "u"))
    assert answer["home"] == str(world.root / "chatgpt_accounts" / world.user.id)
    # Back to Claude: its account and model are as they were.
    again.use_claude_subscription("app")
    last = world.fresh().gateway_for(world.user.id)
    assert last.active_provider_id == CLAUDE_CODE and last.active_model == "haiku" and last.ai_name == "Claude"
    args = json.loads(last._complete(last.resolve_model_for_task("guide"), "s", "u"))["args"]
    assert args[args.index("--model") + 1] == "haiku"


def test_an_older_choice_of_claude_is_kept(world):
    world.accounts.set_ai_settings(world.user.id, {"claude_account": "app", "model": "sonnet"})
    gateway = world.fresh().gateway_for(world.user.id)
    assert gateway.active_provider_id == CLAUDE_CODE and gateway.claude_code.account == "app"


def test_signing_claude_out_does_not_leave_chatgpt(world):
    world.sign_in_chatgpt()
    world.gateway.use_chatgpt()
    world.gateway.forget_claude_account()
    assert world.fresh().gateway_for(world.user.id).active_provider_id == CHATGPT


def test_a_limit_never_switches_the_ai(world):
    world.sign_in_chatgpt()
    world.sign_in_claude()
    world.gateway.use_claude_subscription("app")
    world.gateway.use_chatgpt()
    with pytest.raises(CodexError, match="limit"):
        world.gateway._ask("guide", "s", "FAIL-LIMIT")
    assert world.gateway.active_provider_id == CHATGPT


def test_page_pictures_and_usage_with_chatgpt(world):
    world.sign_in_chatgpt()
    world.gateway.use_chatgpt()
    raw, usage = world.gateway._ask("guide", "s", "u", images=[b"page"])
    assert json.loads(raw)["images"] == ["page"] and usage["output_tokens"] == 7


def prompt(gateway, task, user, images=None):
    return json.loads(gateway._ask(task, "RULES", user, images=images)[0])["prompt"]


def test_chatgpt_gets_the_extra_lines_it_needs_and_claude_does_not(world):
    world.sign_in_chatgpt()
    world.sign_in_claude()
    world.gateway.use_chatgpt()
    assert "alternatives" in prompt(world.gateway, "fix", "Reply type: PROPOSE_BATCH.\nx")
    assert "alternatives" not in prompt(world.gateway, "fix", "Reply type: BLIND.\nx")
    assert "alternatives" not in prompt(world.gateway, "fix", "Reply type: PICTURE_BATCH.\nx", images=[b"p"])
    assert "crowd" in prompt(world.gateway, "voices", "x")
    assert "one person once" in prompt(world.gateway, "guide", "x")
    world.gateway.use_claude_subscription("app")
    assert prompt(world.gateway, "voices", "x").startswith("RULES\n\nx\n\nReply with JSON")


def test_messages_name_the_ai_in_use(world):
    world.sign_in_chatgpt()
    world.gateway.use_chatgpt()
    with pytest.raises(RuntimeError, match="ChatGPT's summary"):
        world.gateway.make_guide("Title", [1], text="x")
    assert world.gateway._not_configured_error().startswith("ChatGPT")


def test_an_open_chatgpt_sign_in_ends_with_echo(world):
    world.gateway.codex.start_login()
    process = world.gateway.codex._flow.process
    world.ai.close()
    assert process.wait(5) is not None
