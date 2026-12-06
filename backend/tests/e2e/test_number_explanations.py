"""Public explanations must keep a common source unit readable."""

import pytest

from tests.e2e.test_named_quantities import analyze_pair


@pytest.mark.parametrize(
    "parameter,values,expected,forbidden",
    [
        (
            "Ресурс",
            ("**2000 часов**", "**3000 часов**"),
            "2000 часов",
            (" day", "**"),
        ),
        (
            "Интервал осмотра",
            ("1000 лётных часов", "2000 лётных часов"),
            "лётных часов",
            (" FH", " day"),
        ),
        ("Интервал осмотра", ("1 час", "60 минут"), "60 мин", (" day",)),
        ("Интервал осмотра", ("1 год", "12 месяцев"), "12 мес.", ("month",)),
        ("Ширина", ("18 мм", "1,4 см"), "14 мм", (" mm",)),
    ],
)
def test_readable_values(client, parameter, values, expected, forbidden):
    report = analyze_pair(
        client, [f"{parameter} узла КР-92 — {v}." for v in values]
    )
    (row,) = report["conflicts"]
    explanation = row["explanation"]
    assert expected in explanation
    assert not any(token in explanation for token in forbidden)
