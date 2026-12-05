"""Общие правила предмета сравнения для незнакомых формулировок.

Фразы намеренно не совпадают с set_A и set_B: проверяем правило, а не
конкретный документ.
"""

from pathlib import Path

import pytest

from sbornik.domain.extraction.context import (
    load_context_lexicon,
    recognize_context,
)


@pytest.fixture(scope="module")
def lexicon():
    backend = Path(__file__).resolve().parents[2]
    return load_context_lexicon(backend / "lexicons" / "context.yaml")


@pytest.mark.parametrize(
    "text",
    (
        "Допустимый износ втулки ВТ-2 — не более 0,2 мм.",
        "Износ втулки ВТ-2 не должен превышать 0,3 мм.",
        "Предельный износ втулки ВТ-2 составляет 0,25 мм.",
    ),
)
def test_wear_is_a_parameter(lexicon, text):
    match = recognize_context(text, lexicon=lexicon)
    assert match.entity == "втулка ВТ-2"
    assert match.attribute == "износ"


def test_wear_check_keeps_its_own_parameter(lexicon):
    text = "Проверка тормозного диска ТД-4 на износ выполняется каждые 6 мес."
    match = recognize_context(text, lexicon=lexicon)
    assert match.attribute == "периодичность проверки на износ"


@pytest.mark.parametrize(
    ("text", "entity"),
    (
        (
            "Замена гидрожидкости в баке Б-4 выполняется через каждые "
            "1000 лётных часов.",
            "бак Б-4",
        ),
        ("Фильтр ФН-2 заменяется каждые 400 лётных часов.", "фильтр ФН-2"),
        ("Замена фильтра ФН-2 — каждые 12 месяцев.", "фильтр ФН-2"),
    ),
)
def test_periodic_replacement_is_replacement_interval(lexicon, text, entity):
    match = recognize_context(text, lexicon=lexicon)
    assert match.entity == entity
    assert match.attribute == "интервал замены"


def test_replacement_by_operating_time_stays_resource(lexicon):
    text = (
        "Замена фильтроэлемента ФГ-3 выполняется по выработке "
        "500 лётных часов."
    )
    match = recognize_context(text, lexicon=lexicon)
    assert match.attribute == "ресурс"


@pytest.mark.parametrize(
    "text",
    (
        "Осмотр крепления панели П-7 выполняется перед каждым полётом.",
        "Осмотр крепления панели П-7 допускается не выполнять.",
    ),
)
def test_inspection_action_from_leading_noun(lexicon, text):
    match = recognize_context(text, lexicon=lexicon)
    assert match.entity == "панель П-7"
    assert match.action == "осмотр крепления"


@pytest.mark.parametrize(
    "text",
    (
        "Проверка затяжки хомутов Х-3 выполняется обязательно ежедневно.",
        "Проверку затяжки хомутов Х-3 допускается не проводить.",
    ),
)
def test_action_is_normalised_across_cases(lexicon, text):
    match = recognize_context(text, lexicon=lexicon)
    assert match.entity == "хомут Х-3"
    assert match.action == "проверка затяжки"


def test_lexicon_action_wins_over_generic_one(lexicon):
    text = (
        "После замены гидроаккумулятора ГА-12 проверка герметичности "
        "соединений обязательна."
    )
    match = recognize_context(text, lexicon=lexicon)
    assert match.action == "проверка герметичности соединений"


@pytest.mark.parametrize(
    ("text", "aircraft"),
    (
        ("Давление в шинах колёс самолётов RRJ-95LR — 0,9 МПа.", "RRJ-95LR"),
        ("Масса груза самолёта RRJ-95B не должна превышать 10 т.", "RRJ-95B"),
    ),
)
def test_aircraft_type_without_preposition(lexicon, text, aircraft):
    match = recognize_context(text, lexicon=lexicon)
    assert match.scope.get("aircraft") == [aircraft]
