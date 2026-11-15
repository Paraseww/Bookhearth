import pytest

from app.services.llm_service import POPULAR_PROVIDERS, TASK_MODEL_ROUTING, UniversalAIGateway

TASKS = ("default", "structure_detection", "script_doctor", "voice_casting", "summary")


@pytest.fixture
def gateway(monkeypatch):
    monkeypatch.delenv("ECHO_TASK_ROUTING", raising=False)
    return UniversalAIGateway()


def test_anthropic_ids_are_current():
    assert POPULAR_PROVIDERS["anthropic"]["default_model"] == "claude-opus-5-5"
    assert POPULAR_PROVIDERS["anthropic"]["popular_models"] == ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
    all_models = [m for p in POPULAR_PROVIDERS.values() for m in p["popular_models"]]
    assert not any("gemini-1.5" in m or "claude-3" in m for m in all_models)


@pytest.mark.parametrize("pid", list(POPULAR_PROVIDERS))
def test_user_model_honoured_by_default(gateway, pid):
    gateway.active_provider_id = pid
    gateway.active_model = POPULAR_PROVIDERS[pid]["default_model"]
    for task in TASKS:
        assert gateway.resolve_model_for_task(task, pid) == gateway.active_model

    gateway.active_model = POPULAR_PROVIDERS[pid]["popular_models"][-1]
    for task in TASKS:
        assert gateway.resolve_model_for_task(task) == gateway.active_model


def test_inactive_provider_gets_its_default(gateway):
    gateway.active_provider_id = "openai"
    assert gateway.resolve_model_for_task("summary", "anthropic") == "claude-opus-5-5"


def test_routing_only_when_enabled(gateway, monkeypatch):
    gateway.active_provider_id = "anthropic"
    gateway.active_model = "claude-opus-5-5"
    assert gateway.resolve_model_for_task("summary") == "claude-opus-5-5"

    monkeypatch.setenv("ECHO_TASK_ROUTING", "1")
    assert gateway.resolve_model_for_task("summary") == "claude-haiku-5-5"
    assert gateway.resolve_model_for_task("script_doctor") == "claude-sonnet-5-5"

    # An explicit non-default choice still wins over routing.
    gateway.active_model = "claude-sonnet-5-5"
    assert gateway.resolve_model_for_task("summary") == "claude-sonnet-5-5"


@pytest.mark.parametrize("pid", list(POPULAR_PROVIDERS))
def test_every_routed_model_is_popular(gateway, monkeypatch, pid):
    monkeypatch.setenv("ECHO_TASK_ROUTING", "1")
    popular = POPULAR_PROVIDERS[pid]["popular_models"]
    for task, model in TASK_MODEL_ROUTING[pid].items():
        assert model in popular, f"{pid}/{task} -> {model}"
    gateway.active_provider_id = pid
    gateway.active_model = POPULAR_PROVIDERS[pid]["default_model"]
    for task in TASKS:
        assert gateway.resolve_model_for_task(task) in popular


def test_routing_ignores_unlisted_models(gateway, monkeypatch):
    monkeypatch.setenv("ECHO_TASK_ROUTING", "1")
    monkeypatch.setitem(TASK_MODEL_ROUTING["groq"], "summary", "retired-model")
    gateway.active_provider_id = "groq"
    gateway.active_model = POPULAR_PROVIDERS["groq"]["default_model"]
    assert gateway.resolve_model_for_task("summary") == gateway.active_model
