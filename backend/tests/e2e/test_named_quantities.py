"""Именованные величины и периодичность в обычной загрузке документов."""

import pytest

from tests.conftest import analyze


def analyze_pair(client, texts):
    files = [
        (
            "files",
            (
                f"source-{i}.md",
                f"Уровень документа: {i}\n\n1.1 {text}".encode(),
                "text/markdown",
            ),
        )
        for i, text in enumerate(texts, 1)
    ]
    assert client.post("/api/documents", files=files).status_code == 201
    url = f"/api/analyses/{analyze(client)['run_id']}"
    return client.get(f"{url}/export?format=full").json()


@pytest.mark.parametrize(
    "subject,values,kind,verdict",
    [
        ("Ширина рамки РМ-22", ("14 мм", "1,7 см"), "units", "conflict"),
        ("Высота опоры", ("18 мм", "21 мм"), "numeric", "conflict"),
        (
            "Минимальное число тренировок в год",
            ("**2 раза**", "**3 раза**"),
            "numeric",
            "conflict",
        ),
        (
            "Минимальная толщина покрытия",
            ("**50 мм**", "**60 мм**"),
            "numeric",
            "conflict",
        ),
    ],
)
def test_named_values_have_subject_bounds_and_finding(
    client, subject, values, kind, verdict
):
    report = analyze_pair(client, [f"{subject} — {v}." for v in values])
    a, b = [c for c in report["claims"] if c["kind"] == "quantity"]
    assert a["attribute"] and a["attribute"] == b["attribute"]
    assert a["entity"] and a["entity"] == b["entity"]
    if subject.startswith("Миним"):
        assert all(c["normalized"]["high"] is None for c in (a, b))
    (finding,) = report["conflicts"]
    assert (finding["type"], finding["verdict"]) == (kind, verdict)


def test_one_time_per_year_matches_12_months(client):
    prefix = "Проверка стойки СТ-46 проводится "
    report = analyze_pair(
        client, [prefix + "каждые 12 месяцев.", prefix + "один раз в год."]
    )
    a, b = [c for c in report["claims"] if c["kind"] == "quantity"]
    assert a["attribute"] and a["attribute"] == b["attribute"]
    assert a["normalized"]["low"] == b["normalized"]["low"] == 12
    (finding,) = report["conflicts"]
    assert finding["verdict"] == "compatible"


@pytest.mark.parametrize(
    "left,right",
    [
        ("Высота опоры — 18 мм.", "Ширина опоры — 21 мм."),
        (
            "Минимальное число тренировок в год — 2 раза.",
            "Минимальное число тренировок в месяц — 3 раза.",
        ),
        (
            "Масса багажа на пассажира — 12 кг.",
            "Масса багажа на экипаж — 21 кг.",
        ),
    ],
)
def test_named_subject_or_counting_period_must_match(client, left, right):
    report = analyze_pair(client, [left, right])
    assert len([c for c in report["claims"] if c["kind"] == "quantity"]) == 2
    assert not any(c["verdict"] == "conflict" for c in report["conflicts"])


def test_explicit_item_count_uses_the_named_unit_and_condition(client):
    prefix = "При контрольной печати число строк в проверочном листе "
    report = analyze_pair(
        client,
        [
            prefix + "должно составлять не менее 18.",
            prefix + "должно составлять не более 17.",
        ],
    )
    a, b = [c for c in report["claims"] if c["kind"] == "quantity"]
    assert a["normalized"]["low"] == 18 and b["normalized"]["high"] == 17
    assert a["entity"] and a["entity"] == b["entity"]
    assert "строк" in a["attribute"]
    assert a["scope"]["phase"] == ["при контрольной печати"]
    (finding,) = report["conflicts"]
    assert (finding["type"], finding["verdict"]) == ("numeric", "conflict")


@pytest.mark.parametrize(
    "first,second,expected",
    [
        ("без заводской выемки", "с заводской выемкой", "compatible"),
        ("с заводской выемкой", "с заводской выемкой", "conflict"),
        ("с заводской выемкой", "с красной маркировкой", "insufficient_data"),
    ],
)
def test_counted_parts_keep_parent_applicability(
    client, first, second, expected
):
    def cases(variant, number):
        return (
            f"Настоящий пункт применяется только к футлярам {variant}.\n"
            f"1.1.1 В каждый футляр помещают ровно {number} защитных чехла."
        )

    report = analyze_pair(client, [cases(first, "два"), cases(second, "три")])
    a, b = [c for c in report["claims"] if c["kind"] == "quantity"]
    assert a["normalized"]["low"] == 2 and b["normalized"]["high"] == 3
    assert a["scope"]["evidence"][0]["clause"] == "1.1"
    (finding,) = report["conflicts"]
    assert finding["verdict"] == expected


def test_dimension_survives_word_order_and_grammatical_case(client):
    report = analyze_pair(
        client,
        [
            "Высота опоры РП-68 — 18 мм.",
            "Опора РП-68 должна иметь высоту 21 мм.",
        ],
    )
    a, b = [c for c in report["claims"] if c["kind"] == "quantity"]
    assert a["attribute"] == b["attribute"] == "высота"
    (finding,) = report["conflicts"]
    assert finding["type"] == "numeric"


def test_distinct_named_height_qualifiers_do_not_collide(client):
    report = analyze_pair(
        client,
        [
            "Рабочая высота опоры РП-68 — 18 мм.",
            "Транспортная высота опоры РП-68 — 21 мм.",
        ],
    )
    a, b = [c for c in report["claims"] if c["kind"] == "quantity"]
    assert all(c["attribute"] is not None for c in (a, b))
    assert a["attribute"] != b["attribute"]
    assert not any(c["verdict"] == "conflict" for c in report["conflicts"])


def test_object_name_keeps_dependents_and_uses_nominative(client):
    report = analyze_pair(
        client,
        [
            "Масса груза на пассажира — 12 кг.",
            "Масса груза на экипаж — 21 кг.",
        ],
    )
    fields = {c["entity"] for c in report["claims"] if c["kind"] == "quantity"}
    assert fields == {"груз на пассажира", "груз на экипаж"}


def test_object_modifier_agrees_with_its_head(client):
    report = analyze_pair(
        client,
        [
            "Масса переносного оборудования — 12 кг.",
            "Масса переносного оборудования — 21 кг.",
        ],
    )
    fields = {c["entity"] for c in report["claims"] if c["kind"] == "quantity"}
    assert fields == {"переносное оборудование"}


def test_opposite_frequency_directions_are_preserved(client):
    report = analyze_pair(
        client,
        [
            "Осмотр стойки МТ-07 проводят не чаще одного раза в два года.",
            "Осмотр стойки МТ-07 проводят не реже, чем раз в год.",
        ],
    )
    quantities = [c for c in report["claims"] if c["kind"] == "quantity"]
    bounds = [
        (c["normalized"]["low"], c["normalized"]["high"]) for c in quantities
    ]
    assert bounds == [(24, None), (None, 12)]
    (finding,) = report["conflicts"]
    assert (finding["type"], finding["verdict"]) == ("dates", "conflict")
