import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.extraction import extract_claims


def _read(tmp_path, container, text):
    p = tmp_path / "decision.txt"
    p.write_text(text)
    parsed = parse_document(p, "DOC-001")
    claims = extract_claims(parsed, container.analysis.lexicons, None)
    return parsed, [
        c for c in claims if c.extraction_method == "rule:directive_infinitive"
    ]


def test_operative_infinitives_preserve_source_and_references(
    tmp_path, container
):
    lead = "В связи с выявленным дефектом принимается следующее решение:"
    removal = "Выполнить демонтаж стойки согласно карте работ."
    report = "Результаты проверок по п.1 направить в отдел контроля."
    task = "ООО «Механик» оформить акт осмотра."
    parsed, claims = _read(
        tmp_path, container, f"{lead}\n1. {removal}\n2. {report}\n3. {task}"
    )
    assert [c.span.quote for c in claims] == [removal, report, task]
    assert [c.action for c in claims] == [
        "выполнить демонтаж",
        "направить",
        "оформить",
    ]
    for i, c in enumerate(claims, 1):
        assert c.kind == "requirement" and c.modality.force == "must"
        assert not c.modality.explicit and c.span.clause == str(i)
        assert c.value.text == parsed.source_text[c.span.start : c.span.end]


@pytest.mark.parametrize(
    "source",
    [
        "1. Выполнить демонтаж стойки.",
        "План работ:\n1. Выполнить демонтаж стойки.",
        "Пример:\nТРЕБУЮ:\n1. Выполнить демонтаж стойки.",
        "ТРЕБУЮ:\nПример заполнения:\n1. Выполнить монтаж стойки.",
        "ТРЕБУЮ:\nПлан работ:\n1. Выполнить монтаж стойки.",
        "ТРЕБУЮ:\n1. Цель работы — выполнить демонтаж.",
        "ТРЕБУЮ:\n1. Запланировано выполнить демонтаж стойки.",
        "ТРЕБУЮ:\n1. Выполнить демонтаж стойки не планируется.",
        "ТРЕБУЮ:\n1. Не выполнить демонтаж при проверке.",
        "ТРЕБУЮ:\n1. Результаты проверок по п.1 не направлять в отдел.",
        "ТРЕБУЮ:\n1. Для того чтобы выполнить демонтаж, изучить чертёж.",
    ],
)
def test_infinitive_outside_an_operative_order(tmp_path, container, source):
    _, claims = _read(tmp_path, container, source)
    assert not claims


@pytest.mark.parametrize("punctuation", [",", "."])
def test_addressee_and_maintenance_event_precede_operation(
    tmp_path, container, punctuation
):
    task = (
        "Обслуживающей организации, совместно с представителями "
        f"ООО «Механик»{punctuation}\nна ближайшей форме ТО, "
        "провести осмотр колёс."
    )
    _, claims = _read(tmp_path, container, f"ТРЕБУЮ:\n1. {task}")
    assert [c.action for c in claims] == ["провести осмотр"]
    assert "ближайшей форме ТО" in claims[0].span.quote
