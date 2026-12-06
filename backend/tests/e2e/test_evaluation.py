"""Оценка качества по gold.json (docs/contract.md, раздел 7)."""

import datetime as dt

from sbornik.application.evaluation import evaluate_run, run_dataset
from sbornik.domain.enums import ContradictionType
from tests.conftest import FixedClock, SET_A_DIR

AT = dt.datetime(2026, 12, 6, 10, 0, tzinfo=dt.timezone.utc)


def _span(doc_id, clause, start=0, end=1, quote="Т"):
    return {
        "doc_id": doc_id,
        "clause": clause,
        "start": start,
        "end": end,
        "quote": quote,
    }


def _finding(verdict, subtype, kind, left, right):
    return {
        "verdict": verdict,
        "subtype": subtype,
        "type": kind,
        "claim_a": {"doc_id": left[0], "span": _span(*left)},
        "claim_b": {"doc_id": right[0], "span": _span(*right)},
        "supporting_spans": [],
    }


DOCUMENTS = {"DOC-1": "a.txt", "DOC-2": "b.txt"}
TEXTS = {"DOC-1": "Текст", "DOC-2": "Текст"}
GOLD = [
    {
        "scenario": "G1",
        "verdict": "conflict",
        "subtype": "limits_differ",
        "type": "numeric",
        "claims": [
            {"file": "a.txt", "clause": "1.1"},
            {"file": "b.txt", "clause": "2.1"},
        ],
    },
    {
        "scenario": "G2",
        "verdict": "version",
        "subtype": "edition_change",
        "type": "reference",
        "claims": [
            {"file": "a.txt", "clause": "3.1"},
            {"file": "b.txt", "clause": "3.1"},
        ],
    },
    {
        "scenario": "G3",
        "verdict": "compatible",
        "subtype": "disjoint_scope",
        "type": "numeric",
        "claims": [
            {"file": "a.txt", "clause": "4.1"},
            {"file": "b.txt", "clause": "4.2"},
        ],
    },
]


def test_match_ignores_pair_order_and_requires_verdict():
    findings = [
        # пара в обратном порядке, вердикт совпал → TP
        _finding(
            "conflict",
            "incompatible",
            "numeric",
            ("DOC-2", "2.1"),
            ("DOC-1", "1.1"),
        ),
        # version с другим подтипом → не совпало: FN для G2 и FP
        _finding(
            "version",
            "outdated_reference",
            "reference",
            ("DOC-1", "3.1"),
            ("DOC-2", "3.1"),
        ),
        # ложный конфликт на ловушке G3 → FN и FP
        _finding(
            "conflict",
            "incompatible",
            "numeric",
            ("DOC-1", "4.1"),
            ("DOC-2", "4.2"),
        ),
    ]
    report = evaluate_run(
        "set_B", findings, DOCUMENTS, TEXTS, GOLD, None, AT, "abc"
    )
    assert (report.overall.tp, report.overall.fp, report.overall.fn) == (
        1,
        2,
        2,
    )
    assert report.overall.precision == round(1 / 3, 4)
    assert report.overall.recall == round(1 / 3, 4)
    numeric = next(
        q for q in report.per_type if q.type is ContradictionType.NUMERIC
    )
    assert (numeric.tp, numeric.fp, numeric.fn) == (1, 1, 1)
    assert report.compatible_accuracy == 0.0
    assert report.version_accuracy == 0.0
    assert report.commit == "abc"


def test_citation_exactness_counts_every_span():
    good = _finding(
        "conflict",
        "limits_differ",
        "numeric",
        ("DOC-1", "1.1", 0, 5, "Текст"),
        ("DOC-2", "2.1", 0, 5, "Текст"),
    )
    bad = _finding(
        "compatible",
        "disjoint_scope",
        "numeric",
        ("DOC-1", "4.1", 0, 5, "Текст"),
        ("DOC-2", "4.2", 0, 4, "Текст"),
    )
    report = evaluate_run(
        "set_A", [good, bad], DOCUMENTS, TEXTS, GOLD, None, AT, None
    )
    assert report.citation_exactness == 0.75


def test_empty_output_has_no_precision():
    report = evaluate_run("set_B", [], DOCUMENTS, TEXTS, GOLD, None, AT, None)
    assert report.overall.precision is None
    assert report.overall.recall == 0.0
    assert report.overall.f1 is None


def test_empty_gold_has_no_recall():
    actual = _finding(
        "conflict",
        "limits_differ",
        "numeric",
        ("DOC-1", "1.1"),
        ("DOC-2", "2.1"),
    )
    for findings, precision in (([], None), ([actual], 0.0)):
        report = evaluate_run(
            "set_B", findings, DOCUMENTS, TEXTS, [], None, AT, None
        )
        assert report.overall.precision == precision
        assert report.overall.recall is None
        assert report.overall.f1 is None
        assert report.overall.fp == len(findings)


def test_wrong_type_matches_the_verdict_but_misses_the_type():
    actual = _finding(
        "conflict", "incompatible", "units", ("DOC-1", "1.1"), ("DOC-2", "2.1")
    )
    report = evaluate_run(
        "set_A", [actual], DOCUMENTS, TEXTS, GOLD[:1], None, AT, None
    )
    assert (report.overall.tp, report.overall.fp, report.overall.fn) == (
        1,
        0,
        0,
    )
    counts = {row.type: (row.tp, row.fp, row.fn) for row in report.per_type}
    assert counts == {"numeric": (0, 0, 1), "units": (0, 1, 0)}


def test_extra_predictions_on_the_same_pair_are_false_positives():
    wrong = _finding(
        "conflict", "incompatible", "units", ("DOC-1", "1.1"), ("DOC-2", "2.1")
    )
    correct = {**wrong, "type": "numeric"}
    for findings in ([wrong, correct, correct], [correct, correct, wrong]):
        report = evaluate_run(
            "set_A", findings, DOCUMENTS, TEXTS, GOLD[:1], None, AT, None
        )
        assert report.overall.precision == round(1 / 3, 4)
        assert report.overall.recall == 1
        rows = {r.type: (r.tp, r.fp, r.fn) for r in report.per_type}
        assert rows == {"numeric": (1, 1, 0), "units": (0, 1, 0)}


def test_wrong_verdict_with_predictions_and_gold_has_zero_f1():
    actual = _finding(
        "compatible",
        "disjoint_scope",
        "numeric",
        ("DOC-1", "1.1"),
        ("DOC-2", "2.1"),
    )
    report = evaluate_run(
        "set_B", [actual], DOCUMENTS, TEXTS, GOLD[:1], None, AT, None
    )
    assert (report.overall.precision, report.overall.recall) == (0, 0)
    assert report.overall.f1 == 0


def test_citation_exactness_requires_a_nonempty_in_bounds_range():
    finding = _finding(
        "conflict",
        "incompatible",
        "numeric",
        ("DOC-1", "1.1", 0, 30, "Текст"),
        ("DOC-2", "2.1", 2, 2, ""),
    )
    report = evaluate_run(
        "set_A", [finding], DOCUMENTS, TEXTS, GOLD[:1], None, AT, None
    )
    assert report.citation_exactness == 0


def test_set_a_scores_full_marks(tmp_path):
    report = run_dataset(
        "set_A",
        SET_A_DIR,
        data_dir=tmp_path,
        clock=FixedClock(),
        analysis_date=dt.date(2026, 12, 6),
        commit=None,
    )
    assert report.overall.precision == 1.0
    assert report.overall.recall == 1.0
    assert report.citation_exactness == 1.0
    assert report.compatible_accuracy == 1.0
    assert report.version_accuracy == 1.0
