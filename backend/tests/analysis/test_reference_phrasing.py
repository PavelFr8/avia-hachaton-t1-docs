import pytest

from tests.conftest import analyze


def _editions(
    client, citation, transition, *, section="7.2", day="11.06.2026"
):
    texts = [
        f"Уровень документа: 3\n2.1 {citation}",
        "Стандарт ПДК.37.018. Учёт плит\nРедакция № 1, дата введения "
        "01.03.2025\n1.1 Редакция № 1 стандарта ПДК.37.018 "
        "применяется с 1 марта 2025 года.\n7.2 Массу плиты вносят в реестр.",
        "Стандарт ПДК.37.018. Учёт плит\n"
        f"Редакция № 2, дата введения {day}\n1.1 {transition}\n"
        f"{section} Массу плиты вносят в реестр.",
    ]
    files = [
        ("files", (f"x-{i}.txt", s.encode())) for i, s in enumerate(texts)
    ]
    uploaded = client.post("/api/documents", files=files)
    assert uploaded.status_code == 201
    url = f"/api/analyses/{analyze(client)['run_id']}"
    return [
        f
        for f in client.get(url + "/findings").json()
        if f["subtype"] == "outdated_reference"
    ]


CITATION = "Учёт ведут согласно редакции № 1 стандарта ПДК.37.018."
TRANSITION = (
    "Редакция № 1 стандарта ПДК.37.018 прекращает действие 11 июня 2026 года. "
    "С этой даты применяется редакция № 2."
)
CLAUSE_CITATION = "Применяют пункт 7.2 стандарта ПДК.37.018 в редакции 1."


@pytest.mark.parametrize("citation", [CITATION, CLAUSE_CITATION])
def test_dated_transition_preserves_exact_reference(client, citation):
    [row] = _editions(client, citation, TRANSITION)
    assert row["verdict"] == "version"
    assert row["claim_b"]["span"]["quote"] == TRANSITION
    assert row["resolution"]["winner_doc_id"] == "DOC-003"
    proposal = row["proposal"]
    assert proposal["replace_from"] in citation
    replacement = (
        "редакции № 2 стандарта ПДК.37.018"
        if citation == CITATION
        else "пункт 7.2 стандарта ПДК.37.018 в редакции 2"
    )
    assert proposal["replace_to"] == replacement
    if citation == CLAUSE_CITATION:
        assert any(
            s["doc_id"] == "DOC-003" and s["clause"] == "7.2"
            for s in row["supporting_spans"]
        )


@pytest.mark.parametrize(
    ("citation", "transition", "section", "day"),
    [
        (
            CITATION.replace("Учёт ведут", "В проекте учёт предлагали вести"),
            TRANSITION,
            "7.2",
            "11.06.2026",
        ),
        (CITATION.replace("№ 1", "№ 2"), TRANSITION, "7.2", "11.06.2026"),
        (CITATION.replace("018", "0180"), TRANSITION, "7.2", "11.06.2026"),
        (
            "Учёт ведут по стандарту ПДК.37.018.",
            TRANSITION,
            "7.2",
            "11.06.2026",
        ),
        (
            "Ранее учёт вели согласно редакции № 1 стандарта ПДК.37.018.",
            TRANSITION,
            "7.2",
            "11.06.2026",
        ),
        (CITATION, TRANSITION.replace("2026", "2027"), "7.2", "11.06.2027"),
    ],
)
def test_requires_pinned_live_reference(
    client, citation, transition, section, day
):
    assert not _editions(
        client, citation, transition, section=section, day=day
    )


def test_missing_destination_clause_is_not_an_automatic_edit(client):
    rows = _editions(client, CLAUSE_CITATION, TRANSITION, section="7.3")
    assert not any(row["proposal"] for row in rows)


@pytest.mark.parametrize(
    ("header", "phrase"),
    [
        ("Дата введения: 10.01.2027", "Применяется"),
        ("Дата введения: 10.01.2026", "Ранее применялся"),
        ("Статус: отменён", "Применяется"),
    ],
)
def test_simple_header_does_not_replace_future_or_historical_reference(
    client, header, phrase
):
    files = [
        f"1.2 {phrase} стандарт СТО-ВК-08 (редакция 1).",
        "Обозначение: СТО-ВК-08\nРедакция: 1\nДата редакции: 11.01.2025",
        "Обозначение: СТО-ВК-08\nРедакция: 2\nДата редакции: 10.01.2026\n"
        + header
        + "\nВзамен: СТО-ВК-08 редакция 1",
    ]
    assert client.post(
        "/api/documents",
        files=[
            ("files", (f"x-{i}.txt", s.encode())) for i, s in enumerate(files)
        ],
    ).is_success
    url = f"/api/analyses/{analyze(client)['run_id']}"
    assert not [
        r
        for r in client.get(url + "/findings").json()
        if r["subtype"] == "outdated_reference"
    ]


def test_replacement_does_not_invent_an_unprinted_successor_number(client):
    texts = [
        "1.2 Применяется стандарт СТО-ВК-08 (редакция 1).",
        "Обозначение: СТО-ВК-08\nРедакция: 1\nДата редакции: 11.01.2025",
        "Обозначение: СТО-ВК-08\nДата введения: 10.01.2026\n"
        "Взамен: СТО-ВК-08 редакция 1",
    ]
    assert client.post(
        "/api/documents",
        files=[
            ("files", (f"x-{i}.txt", s.encode())) for i, s in enumerate(texts)
        ],
    ).is_success
    url = f"/api/analyses/{analyze(client)['run_id']}"
    [row] = client.get(url + "/findings").json()
    assert row["verdict"] == "version"
    assert row["resolution"]["requires_expert"]
    assert row["proposal"] is None
