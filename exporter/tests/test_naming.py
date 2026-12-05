"""Имя архива связано с документами проверки (contract.md, раздел 9)."""

from sbornik_exporter.naming import archive_name, content_disposition


def test_name_lists_documents_and_analysis_date():
    name = archive_name(
        ["demo1_normativ.txt", "demo2_reglament.docx"], "2026-12-06"
    )
    assert name == "Сверка_demo1_normativ_demo2_reglament_2026-12-06"


def test_more_than_three_documents_are_counted():
    files = [f"doc{index}.txt" for index in range(1, 6)]
    name = archive_name(files, "2026-12-06")
    assert name == "Сверка_doc1_doc2_doc3_и_ещё_2_2026-12-06"


def test_unsafe_characters_and_long_names_are_cleaned():
    long_name = "Регламент " + "я" * 60 + ".txt"
    name = archive_name(['ТО: шасси "Ансат"?.pdf', long_name], "2026-12-06")
    first, second = name.removeprefix("Сверка_").split("_Регламент_")
    assert first == "ТО_шасси_Ансат"
    assert second == "я" * 30 + "_2026-12-06"
    assert not any(char in name for char in '\\/:*?"<>| ')


def test_header_gives_ascii_fallback_and_russian_name():
    header = content_disposition("RUN-0001", "Сверка_doc1_2026-12-06")
    assert header.startswith('attachment; filename="sbornik_RUN-0001.zip"; ')
    assert header.endswith(
        "filename*=UTF-8''%D0%A1%D0%B2%D0%B5%D1%80%D0%BA%D0%B0"
        "_doc1_2026-12-06.zip"
    )
