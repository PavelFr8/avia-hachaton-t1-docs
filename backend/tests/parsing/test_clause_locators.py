from pathlib import Path

from sbornik.adapters.parsers import parse_document
from sbornik.domain.extraction import extract_claims, load_lexicons

LEXICONS = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")


def read(tmp_path, text):
    path = tmp_path / "input.txt"
    path.write_text(text)
    parsed = parse_document(path, "DOC-001")
    assert parsed.source_text == text
    claims = extract_claims(parsed, LEXICONS, None)
    for c in claims:
        span = c.span
        assert span.quote == text[span.start : span.end]
    return parsed.clauses, claims


def test_amending_instruction_and_enacted_clause_both_remain_traceable(
    tmp_path,
):
    clauses, claims = read(
        tmp_path,
        "8. Дополнить пунктами 41(2)–41(4) следующего содержания:\n"
        "«41(2). Длина детали — ровно 7 мм.\n"
        "41(3). Диаметр детали — ровно 4 мм.\n"
        "41(4). Ширина детали — ровно 8 мм.».\n"
        "9. Пункт 54 изложить в следующей редакции:\n"
        "«54. Длина троса — ровно 12 мм.».\n"
        "10. Диаметр втулки — ровно 5 мм.",
    )
    assert [(c.clause_id, c.parent_id) for c in clauses] == [
        ("8", None),
        ("41(2)", "8"),
        ("41(3)", "8"),
        ("41(4)", "8"),
        ("9", None),
        ("54", "9"),
        ("10", None),
    ]
    assert [s.span.clause for s in claims] == [
        "41(2)",
        "41(3)",
        "41(4)",
        "54",
        "10",
    ]
    assert claims[1].span.clause_label == "п. 8 изменений, п. 41(3)"


def test_standalone_parenthetical_item_and_reference_keep_separate(tmp_path):
    clauses, claims = read(
        tmp_path,
        "7.4 Правила обслуживания.\n7.4 (3). Длина детали — ровно 8 мм.\n"
        "Ссылка на п. 7.4 (5) приведена отдельно.\n"
        "7.4 (температура образца) не является новым подпунктом.",
    )
    assert "7.4(3)" in [c.clause_id for c in clauses]
    assert "7.4(5)" not in [c.clause_id for c in clauses]
    assert claims[0].span.clause == "7.4(3)"


def test_duplicate_clause_numbers_are_qualified_by_printed_chapter(tmp_path):
    _, claims = read(
        tmp_path,
        "Глава 3. ПЕРВАЯ ЧАСТЬ\n"
        "2.1 Радиус втулки — ровно 2 мм.\n"
        "ГЛАВА 4. ВТОРАЯ ЧАСТЬ\n"
        "2.1 Радиус втулки — ровно 3 мм.",
    )
    assert [c.span.clause for c in claims] == ["2.1", "2.1"]
    assert [c.span.clause_label for c in claims] == [
        "гл. 3, п. 2.1",
        "гл. 4, п. 2.1",
    ]


def test_unrelated_quote_is_not_enacted_by_an_amendment(tmp_path):
    clauses, _ = read(
        tmp_path,
        "3. Пункт 18 изложить в следующей редакции:\n"
        "«22. Это пример из другого документа».\n"
        "4. Пояснение: «19. Это также пример».",
    )
    assert [c.clause_id for c in clauses] == ["3", "4"]
