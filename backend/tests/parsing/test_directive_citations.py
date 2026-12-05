from datetime import date

import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.extraction import extract_claims


def parse(text, tmp_path, container):
    path = tmp_path / "директива.txt"
    path.write_text(text)
    parsed = parse_document(path, "DOC-001")
    return parsed, extract_claims(parsed, container.analysis.lexicons, None)


def test_operative_reference_and_numbered_note_are_distinct(
    tmp_path, container
):
    parsed, claims = parse(
        "1. При принятии решения о выдаче свидетельства необходимо\n"
        "руководствоваться выпущенной EASA директивой летной годности AD\n"
        "2025-03-08.\nПримечания:\n"
        "1. С момента издания настоящей Директивы Директива летной годности\n"
        "Авиарегистра МАК № 2016-19-03 от 8 марта 2016 года прекращает\n"
        "своё действие.",
        tmp_path,
        container,
    )
    follow, revoke = [c for c in claims if c.references]
    assert follow.action == "руководствоваться"
    assert follow.references[0].designation == "2025-03-08"
    assert "выдаче свидетельства" in follow.scope.raw[0]
    assert follow.span.clause_label == "п. 1"
    assert revoke.references[0].designation == "2016-19-03"
    assert revoke.references[0].date == date(2016, 3, 8)
    assert "момента издания" in revoke.scope.raw[0]
    assert revoke.span.clause_label == "примечание, п. 1"
    assert parsed.document.supersedes == ["2016-19-03"]
    for c in (follow, revoke):
        assert parsed.source_text[c.span.start : c.span.end] == c.span.quote


@pytest.mark.parametrize(
    "text",
    [
        "Не следует руководствоваться директивой летной годности "
        "AD 2025-01-03.",
        "Директива летной годности FAA AD 2025-01-03 размещена на сайте.",
        "Директива летной годности № 2015-03-04 не прекращает своё действие.",
        "В случае подтверждения директива летной годности № 2015-03-04 "
        "прекращает свое действие.",
        "Директива летной годности № 2015-03-04 прекращает действие\n"
        "после выполнения работ на всех машинах.",
    ],
)
def test_mention_negation_or_condition_is_not_an_order(
    text, tmp_path, container
):
    parsed, claims = parse(text, tmp_path, container)
    assert not parsed.document.supersedes
    assert not any(
        c.extraction_method
        in {"rule:directive_requirement", "rule:revoke_directive"}
        for c in claims
    )


def test_cover_edition_requires_consistent_printed_evidence():
    from sbornik.adapters.parsers.headers import running_edition

    cover = "Руководство по обслуживанию\nРД 72-06"
    footer = "Издание №4 Дата издания 09.05.2024 Страница "
    pages = [cover, "текст\n" + footer + "2", footer + "3"]
    assert running_edition(pages) == {
        "designation": "РД 72-06",
        "edition": "4",
        "version_date": date(2024, 5, 9),
    }
    assert running_edition(pages[:2]) == {}
    assert (
        running_edition([cover, pages[1], pages[2].replace("№4", "№3")]) == {}
    )
    assert running_edition(["Справка о РД 72-06", *pages[1:]]) == {}
