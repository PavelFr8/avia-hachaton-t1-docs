"""Чат «Помощь»: локальный поиск по справочным темам."""

import pytest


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
