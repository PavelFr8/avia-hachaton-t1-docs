from pathlib import Path

import pytest
import yaml

from sbornik.domain.extraction.numeric import (
    compile_numeric_rules,
    find_quantities,
)


@pytest.fixture(scope="module")
def rules():
    path = Path(__file__).resolve().parents[2] / "lexicons" / "units.yaml"
    return compile_numeric_rules(yaml.safe_load(path.read_text("utf-8")))


@pytest.mark.parametrize(
    "source,raw,low,high,base",
    [
        ("Шкала на 5 минут.", "5 минут", 5 / 1440, 5 / 1440, "day"),
        (
            "Ждали полторы минуты.",
            "полторы минуты",
            90 / 86400,
            90 / 86400,
            "day",
        ),
        (
            "Выдержка не менее 90 секунд.",
            "не менее 90 секунд",
            90 / 86400,
            None,
            "day",
        ),
        (
            "Каждые десять календарных дней проверяют папки.",
            "Каждые десять календарных дней",
            10,
            10,
            "day",
        ),
        (
            "Доставить за три рабочих дня.",
            "три рабочих дня",
            3,
            3,
            "business_day",
        ),
        ("Ширина 2 688 пикселей.", "2 688 пикселей", 2688, 2688, "px"),
        (
            "Срок не более 180 часов фактической работы привода.",
            "не более 180 часов фактической работы",
            None,
            180,
            "operating_hour",
        ),
        (
            "Скорость от 36 км/ч до 20 м/с.",
            "от 36 км/ч до 20 м/с",
            10,
            20,
            "m/s",
        ),
        ("Давление 15 мПа.", "15 мПа", 0.015, 0.015, "Pa"),
        ("Давление 15 МПа.", "15 МПа", 15000000, 15000000, "Pa"),
        (
            "Плановый визит через двадцать два месяца.",
            "двадцать два месяца",
            22,
            22,
            "month",
        ),
    ],
)
def test_normalized_values_from_prose(rules, source, raw, low, high, base):
    [quantity] = find_quantities(source, rules=rules)
    assert source[quantity.start : quantity.end] == quantity.raw == raw
    assert (quantity.base_low, quantity.base_high, quantity.base_unit) == (
        low,
        high,
        base,
    )


def test_stated_calendar_year_and_mass_in_grams(rules):
    source = (
        "СМ-9, декабрь 2026 г. Изделие выпущено в 2025 году. Масса 2026 г."
    )
    [mass] = find_quantities(source, rules=rules)
    assert mass.raw == "2026 г"
    assert mass.base_low == 2.026


def test_partial_date_after_sentence_segmentation(rules):
    assert not find_quantities(
        "декабря 2026 года, закрытие смены", rules=rules
    )


def test_unknown_compound_unit_not_reported_as_length(rules):
    assert not find_quantities("Коэффициент 7 мм/об.", rules=rules)


@pytest.mark.parametrize(
    ("text", "raw", "lower", "upper"),
    [
        (
            "Ответ выдать не позднее третьего рабочего дня после приема.",
            "не позднее третьего рабочего дня",
            None,
            3,
        ),
        (
            "Ответ выдавать на пятый рабочий день после регистрации.",
            "на пятый рабочий день",
            5,
            5,
        ),
        (
            "Предельный срок отправки накладной — четыре рабочих дня "
            "после регистрации.",
            "четыре рабочих дня",
            None,
            4,
        ),
        (
            "На отправку накладной отводится четыре рабочих дня.",
            "четыре рабочих дня",
            None,
            4,
        ),
    ],
)
def test_relative_deadlines_in_working_days(rules, text, raw, lower, upper):
    [value] = find_quantities(text, rules=rules)
    assert (value.raw, value.base_low, value.base_high, value.base_unit) == (
        raw,
        lower,
        upper,
        "business_day",
    )


def test_standalone_ordinal_is_not_a_duration(rules):
    assert not find_quantities("Третий рабочий день прошёл.", rules=rules)
    assert not find_quantities("Пятый метр троса отмечен.", rules=rules)


