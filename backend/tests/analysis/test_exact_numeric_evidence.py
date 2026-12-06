import pytest

from tests.conftest import analyze


def findings(client, left, right):
    texts = [f"1.2. {left}", f"5.3. {right}"]
    files = [
        ("files", (f"item-{i}.txt", text.encode()))
        for i, text in enumerate(texts)
    ]
    client.post("/api/documents", files=files).raise_for_status()
    path = "/api/analyses/" + analyze(client)["run_id"]
    cards = client.get(path + "/findings").json()
    rows = client.get(path + "/export?format=json").json()["findings"]
    return cards, rows


@pytest.mark.parametrize(
    ("subject", "left", "right", "base", "verdict"),
    [
        (
            "расстояние от торца до центра отверстия",
            "На лекале расстояние от торца до центра отверстия "
            "принимают равным 32 мм.",
            "На лекале расстояние от торца до центра отверстия "
            "принимают равным 3,7 см.",
            ("32 мм", "37 мм"),
            "conflict",
        ),
        (
            "ширина латунной полосы",
            "Рабочая ширина латунной полосы составляет 4,8 см.",
            "Рабочая ширина латунной полосы составляет 48 мм.",
            ("48 мм", "48 мм"),
            "compatible",
        ),
    ],
    ids=["different-distances", "equivalent-widths"],
)
def test_exact_values_identify_the_dimension_and_both_amounts(
    client, subject, left, right, base, verdict
):
    [card], [row] = findings(client, left, right)
    assert card["verdict"] == verdict
    assert (row["quote_a"], row["quote_b"]) == (left, right)
    assert len(row) == 10
    for text in (
        card["decisive_condition"],
        card["explanation"],
        row["unification"],
    ):
        assert subject in text.lower()
        for value in set(base):
            assert text.count(value) >= base.count(value)
    if verdict == "conflict":
        assert card["resolution"]["requires_expert"]
        assert card["proposal"] is None


@pytest.mark.parametrize(
    "right",
    [
        "На лекале расстояние от центра отверстия до торца "
        "второго держателя принимают равным 3,7 см.",
        "На лекале расстояние от торца до центра отверстия "
        "принимают равным 37 кг.",
    ],
)
def test_similar_text_is_insufficient_for_numeric_identity(client, right):
    left = (
        "На лекале расстояние от торца до центра отверстия "
        "принимают равным 32 мм."
    )
    cards, rows = findings(client, left, right)
    assert cards == rows == []


def test_close_values_with_the_same_suffix_keep_both_actual_results(client):
    left = "Оставляют 2,006 см между выступами на салазках."
    right = "Оставляют 20 мм между выступами на салазках."
    [card], _ = findings(client, left, right)
    assert card["verdict"] == "conflict"
    explanation = card["explanation"]
    for token in ("между выступами на салазках", "20,06 мм", "20 мм"):
        assert token in explanation
    assert "разные точные значения" in explanation


@pytest.mark.parametrize(
    ("left", "right", "outcome"),
    [
        ("100 мм", "100,4 мм", "incompatible"),
        ("10 см", "100,4 мм", "incompatible"),
        ("10 см", "100 мм", "equal_after_conversion"),
        ("10,0 ± 0,1 см", "100 ± 1 мм", "equal_after_conversion"),
        ("100 ± 1 мм", "100,4 ± 1 мм", "limits_differ"),
        ("100 ± 0,1 мм", "100,4 ± 0,1 мм", "incompatible"),
    ],
)
def test_exact_nominals_and_printed_tolerances(client, left, right, outcome):
    frame = "Номинальная длина мерной пластинки составляет {}."
    [card], [row] = findings(client, frame.format(left), frame.format(right))
    assert card["subtype"] == outcome
    assert row["quote_a"] == frame.format(left)
    assert row["quote_b"] == frame.format(right)
