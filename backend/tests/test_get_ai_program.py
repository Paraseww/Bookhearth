"""The download button's routes, and the engines using the program Echo got itself."""
import os
import sys

import httpx
import pytest

from app import deps
from app.services import claude_code, codex_engine
from app.services.ai_programs import AiPrograms
from app.services.claude_code import ClaudeCodeEngine
from app.services.codex_engine import CodexEngine
from tests.test_ai_programs import PROGRAM, _end, _release

URL = "/api/settings/ai/program"


@pytest.fixture
def programs(tmp_path, monkeypatch):
    made = AiPrograms(str(tmp_path / "programs"), {"chatgpt": _release()},
                      transport=httpx.MockTransport(lambda r: httpx.Response(200, content=PROGRAM)),
                      check_signature=lambda path, signer: True)
    monkeypatch.setattr(deps, "ai_programs", made)
    return made


def test_the_button_downloads_and_tells_how_far(user_client, programs):
    client = user_client("get@example.com")
    state = client.get(f"{URL}?ai=chatgpt").json()
    assert state["can_download"] and state["phase"] == "idle" and state["total_bytes"] == len(PROGRAM)
    assert client.post(f"{URL}/start", json={"ai": "chatgpt", "confirm": True}).status_code == 200
    _end(programs)
    assert client.get(f"{URL}?ai=chatgpt").json()["phase"] == "ready"
    assert client.post(f"{URL}/cancel", json={"ai": "chatgpt", "confirm": True}).json()["phase"] == "ready"


def test_only_the_two_ais_and_only_on_purpose(user_client, programs):
    client = user_client("get2@example.com")
    assert client.get(f"{URL}?ai=../x").status_code == 422
    assert client.post(f"{URL}/start", json={"ai": "other", "confirm": True}).status_code == 422
    assert client.post(f"{URL}/start", json={"ai": "chatgpt", "confirm": False}).status_code == 400
    assert client.get(f"{URL}?ai=claude_code").json()["can_download"] is False
    assert programs.state("chatgpt")["phase"] == "idle"


@pytest.mark.parametrize("engine, module, off", [
    (lambda own: ClaudeCodeEngine(per_user=True, own_copy=own), claude_code, "ECHO_DISABLE_CLAUDE_CODE"),
    (lambda own: CodexEngine(own_copy=own), codex_engine, "ECHO_DISABLE_CODEX"),
])
def test_an_engine_finds_echos_copy_at_once_but_prefers_the_computers(engine, module, off, tmp_path, monkeypatch):
    monkeypatch.delenv(off)
    there, own = {}, []
    monkeypatch.setattr(module.shutil, "which", there.get)
    e = engine(lambda: own[0] if own else None)
    assert not e.is_installed()
    own.append(str(tmp_path / "echo-copy.exe"))
    assert e.command() == own  # right after the download, without waiting for the next search
    there.update(claude="/usr/bin/claude", codex="/usr/bin/codex")
    assert engine(lambda: own[0]).command()[0].startswith("/usr/bin/")


def test_echos_claude_never_updates_itself(tmp_path, monkeypatch):
    monkeypatch.delenv("ECHO_DISABLE_CLAUDE_CODE")
    monkeypatch.setattr(claude_code.shutil, "which", lambda name: None)
    e = ClaudeCodeEngine(per_user=True, app_config_dir=str(tmp_path), own_copy=lambda: sys.executable)
    assert e._invocation("app")[1]["DISABLE_UPDATES"] == "1"
    monkeypatch.setattr(claude_code.shutil, "which", lambda name: "/usr/bin/claude")
    e = ClaudeCodeEngine(per_user=True, app_config_dir=str(tmp_path), own_copy=lambda: sys.executable)
    assert e._invocation("app")[1].get("DISABLE_UPDATES") == os.environ.get("DISABLE_UPDATES")


def test_a_claude_only_inside_wsl_does_not_count_for_a_reader(monkeypatch):
    """Readers cannot use that one (it shares one sign-in), so the download must be offered instead."""
    monkeypatch.delenv("ECHO_DISABLE_CLAUDE_CODE")
    monkeypatch.setattr(claude_code.os, "name", "nt")
    monkeypatch.setattr(claude_code.shutil, "which", lambda name: "wsl.exe" if name == "wsl.exe" else None)
    monkeypatch.setattr(claude_code.subprocess, "run", lambda *a, **k: pytest.fail("WSL was asked"))
    assert ClaudeCodeEngine(per_user=True, own_copy=lambda: None).command() is None