def test_flight_time_abbreviation_and_repeat_tolerance(rules):
    [q] = find_quantities("каждые 25±5 л.ч.", rules=rules)
    assert (q.base_low, q.base_high, q.base_unit, q.periodic) == (
        20,
        30,
        "FH",
        True,
    )


def test_accumulated_resource_selects_parts_and_does_not_set_two_limits(
    tmp_path,
):
    from sbornik.adapters.parsers import parse_document
    from sbornik.domain.extraction import extract_claims, load_lexicons

    path = tmp_path / "resource.txt"
    path.write_text(
        "2. Подшипникам, имеющим наработку менее 270 л.ч. на момент осмотра, "
        "установить ограничение ресурса – 290 л.ч. "
        "Подшипникам, имеющим наработку 270 л.ч. и более на момент осмотра, "
        "установить ограничение ресурса 90 л.ч. сверх наработанного."
    )
    lex = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")
    result = extract_claims(parse_document(path, "DOC-001"), lex, None)
    values = [c for c in result if c.dimension == "flight_hours"]
    assert [(q.value.base_low, q.value.base_high) for q in values] == [
        (None, 290),
        (None, 90),
    ]
    assert [q.attribute for q in values] == ["ресурс", "остаточный ресурс"]
    assert all(len(q.scope.unresolved) == 1 for q in values)
    assert values[1].span.quote.startswith("Подшипникам,")


def test_daily_flight_check_uses_flight_days(rules):
    source = "Выполнять в конце каждого летного дня при подготовке."
    [quantity] = find_quantities(source, rules=rules)
    assert quantity.raw == "в конце каждого летного дня"
    assert (quantity.periodic, quantity.base_unit, quantity.base_high) == (
        True,
        "flight_day",
        1,
    )
    assert not find_quantities("Каждый метр отмечен краской.", rules=rules)


def test_unrepresentable_number_does_not_hide_following_measurement(rules):
    source = f"Извлеченные данные {'9' * 400} мм. Зазор 5 мм."
    assert [q.raw for q in find_quantities(source, rules=rules)] == ["5 мм"]


def test_latest_and_earliest_cardinal_deadlines(rules):
    source = "Не позднее 3 рабочих дней. Не ранее двух рабочих дней."
    upper, lower = find_quantities(source, rules=rules)
    assert (upper.base_low, upper.base_high) == (None, 3)
    assert (lower.base_low, lower.base_high) == (2, None)


def test_si_second_and_preposition_are_distinguished(rules):
    source = "Контейнер 3 с документами. Выдержка 0,5 с перед включением."
    [value] = find_quantities(source, rules=rules)
    assert value.raw == "0,5 с"
    assert value.base_high == 0.5 / 86400
    assert not find_quantities(
        "Применить вариант 2 с 01.12.2026.", rules=rules
    )
    assert not find_quantities(
        "Учесть пункт 4 с момента регистрации.", rules=rules
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("5 тысяч часов", 5000),
        ("2 тысячи метров", 2000),
        ("2,5 тысячи метров", 2500),
        ("2 тысячи 150 метров", 2150),
        ("0 тысяч метров", 0),
        ("5 тыс. часов", 5000),
        ("один миллион три тысячи пять метров", 1003005),
    ],
)
def test_scale_word_keeps_the_leading_coefficient(rules, text, expected):
    [quantity] = find_quantities(text, rules=rules)
    assert quantity.raw == text
    assert quantity.low == quantity.high == expected


def test_scanned_tolerance_signs_are_not_the_tolerance_alone(rules):
    assert not find_quantities("каждые 25+5 летных часов", rules=rules)
    assert not find_quantities("каждые 25:5 л.ч.", rules=rules)
    [q] = find_quantities("каждые 25±5 л.ч.", rules=rules)
    assert (q.base_low, q.base_high, q.base_unit) == (20, 30, "FH")


def test_stated_flight_hours_do_not_turn_into_calendar_days(rules):
    text = "Налет 896,5 часов, срок хранения 24 часа, наработка 25 часов."
    values = find_quantities(text, rules=rules)
    assert [(q.base_high, q.base_unit) for q in values] == [
        (896.5, "FH"),
        (1, "day"),
        (25, "operating_hour"),
    ]
