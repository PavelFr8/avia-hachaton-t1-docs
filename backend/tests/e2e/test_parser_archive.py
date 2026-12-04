"""Интеграционный тест на входах из архива контрактов парсера.

Архив `first-run-examples.zip` (ветка parsing/txt-first-run) задаёт
формат, который расходится с контрактом dev; расхождения записаны в
docs/integration-log.md. Отсюда берутся только два входных TXT —
они совместимы. Ожидания — по контракту dev и разделу 6 ТЗ: два
внутренних регламента одного уровня без явной связи → конфликт с
передачей эксперту, хотя архив предлагает правило newer_document_date.

Пока парсер и анализ — заглушки, тест помечен xfail(strict=True).
"""

from pathlib import Path

import pytest

from tests.conftest import analyze, upload

FIXTURES = Path(__file__).with_name("fixtures") / "first_run"
SEPTEMBER = FIXTURES / "september.txt"
OCTOBER = FIXTURES / "october.txt"


def _span_by_file(finding: dict, documents: list[dict]) -> dict:
    file_by_doc = {doc["doc_id"]: doc["file_name"] for doc in documents}
    spans = [finding["claim_a"]["span"], finding["claim_b"]["span"]]
    return {file_by_doc[span["doc_id"]]: span for span in spans}


@pytest.mark.xfail(
    strict=True, reason="заглушки parse_document/extract_claims/analyze"
)
def test_archive_intervals_conflict_goes_to_expert(client):
    documents = upload(client, [SEPTEMBER, OCTOBER])
    run = analyze(client)
    findings = client.get(f"/api/analyses/{run['run_id']}/findings").json()

    conflicts = [f for f in findings if f["verdict"] == "conflict"]
    assert len(conflicts) == 1
    finding = conflicts[0]
    assert finding["type"] == "dates"
    assert finding["resolution"]["requires_expert"] is True

    spans = _span_by_file(finding, documents)
    assert spans["september.txt"]["clause"] == "4.2.1"
    assert spans["october.txt"]["clause"] == "7.1.1"
    assert spans["september.txt"]["line"] == 7
    assert spans["october.txt"]["line"] == 7
    assert "12 месяцев" in spans["september.txt"]["quote"]
    assert "24 месяца" in spans["october.txt"]["quote"]

    for name, path in (("september.txt", SEPTEMBER), ("october.txt", OCTOBER)):
        text = path.read_text(encoding="utf-8")
        span = spans[name]
        assert text[span["start"] : span["end"]] == span["quote"]
