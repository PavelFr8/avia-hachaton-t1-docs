import pytest

from sbornik.domain.extraction.context import recognize_context


@pytest.mark.parametrize(
    ("model", "verdict"),
    [("МС-21-310", "compatible"), ("МС-21-300", "conflict")],
)
def test_same_component_pressure_on_aircraft_variants(client, model, verdict):
    a = "Для самолёта МС-21-300 давление в амортизаторе АО-42 — 9 МПа."
    b = f"Давление в амортизаторе АО-42 самолётов {model} — 11 МПа."
    files = [
        ("files", ("a.txt", f"2.3 {a}".encode(), "text/plain")),
        ("files", ("b.txt", f"7.4 {b}".encode(), "text/plain")),
    ]
    response = client.post("/api/documents", files=files)
    assert response.status_code == 201
    response = client.post(
        "/api/analyses",
        json={
            "doc_ids": [doc["doc_id"] for doc in response.json()],
            "llm_mode": "off",
        },
    )
    run = response.json()["run_id"]
    (finding,) = client.get(f"/api/analyses/{run}/findings").json()
    assert finding["verdict"] == verdict
    if verdict == "compatible":
        assert finding["subtype"] == "disjoint_scope"
        assert finding["proposal"] is None
    first, second = finding["claim_a"], finding["claim_b"]
    assert first["entity_key"] == second["entity_key"] == "амортизатор ао-42"
    assert first["scope"]["aircraft"] == ["МС-21-300"]
    assert second["scope"]["aircraft"] == [model]
    assert (first["span"]["quote"], second["span"]["quote"]) == (a, b)


@pytest.mark.parametrize(
    ("text", "aircraft"),
    [
        ("Рабочее давление на самолёте ТУ-204 — 3 МПа.", ["ТУ-204"]),
        ("Давление в амортизаторе самолета типа ТУ-204 — 3 МПа.", ["ТУ-204"]),
        (
            "Давление — 3 МПа согласно руководству по эксплуатации "
            "самолёта ТУ-204.",
            [],
        ),
        ("Давление — 3 МПа, см. документ РЭ-14.", []),
    ],
)
def test_aircraft_qualifier_in_context(container, text, aircraft):
    context = recognize_context(
        text, lexicon=container.analysis.lexicons.context
    )
    assert context.scope.get("aircraft", []) == aircraft


@pytest.mark.parametrize(
    ("header", "field", "expected"),
    [
        (
            "Применимость - двигатели типа ПС-90 А, ПС-90 А-76",
            "engine",
            ["ПС-90А", "ПС-90А-76"],
        ),
        (
            "Применимость – вертолеты типа АНСАТ, АНСАТ-К "
            "(модель АНСАТ-К) и их модификации",
            "aircraft",
            ["АНСАТ", "АНСАТ-К"],
        ),
        (
            "Применимость - самолеты RRJ-95",
            "aircraft",
            ["RRJ-95"],
        ),
        (
            "Применимость: самолёты МС-21-300 и МС-21-310. См. РЭ-14.",
            "aircraft",
            ["МС-21-300", "МС-21-310"],
        ),
    ],
)
def test_inherits_all_models_listed_in_applicability_header(
    container, header, field, expected
):
    context = recognize_context(
        "Контроль выполнять каждые 12 месяцев.",
        (header,),
        lexicon=container.analysis.lexicons.context,
    )
    assert context.scope[field] == expected


def test_applicability_list_in_a_parent_clause(container):
    context = recognize_context(
        "Контролировать через каждые 25 л.ч.",
        (
            "Организациям вертолетов типа АНСАТ, АНСАТ-К выполнять осмотр.",
            "Применимость – вертолеты типа АНСАТ, АНСАТ-К (модель АНСАТ-К)",
        ),
        lexicon=container.analysis.lexicons.context,
    )
    assert context.scope["aircraft"] == ["АНСАТ", "АНСАТ-К"]


def test_model_in_parentheses_restricts_generic_type(container):
    context = recognize_context(
        "Выполнить проверку.",
        ("Применимость – вертолеты типа АНСАТ (модель АНСАТ-СК)",),
        lexicon=container.analysis.lexicons.context,
    )
    assert context.scope["aircraft"] == ["АНСАТ-СК"]
