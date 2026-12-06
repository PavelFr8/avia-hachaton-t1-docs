from datetime import date

import pytest

from sbornik.adapters.exporters.json_export import export_judge
from sbornik.adapters.parsers import parse_document
from sbornik.domain.analysis import analyze
from sbornik.domain.extraction import extract_claims
from sbornik.domain.models import AnalysisSettings


def _inputs(
    tmp_path, container, exception, current_clause="4.3", supersedes=""
):
    old = (
        "КТ-82. Порядок выдачи\nРедакция 1. Дата выпуска 02.01.2025. "
        "Дата введения 01.02.2025.\n\n"
        "4.3. Переводной лист выдавать под обозначением ГТ-5.\n"
        "7.1. Обходной лист выдавать под обозначением КМ-6."
    )
    new = (
        "КТ-82. Порядок выдачи\nРедакция 2 / выпуск от 05 ноября 2026 года\n"
        f"{supersedes}\n"
        f"{current_clause}. Переводной лист имеет обозначение ГТ-8.\n"
        "7.1. Обходной лист имеет обозначение КМ-12."
    )
    order = (
        "ПРИКАЗ № 18 от 25 ноября 2026 года\n\n"
        "1.1. Ввести КТ-82 редакции 2 с 01.12.2026.\n"
        f"1.2. До 14.01.2027 включительно сохранить {exception} редакции 1."
    )
    instruction = (
        "3.4. Переводной лист выдавайте по пункту 4.3 редакции 1 КТ-82.\n"
        "3.5. Обходной лист выдавайте по пункту 7.1 редакции 1 КТ-82."
    )
    parsed, claims = [], []
    for i, content in enumerate([old, new, order, instruction], 1):
        p = tmp_path / f"file-{i}.txt"
        p.write_text(content)
        d = parse_document(p, f"DOC-{i:03d}")
        parsed.append(d)
        claims.extend(extract_claims(d, container.analysis.lexicons, None))
    return parsed, claims


def _findings(parsed, claims, day):
    return [
        f
        for f in analyze(
            [d.document for d in parsed],
            claims,
            AnalysisSettings(run_id="r", analysis_date=day),
            None,
        )
        if f.subtype == "outdated_reference"
    ]


def test_proposal_preserves_clause_and_replaces_only_the_edition(
    tmp_path, container
):
    parsed, claims = _inputs(tmp_path, container, "раздел 7 и приложение И")
    [f] = _findings(parsed, claims, date(2026, 12, 5))
    assert f.verdict == "version"
    assert (f.claim_a.doc_id, f.claim_a.span.clause) == ("DOC-004", "3.4")
    assert (f.claim_b.doc_id, f.claim_b.span.clause) == ("DOC-002", "4.3")
    assert f.resolution.winner_doc_id == "DOC-002"
    assert f.stale_edition_of == "DOC-001"
    assert f.proposal.replace_from == "пункту 4.3 редакции 1 КТ-82"
    assert f.proposal.replace_to == "пункту 4.3 редакции 2 КТ-82"
    assert "ГТ-8" in f.proposal.text
    supporting = {(s.doc_id, s.clause) for s in f.supporting_spans}
    assert {
        ("DOC-001", "4.3"),
        ("DOC-003", "1.1"),
        ("DOC-003", "1.2"),
    } <= supporting
    for span in (f.claim_a.span, f.claim_b.span, *f.supporting_spans):
        d = next(doc for doc in parsed if doc.document.doc_id == span.doc_id)
        assert d.source_text[span.start : span.end] == span.quote
    judge = export_judge([d.document for d in parsed], claims, [f])
    [row] = judge["findings"]
    assert len(row) == 10 and all(isinstance(v, str) for v in row.values())
    for span in f.supporting_spans:
        source = next(d for d in parsed if d.document.doc_id == span.doc_id)
        evidence = [
            line
            for line in row["rule_applied"].splitlines()
            if source.document.file_name in line and span.clause_label in line
        ]
        assert any(span.quote in line for line in evidence)
    assert row["quote_a"] == f.claim_a.span.quote
    assert row["quote_b"] == f.claim_b.span.quote
    assert row["section_a"] == "3.4" and row["section_b"] == "4.3"
    assert "ГТ-8" in row["quote_b"] and "ГТ-8" in row["unification"]


@pytest.mark.parametrize(
    ("day", "exception", "sections"),
    [
        (date(2026, 11, 30), "раздел 7", []),
        (date(2026, 12, 5), "пункт 4.3", ["3.5"]),
        (date(2027, 1, 14), "раздел 7", ["3.4"]),
        (date(2027, 1, 15), "раздел 7", ["3.4", "3.5"]),
        (date(2026, 12, 5), "раздел 70", ["3.4", "3.5"]),
    ],
)
def test_retention_and_effective_dates(
    tmp_path, container, day, exception, sections
):
    parsed, claims = _inputs(tmp_path, container, exception)
    assert [
        f.claim_a.span.clause for f in _findings(parsed, claims, day)
    ] == sections


def test_does_not_replace_reference_until_target_clause_is_verified(
    tmp_path, container
):
    parsed, claims = _inputs(
        tmp_path, container, "раздел 7", current_clause="4.4"
    )
    assert not _findings(parsed, claims, date(2026, 12, 5))


def test_partial_retention_overrides_a_general_supersedes_header(
    tmp_path, container
):
    parsed, claims = _inputs(
        tmp_path,
        container,
        "раздел 7",
        supersedes="Взамен: КТ-82 редакция 1\n",
    )
    findings = _findings(parsed, claims, date(2026, 12, 5))
    assert [
        (f.claim_a.span.clause, f.claim_b.span.clause) for f in findings
    ] == [("3.4", "4.3")]


def test_historical_description_and_negative_instruction_are_not_rewritten(
    tmp_path, container
):
    parsed, claims = _inputs(tmp_path, container, "раздел 7")
    path = tmp_path / "historical.txt"
    path.write_text(
        "6.1. Ранее переводной лист выдавали по пункту 4.3 редакции 1 КТ-82.\n"
        "6.2. Не выдавайте переводной лист по пункту 4.3 редакции 1 КТ-82."
    )
    document = parse_document(path, "DOC-005")
    parsed.append(document)
    claims.extend(extract_claims(document, container.analysis.lexicons, None))
    found = _findings(parsed, claims, date(2026, 12, 5))
    assert [f.claim_a.doc_id for f in found] == ["DOC-004"]
