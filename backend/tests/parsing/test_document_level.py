from datetime import date

import pytest

from sbornik.adapters.parsers import parse_document


def parse_headers(tmp_path, header):
    source = f"{header}\n\n1.2. Диаметр втулки — 16 мм.\n"
    path = tmp_path / "copy.txt"
    path.write_text(source, encoding="utf-8")
    parsed = parse_document(path, "DOC-001")
    assert parsed.source_text == source
    (clause,) = parsed.clauses
    assert source[clause.start : clause.end] == "Диаметр втулки — 16 мм."
    return parsed.document


def test_compound_revision_and_level(tmp_path):
    header = (
        "(архивная копия) ИК-73 — внутренняя инструкция\n"
        "Редакция: 2025-08-21. Уровень документа: 3 (внутренняя инструкция)."
    )
    document = parse_headers(tmp_path, header)
    assert document.priority_level == 3
    assert document.doc_type == "instruction"
    assert document.designation == "ИК-73"
    assert document.version_date == date(2025, 8, 21)
    assert document.edition is None and document.effective_date is None
    assert document.header_span.quote == header


@pytest.mark.parametrize(
    "title,kind,level",
    [
        ("ФЕДЕРАЛЬНЫЕ АВИАЦИОННЫЕ ПРАВИЛА", "normative", 1),
        ("СТАНДАРТ ОРГАНИЗАЦИИ «Приёмка деталей»", "standard", 2),
        ("Внутренняя инструкция по учёту деталей", "instruction", 4),
        ("Справка о применении федеральных авиационных правил", None, None),
        ("Инструкция по учёту деталей отменена.", None, None),
    ],
)
def test_document_class_from_a_title_without_a_printed_level(
    tmp_path, title, kind, level
):
    doc = parse_headers(tmp_path, title)
    assert (doc.doc_type, doc.priority_level) == (kind, level)


@pytest.mark.parametrize(
    "header",
    [
        "Уровень документа: 2\nТип документа: регламент",
        "Тип документа: регламент\nУровень документа: 2",
    ],
)
def test_explicit_level_overrides_default_in_either_order(tmp_path, header):
    doc = parse_headers(tmp_path, header)
    assert doc.priority_level == 2 and doc.doc_type == "regulation"


@pytest.mark.parametrize("value", ["3 или 4", "0", "2\nУровень документа: 4"])
def test_ambiguous_or_invalid_level_stays_unknown(tmp_path, value):
    doc = parse_headers(
        tmp_path, f"Тип документа: регламент\nУровень документа: {value}"
    )
    assert doc.priority_level is None
    assert any("уров" in warning.lower() for warning in doc.warnings)


def test_priority_in_body_cannot_override_the_header(tmp_path):
    path = tmp_path / "copy.txt"
    path.write_text(
        "Тип документа: инструкция\nРедакция: 2\n"
        "1.1 Пример оформления карточки\nУровень документа: 1"
    )
    doc = parse_document(path, "DOC-001").document
    assert doc.priority_level == 4 and doc.edition == "2"


def test_title_mentioning_another_document_does_not_set_priority(tmp_path):
    doc = parse_headers(tmp_path, "ШФ-51 — как обновить регламент")
    assert doc.designation == "ШФ-51"
    assert doc.doc_type is None and doc.priority_level is None
