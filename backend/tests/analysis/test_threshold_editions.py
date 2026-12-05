from datetime import date
from pathlib import Path

import pytest

from sbornik.adapters.exporters.json_export import export_judge
from sbornik.adapters.parsers.office import _assemble, Segment
from sbornik.domain.analysis import analyze
from sbornik.domain.extraction import extract_claims, load_lexicons
from sbornik.domain.models import AnalysisSettings, ParsedDocument

LEXICONS = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")


def source(
    doc_id,
    edition,
    threshold,
    *,
    issuer="Линия",
    code="РД 71-06",
    clause=None,
    cover=None,
):
    cover = cover or f"ПРАВИЛА ПЕРЕВОЗКИ\nАО «{issuer}»\n{code}"
    footer = f"Издание №{edition} Дата издания 15.03.202{edition} Страница"
    clause = clause or (
        "8.5 Вынужденным отказом пассажира от перевозки признаётся "
        "отказ в случае:\n— задержки рейса, указанного в билете"
        + (", " + threshold if threshold else "")
        + ";"
    )
    pages = [cover, clause + "\n" + footer + " 2", footer + " 3"]
    return ParsedDocument.model_validate(
        _assemble(
            Path(doc_id + ".pdf"),
            doc_id,
            "\n\n".join(pages).encode(),
            [Segment(page, n) for n, page in enumerate(pages, 1)],
            [],
        )
    )


def compare(left, right, day=date(2026, 12, 5), *, all_claims=False):
    docs = [left.document, right.document]
    claims = [
        c
        for d in (left, right)
        for c in extract_claims(d, LEXICONS, None)
        if all_claims
        or c.extraction_method
        in {"rule:passenger_refusal", "rule:printed_edition"}
    ]
    assert len(claims) >= 2
    settings = AnalysisSettings(run_id="RUN-0001", analysis_date=day)
    findings = analyze(docs, claims, settings, None)
    return findings, export_judge(docs, claims, findings)["findings"]


@pytest.mark.parametrize("swapped", [False, True])
@pytest.mark.parametrize("removed", [False, True])
def test_identify_changed_threshold_without_assuming_effective_date(
    swapped, removed
):
    wording = "не менее чем на два часа"
    old = source(
        "DOC-002" if swapped else "DOC-001", 2, wording if removed else ""
    )
    new = source(
        "DOC-001" if swapped else "DOC-002", 4, "" if removed else wording
    )
    [card], [row] = compare(old, new)
    assert (card.verdict, card.subtype, card.type) == (
        "version",
        "edition_change",
        "numeric",
    )
    assert card.resolution.requires_expert
    assert card.resolution.winner_doc_id is None
    assert card.stale_edition_of is None and card.proposal is None
    assert (
        "15.03.2022" in card.explanation and "15.03.2024" in card.explanation
    )
    assert (
        wording in row["unification"]
        and "порог не указан" in row["unification"]
    )
    docs = {d.document.doc_id: d for d in [old, new]}
    assert {s.doc_id for s in card.supporting_spans} == set(docs)
    for span in [card.claim_a.span, card.claim_b.span, *card.supporting_spans]:
        assert (
            span.quote == docs[span.doc_id].source_text[span.start : span.end]
        )
    assert set(row) == {
        "doc_a",
        "doc_b",
        "section_a",
        "section_b",
        "object",
        "type",
        "rule_applied",
        "unification",
        "quote_a",
        "quote_b",
    }


@pytest.mark.parametrize(
    ("other", "day"),
    [
        ({"issuer": "Горизонт"}, date(2026, 12, 5)),
        ({"code": "РД 71-09"}, date(2026, 12, 5)),
        ({}, date(2023, 12, 5)),
        ({"edition": 2}, date(2026, 12, 5)),
    ],
)
def test_require_matching_issuer_family_and_known_issues(other, day):
    old = source("DOC-001", 2, "")
    fields = {
        "edition": 4,
        "threshold": "более чем на сорок пять минут",
        **other,
    }
    new = source("DOC-002", **fields)
    cards, _ = compare(old, new, day)
    assert not any(c.verdict == "version" for c in cards)


