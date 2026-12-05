"""Markdown-документы с шапкой «Редакция: … Уровень документа: …»."""

from datetime import date

from sbornik.adapters.parsers import parse_document
from tests.conftest import analyze, upload

STANDARD = (
    "# (было doc_7_СТО) СТО-12 — стандарт предприятия\n"
    "\n"
    "Редакция: 2025-03-14. Уровень документа: 2 (стандарт организации).\n"
    "\n"
    "## 1. Общие положения\n"
    "\n"
    "Стандарт уточняет требования для своих цехов.\n"
    "\n"
    "## 2.1. Масса сменного блока\n"
    "\n"
    "Масса сменного блока — **15 кг**.\n"
)
RULES = (
    "# (было doc_2_ФАП) ФАП-07 — федеральные авиационные правила\n"
    "\n"
    "Редакция: 2021-10-01. Уровень документа: 1 (федеральные авиационные "
    "правила).\n"
    "\n"
    "## 4.1. Масса сменного блока\n"
    "\n"
    "Масса сменного блока — **12 кг**. Требование обязательное.\n"
)
INSTRUCTION = (
    "# (было doc_3_И) И-31 — внутренняя инструкция\n"
    "\n"
    "Редакция: 2026-02-20. Уровень документа: 3 (внутренняя инструкция).\n"
    "\n"
    "## 5.1. Масса сменного блока\n"
    "\n"
    "Масса сменного блока — **18 кг**.\n"
)


def test_markdown_file_is_read_verbatim(tmp_path):
    path = tmp_path / "doc07.md"
    path.write_text(STANDARD, encoding="utf-8")
    parsed = parse_document(path, "DOC-001")
    assert parsed.document.format == "md"
    assert parsed.source_text == STANDARD


def test_labelled_header_gives_date_type_and_level(tmp_path):
    path = tmp_path / "doc07.md"
    path.write_text(STANDARD, encoding="utf-8")
    parsed = parse_document(path, "DOC-001")
    doc = parsed.document
    assert doc.designation == "СТО-12"
    assert doc.title == "стандарт предприятия"
    assert doc.version_date == date(2025, 3, 14)
    assert doc.edition is None
    assert (doc.doc_type, doc.priority_level) == ("standard", 2)
    assert doc.warnings == []


def test_markdown_headings_are_clauses(tmp_path):
    path = tmp_path / "doc07.md"
    path.write_text(STANDARD, encoding="utf-8")
    parsed = parse_document(path, "DOC-001")
    assert [c.clause_id for c in parsed.clauses] == ["1", "2.1"]


def test_level_number_is_used_when_the_type_is_unknown(tmp_path):
    path = tmp_path / "memo.md"
    path.write_text(
        "# П-4 — памятка смены\n"
        "\n"
        "Редакция: 2024-05-06. Уровень документа: 3.\n"
        "\n"
        "## 1. Порядок\n"
        "\n"
        "Смена сдаётся по журналу.\n",
        encoding="utf-8",
    )
    doc = parse_document(path, "DOC-001").document
    assert doc.doc_type is None
    assert doc.priority_level == 3


def test_higher_level_wins_by_hierarchy(tmp_path, client):
    paths = []
    for name, text in (
        ("doc01.md", RULES),
        ("doc02.md", STANDARD),
        ("doc03.md", INSTRUCTION),
    ):
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        paths.append(path)
    documents = upload(client, paths)
    doc_by_file = {doc["file_name"]: doc["doc_id"] for doc in documents}
    run = analyze(client)
    findings = client.get(f"/api/analyses/{run['run_id']}/findings").json()

    winners = {}
    for finding in findings:
        pair = frozenset(
            (finding["claim_a"]["doc_id"], finding["claim_b"]["doc_id"])
        )
        resolution = finding["resolution"]
        winners[pair] = (resolution["rule"], resolution["winner_doc_id"])
    rules_id = doc_by_file["doc01.md"]
    standard_id = doc_by_file["doc02.md"]
    instruction_id = doc_by_file["doc03.md"]
    assert winners[frozenset((rules_id, standard_id))] == (
        "hierarchy",
        rules_id,
    )
    assert winners[frozenset((rules_id, instruction_id))] == (
        "hierarchy",
        rules_id,
    )
    assert winners[frozenset((standard_id, instruction_id))] == (
        "hierarchy",
        standard_id,
    )
