"""Stopping work under a directive leaves its other provisions in force."""

from datetime import date
from pathlib import Path

import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.analysis import analyze
from sbornik.domain.extraction import extract_claims, load_lexicons
from sbornik.domain.models import AnalysisSettings

LEXICONS = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")
OLD = "2021-901-06"
STOP = (
    "Работы на ВС типа RRJ-95 в соответствии с директивой лётной годности "
    f"от 23.12.2021 № {OLD} с 24.02.2022 не выполнять."
)
DONE_BEFORE = (
    "Для ВС типа RRJ-95, на которых до 24.02.2022 выполнены работы в "
    f"соответствии с директивой лётной годности от 23.12.2021 № {OLD}, "
    "работы по данной Директиве не выполнять."
)
OLD_RANGE = "Проверку необходимо проводить при температуре от 13 °C до 30 °C."
NEW_RANGE = "Проверку необходимо проводить при температуре от 0 °C до 30 °C."


def findings(
    tmp_path,
    sentence,
    day,
    title="ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ",
    extras=("", ""),
    applicability="",
):
    sources = [
        f"ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ\n23 декабря 2021 года № {OLD}\n"
        f"{applicability}1. {OLD_RANGE}{extras[0]}",
        "ТЕХНИЧЕСКОЕ РЕШЕНИЕ\n15 февраля 2022 года № RRJ0000-OR-053-0015/A\n"
        f"3. {NEW_RANGE}{extras[1]}",
        f"{title}\n24 февраля 2022 года № 2022-901-05\n6. {sentence}",
    ]
    docs, claims = [], []
    for index, content in enumerate(sources, 1):
        path = tmp_path / f"{index}.txt"
        path.write_text(content)
        parsed = parse_document(path, f"DOC-{index:03}")
        docs.append(parsed.document)
        claims.extend(extract_claims(parsed, LEXICONS, None))
    return analyze(
        docs,
        claims,
        AnalysisSettings(run_id="RUN-0001", analysis_date=day),
        None,
    )


def conflicts(result):
    return [f for f in result if f.verdict == "conflict"]


def test_the_two_ranges_conflict_without_the_stop(tmp_path):
    assert conflicts(findings(tmp_path, DONE_BEFORE, date(2026, 12, 5)))


@pytest.mark.parametrize(
    "title", ["ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ", "ДИРЕКТИВА ЛЕТНОЙ ГОДИОСТИ"]
)
def test_stopped_work_keeps_other_requirements_comparable(tmp_path, title):
    result = findings(tmp_path, STOP, date(2026, 12, 5), title)
    [stop] = [f for f in result if f.subtype == "special_scope"]
    assert stop.verdict == "compatible"
    assert stop.resolution.rule == "special_scope"
    assert (
        stop.claim_a.doc_id == "DOC-001" and stop.claim_b.doc_id == "DOC-003"
    )
    assert "не выполнять" in stop.claim_b.span.quote
    assert stop.stale_edition_of is None and stop.proposal is None
    assert not [f for f in result if f.resolution.rule == "explicit_supersede"]
    assert not conflicts(result)
    [review] = [f for f in result if f.subtype == "unresolved_scope"]
    assert stop.claim_b.span in review.supporting_spans


def test_stop_for_different_aircraft_keeps_the_work_comparable(tmp_path):
    result = findings(
        tmp_path,
        STOP,
        date(2026, 12, 5),
        applicability="Применимость — самолеты ИЛ-76\n",
    )
    assert conflicts(result)


@pytest.mark.parametrize("first_aircraft", ["RRJ-95", "ИЛ-76"])
def test_distinct_work_stops_in_either_clause_order(tmp_path, first_aircraft):
    other = "ИЛ-76" if first_aircraft == "RRJ-95" else "RRJ-95"
    orders = "\n7. ".join(
        STOP.replace("RRJ-95", model) for model in (first_aircraft, other)
    )
    result = findings(
        tmp_path,
        orders,
        date(2026, 12, 5),
        applicability="Применимость — самолеты ИЛ-76\n",
    )
    scoped = [f for f in result if f.subtype == "special_scope"]
    assert {tuple(f.claim_b.scope.aircraft) for f in scoped} == {
        ("RRJ-95",),
        ("ИЛ-76",),
    }
    [review] = [f for f in result if f.subtype == "unresolved_scope"]
    assert len(review.supporting_spans) == 1
    assert "ИЛ-76" in review.supporting_spans[0].quote
    assert not conflicts(result)


def test_separate_provision_remains_in_force_after_works_stop(tmp_path):
    result = findings(
        tmp_path,
        STOP,
        date(2026, 12, 5),
        extras=(
            "\n2. Зазор кронштейна КК-709 — не более 5 мм.",
            "\n4. Зазор кронштейна КК-709 — не более 8 мм.",
        ),
    )
    [different_clearance] = conflicts(result)
    assert "Зазор" in different_clearance.claim_a.span.quote
    assert "Зазор" in different_clearance.claim_b.span.quote


def test_stop_before_its_start_date_is_not_applied(tmp_path):
    result = findings(tmp_path, STOP, date(2022, 2, 23))
    assert conflicts(result)
    assert not [
        f for f in result if f.subtype in {"special_scope", "edition_change"}
    ]


@pytest.mark.parametrize(
    "sentence",
    [
        DONE_BEFORE,
        STOP.replace("не выполнять", "выполнять"),
        STOP.replace("Работы", "Работы по пункту 3"),
    ],
)
def test_conditional_or_partial_stop_does_not_end_the_directive(
    tmp_path, sentence
):
    result = findings(tmp_path, sentence, date(2026, 12, 5))
    assert not [
        f for f in result if f.subtype in {"special_scope", "edition_change"}
    ]


@pytest.mark.parametrize("explicit", [True, False])
def test_old_qualified_work_stop_only_removes_the_inferred_document_link(
    client, container, tmp_path, explicit
):
    body = STOP.rstrip(".") + " на период испытаний."
    extra = (
        f"2. Считать утратившей силу директиву № {OLD}." if explicit else ""
    )
    path = tmp_path / "old.txt"
    path.write_text(
        f"ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ\n24 февраля 2022 года № 2022-901-05\n"
        f"1. {body}\n{extra}"
    )
    parsed = parse_document(path, "DOC-001")
    parsed.document.supersedes = [OLD]
    container.repository.save_document(parsed)
    started = client.post(
        "/api/analyses", json={"analysis_date": "2026-12-05"}
    )
    started.raise_for_status()
    run = started.json()["run_id"]
    [snapshot] = client.get("/api/documents", params={"run_id": run}).json()
    assert snapshot["supersedes"] == ([OLD] if explicit else [])


@pytest.mark.parametrize("manual", [False, True])
def test_old_upload_reconciles_its_automatic_references_only_on_new_run(
    client, container, tmp_path, manual
):
    other = "2020-TEST-04"
    path = tmp_path / "scanned.txt"
    path.write_text(
        "ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ\n24 февраля 2022 года № 2022-901-05\n"
        f"1. {STOP}\n2. Считать утратившей силу директиву № {other}."
    )
    parsed = parse_document(path, "DOC-001")
    parsed.document.supersedes = [OLD]
    parsed.document.metadata_edited = manual
    container.repository.save_document(parsed)
    started = client.post(
        "/api/analyses", json={"analysis_date": "2026-12-05"}
    )
    started.raise_for_status()
    run = started.json()["run_id"]
    [snapshot] = client.get("/api/documents", params={"run_id": run}).json()
    assert snapshot["supersedes"] == ([OLD] if manual else [other])
    assert container.repository.get_document("DOC-001").supersedes == [OLD]
