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


def test_minimum_and_maximum_apply_to_their_own_quantity(rules):
    source = (
        "Минимальная толщина покрытия — 50 мм; "
        "максимальная толщина покрытия составляет 0,7 см. "
        "Длина образца — 60 мм."
    )
    result = find_quantities(source, rules=rules)
    assert [(q.base_low, q.base_high) for q in result] == [
        (50, None),
        (None, 7),
        (60, 60),
    ]
    assert [source[q.start : q.end] for q in result] == [
        "50 мм",
        "0,7 см",
        "60 мм",
    ]


@pytest.mark.parametrize(
    "source,expected",
    [
        ("Минимальная толщина не должна превышать 12 мм.", (None, 12)),
        ("Максимальная ширина — не менее 25 мм.", (25, None)),
        ("Минимальная толщина. Ширина составляет 12 мм.", (12, 12)),
        ("Допустимая толщина покрытия — 12 мм.", (12, 12)),
        ("Предельная толщина покрытия — 12 мм.", (12, 12)),
        ("Минимальная масса упаковки — 12 мм.", (12, 12)),
        ("При минимальной высоте толщина покрытия — 12 мм.", (12, 12)),
        ("Минимальная толщина и ширина полосы — 12 мм.", (12, 12)),
    ],
)
def test_local_subject_and_explicit_operator_take_precedence(
    rules, source, expected
):
    [quantity] = find_quantities(source, rules=rules)
    assert (quantity.base_low, quantity.base_high) == expected
