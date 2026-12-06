from datetime import date
from pathlib import Path

import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.analysis import analyze
from sbornik.domain.extraction import extract_claims, load_lexicons
from sbornik.domain.models import AnalysisSettings

LEXICONS = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")
OLD = "2016-901-03"
PASSIVE = f"Действие ДЛГ № {OLD} от 06.08.2016 отменяется."
ACTIVE = f"Считать утратившей силу директиву лётной годности № {OLD}."


def evaluate(tmp_path, sentence, day, old_number=OLD):
    docs, claims = [], []
    for index, content in enumerate(
        [
            f"ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ\n06 августа 2016 года № {old_number}\n"
            "1. Рабочее давление — не более 40 Па.",
            "ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ\n08 января 2019 года Ne 2019-901-14\n"
            "2. " + sentence,
        ],
        1,
    ):
        path = tmp_path / f"{index}.txt"
        path.write_text(content)
        d = parse_document(path, f"DOC-{index:03}")
        for block in d.blocks:
            block.page = index
        docs.append(d.document)
        claims.extend(extract_claims(d, LEXICONS, None))
    result = analyze(
        docs,
        claims,
        AnalysisSettings(run_id="RUN-0001", analysis_date=day),
        None,
    )
    return [
        f
        for f in result
        if f.claim_b.extraction_method == "rule:revoke_directive"
    ]


@pytest.mark.parametrize("sentence", [PASSIVE, ACTIVE])
def test_direct_revocation_has_both_sources_and_analysis_date(
    tmp_path, sentence
):
    [finding] = evaluate(tmp_path, sentence, date(2019, 1, 8))
    assert finding.verdict == "version"
    assert finding.resolution.rule == "explicit_supersede"
    assert finding.stale_edition_of == "DOC-001"
    assert finding.claim_a.span.page == 1
    assert OLD in finding.claim_a.span.quote
    assert finding.claim_b.span.page == 2
    assert finding.claim_b.span.clause == "2"
    assert not evaluate(tmp_path, sentence, date(2019, 1, 7))


@pytest.mark.parametrize(
    "sentence",
    [
        f"Действие ДЛГ № {OLD} от 06.08.2016 не отменяется.",
        PASSIVE.rstrip(".") + " в связи с изменениями в отношении двигателя.",
        f"Действие ДЛГ № {OLD} от 06.08.2016 отменяется в части пункта 3.",
        f"Действие ДЛГ № {OLD} от 07.08.2016 отменяется.",
        f"Действие ДЛГ № {OLD} от 06.08.2016 отменяется с 01.01.2035.",
        f"Считать утратившим силу пункт 3 директивы № {OLD}.",
    ],
)
def test_partial_delayed_or_unmatched_revocation_is_not_applied(
    tmp_path, sentence
):
    assert not evaluate(tmp_path, sentence, date(2026, 12, 5))


def test_cyrillic_aircraft_identifier_preserves_original_ocr_quote(tmp_path):
    p = tmp_path / "source.txt"
    p.write_text(
        "ДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ\n"
        "06 июля 2023 года № 2023-AHCAT, AHCAT-CK-14"
    )
    d = parse_document(p, "DOC-001")
    assert d.document.designation == "2023-АНСАТ, АНСАТ-СК-14"
    [identity] = extract_claims(d, LEXICONS, None)
    assert identity.value.raw == "2023-AHCAT, AHCAT-CK-14"
    assert identity.value.text == d.document.designation
    assert "AHCAT-CK" in identity.span.quote
