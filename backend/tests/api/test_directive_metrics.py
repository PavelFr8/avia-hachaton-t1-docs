"""Оценка прямых отмен по снимку и размеченным оригиналам Росавиации."""

import datetime as dt
import json

import pytest

from sbornik.domain.enums import RunStatus
from sbornik.domain.models import AnalysisRun, Document, Finding
from sbornik.settings import REPO_DIR


@pytest.fixture
def snapshot(container):
    key_path = REPO_DIR / "eval/directive-quality/gold.json"
    by_id = {
        row["id"]: row for row in json.loads(key_path.read_text())["documents"]
    }
    # IDs of the original seven-PDF demonstration subset. Only two
    # directed whole-document repeals are labelled within this subset.
    docs = [
        Document(
            doc_id=f"DOC-{i:03d}",
            file_name=f"original-{i}.pdf",
            format="pdf",
            sha256=by_id[key]["sha256"],
        )
        for i, key in enumerate(
            ("D05", "D30", "D14", "D40", "D42", "D34", "D39")
        )
    ]
    run = AnalysisRun(
        run_id="RUN-0051",
        status="done",
        created_at=container.clock.now(),
        finished_at=container.clock.now(),
        analysis_date=dt.date(2026, 12, 6),
        llm_mode="off",
        doc_ids=[doc.doc_id for doc in docs],
    )
    container.repository.save_run(run)
    container.repository.save_results(run.run_id, docs, [], [])
    return run, docs


def report(client, run):
    response = client.get("/api/admin/metrics", params={"run_id": run.run_id})
    response.raise_for_status()
    return response.json()["run_benchmark"]


def test_pdf_pairs_are_scored_against_this_run(client, container, snapshot):
    run, docs = snapshot
    missing = report(client, run)
    assert (missing["tp"], missing["fp"], missing["fn"]) == (0, 0, 2)
    assert missing["documents"] == 7
    rows = json.loads(
        (REPO_DIR / "contracts/findings.sample.json").read_text()
    )
    card = next(row for row in rows if row["subtype"] == "edition_change")
    winner, stale = docs[1], docs[0]
    card.update(run_id=run.run_id, stale_edition_of=stale.doc_id)
    card["resolution"].update(
        rule="explicit_supersede", winner_doc_id=winner.doc_id
    )
    for side, doc in (("claim_a", winner), ("claim_b", stale)):
        card[side]["doc_id"] = card[side]["span"]["doc_id"] = doc.doc_id
        card[side]["span"]["quote"] = doc.file_name + " — цитата из снимка"
    f = Finding.model_validate(card)
    container.repository.save_results(
        run.run_id,
        docs,
        [],
        [f, f.model_copy(update={"finding_id": "FND-0999"})],
    )
    scored = report(client, run)
    assert (scored["tp"], scored["fp"], scored["fn"]) == (1, 1, 1)
    hit = next(case for case in scored["cases"] if case["outcome"] == "tp")
    assert hit["left"]["file"] == winner.file_name
    assert hit["left"]["sha256"] == winner.sha256
    assert hit["left"]["quote"] == f.claim_a.span.quote
    assert hit["left"]["url"].startswith("https://")
    assert hit["right"]["file"] == stale.file_name

    def ask(question):
        return client.post(
            "/api/help/ask", json={"run_id": run.run_id, "question": question}
        ).json()["answer"]

    for question in (
        "дай статистику по противоречиям",
        "Покажи разбивку находок по вердиктам",
        "Дай сводку по конфликтам",
        "Почему в разборе пар 3 строки, а противоречий 0?",
        "Сколько противоречий?",
        "Почему нет противоречий, если в документах есть отмены?",
    ):
        stats = ask(question)
        assert "Находок: 2." in stats and "Противоречий: 0." in stats
        assert "Редакция — 2" in stats
        assert "действующие одновременно" in stats
        assert "Карточек с прямой отменой — 2" in stats
        assert "подтверждено 1" in stats and "лишних карточек — 1" in stats
        assert "Пропущено 1 из 2" in stats
        assert "«Разобрать пары» — 3" in stats

    for question in (
        "Какая точность и полнота?",
        "Какова полнота поиска прямых отмен?",
    ):
        answer = ask(question)
        assert "отмен" in answer and "50%" in answer
        assert answer.count("1 из 2") == 2
        assert "F1" not in answer
        assert "TP = 1, FP = 1, FN = 1" in answer
    assert "F1" in ask("Какой F1 у этого прогона?")
    for question in (
        "Сколько отмен нашлось в этой проверке?",
        "Сколько прямых отмен мы пропустили?",
        "Сколько было лишних карточек прямой отмены?",
    ):
        answer = ask(question)
        assert "Карточек с прямой отменой — 2" in answer
        assert "подтверждено 1" in answer and "лишних карточек — 1" in answer
        assert "Пропущено 1 из 2" in answer
    # A specific source question must continue through document search.
    assert "Карточек с прямой отменой" not in ask(
        f"Сколько отмен указано в документе {winner.file_name}?"
    )
    assert "Карточек с прямой отменой" not in ask(
        "Сколько дней отводится до отмены действия?"
    )
    docs[0].sha256 = "0" * 64
    container.repository.save_results(run.run_id, docs, [], [f])
    unknown = ask("Сколько прямых отмен пропущено?")
    assert "Карточек с прямой отменой — 1" in unknown
    assert "неизвестно" in unknown and "Пропущено 0" not in unknown
    stats = ask("Дай статистику по противоречиям")
    assert "Находок: 1." in stats and "Редакция — 1" in stats
    assert "«Разобрать пары»" not in stats and "Пропущено" not in stats


def test_run_benchmark_requires_originals_and_matching_conditions(
    client, container, snapshot
):
    repo = container.repository
    run, docs = snapshot
    # Two real documents, without a labelled relation between them.
    chosen = [docs[0], docs[2]]
    run.doc_ids = [doc.doc_id for doc in chosen]
    repo.save_run(run)
    repo.save_results(run.run_id, chosen, [], [])
    empty = report(client, run)
    assert empty["documents"] == 2
    assert (empty["tp"], empty["fp"], empty["fn"]) == (0, 0, 0)
    answer = client.post(
        "/api/help/ask", json={"run_id": run.run_id, "question": "Полнота?"}
    ).json()["answer"]
    assert "не определено" in answer and "%" not in answer
    # A renamed outsider, incomplete snapshots, changes of status/date,
    # and explicitly modified metadata cannot reuse this subset's labels.
    for modified in (
        [chosen[0], chosen[1].model_copy(update={"sha256": "0" * 64})],
        [chosen[0], chosen[1].model_copy(update={"metadata_edited": True})],
        chosen[:1],
    ):
        repo.save_results(run.run_id, modified, [], [])
        assert report(client, run) is None
    repo.save_results(run.run_id, chosen, [], [])
    for change in (
        {"status": RunStatus.FAILED},
        {"analysis_date": dt.date(2001, 1, 1)},
    ):
        repo.save_run(run.model_copy(update=change))
        assert report(client, run) is None
