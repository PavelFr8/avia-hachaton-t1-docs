"""Чат «Помощь»: локальный поиск по справочным темам."""

import pytest

from tests.conftest import ANALYSIS_DATE, analyze, DEMO_FILES, upload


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
        ("Сюда можно закинуть скан в пдф?", "formats"),
        ("Хочу выгрузить итоги проверки в ворд", "export_report"),
        ("Как начать сравнение загруженных файлов?", "run_analysis"),
        ("У меня таблица эксель, вы её прочитаете?", "formats"),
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


def ask(client, question, **context):
    response = client.post(
        "/api/help/ask", json={"question": question, **context}
    )
    response.raise_for_status()
    return response.json()["answer"]


def test_ask_answers_from_each_run_snapshot(client):
    docs = upload(client, DEMO_FILES)
    first = analyze(client)["run_id"]
    second = client.post(
        "/api/analyses",
        json={"doc_ids": [docs[1]["doc_id"]], "analysis_date": ANALYSIS_DATE},
    ).json()["run_id"]
    for doc in docs:
        client.delete("/api/documents/" + doc["doc_id"]).raise_for_status()

    for run_id in (first, second):
        counts = client.get("/api/analyses/" + run_id).json()["counts"]
        answer = ask(client, f"Что в итоге обнаружилось в {run_id}?")
        assert run_id in answer
        assert f"Находок: {counts['findings']}" in answer
        documents = ask(client, f"Какие файлы вошли в {run_id}?")
        assert docs[1]["file_name"] in documents
        assert (docs[0]["file_name"] in documents) == (run_id == first)

    evidence = ask(client, f"{first}, какой допустимый люфт по НТО-11?")
    assert "суммарный угловой или линейный зазор" in evidence
    assert docs[0]["file_name"] in evidence
    assert docs[1]["file_name"] not in evidence
    for question in (
        "Как в НТО-11 определяется люфт?",
        "Что под люфтом понимается в НТО-11?",
    ):
        reply = ask(client, question, run_id=first)
        assert "суммарный угловой или линейный зазор" in reply
        assert docs[1]["file_name"] not in reply
    period = ask(
        client, "Сколько месяцев между осмотрами стойки шасси?", run_id=first
    )
    assert "12 месяцев" in period and "24 месяца" in period
    quality = ask(
        client, "Какая точность и полнота у этой проверки?", run_id=second
    )
    assert "эталон" in quality and "%" not in quality
    absent = ask(client, f"{second}, что сказано о калибровке барометра?")
    assert "барометр" not in absent or "не наш" in absent.lower()
    assert "не наш" in absent.lower()


def test_ask_explains_finding_and_follows_up_from_the_same_run(set_a_run):
    client, run, findings, docs = set_a_run
    finding = next(f for f in findings if f["proposal"])
    question = f"{run['run_id']} — объясни {finding['finding_id']}"
    answer = ask(client, question)
    assert finding["resolution"]["reason"] in answer
    assert finding["claim_a"]["span"]["quote"] in answer
    assert finding["claim_b"]["span"]["quote"] in answer
    followup = ask(
        client,
        "А что предлагается поменять?",
        history=[{"role": "user", "text": question}],
    )
    assert finding["proposal"]["text"] in followup
    assert run["run_id"] in followup


def test_unknown_explicit_id_never_uses_another_run(set_a_run):
    client, run, findings, docs = set_a_run
    answer = ask(client, "Объясни находку FND-9999 проверки RUN-9999")
    assert "RUN-9999" in answer
    assert run["run_id"] not in answer
    assert "не найден" in answer.lower()


def test_context_fields_answer_card_and_free_questions(set_a_run):
    client, run, findings, docs = set_a_run
    finding = next(f for f in findings if f["proposal"])
    context = {"run_id": run["run_id"], "finding_id": finding["finding_id"]}
    answer = client.post(
        "/api/help/ask", json={"question": "На каком основании?", **context}
    ).json()
    assert answer["source"] == "run"
    assert finding["resolution"]["reason"] in answer["answer"]
    assert "отчёт" in ask(client, "Как скачать отчёт?", **context)
    assert "не наш" in ask(client, "А почему небо голубое?", **context).lower()
    conflicts = [f for f in findings if f["verdict"] == "conflict"]
    listing = ask(client, "Какие конфликты вы нашли?", run_id=run["run_id"])
    assert conflicts[0]["finding_id"] in listing
    assert f"Противоречий: {len(conflicts)}" in listing


