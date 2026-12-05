import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.extraction import extract_claims


@pytest.mark.parametrize(
    "line, expected",
    [
        ("Фамилия: не указана", []),
        ("ФИО: нет данных", []),
        ("Фамилия: отсутствует", []),
        ("Фамилия: черных", ["черных"]),
        ("Фамилия: сидоров-петров", ["сидоров-петров"]),
        ("Ответственный: соколов А. П.", ["соколов"]),
        ("Проверил: И. А. смирнов.", ["смирнов"]),
        ("Подпись: петров Иван Сергеевич", ["петров"]),
        ("Проверил Иван Сергеевич петров.", ["петров"]),
        ("Проверил А. Б. Иванов. Согласовала И. В. Петрова.", []),
        ("Записать фамилию сотрудника. Контроль И. О. выполнен.", []),
        ("Сотрудник Иванов И. А. подписал акт.", []),
        ("Дежурный А. Б. выполнил осмотр.", []),
    ],
)
def test_spelling_checks_only_identified_surnames(
    tmp_path, container, line, expected
):
    path = tmp_path / "signatures.txt"
    path.write_text("4.1 " + line, encoding="utf-8")
    parsed = parse_document(path, "DOC-001")
    claims = extract_claims(parsed, container.analysis.lexicons, None)
    typos = [c for c in claims if c.extraction_method == "rule:surname_case"]
    assert [c.span.quote for c in typos] == expected
    for claim in typos:
        assert (
            claim.span.quote
            == parsed.source_text[claim.span.start : claim.span.end]
        )
        assert claim.span.clause == "4.1"