def test_two_printed_limits_do_not_establish_the_effective_edition():
    clause = "7.1 Давление зарядки гидроаккумулятора ГА-12 — не более "
    old = source("DOC-002", 2, "", clause=clause + "40 Па.")
    new = source("DOC-001", 4, "", clause=clause + "45 Па.")
    cards, rows = compare(old, new, all_claims=True)
    [card] = [c for c in cards if c.verdict == "version"]
    assert (
        card.resolution.winner_doc_id is None
        and card.resolution.requires_expert
    )
    future_cards, _ = compare(old, new, day=date(2023, 5, 1), all_claims=True)
    assert not any(c.verdict == "version" for c in future_cards)
    assert card.stale_edition_of is None and card.proposal is None
    assert "40" in card.explanation and "45" in card.explanation
    assert any(
        "40" in row["unification"] and "45" in row["unification"]
        for row in rows
    )


def test_confirmed_supersession_uses_only_effective_evidence():
    old = source("DOC-001", 2, "")
    new = source("DOC-002", 4, "не менее чем на два часа")
    new.document.supersedes = ["РД 71-06 ред. 2"]
    [unverified], _ = compare(old, new)
    assert unverified.resolution.winner_doc_id is None
    new.document.effective_date = date(2026, 11, 1)
    [card], _ = compare(old, new)
    assert card.resolution.rule == "explicit_supersede"
    assert card.resolution.winner_doc_id == new.document.doc_id
    [future], _ = compare(old, new, day=date(2026, 10, 31))
    assert future.resolution.winner_doc_id is None


@pytest.mark.parametrize(
    ("cover_old", "cover_new", "expect_shared"),
    [
        ("РД 71-06\nАО «Альфа»", "РД 71-06\nАО «Бета»", False),
        (
            "Издатель: АО «Альфа»\nЗаказчик:\nАО «Клиент»\nРД 71-06",
            "Издатель: АО «Бета»\nЗаказчик:\nАО «Клиент»\nРД 71-06",
            False,
        ),
        ("АО «Линия»\nРД 71-06", 'АО "Линия"\nРД 71-06', True),
        ("РД 71-06", "РД 71-06", False),
    ],
)
def test_publisher_of_local_numeric_limits(
    cover_old, cover_new, expect_shared
):
    clause = "6.3 Давление зарядки гидроаккумулятора ГА-12 — не более "
    old = source("DOC-001", 2, "", cover=cover_old, clause=clause + "40 Па.")
    new = source("DOC-002", 4, "", cover=cover_new, clause=clause + "45 Па.")
    cards, _ = compare(old, new, all_claims=True)
    assert bool([c for c in cards if c.verdict == "version"]) == expect_shared
    assert all(c.resolution.winner_doc_id is None for c in cards)
    if expect_shared:
        [card] = [c for c in cards if c.verdict == "version"]
        quotes = [s.quote for s in card.supporting_spans if s.page == 2]
        assert any("Дата издания 15.03.2022" in q for q in quotes)
        assert any("Дата издания 15.03.2024" in q for q in quotes)


def test_scoped_limit_does_not_replace_general_limit_on_an_issue_date():
    clause = "давление зарядки гидроаккумулятора ГА-12 — не более "
    old = source("DOC-001", 2, "", clause="7.1 " + clause + "40 Па.")
    new = source(
        "DOC-002",
        4,
        "",
        clause="7.1 При температуре наружного воздуха ниже минус 20 °C, "
        + clause
        + "45 Па.",
    )
    cards, _ = compare(old, new, all_claims=True)
    assert cards
    assert all(
        c.resolution.winner_doc_id is None and not c.proposal for c in cards
    )
