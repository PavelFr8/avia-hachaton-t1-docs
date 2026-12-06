"""Оценка числовых расхождений в снимке задания организатора."""

import datetime as dt
import json

import pytest

from sbornik.domain.models import (
    AnalysisRun,
    Document,
    Finding,
    ParsedDocument,
)
from sbornik.settings import REPO_DIR


@pytest.fixture
def pack(container):
    key = json.loads((REPO_DIR / "eval/expert-pack/gold.json").read_bytes())
    # Model stored snapshots using only the public short annotated values
    # at their original offsets. Do not copy the organizer's private files.
    parsed = []
    for i, record in enumerate(key["documents"]):
        document = Document(
            doc_id=f"DOC-{i:03d}",
            file_name=f"переименован-{i}.md",
            format="md",
            sha256=record["sha256"],
            version_date=dt.date(2026, 1, 1),
        )
        text = ""
        for fact in key["facts"]:
            if fact["file"] == record["file"]:
                text += "\n" * (fact["line"] - 1 - text.count("\n"))
                text = text.ljust(fact["quote_start"]) + fact["quote"]
        parsed.append(
            ParsedDocument(
                document=document, source_text=text, blocks=[], clauses=[]
            )
        )
    run = AnalysisRun(
        run_id="RUN-0001",
        status="done",
        created_at=container.clock.now(),
        finished_at=container.clock.now(),
        analysis_date=dt.date(2026, 12, 6),
        llm_mode="off",
        doc_ids=[p.document.doc_id for p in parsed],
    )
    container.repository.save_run(run)
    return key, parsed, run


def test_organizer_metrics_count_the_snapshot(client, container, pack):
    key, parsed, run = pack
    docs = [p.document for p in parsed]
    repo = container.repository
    repo.save_results(run.run_id, docs, [], [], parsed)

    def report():
        response = client.get(
            "/api/admin/metrics", params={"run_id": run.run_id}
        )
        response.raise_for_status()
        return response.json()["run_benchmark"]

    empty = report()
    assert empty is not None
    assert empty["source_kind"] == "organizer_pack"
    assert (empty["tp"], empty["fp"], empty["fn"]) == (0, 0, 20)

    rows = json.loads(
        (REPO_DIR / "contracts/findings.sample.json").read_bytes()
    )
    card = next(row for row in rows if row["verdict"] == "conflict")
    card["run_id"] = run.run_id
    by_file = {r["file"]: d for r, d in zip(key["documents"], docs)}
    facts = {f["id"]: f for f in key["facts"]}
    pair = key["pairs"][0]
    for side, fact_id in (
        ("claim_a", pair["right"]),
        ("claim_b", pair["left"]),
    ):
        fact = facts[fact_id]
        doc = by_file[fact["file"]]
        claim = card[side]
        claim["doc_id"] = doc.doc_id
        claim["span"].update(
            doc_id=doc.doc_id,
            start=fact["quote_start"],
            end=fact["quote_end"],
            quote=fact["quote"],
            clause=fact["clause"],
            clause_label="п. " + fact["clause"],
        )
        claim["value"].update(
            low=None, high=fact["value"], unit=fact["unit"], raw=fact["quote"]
        )
    finding = Finding.model_validate(card)
    repo.save_results(
        run.run_id,
        docs,
        [],
        [finding, finding.model_copy(update={"finding_id": "FND-0999"})],
        parsed,
    )
    result = report()
    assert (result["tp"], result["fp"], result["fn"]) == (1, 1, 19)
    hit = next(case for case in result["cases"] if case["outcome"] == "tp")
    for side in ("left", "right"):
        source = hit[side]
        doc = next(d for d in docs if d.sha256 == source["sha256"])
        assert source["file"] == doc.file_name
        response = client.get(source["url"])
        assert response.status_code == 200 and run.run_id in source["url"]
        assert source["quote"] in response.json()["source_text"]

    def ask(text):
        return client.post(
            "/api/help/ask", json={"question": text, "run_id": run.run_id}
        ).json()["answer"]

    answer = ask("Какова точность и полнота этой проверки?")
    assert (
        "расхождени" in answer and "1 из 2" in answer and "1 из 20" in answer
    )
    assert "отмен" not in answer
    counts = ask("Сколько числовых расхождений пропущено в этой проверке?")
    assert "Пропущено 19 из 20" in counts and "лишних карточек — 1" in counts
    assert "Противоречий: 2" in ask("Сколько конфликтов найдено?")
    assert "неизвестны" in ask("Какова точность поиска отмен?")
    assert "отменой — 0" in ask("Сколько отмен нашлось?")


def test_organizer_metrics_require_matchable_sources(client, container, pack):
    _, parsed, run = pack
    repo = container.repository

    def report():
        return client.get(
            "/api/admin/metrics", params={"run_id": run.run_id}
        ).json()["run_benchmark"]

    selected = [parsed[0], parsed[4]]
    subset = [p.document for p in selected]
    run.doc_ids = [doc.doc_id for doc in subset]
    repo.save_run(run)
    repo.save_results(run.run_id, subset, [], [], selected)
    partial = report()
    assert partial is not None and 0 < partial["fn"] < 20
    assert partial["documents"] == 2

    for changed in (
        subset[:1],
        [subset[0], subset[1].model_copy(update={"sha256": "0" * 64})],
        [subset[0], subset[1].model_copy(update={"sha256": subset[0].sha256})],
        [subset[0], subset[1].model_copy(update={"metadata_edited": True})],
    ):
        repo.save_results(run.run_id, changed, [], [], selected)
        assert report() is None

    for snapshots in (
        selected[:1],
        [
            selected[0],
            selected[1].model_copy(update={"source_text": "old parser"}),
        ],
    ):
        repo.save_results(run.run_id, subset, [], [], snapshots)
        assert report() is None
    repo.save_results(run.run_id, subset, [], [], selected)
    repo.save_run(
        run.model_copy(update={"analysis_date": dt.date(2001, 1, 1)})
    )
    assert report() is None
