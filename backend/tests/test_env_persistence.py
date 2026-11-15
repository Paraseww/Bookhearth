import os

import pytest

from app.services import llm_service
from app.services.llm_service import UniversalAIGateway

REAL_PATHS = {
    os.path.normcase(os.path.abspath(os.path.join(llm_service.PROJECT_ROOT, ".env"))),
    os.path.normcase(os.path.abspath(os.path.join(llm_service.BASE_DIR, ".env"))),
}


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@pytest.fixture
def gateway():
    return UniversalAIGateway()


def test_persist_writes_only_to_echo_env_file(gateway, isolated_env, monkeypatch):
    written = []
    real_replace = os.replace

    def _tracking_replace(src, dst):
        written.append(os.path.normcase(os.path.abspath(dst)))
        return real_replace(src, dst)

    monkeypatch.setattr(llm_service.os, "replace", _tracking_replace)

    gateway.set_api_key("sk-example-0123456789abcdef", "openai")
    gateway.connect_account("gemini", account_name="user@example.com", auth_token="AIzaSyExampleKey1234567890abcd")
    gateway.set_provider("groq")

    assert written, "expected at least one write"
    assert set(written) == {os.path.normcase(os.path.abspath(str(isolated_env)))}
    content = _read(isolated_env)
    assert "OPENAI_API_KEY=sk-example-0123456789abcdef" in content
    assert "GEMINI_ACCOUNT=user@example.com" in content
    assert "AI_PROVIDER=groq" in content


def test_comments_and_unrelated_keys_survive(gateway, isolated_env):
    isolated_env.write_text(
        "# Echo configuration\n"
        "UNRELATED=keep-me\n"
        "\n"
        "# provider below\n"
        "AI_PROVIDER=gemini\n",
        encoding="utf-8",
    )

    gateway.set_provider("openai")

    lines = _read(isolated_env).splitlines()
    assert lines[0] == "# Echo configuration"
    assert "UNRELATED=keep-me" in lines
    assert "# provider below" in lines
    assert "" in lines
    # Replaced in place, not duplicated
    assert lines.count("AI_PROVIDER=openai") == 1
    assert not any(line.startswith("AI_PROVIDER=gemini") for line in lines)
    assert lines.index("AI_PROVIDER=openai") == 4


@pytest.mark.parametrize("bad", ["abc\ndef1234567", "abc\rdef1234567", "abc\0def1234567"])
def test_newline_injection_raises(gateway, isolated_env, bad):
    isolated_env.write_text("UNRELATED=keep-me\n", encoding="utf-8")
    with pytest.raises(ValueError):
        gateway._persist_to_env("openai", api_key=bad)
    assert _read(isolated_env) == "UNRELATED=keep-me\n"


def test_remove_account_removes_only_target_key(gateway, isolated_env):
    isolated_env.write_text(
        "# keep\n"
        "GEMINI_ACCOUNT=user@example.com\n"
        "OPENAI_ACCOUNT=other@example.com\n"
        "GEMINI_API_KEY=AIzaSyExampleKey1234567890abcd\n",
        encoding="utf-8",
    )

    gateway._remove_account_from_env("gemini")

    assert _read(isolated_env) == (
        "# keep\n"
        "OPENAI_ACCOUNT=other@example.com\n"
        "GEMINI_API_KEY=AIzaSyExampleKey1234567890abcd\n"
    )


def test_update_model_config_without_key_does_not_rewrite_key(gateway, isolated_env):
    isolated_env.write_text("OPENAI_API_KEY=sk-existing-0123456789\n", encoding="utf-8")
    gateway.update_model_config(provider="openai", model="gpt-6.1-terra")
    content = _read(isolated_env)
    assert "OPENAI_API_KEY=sk-existing-0123456789" in content
    assert content.count("OPENAI_API_KEY=") == 1


def test_real_path_never_used_while_echo_env_file_set(gateway, isolated_env):
    assert llm_service.env_file_path() == str(isolated_env)
    assert os.path.normcase(os.path.abspath(gateway._env_path())) not in REAL_PATHS


def test_explicit_env_file_argument_wins(tmp_path, isolated_env):
    explicit = tmp_path / "explicit.env"
    gw = UniversalAIGateway(env_file=str(explicit))
    gw.set_provider("deepseek")
    assert "AI_PROVIDER=deepseek" in _read(explicit)
    assert not isolated_env.exists()


def test_load_env_files_disabled_by_flag(tmp_path, monkeypatch):
    env = tmp_path / "flag.env"
    env.write_text("ECHO_TEST_SENTINEL=loaded\n", encoding="utf-8")
    monkeypatch.setenv("ECHO_ENV_FILE", str(env))
    monkeypatch.delenv("ECHO_TEST_SENTINEL", raising=False)

    monkeypatch.setenv("ECHO_LOAD_DOTENV", "0")
    llm_service.load_env_files()
    assert "ECHO_TEST_SENTINEL" not in os.environ

    monkeypatch.setenv("ECHO_LOAD_DOTENV", "1")
    monkeypatch.setattr(llm_service, "BASE_DIR", str(tmp_path / "no-legacy"))
    llm_service.load_env_files()
    assert os.environ.get("ECHO_TEST_SENTINEL") == "loaded"
    monkeypatch.delenv("ECHO_TEST_SENTINEL")
