from hashlib import sha256
from pathlib import Path

import pytest

from sbornik.adapters.parsers import parse_document, UnsupportedFormatError
from sbornik.adapters.parsers.txt import read_txt


def test_txt_preserves_exact_source_and_clause_bounds(tmp_path: Path) -> None:
    text = (
        "Обозначение: СТО-ТО-02\r\n"
        "Дата редакции: 01.03.2026\r\n\r\n"
        "4 Осмотр\r\n"
        "4.2 Гидроаккумулятор ГА-12 для RRJ-95B\r\n"
        "а) Осмотр — не реже раза в 12 мес.\r\n"
        "   В соответствии с п. 4.2 и ГОСТ Р 1234-2020.\r\n"
        "б) Визуальный контроль.\r\n"
        "4.3 Следующий пункт.\r\n"
    )
    data = text.encode("utf-8-sig")
    path = tmp_path / "sample.txt"
    path.write_bytes(data)

    parsed = read_txt(path, "DOC-001")

    source = parsed["source_text"]
    assert source == text.replace("\r\n", "\n")
    assert parsed["document"]["sha256"] == sha256(data).hexdigest()
    clauses = {clause["clause_id"]: clause for clause in parsed["clauses"]}
    assert list(clauses) == ["4", "4.2", "4.2.а", "4.2.б", "4.3"]
    assert clauses["4.2"]["parent_id"] == "4"
    assert clauses["4.2.а"]["parent_id"] == "4.2"
    assert clauses["4.2.б"]["parent_id"] == "4.2"
    assert clauses["4.2.а"]["line"] == 6
    first = clauses["4.2.а"]
    assert source[first["start"] : first["end"]] == (
        "Осмотр — не реже раза в 12 мес.\n"
        "   В соответствии с п. 4.2 и ГОСТ Р 1234-2020."
    )
    header = parsed["document"]["header_span"]
    assert header["quote"] == source[header["start"] : header["end"]]
    assert header["clause"] == "header"


def test_metadata_in_cp1251_and_invalid_date(tmp_path: Path) -> None:
    path = tmp_path / "regulation.txt"
    path.write_bytes(
        (
            "created_for_testing: true\n"
            "Обозначение: РТО-02\n"
            "Наименование: Тестовый регламент\n"
            "Тип документа: внутренний регламент\n"
            "Ред. 2 от 12.10.2026\n"
            "Дата введения: 31.02.2026\n"
            "Взамен РТО-02 ред. 1\n\n"
            "1.1 Требование.\n"
        ).encode("cp1251")
    )

    metadata = read_txt(path, "DOC-002")["document"]

    assert metadata["created_for_testing"] is True
    assert metadata["designation"] == "РТО-02"
    assert metadata["title"] == "Тестовый регламент"
    assert metadata["doc_type"] == "regulation"
    assert metadata["priority_level"] == 3
    assert metadata["edition"] == "2"
    assert metadata["version_date"] == "2026-10-12"
    assert metadata.get("effective_date") is None
    assert metadata["supersedes"] == ["РТО-02 ред. 1"]
    assert any("Windows-1251" in warning for warning in metadata["warnings"])
    assert any("31.02.2026" in warning for warning in metadata["warnings"])


def test_unnumbered_dates_and_amounts(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text(
        "01.03.2026 введено изменение.\n"
        "12 мес. от начала эксплуатации.\n"
        "1 200 лётных часов наработки.\n\n"
        "Проверить по п. 4.2 стандарта.\n",
        encoding="utf-8",
    )

    parsed = read_txt(path, "DOC-003")

    assert parsed["clauses"] == []
    assert [block["line"] for block in parsed["blocks"]] == [1, 5]
    assert [block["kind"] for block in parsed["blocks"]] == [
        "paragraph",
        "paragraph",
    ]


def test_reject_unsupported_extension_before_reading(tmp_path: Path) -> None:
    with pytest.raises(UnsupportedFormatError, match=".bin"):
        parse_document(tmp_path / "document.bin", "DOC-004")


def test_appendix_and_continuations(tmp_path: Path) -> None:
    source = (
        "Приложение А\n"
        "А.1. Контроль ГА-12.\n\n"
        "Срок осмотра — 12 мес.\n"
        "1) Проверить корпус.\n"
        "2) Проверить герметичность.\n"
        "А.2 Контроль ГА-13.\n"
    )
    path = tmp_path / "appendix.txt"
    path.write_text(source, encoding="utf-8")

    parsed = read_txt(path, "DOC-005")
    appendix, first, item_1, item_2, second = parsed["clauses"]

    assert first["parent_id"] == second["parent_id"] == appendix["clause_id"]
    assert item_1["parent_id"] == item_2["parent_id"] == first["clause_id"]
    assert source[first["start"] : first["end"]] == (
        "Контроль ГА-12.\n\nСрок осмотра — 12 мес."
    )


def test_written_date_in_letterhead_is_not_a_clause(tmp_path):
    path = tmp_path / "notice.txt"
    path.write_text(
        "24 февраля 2022 года № Т-42\n1. Провести осмотр.",
        encoding="utf-8",
    )
    parsed = read_txt(path, "DOC-001")
    assert [c["clause_id"] for c in parsed["clauses"]] == ["1"]


def test_title_and_revision_with_prose_dates(tmp_path):
    path = tmp_path / "edition.txt"
    path.write_text(
        "created_for_testing: true\nИнструкция ИН-400. Учёт ламп.\n"
        "Редакция 2. Дата утверждения 10.02.2025. Действует с 01.03.2025.\n"
        "1.1 Время проверки составляет 4 минуты.",
        encoding="utf-8",
    )
    doc = read_txt(path, "DOC-001")["document"]
    assert doc["designation"] == "ИН-400"
    assert doc["edition"] == "2"
    assert doc["version_date"] == "2025-02-10"
    assert doc["effective_date"] == "2025-03-01"
