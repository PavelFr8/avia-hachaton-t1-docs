from datetime import date

import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.analysis import analyze
from sbornik.domain.extraction import extract_claims
from sbornik.domain.models import AnalysisSettings
from sbornik.settings import REPO_DIR
from tests.conftest import analyze as run_analysis
from tests.conftest import upload


def _run(tmp_path, container, content):
    path = tmp_path / "example.txt"
    path.write_text(content)
    d = parse_document(path, "DOC-001")
    claims = extract_claims(d, container.analysis.lexicons, None)
    findings = analyze(
        [d.document],
        claims,
        AnalysisSettings(run_id="r", analysis_date=date(2026, 12, 5)),
        None,
    )
    return d, claims, findings


def _intro(component):
    return f"Работы по осмотру {component} выполнять с периодичностью:"


def _condition(relation, schedule):
    return f"Для самолётов с налётом {relation} 450 часов — {schedule}."


def test_boundary_and_distinct_events_are_separate_expert_questions(
    tmp_path, container
):
    under = _condition("менее", "через каждые 12±2 лётных часа")
    over = _condition("более", "в конце каждого лётного дня")
    shift = _condition("более", "в конце каждой лётной смены")
    intro = _intro("панели № 9")
    text = (
        f"1. {intro}\nа) {under}\nб) {over}\n"
        f"2. {intro}\n2.1. {under}\n2.2. {shift}"
    )
    d, _, findings = _run(tmp_path, container, text)
    reviews = [f for f in findings if f.verdict == "insufficient_data"]
    assert len(reviews) == 2
    assert all(
        f.resolution.requires_expert and not f.proposal for f in reviews
    )
    boundary, event = sorted(reviews, key=lambda f: f.claim_a.span.start)
    assert "450" in boundary.decisive_condition
    assert [boundary.claim_a.span.quote, boundary.claim_b.span.quote] == [
        under,
        over,
    ]
    assert len(boundary.supporting_spans) == 2
    assert {event.claim_a.span.quote, event.claim_b.span.quote} == {
        over,
        shift,
    }
    assert (
        "смен" in event.resolution.reason and "дн" in event.resolution.reason
    )
    for f in reviews:
        for span in (f.claim_a.span, f.claim_b.span, *f.supporting_spans):
            assert span.quote == d.source_text[span.start : span.end]


@pytest.mark.parametrize(
    "negative", ["inclusive", "equal", "other_subject", "elsewhere"]
)
def test_negative_controls_for_thresholds(tmp_path, container, negative):
    title = _intro("панели № 7")
    first = _condition("менее", "каждые 12 лётных часов")
    second = _condition(
        "не менее" if negative == "inclusive" else "более",
        "в конце каждого лётного дня",
    )
    if negative == "equal":
        second += "\nв) " + _condition("ровно", "при первом осмотре")
    if negative == "other_subject":
        between = "\n3. " + _intro("панели № 12")
    elif negative == "elsewhere":
        between = "\n3. Правила передачи груза"
    else:
        between = ""
    _, _, findings = _run(
        tmp_path, container, f"2. {title}\nа) {first}{between}\nб) {second}"
    )
    assert not findings


def test_model_specific_deadlines_do_not_leak_between_branches(
    tmp_path, container
):
    text = (
        "Применимость: самолёты МС-21-300, МС-21-310\n\n"
        "2. На самолётах выполнить проверку:\n"
        "- модель МС-21-300 — незамедлительно (на ближайшей форме "
        "оперативного технического обслуживания);\n"
        "- модель МС-21-310 — в течение ближайших 45 л.ч.\n"
        "проверить прибор."
    )
    _, claims, findings = _run(tmp_path, container, text)
    selected = [
        c for c in claims if c.extraction_method == "rule:model_deadline"
    ]
    assert len(selected) == 2
    event, hours = selected
    assert event.scope.aircraft == ["МС-21-300"]
    assert "оперативного технического обслуживания" in event.value.text
    assert hours.scope.aircraft == ["МС-21-310"]
    assert (
        hours.value.base_low,
        hours.value.base_high,
        hours.value.base_unit,
    ) == (None, 45, "FH")
    assert [c.claim_id for c in claims if c.dimension == "flight_hours"] == [
        hours.claim_id
    ]
    assert not [f for f in findings if f.verdict == "conflict"]


def test_printed_clause_without_space_keeps_model_deadline_locator(
    tmp_path, container
):
    _, claims, _ = _run(
        tmp_path,
        container,
        "ТРЕБУЮ:\n2.На самолётах МС-21:\n- модель МС-21-310 — "
        "в течение ближайших 45 л.ч.",
    )
    [timing] = [
        c for c in claims if c.extraction_method == "rule:model_deadline"
    ]
    assert timing.span.clause == "2"


def test_repeated_operation_in_other_modes_does_not_imply_equal_conditions(
    tmp_path, container
):
    content = (
        "1. Осмотр панели № 8 в ночном режиме выполнять с периодичностью:\nа) "
        + _condition("более", "в конце каждого лётного дня")
        + "\n2. Осмотр панели № 8 в дневном режиме выполнять "
        "с периодичностью:\nа) "
        + _condition("более", "в конце каждой лётной смены")
    )
    _, _, findings = _run(tmp_path, container, content)
    assert not findings


def test_explicit_interval_covering_the_boundary_suppresses_question(
    tmp_path, container
):
    text = (
        "1. Осмотр панели № 8 выполнять с периодичностью:\nа) "
        + _condition("менее", "каждые 8 лётных часов")
        + "\nб) "
        + _condition("более", "в конце каждого лётного дня")
        + "\nв) Для самолётов с налётом от 420 до 470 часов — "
        "при первом осмотре."
    )
    _, _, findings = _run(tmp_path, container, text)
    assert not findings


def test_ansat_transcript_reports_only_the_uncovered_threshold(client):
    source = (
        REPO_DIR
        / "corpus"
        / "real"
        / "transcripts"
        / "2020-АНСАТ-К-09_стр-1_фрагмент.txt"
    )
    upload(client, [source])
    run = run_analysis(client)
    response = client.get(f"/api/analyses/{run['run_id']}/findings")
    response.raise_for_status()
    pair = [
        item
        for item in response.json()
        if {item[side]["span"]["clause"] for side in ("claim_a", "claim_b")}
        == {"1.а", "1.б"}
    ]
    assert len(pair) == 1
    finding = pair[0]
    assert finding["verdict"] == "insufficient_data"
    assert finding["resolution"]["requires_expert"]
    assert "ровно 300 ч" in finding["resolution"]["reason"]
    assert "ровно 300 ч" in finding["explanation"]
    assert finding["proposal"] is None
    assert finding["recommendation"] is None
