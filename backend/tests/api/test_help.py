"""Чат «Помощь»: ответ модели и запасной поиск по темам."""

import pytest

from sbornik.adapters.llm.gateway import YandexGateway
from sbornik.api.container import build_container
from sbornik.application.help import (
    HelpLlmOutput,
    HelpService,
    NO_ANSWER_TEXT,
)
from sbornik.domain.enums import HelpSource, LlmMode, LlmTask
from sbornik.domain.models import HelpQuestion, HelpTopic, HelpTurn
from sbornik.settings import AppSettings

TOPICS = [
    HelpTopic(
        topic_id="export_report",
        question="Как скачать отчёт?",
        answer="Отчёт скачивается в JSON, HTML или DOCX.",
    ),
    HelpTopic(
        topic_id="formats",
        question="Какие форматы файлов поддерживаются?",
        answer="TXT, DOCX, PDF с текстовым слоем и XLSX.",
    ),
]


class FakeGateway:
    def __init__(self, result: HelpLlmOutput | None) -> None:
        self.result = result
        self.calls: list[dict] = []

    def complete_json(self, task, prompt_version, payload, schema):
        self.calls.append(
            {
                "task": task,
                "prompt_version": prompt_version,
                "payload": payload,
                "schema": schema,
            }
        )
        return self.result


def _ask(service: HelpService, text: str = "Как скачать отчёт?"):
    return service.ask(HelpQuestion(question=text))


def test_topics_endpoint_lists_topics(client):
    response = client.get("/api/help/topics")

    assert response.status_code == 200
    topics = response.json()
    assert len(topics) >= 12
    ids = [item["topic_id"] for item in topics]
    assert len(set(ids)) == len(ids)
    for item in topics:
        assert item["topic_id"].strip()
        assert item["question"].strip()
        assert item["answer"].strip()


