"""Cloud mode, evidence integrity and local help through the normal API."""

import json

from fastapi.testclient import TestClient
import httpx
import pytest

from sbornik.api.container import build_container
from sbornik.api.main import create_app
from sbornik.settings import AppSettings
from tests.conftest import DEMO_FILES, upload


@pytest.fixture
def offline_provider(monkeypatch):
    payloads = []
    output = {"style": "instead"}

    def respond(request):
        body = json.loads(request.content)
        payloads.append(json.loads(body["messages"][1]["content"]))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(output)}}],
            },
        )

    with httpx.Client(transport=httpx.MockTransport(respond)) as http:
        monkeypatch.setattr(httpx, "post", http.post)
        yield payloads, output


def app_client(tmp_path, mode):
    settings = AppSettings(
        _env_file=None,
        llm_mode=mode,
        data_dir=tmp_path,
        llm_model="test",
        YANDEX_API_KEY="test",
        yandex_base_url="https://test.invalid",
    )
    return TestClient(create_app(build_container(settings)))


def run(client, request):
    started = client.post(
        "/api/analyses", json={"analysis_date": "2026-12-06", **request}
    )
    started.raise_for_status()
    path = "/api/analyses/" + started.json()["run_id"]
    result = client.get(path).json()
    assert result["status"] == "done"
    return result, client.get(path + "/findings").json()


@pytest.mark.parametrize(
    ("server", "request_data", "effective"),
    [
        ("off", {"llm_mode": "online"}, "off"),
        ("off", {}, "off"),
        ("offline", {"llm_mode": "online"}, "offline"),
        ("online", {}, "off"),
        ("online", {"llm_mode": "off"}, "off"),
    ],
)
def test_server_and_request_each_limit_cloud(
    tmp_path, offline_provider, server, request_data, effective
):
    client = app_client(tmp_path, server)
    upload(client, DEMO_FILES)
    result, findings = run(client, request_data)
    assert findings
    assert result["llm_mode"] == effective
    assert not offline_provider[0]


def test_demo_allows_only_a_style_choice(tmp_path, offline_provider):
    payloads, output = offline_provider
    client = app_client(tmp_path, "online")
    upload(client, DEMO_FILES)
    _, baseline = run(client, {})
    result, styled = run(client, {"llm_mode": "online"})
    assert result["llm_mode"] == "online" and result["llm_invariance"]
    assert payloads and all(set(payload) == {"type"} for payload in payloads)
    changed = 0
    for original, current in zip(baseline, styled, strict=True):
        for field in (
            "claim_a",
            "claim_b",
            "resolution",
            "verdict",
            "recommendation",
            "explanation",
        ):
            assert original[field] == current[field]
        if current["llm_used"]:
            changed += 1
            old = original["proposal"]
            assert current["proposal"]["target_doc_id"] == old["target_doc_id"]
            assert current["proposal"]["replace_to"] == old["replace_to"]
            before, after = old["replace_from"], old["replace_to"]
            expected = f"вместо «{before}» использовать «{after}»"
            assert expected in current["proposal"]["text"]
    assert changed
    output.update(
        explanation="Вывод вымышленной комиссии https://example.invalid/",
        recommendation_text="Увеличить зазор до 7 мм.",
    )
    _, invalid = run(client, {"llm_mode": "online"})
    for original, current in zip(baseline, invalid, strict=True):
        assert current["llm_used"] is False
        for field in (
            "explanation",
            "proposal",
            "recommendation",
            "resolution",
        ):
            assert current[field] == original[field]


def test_unrecognized_bytes_and_help_stay_local(
    tmp_path, offline_provider, monkeypatch
):
    monkeypatch.setenv("HELP_LLM_MODE", "online")  # old installations
    client = app_client(tmp_path, "online")
    upload(client, DEMO_FILES)
    original = DEMO_FILES[0]
    content = (
        original.read_bytes() + "\nВымышленная тестовая строка.\n".encode()
    )
    client.post(
        "/api/documents",
        files=[("files", (original.name, content, "text/plain"))],
    ).raise_for_status()
    result, findings = run(client, {"llm_mode": "online"})
    assert findings and result["llm_mode"] == "off"
    answer = client.post(
        "/api/help/ask",
        json={
            "question": "Как скачать отчёт?",
            "history": [
                {"role": "user", "text": "Вымышленная тестовая реплика."}
            ],
        },
    ).json()
    assert answer["source"] == "faq" and answer["topic_ids"] == [
        "export_report"
    ]
    assert not offline_provider[0]


def test_online_help_routes_only_public_cues_to_current_run(
    tmp_path, offline_provider
):
    payloads, output = offline_provider
    output.clear()
    output["intent"] = "quality"
    client = app_client(tmp_path, "online")
    upload(client, DEMO_FILES)
    result, _ = run(client, {"llm_mode": "off"})
    rid = result["run_id"]

    def ask(text):
        return client.post(
            "/api/help/ask",
            json={
                "run_id": rid,
                "question": text,
                "history": [{"role": "user", "text": "PRIVATE_HISTORY_997"}],
            },
        ).json()

    direct = ask("Какова точность и полнота этой проверки?")
    assert direct["source"] == "run" and not payloads
    query = "Какая доля попаданий и промахов? PRIVATE_447"
    assert ask(query) == direct
    assert payloads == [{"signals": ["hit", "miss", "share"]}]
    metrics = client.get("/api/admin/metrics", params={"run_id": rid}).json()
    assert any(
        item["task"] == "help_answer" and item["calls"] == 1
        for item in metrics["llm"]["by_task"]
    )
    for invalid in (
        {"intent": "unknown"},
        {"intent": "pending"},
        {"intent": "invented"},
        {"intent": "quality", "answer": "Сочинённые цифры"},
    ):
        output.clear()
        output.update(invalid)
        assert ask(query)["source"] == "none"


def test_help_provider_timeout_preserves_local_fallback(tmp_path, monkeypatch):
    attempted = []

    def timeout(*args, **kwargs):
        attempted.append(True)
        raise httpx.ReadTimeout("test timeout")

    monkeypatch.setattr(httpx, "post", timeout)
    client = app_client(tmp_path, "online")
    upload(client, DEMO_FILES)
    result, _ = run(client, {"llm_mode": "off"})
    reply = client.post(
        "/api/help/ask",
        json={
            "run_id": result["run_id"],
            "question": "Какая доля попаданий и промахов?",
        },
    ).json()
    assert attempted == [True] and reply["source"] == "none"
