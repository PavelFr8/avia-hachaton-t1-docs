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
