"""«Работы по директиве № X с <даты> не выполнять» ends directive X.

Reproduces the Rosaviatsiya pair: ДЛГ 2021-FATA-01020А-06 required a
test at 13–30 °C, decision 053-0015/A allows 0–30 °C, and ДЛГ
2022-FATA-01020A-05, p. 6, stops all work under the 2021 directive.
"""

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


def findings(tmp_path, sentence, day, title="ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ"):
    sources = [
        f"ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ\n23 декабря 2021 года № {OLD}\n"
        f"1. {OLD_RANGE}",
        "ТЕХНИЧЕСКОЕ РЕШЕНИЕ\n15 февраля 2022 года № RRJ0000-OR-053-0015/A\n"
        f"3. {NEW_RANGE}",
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


def test_stopped_directive_is_superseded_and_not_compared(tmp_path):
    result = findings(tmp_path, STOP, date(2026, 12, 5))
    assert not conflicts(result)
    [version] = [f for f in result if f.verdict == "version"]
    assert version.stale_edition_of == "DOC-001"
    assert version.resolution.winner_doc_id == "DOC-003"
    assert "не выполнять" in version.claim_b.span.quote


def test_stop_is_applied_when_ocr_reads_н_as_и_in_the_title(tmp_path):
    # The scanned ДЛГ 2022-FATA-01020A-05 is read as «ГОДИОСТИ».
    title = "ДИРЕКТИВА ЛЕТНОЙ ГОДИОСТИ"
    result = findings(tmp_path, STOP, date(2026, 12, 5), title)
    assert not conflicts(result)
    [version] = [f for f in result if f.verdict == "version"]
    assert version.stale_edition_of == "DOC-001"


def test_stop_before_its_start_date_is_not_applied(tmp_path):
    result = findings(tmp_path, STOP, date(2022, 2, 23))
    assert conflicts(result)
    assert not [f for f in result if f.verdict == "version"]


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
    assert not [f for f in result if f.verdict == "version"]
