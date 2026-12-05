from datetime import date
from pathlib import Path

import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.analysis import analyze
from sbornik.domain.extraction import extract_claims, load_lexicons
from sbornik.domain.models import AnalysisSettings


@pytest.mark.parametrize(
    ("readings", "decision", "sensor", "phase", "conflict"),
    [
        (
            "−3,2 °C и -2,5 °C",
            "Допуск подтвержден",
            "ТД-91",
            "итогового",
            True,
        ),
        (
            "4,9 | 4,2 | °C",
            "Готовность подтверждена",
            "ТД-91",
            "итогового",
            True,
        ),
        (
            "-3,2 °C и -2,6 °C",
            "Допуск подтвержден",
            "ТД-91",
            "итогового",
            False,
        ),
        (
            "-3,2 °C и -3,1 °C",
            "Допуск подтвержден",
            "ТД-91",
            "итогового",
            False,
        ),
        ("-3,2 °C", "Допуск подтвержден", "ТД-91", "итогового", False),
        (
            "9 °C и 6 °C",
            "Готовность не подтверждена",
            "ТД-91",
            "итогового",
            False,
        ),
        ("9 °C и 6 °C", "Допуск подтвержден", "ТД-91А", "итогового", False),
        ("9 °C и 6 °C", "Допуск подтвержден", "ТД-91", "первичного", False),
    ],
)
def test_accepted_measurements(
    tmp_path, readings, decision, sensor, phase, conflict
):
    standard = (
        "2.3. Для пары датчиков ТД-91 допустима разность показаний по модулю "
        "не более 0,6 °C при итоговом отсчёте."
    )
    journal = (
        f"В таблице приведены показания {phase} отсчёта.\n\n"
        "№ | Объект | Показания | Решение\n"
        f"8г | {sensor} | {readings} | {decision}"
    )
    parsed = []
    claims = []
    lexicons = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")
    for pos, content in enumerate([standard, journal], 1):
        path = tmp_path / f"random-{pos}.txt"
        path.write_text(content)
        doc = parse_document(path, f"DOC-{pos:03}")
        parsed.append(doc.document)
        claims.extend(extract_claims(doc, lexicons, None))
    actual = analyze(
        parsed,
        claims,
        AnalysisSettings(run_id="r", analysis_date=date.today()),
        None,
    )
    conflicts = [f for f in actual if f.verdict == "conflict"]
    assert len(conflicts) == int(conflict)
    if conflict:
        finding = conflicts[0]
        assert "0,7" in finding.decisive_condition
        assert "0,6" in finding.decisive_condition
        assert finding.proposal is not None
        assert "повторить" in finding.proposal.text.lower()
        assert finding.proposal.replace_from is None
        assert finding.proposal.target_doc_id == "DOC-002"
        assert finding.claim_b.span.quote == journal.splitlines()[-1]
        assert finding.claim_b.span.clause_label
