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


def test_compound_header_keeps_source_dates_and_dotted_level(tmp_path):
    p = tmp_path / "source.md"
    p.write_text(
        "Редакция: 2025-03-14. Источник: https://example.org/i. "
        "Дата получения: 2025-06-02. Уровень документа: 3. (инструкция).\n"
        "\n## 1. Порядок\n\nДокумент применяется на участке.",
        encoding="utf-8",
    )
    doc = parse_document(p, "DOC-001").document
    assert doc.source_url == "https://example.org/i"
    assert doc.retrieved_at == date(2025, 6, 2)
    assert doc.version_date == date(2025, 3, 14)
    assert (doc.doc_type, doc.priority_level) == ("instruction", 3)
    assert doc.warnings == []


def _hierarchy_run(client, tmp_path, sources):
    paths = []
    for name, text in sources:
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        paths.append(path)
    documents = upload(client, paths)
    doc_by_file = {doc["file_name"]: doc["doc_id"] for doc in documents}
    run = analyze(client)
    url = f"/api/analyses/{run['run_id']}"
    return doc_by_file, url, client.get(f"{url}/findings").json()


def test_higher_level_wins_by_hierarchy(tmp_path, client):
    docs, _, findings = _hierarchy_run(
        client, tmp_path, [("doc02.md", STANDARD), ("doc03.md", INSTRUCTION)]
    )
    (finding,) = findings
    assert finding["resolution"]["rule"] == "hierarchy"
    assert finding["resolution"]["winner_doc_id"] == docs["doc02.md"]
    assert finding["proposal"]["target_doc_id"] == docs["doc03.md"]
    assert finding["proposal"]["replace_to"] == "15 кг"


def test_third_higher_source_supplies_both_target_values(tmp_path, client):
    doc_by_file, url, findings = _hierarchy_run(
        client,
        tmp_path,
        [
            ("doc01.md", RULES),
            ("doc02.md", STANDARD),
            ("doc03.md", INSTRUCTION),
        ],
    )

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
        "expert",
        None,
    )
    (group,) = client.get(f"{url}/groups").json()
    assert group["actionable"]
    assert [
        m["doc_id"] for m in group["members"] if m["status"] == "source"
    ] == [rules_id]
    assert {
        m["doc_id"]: (m["replace_from"], m["replace_to"])
        for m in group["members"]
        if m["status"] == "change"
    } == {standard_id: ("15 кг", "12 кг"), instruction_id: ("18 кг", "12 кг")}