def test_ask_without_llm_uses_faq(client):
    response = client.post(
        "/api/help/ask", json={"question": "Как скачать отчёт?"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "faq"
    assert "export_report" in body["topic_ids"]


def test_ask_off_topic_finds_nothing(client):
    response = client.post(
        "/api/help/ask", json={"question": "Какая завтра погода?"}
    )

    assert response.status_code == 200
    assert response.json() == {
        "answer": (
            "Не нашёл ответа. Переформулируйте вопрос или откройте "
            "раздел «Помощь»."
        ),
        "source": "none",
        "topic_ids": [],
    }


@pytest.mark.parametrize(
    "body",
    [
        {"question": ""},
        {"question": "   "},
        {"question": "а" * 501},
        {
            "question": "Как?",
            "history": [{"role": "user", "text": "я" * 1201}],
        },
        {},
    ],
)
def test_ask_rejects_bad_question(client, body):
    assert client.post("/api/help/ask", json=body).status_code == 422


def test_llm_answer_is_accepted_and_unknown_topics_dropped():
    gateway = FakeGateway(
        HelpLlmOutput(
            answer="Нажмите «Скачать отчёт».",
            topic_ids=["export_report", "no_such_topic"],
        )
    )

    answer = _ask(HelpService(TOPICS, gateway))

    assert answer.source == HelpSource.LLM
    assert answer.answer == "Нажмите «Скачать отчёт»."
    assert answer.topic_ids == ["export_report"]


@pytest.mark.parametrize("text", ["", "   \n", "я" * 1201])
def test_bad_llm_answer_falls_back_to_faq(text):
    gateway = FakeGateway(HelpLlmOutput(answer=text, topic_ids=[]))

    answer = _ask(HelpService(TOPICS, gateway))

    assert answer.source == HelpSource.FAQ
    assert answer.topic_ids == ["export_report"]
    assert answer.answer == TOPICS[0].answer


def test_llm_answer_of_max_length_is_accepted():
    gateway = FakeGateway(HelpLlmOutput(answer="я" * 1200, topic_ids=[]))

    assert _ask(HelpService(TOPICS, gateway)).source == HelpSource.LLM


def test_gateway_none_falls_back_to_faq():
    answer = _ask(HelpService(TOPICS, FakeGateway(None)))

    assert answer.source == HelpSource.FAQ
    assert answer.topic_ids == ["export_report"]


def test_gateway_none_and_no_match_gives_none():
    answer = _ask(
        HelpService(TOPICS, FakeGateway(None)), "Какая завтра погода?"
    )

    assert answer.source == HelpSource.NONE
    assert answer.answer == NO_ANSWER_TEXT
    assert answer.topic_ids == []


def test_payload_has_only_question_history_and_topics():
    gateway = FakeGateway(HelpLlmOutput(answer="Ок", topic_ids=[]))
    question = HelpQuestion(
        question="Как скачать отчёт?",
        history=[HelpTurn(role="user", text="Привет")],
    )

    HelpService(TOPICS, gateway).ask(question)

    (call,) = gateway.calls
    assert call["task"] == LlmTask.HELP_ANSWER
    assert call["prompt_version"] == "help_v1"
    assert call["schema"] is HelpLlmOutput
    payload = call["payload"]
    assert set(payload) == {"question", "history", "topics"}
    assert payload["question"] == "Как скачать отчёт?"
    assert payload["history"] == [{"role": "user", "text": "Привет"}]
    assert payload["topics"] == [item.model_dump() for item in TOPICS]


@pytest.mark.parametrize(
    ("text", "topic_id"),
    [
        ("Что такое вердикт?", "verdicts"),
        ("Что означают вердикты", "verdicts"),
        ("Как скачать отчёт?", "export_report"),
        ("Как попробовать демо на примере", "demo_set"),
        ("как собрать черновик", "draft_edition"),
        ("правила R1-R6", "selection_rules"),
        ("Как принять правку?", "decisions"),
        ("Как изменить правку?", "decisions"),
        ("Где мои проверки?", "history_journal"),
        ("Что такое редакция?", "verdicts"),
        ("Где посмотреть метрики?", "metrics"),
        ("Сохраняются ли результаты после перезапуска?", "limitations"),
        ("Что такое голден-сет?", "demo_set"),
        ("Как экспортировать?", "export_report"),
        ("Что делает LLM?", "llm_modes"),
    ],
)
def test_faq_ranks_topic_by_question(client, text, topic_id):
    body = client.post("/api/help/ask", json={"question": text}).json()

    assert body["source"] == "faq"
    assert body["topic_ids"] == [topic_id]


@pytest.mark.parametrize(
    "text", ["Как?", "Какая завтра погода?", "Как приготовить борщ?"]
)
def test_faq_ignores_stop_words_and_off_topic(client, text):
    body = client.post("/api/help/ask", json={"question": text}).json()

    assert body["source"] == "none"
    assert body["topic_ids"] == []


def test_duplicate_llm_topic_ids_are_merged():
    gateway = FakeGateway(
        HelpLlmOutput(
            answer="Ок", topic_ids=["formats", "export_report", "formats"]
        )
    )

    answer = _ask(HelpService(TOPICS, gateway))

    assert answer.topic_ids == ["formats", "export_report"]


def _settings(tmp_path, **modes) -> AppSettings:
    return AppSettings(
        _env_file=None,
        data_dir=tmp_path / "data",
        eval_results=tmp_path / "latest.json",
        **modes,
    )


def test_help_llm_mode_is_separate_from_analysis(tmp_path):
    settings = _settings(
        tmp_path, llm_mode=LlmMode.OFF, help_llm_mode=LlmMode.ONLINE
    )

    gateway = build_container(settings).help._gateway

    assert isinstance(gateway, YandexGateway)
    assert gateway.mode == LlmMode.ONLINE


def test_help_llm_mode_defaults_to_llm_mode(tmp_path):
    settings = _settings(tmp_path, llm_mode=LlmMode.OFF)

    assert build_container(settings).help._gateway is None
