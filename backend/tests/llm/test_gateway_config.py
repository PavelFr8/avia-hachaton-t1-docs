import httpx
import pytest

from sbornik.adapters.llm.gateway import build_gateway
from sbornik.adapters.telemetry.memory import InMemoryTelemetry
from sbornik.domain.analysis.help_intent import HelpIntent
from sbornik.domain.analysis.phrasing import ProposalStyle
from sbornik.domain.enums import LlmMode, LlmTask
from sbornik.settings import AppSettings


@pytest.fixture
def local_gateway_config(tmp_path, monkeypatch):
    settings_file = tmp_path / ".env"
    settings_file.write_text(
        "YANDEX_BASE_URL=https://test.invalid/v1\n"
        "YANDEX_API_KEY=test-file-key\n"
        "LLM_MODEL=test-file-model\n"
        "LLM_TIMEOUT_S=13\n",
        encoding="utf-8",
    )
    monkeypatch.setitem(AppSettings.model_config, "env_file", settings_file)
    for name in (
        "YANDEX_BASE_URL",
        "YANDEX_API_KEY",
        "OPENAI_API_KEY",
        "LLM_MODEL",
        "LLM_TIMEOUT_S",
    ):
        monkeypatch.delenv(name, raising=False)


def test_gateway_reads_documented_env_file(local_gateway_config, monkeypatch):
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        return httpx.Response(
            200,
            request=httpx.Request("POST", url),
            json={
                "choices": [{"message": {"content": '{"style":"instead"}'}}]
            },
        )

    monkeypatch.setattr(httpx, "post", post)
    gateway = build_gateway(LlmMode.ONLINE, InMemoryTelemetry())
    style = gateway.complete_json(
        LlmTask.EXPLANATION, "test", {"type": "numeric"}, ProposalStyle
    )
    assert style == ProposalStyle(style="instead")
    assert len(calls) == 1
    url, options = calls[0]
    assert url == "https://test.invalid/v1/chat/completions"
    assert options["headers"]["Authorization"] == "Bearer test-file-key"
    assert options["json"]["model"] == "test-file-model"
    assert options["timeout"] == 13
    instruction = options["json"]["messages"][0]["content"].lower()
    assert "direct" in instruction and "instead" in instruction


def test_process_config_overrides_env_file(local_gateway_config, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "test-shell-model")
    monkeypatch.setenv("OPENAI_API_KEY", "test-shell-key")
    gateway = build_gateway(LlmMode.ONLINE, InMemoryTelemetry())
    assert gateway.model == "test-shell-model"
    assert gateway.api_key.get_secret_value() == "test-shell-key"


@pytest.mark.parametrize(
    ("task", "payload"),
    [
        (LlmTask.HELP_ANSWER, {"type": "numeric"}),
        (
            LlmTask.EXPLANATION,
            {"type": "numeric", "quote": "Вымышленная цитата"},
        ),
        (LlmTask.EXPLANATION, {"type": "Вымышленное значение"}),
    ],
)
def test_gateway_rejects_free_text_and_help(
    local_gateway_config, monkeypatch, task, payload
):
    def unexpected_http(*args, **kwargs):
        pytest.fail("Gateway attempted an unapproved network call")

    monkeypatch.setattr(httpx, "post", unexpected_http)
    gateway = build_gateway(LlmMode.ONLINE, InMemoryTelemetry())
    assert gateway.complete_json(task, "test", payload, ProposalStyle) is None


@pytest.mark.parametrize(
    "payload",
    [
        {"question": "Произвольный текст"},
        {"signals": ["hit", "miss"], "history": ["Личная история"]},
        {"signals": ["hit", "miss", "DOC-123"]},
        {"signals": ["miss", "hit", "miss"]},
        {"signals": [["untrusted"], "miss"]},
    ],
)
def test_help_gateway_sends_only_fixed_semantic_cues(
    local_gateway_config, monkeypatch, payload
):
    def unexpected_http(*args, **kwargs):
        pytest.fail("Free text or an invalid list reached the provider")

    monkeypatch.setattr(httpx, "post", unexpected_http)
    gateway = build_gateway(LlmMode.ONLINE, InMemoryTelemetry())
    assert (
        gateway.complete_json(
            LlmTask.HELP_ANSWER, "help_intent_v1", payload, HelpIntent
        )
        is None
    )
