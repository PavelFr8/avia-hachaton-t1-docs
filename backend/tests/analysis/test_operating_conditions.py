"""Section 6 requires evidence of overlapping operating conditions."""

import pytest

from tests.conftest import analyze


def compare(client, left, right, right_part="КК-7"):
    files = []
    for name, kind, value, condition, part in (
        ("a", "норматив", 5, left, "КК-7"),
        ("b", "регламент", 8, right, right_part),
    ):
        text = (
            f"created_for_testing: true\nОбозначение: Н-{name}\n"
            f"Тип документа: {kind}\nДата редакции: 01.01.2025\n\n"
            f"5.1 Зазор в шарнирном соединении кронштейна {part} — "
            f"не более {value} мм {condition}.\n"
        )
        files.append(("files", (f"{name}.txt", text.encode(), "text/plain")))
    assert client.post("/api/documents", files=files).status_code == 201
    path = "/api/analyses/" + analyze(client)["run_id"]
    return client.get(path + "/findings").json()


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("только в дневную смену", "только в ночную смену"),
        ("только до ремонта", "только после ремонта"),
        ("при эксплуатации на суше", "при эксплуатации на воде"),
        ("при полностью открытой створке", "при полностью закрытой створке"),
        ("при открытой створке днём", "при открытой створке ночью"),
    ],
)
def test_mutually_exclusive_operating_conditions(client, left, right):
    (card,) = compare(client, left, right)
    assert (card["verdict"], card["subtype"]) == (
        "compatible",
        "disjoint_scope",
    )
    assert card["proposal"] is None
    assert card["resolution"]["winner_doc_id"] is None


@pytest.mark.parametrize(
    ("left", "right", "verdict"),
    [
        (
            "кроме работ в ночную смену",
            "при работах в ночную смену",
            "compatible",
        ),
        (
            "кроме работ в ночную смену",
            "при работах в дневную смену",
            "conflict",
        ),
        ("во время ночной смены", "только в ночную смену", "conflict"),
        (
            "только в режиме стендовой имитации",
            "в ночную смену",
            "insufficient_data",
        ),
        ("при открытой створке", "при закрытом люке", "insufficient_data"),
        (
            "при повышенной вибрации",
            "при отсутствии вибрации",
            "insufficient_data",
        ),
        (
            "кроме нестандартных опор",
            "при открытой створке",
            "insufficient_data",
        ),
        (
            "кроме работ в ночную смену при открытой створке",
            "в ночную смену",
            "insufficient_data",
        ),
    ],
)
def test_only_matching_conditions_or_explicit_exceptions(
    client, left, right, verdict
):
    (card,) = compare(client, left, right)
    assert card["verdict"] == verdict
    if verdict == "compatible":
        assert card["resolution"]["rule"] == "special_scope"
    if verdict == "insufficient_data":
        assert card["resolution"]["requires_expert"]
        assert card["resolution"]["missing_data"]
        assert any(
            word in card["decisive_condition"].lower()
            for word in ("стендовой", "створке", "люке", "вибрации")
        )
    if verdict != "conflict":
        assert card["proposal"] is None


def test_different_component_in_same_shift_is_not_compared(client):
    assert not compare(client, "в ночную смену", "в ночную смену", "КК-8")
