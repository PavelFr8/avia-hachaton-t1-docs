from datetime import date

import pytest

from sbornik.adapters.parsers import office, parse_document
from sbornik.domain.extraction import extract_claims
from sbornik.domain.models import ParsedDocument
from tests.parsing.test_formats import pdf_bytes

COVER = "ПАСПОРТ ОБСЛУЖИВАНИЯ\nРД 72-06\nАО «Тестовые линии»"


def footer(page, edition="4", issued="09.05.2024"):
    return f"Издание №{edition} Дата издания {issued} Страница {page}"


def read(tmp_path, monkeypatch, container, texts):
    path = tmp_path / "source.pdf"
    path.write_bytes(pdf_bytes([["printed"] for _ in texts]))
    monkeypatch.setattr(
        office,
        "_page_text",
        lambda page, warnings, ocr_pages: texts[page.page_number - 1],
    )
    parsed = parse_document(path, "DOC-007")
    # Stored parsed documents are reloaded before the analysis starts.
    restored = ParsedDocument.model_validate_json(parsed.model_dump_json())
    claims = extract_claims(restored, container.analysis.lexicons, None)
    return parsed, [
        c for c in claims if c.extraction_method == "rule:printed_edition"
    ]


def test_printed_edition_cover_and_first_verified_footer(
    tmp_path, monkeypatch, container
):
    body = "\n".join(
        (
            footer(88),
            "1. Раздел",
            "Первый абзац.",
            "Второй абзац.",
            "Третий абзац.",
            "   " + footer(3) + "  ",
        )
    )
    parsed, marked = read(
        tmp_path,
        monkeypatch,
        container,
        [
            COVER,
            "",
            body,
            "2. Следующий раздел.\n" + footer(4),
        ],
    )
    header = parsed.document.header_span
    assert (header.page, header.line, header.start, header.end) == (
        1,
        1,
        0,
        len(COVER),
    )
    assert (
        header.quote == COVER == parsed.source_text[header.start : header.end]
    )
    (claim,) = marked
    assert claim.kind == "metadata"
    assert claim.value.kind == "date"
    assert claim.value.date_value == date(2024, 5, 9)
    assert claim.value.text == "4"
    source = parsed.source_text
    span = claim.span
    assert span.page == 3 and span.line == 1 + source.count(
        "\n", 0, span.start
    )
    assert span.quote == source[span.start : span.end] == footer(3)
    assert span.start == source.index(footer(3))


@pytest.mark.parametrize(
    "pages",
    [
        [COVER, "", footer(3)],
        [COVER, footer(2) + "\n" + footer(2), "Текст без колонтитула"],
        [COVER, footer(2), footer(3, issued="12.05.2024")],
        [COVER, footer(2), footer(3, edition="5")],
        [COVER, footer(2) + "\n" + footer(2, edition="7"), footer(3)],
        [COVER + "\nСТП 92-58", footer(2), footer(3)],
        ["", COVER, footer(3), footer(4)],
        [
            COVER,
            footer(2, issued="31.02.2024"),
            footer(3, issued="31.02.2024"),
        ],
    ],
)
def test_unconfirmed_edition_does_not_create_evidence(
    tmp_path, monkeypatch, container, pages
):
    _, claims = read(tmp_path, monkeypatch, container, pages)
    assert not claims


def test_saved_edition_without_new_cover_span_can_recover_footer(
    tmp_path, monkeypatch, container
):
    parsed, _ = read(
        tmp_path, monkeypatch, container, [COVER, footer(2), footer(3)]
    )
    old = parsed.model_copy(
        update={
            "document": parsed.document.model_copy(
                update={"header_span": None}
            )
        }
    )
    claims = extract_claims(old, container.analysis.lexicons, None)
    (marker,) = [
        c for c in claims if c.extraction_method == "rule:printed_edition"
    ]
    assert marker.span.page == 2 and marker.span.quote == footer(2)
