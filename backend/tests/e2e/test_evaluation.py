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
