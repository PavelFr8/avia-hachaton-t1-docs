from pathlib import Path

import pytest
import yaml

from sbornik.domain.extraction.context import (
    load_context_lexicon,
    recognize_context,
)
from sbornik.domain.extraction.numeric import (
    compile_numeric_rules,
    find_quantities,
)

LEXICONS = Path(__file__).resolve().parents[2] / "lexicons"


@pytest.fixture(scope="module")
def numeric():
    return compile_numeric_rules(
        yaml.safe_load((LEXICONS / "units.yaml").read_text())
    )


def test_age_range_without_explicit_upper_end_is_not_assumed_closed(numeric):
    text = (
        "Льгота для участников в возрасте от трёх до девяти лет "
        "составляет 35%."
    )
    assert [q.raw for q in find_quantities(text, rules=numeric)] == ["35%"]


@pytest.mark.parametrize(
    "tail,inclusive", [("включительно", True), ("не включительно", False)]
)
def test_age_end_explicit_in_source(numeric, tail, inclusive):
    text = f"Учащиеся в возрасте от 7 до 16 лет {tail} получают льготу."
    [quantity] = find_quantities(text, rules=numeric)
    assert (quantity.low, quantity.high) == (7, 16)
    assert quantity.high_inclusive is inclusive
    assert quantity.raw == f"от 7 до 16 лет {tail}"
    assert quantity.raw == text[quantity.start : quantity.end]


def test_elapsed_years_keep_ordinary_range(numeric):
    text = "Срок хранения заявлений детей составляет от 3 до 7 лет."
    [quantity] = find_quantities(text, rules=numeric)
    assert (quantity.low, quantity.high, quantity.base_unit) == (3, 7, "month")
    assert quantity.high_inclusive


def test_single_age_upper_end_follows_explicit_inclusive(numeric):
    [q] = find_quantities("Детям до 14 лет включительно", rules=numeric)
    assert (q.high, q.base_high, q.high_inclusive) == (14, 14, True)
    assert q.base_unit == "year_of_age"
    assert q.rule_id == "qty_upper_bound"


def test_wrapped_relative_clause_stays_in_exception():
    ctx = load_context_lexicon(LEXICONS / "context.yaml")
    exception = (
        "за исключением заявок по\nмаршрутам, расходы по которым "
        "оплачивает регион, и (или) рейсов, билеты на которые оплачивает "
        "работодатель, а также заявок, которые оплачивает муниципалитет"
    )
    text = f"Скидка составляет 35%, {exception}."
    assert recognize_context(text, lexicon=ctx).scope["exception"] == exception


def test_exception_stops_before_independent_main_clause():
    ctx = load_context_lexicon(LEXICONS / "context.yaml")
    text = (
        "За исключением аварийных работ, проверка выполняется каждые 8 часов."
    )
    scope = recognize_context(text, lexicon=ctx)
    assert scope.scope["exception"] == "За исключением аварийных работ"
    assert all(end <= text.index(",") for _, end in scope.excluded_spans)


def test_exception_stops_before_new_bullet():
    ctx = load_context_lexicon(LEXICONS / "context.yaml")
    text = "Проводить проверку, кроме тяжёлых работ\n• Выполнить осмотр."
    assert recognize_context(text, lexicon=ctx).scope["exception"] == (
        "кроме тяжёлых работ"
    )


@pytest.mark.parametrize(
    "phrase,relative",
    [("оборудование", "которое"), ("агрегат", "который")],
)
def test_relative_must_refer_to_the_excluded_noun(phrase, relative):
    ctx = load_context_lexicon(LEXICONS / "context.yaml")
    text = (
        f"Изделие — {phrase}, за исключением запасного модуля, "
        f"{relative} подлежит обязательной маркировке."
    )
    assert recognize_context(text, lexicon=ctx).scope["exception"] == (
        "за исключением запасного модуля"
    )


@pytest.mark.parametrize("heading", ["Приказ № 54", "Таблица 12"])
def test_wrapped_table_does_not_consume_adjacent_document_or_table(heading):
    ctx = load_context_lexicon(LEXICONS / "context.yaml")
    text = (
        "Требуется, кроме машин массой до 230 кг или\n"
        f"{heading},\nприцепов массой до 90 кг."
    )
    assert recognize_context(text, lexicon=ctx).scope["exception"] == (
        "кроме машин массой до 230 кг или"
    )