def test_followup_does_not_reuse_finding_from_another_run(set_a_run):
    client, first, findings, docs = set_a_run
    second = analyze(client)["run_id"]
    reply = ask(
        client,
        "А на каком основании?",
        run_id=second,
        history=[
            {
                "role": "assistant",
                "text": f"{first['run_id']} — {findings[0]['finding_id']}",
            },
        ],
    )
    assert findings[0]["finding_id"] not in reply


def test_suggested_questions_and_decision_counts_use_run_data(set_a_run):
    client, run, findings, docs = set_a_run
    run_id = run["run_id"]
    finding = next(f for f in findings if f["proposal"])
    context = {"run_id": run_id, "finding_id": finding["finding_id"]}
    client.post(
        f"/api/analyses/{run_id}/findings/{finding['finding_id']}/decisions",
        json={"action": "accept"},
    ).raise_for_status()
    assert docs[0]["file_name"] in ask(
        client, "Какие документы сравнивались?", run_id=run_id
    )
    conflicts = sum(f["verdict"] == "conflict" for f in findings)
    assert f"Противоречий: {conflicts}" in ask(
        client, "Сколько противоречий найдено?", run_id=run_id
    )
    assert f"Противоречий: {conflicts}" in ask(
        client, "Сколько расхождений в этой проверке?", **context
    )
    pending = ask(client, "Какие находки ещё требуют решения?", run_id=run_id)
    assert next(f["finding_id"] for f in findings if f != finding) in pending
    assert finding["finding_id"] not in pending
    assert "Принято: 1" in ask(client, "А сколько принято?", **context)
    assert "Отклонено: 0" in ask(client, "А сколько отклонено?", **context)
    assert finding["resolution"]["reason"] in ask(
        client, "Почему возникло расхождение?", **context
    )
    assert finding["claim_b"]["span"]["quote"] in ask(
        client, "Какие пункты сравнивались?", **context
    )
    assert finding["proposal"]["text"] in ask(
        client, "Какую правку предлагает система?", **context
    )


def test_answers_run_quality_and_elapsed_time(set_a_run):
    client, run, _, _ = set_a_run
    run_id = run["run_id"]
    expected = client.get(
        "/api/admin/metrics", params={"run_id": run_id}
    ).json()["run_quality"]["overall"]
    result = ask(
        client, "Какая точность и полнота у этой проверки?", run_id=run_id
    )
    for metric in ("tp", "fp", "fn"):
        assert f"{metric.upper()} = {expected[metric]}" in result
    assert "учебным эталоном" in result
    assert "100%" in result
    direct = ask(client, "Какова полнота поиска прямых отмен?", run_id=run_id)
    assert "неизвестны" in direct and "%" not in direct
    assert "0 с" in ask(client, "Сколько времени занял анализ?", run_id=run_id)


def test_custom_source_search_matches_case_and_file_name(client):
    client.post(
        "/api/documents",
        files=[
            (
                "files",
                (
                    "методика.md",
                    (
                        "# Ширина\n\nШирина футляра — 12 мм.\n\n"
                        "## Высота футляра — 27 мм"
                    ).encode(),
                    "text/markdown",
                ),
            )
        ],
    ).raise_for_status()
    run = analyze(client)
    result = ask(
        client,
        "Какую ширину футляра задаёт методика.md?",
        run_id=run["run_id"],
    )
    assert "Ширина футляра — 12 мм." in result
    assert "методика.md" in result
    assert "«Ширина»" not in result and "«# Ширина»" not in result
    height = ask(client, "Какова высота футляра?", run_id=run["run_id"])
    assert "27 мм" in height
