from pathlib import Path

from sbornik.adapters.parsers import parse_document
from sbornik.domain.extraction import extract_claims, load_lexicons

LEXICONS = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")


def test_aircraft_serial_union_and_distinct_dates(tmp_path):
    p = tmp_path / "requirement.txt"
    p.write_text(
        "4. Начиная с 08.03.2024, на ВС ТУ-204 зав. № 00110, 112 и "
        "с № 210 по № 221 выполнять осмотр узла. "
        "(Планируемый срок выпуска СБ — 02.03.2024).\n"
        "5. Бюллетень № 600 выпущен 09.03.2024."
    )
    d = parse_document(p, "DOC-001")
    claims = extract_claims(d, LEXICONS, None)
    selected = [
        c
        for c in claims
        if c.extraction_method.startswith("rule:aircraft_serial")
    ]
    assert [c.value.raw for c in selected] == [
        "00110",
        "112",
        "с № 210 по № 221",
        "08.03.2024",
        "02.03.2024",
    ]
    assert [c.value.text for c in selected[:2]] == ["00110", "112"]
    assert (selected[2].value.low, selected[2].value.high) == (210, 221)
    assert selected[2].value.low_inclusive and selected[2].value.high_inclusive
    assert [c.attribute for c in selected[-2:]] == [
        "дата начала применения требования",
        "плановая дата выпуска документа",
    ]
    for claim in selected:
        assert claim.scope.aircraft == ["ТУ-204"]
        span = claim.span
        assert span.clause == "4"
        assert span.quote == d.source_text[span.start : span.end]
