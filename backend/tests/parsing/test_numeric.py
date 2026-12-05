from pathlib import Path

import pytest
import yaml

from sbornik.domain.extraction.modality import (
    compile_modality_rules,
    find_modality,
    ModalityRules,
)
from sbornik.domain.extraction.numeric import (
    compile_numeric_rules,
    find_quantities,
    NumericRules,
)

LEXICONS = Path(__file__).resolve().parents[2] / "lexicons"


@pytest.fixture(scope="module")
def numeric_rules() -> NumericRules:
    data = yaml.safe_load((LEXICONS / "units.yaml").read_text("utf-8"))
    return compile_numeric_rules(data)


@pytest.fixture(scope="module")
def modality_rules() -> ModalityRules:
    data = yaml.safe_load((LEXICONS / "modality.yaml").read_text("utf-8"))
    return compile_modality_rules(data)


@pytest.mark.parametrize(
    "raw,low,high,periodic",
    [
        ("ровно 5 мм", 5, 5, False),
        ("не более 0,5 мм", None, 0.5, False),
        ("не должна превышать 28 фунтов", None, 28, False),
        ("не менее 18 мм", 18, None, False),
        (
            "Минимально допустимая толщина тормозного диска — 16 мм",
            16,
            None,
            False,
        ),
        ("от 5 до 7 мм", 5, 7, False),
        ("от 5 мм до 7 мм", 5, 7, False),
        ("5–7 мм", 5, 7, False),
        ("5 ± 0,2 мм", 4.8, 5.2, False),
        ("не реже одного раза в 12 месяцев", None, 12, True),
        ("не реже раза в 24 месяца", None, 24, True),
        ("каждые 24 месяца", 24, 24, True),
        ("each 1\u202f500 flight hours", 1500, 1500, True),
        ("ниже минус 40 °C", None, -40, False),
        ("−5…−3 °C", -5, -3, False),
    ],
)
def test_extract_quantity(raw, low, high, periodic, numeric_rules):
    text = "Требование: " + raw + "."
    [value] = find_quantities(text, rules=numeric_rules)

    fields = value.constraint_fields()
    assert (fields["low"], fields["high"], fields["periodic"]) == (
        low,
        high,
        periodic,
    )
    assert fields["raw"] == text[value.start : value.end]
    assert fields["raw"].endswith(raw.rsplit(" — ", 1)[-1])


def test_conversion_and_distinct_time_bases(numeric_rules):
    def find(text):
        return find_quantities(text, rules=numeric_rules)[0]

    inches = find("1 дюйм")
    centimeters = find("2,54 см")
    pounds = find("28 фунтов")

    assert inches.base_unit == centimeters.base_unit == "mm"
    assert inches.base_high == centimeters.base_high == 25.4
    assert pounds.base_high == pytest.approx(12.70058636)
    assert find("1 год").base_high == find("12 мес.").base_high == 12
    assert find("12 мес.").base_unit != find("360 дней").base_unit
    assert find("1500 лётных часов").dimension == "flight_hours"
    assert find("1500 ч.").dimension == "calendar_time"


def test_strict_limit_and_context_exclusion(numeric_rules):
    text = "При температуре ниже −40 °C выполнять каждые 300 лётных часов."
    condition, period = find_quantities(text, rules=numeric_rules)
    assert condition.high == -40
    assert condition.high_inclusive is False
    assert find_quantities(
        text, excluded=((0, condition.end),), rules=numeric_rules
    ) == [period]


def test_document_identifiers_and_dates_are_not_quantities(numeric_rules):
    text = (
        "ГОСТ Р 1234-2020, самолёт RRJ-95, дата 01.03.2026, "
        "см. п. 4.2 и ч. 2 документа. Зазор 5 мм."
    )
    [value] = find_quantities(text, rules=numeric_rules)
    assert value.raw == "5 мм"
    assert not find_quantities(
        "01.03.2026 мм; RRJ-95 мм; RRJ−95 мм", rules=numeric_rules
    )


def test_scope_can_exclude_signed_quantity(numeric_rules):
    scope = "При температуре ниже минус 40 °C"
    text = f"{scope} следует смазывать узел каждые 300 лётных часов."
    values = find_quantities(text, rules=numeric_rules)
    assert [value.base_high for value in values] == [-40, 300]

    [period] = find_quantities(
        text,
        rules=numeric_rules,
        excluded=((0, len(scope)),),
    )
    assert period.raw == "каждые 300 лётных часов"


@pytest.mark.parametrize(
    "text,force,polarity,explicit",
    [
        ("Проверка обязательна.", "must", "positive", True),
        ("Работа выполняется.", "must", "positive", False),
        ("Допускается не выполнять операцию.", "may", "negative", True),
        ("Не допускается выполнять операцию.", "must_not", "positive", True),
        ("The part shall not be installed.", "must_not", "positive", True),
        ("The part need not be inspected.", "may", "negative", True),
    ],
)
def test_find_modality(text, force, polarity, explicit, modality_rules):
    modal = find_modality(text, rules=modality_rules)
    assert modal.modality_fields() == {
        "force": force,
        "polarity": polarity,
        "explicit": explicit,
        "raw": text[modal.start : modal.end],
    }


def test_ambiguous_modal_english_is_not_silently_classified(modality_rules):
    modal = find_modality("The part may not be used.", rules=modality_rules)
    assert modal.force == "unknown"


def test_date_in_words_and_table_position_are_not_measurements(numeric_rules):
    text = (
        "Регистрация 14 марта 2028 года. Срок хранения 2 года.\n"
        "7г | Плита | Просвет 175 мкм"
    )
    values = find_quantities(text, rules=numeric_rules)
    assert [v.raw for v in values] == ["2 года", "175 мкм"]
    assert values[1].base_high == 0.175
    assert values[1].base_unit == "mm"


def test_parenthetical_conversion_requires_consistency(numeric_rules):
    for text, expected in [
        ("Ширина 25.4 mm (1.00 in).", [25.4]),
        ("Ширина 25.4 mm (3.00 in).", [25.4, 76.2]),
        ("Ширина 7 мм (толщина 3 мм).", [7, 3]),
    ]:
        values = find_quantities(text, rules=numeric_rules)
        assert [q.base_high for q in values] == expected
        assert all(q.raw == text[q.start : q.end] for q in values)
