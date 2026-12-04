"""Обязательный тест 1 — скелет (docs/development.md, раздел 6).

Пока парсер и анализ — заглушки, тест помечен xfail(strict=True).
Когда реализация заработает, тест «неожиданно пройдёт» и упадёт:
тогда снимите маркер xfail. Удалять или ослаблять тест нельзя.
"""

import pytest

from tests.conftest import analyze, upload

HEADER = (
    "created_for_testing: true\n"
    "Обозначение: {designation}\n"
    "Наименование: Регламент контроля образцов\n"
    "Тип документа: регламент\n"
    "Редакция: 1\n"
    "Дата редакции: 01.03.2026\n"
    "Источник: синтетический документ, создан для тестирования\n\n"
)


def _write(tmp_path, name, designation, clause, length):
    text = HEADER.format(designation=designation) + (
        f"1 Требования\n{clause} Длина образца К должна составлять ровно "
        f"{length}.\n"
    )
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.xfail(
    strict=True, reason="заглушки parse_document/extract_claims/analyze"
)
def test_two_regulations_conflict_goes_to_expert(client, tmp_path):
    first = _write(tmp_path, "a.txt", "Р-1", "1.1", "5 мм")
    second = _write(tmp_path, "b.txt", "Р-2", "1.2", "7 мм")
    upload(client, [first, second])
    run = analyze(client)
    findings = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    assert len(findings) == 1
    finding = findings[0]
    assert finding["verdict"] == "conflict"
    assert finding["resolution"]["requires_expert"] is True
    clauses = {
        finding["claim_a"]["span"]["clause"],
        finding["claim_b"]["span"]["clause"],
    }
    assert clauses == {"1.1", "1.2"}


@pytest.mark.xfail(
    strict=True, reason="заглушки parse_document/extract_claims/analyze"
)
def test_equal_after_unit_conversion_is_compatible(client, tmp_path):
    first = _write(tmp_path, "a.txt", "Р-1", "1.1", "5 мм")
    second = _write(tmp_path, "b.txt", "Р-2", "1.2", "0,5 см")
    upload(client, [first, second])
    run = analyze(client)
    findings = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    assert [f["verdict"] for f in findings] == ["compatible"]
    assert findings[0]["subtype"] == "equal_after_conversion"
