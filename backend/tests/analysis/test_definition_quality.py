"""Definitions are compared within one term and their printed conditions."""

import pytest

from tests.conftest import analyze


def _findings(
    client,
    left,
    right,
    explicit=False,
    term="Архивная метка",
    section="Требования",
):
    docs = []
    for side, body in enumerate((left, right)):
        line = (
            f"Для каждого макета термин «{term}» означает {body}."
            if explicit
            else f"{term} — {body}."
        )
        text = f"Уровень документа: {side + 1}\n1 {section}\n1.1 {line}"
        docs.append(("files", (f"{side}.txt", text.encode(), "text/plain")))
    assert client.post("/api/documents", files=docs).status_code == 201
    url = f"/api/analyses/{analyze(client)['run_id']}"
    return (
        client.get(url + "/findings").json(),
        client.get(url + "/export?format=full").json()["claims"],
    )


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (
            "знак с номером и датой испытания",
            "знак с датой испытания и номером",
        ),
        (
            "продолжительность или объём работы",
            "объём или длительность работы",
        ),
        ("запись с номером и датой", "запись с датой и номером"),
        ("знак с длительностью печати", "знак с продолжительностью печати"),
    ],
)
def test_equivalent_enumeration_is_not_a_conflict(client, left, right):
    rows, claims = _findings(client, left, right)
    assert len([c for c in claims if c["kind"] == "definition"]) == 2
    assert not rows


def test_equivalent_numeric_criterion_in_explicit_definition(client):
    rows, claims = _findings(
        client, "знак размером 1,0 мм", "знак размером 1.00 мм", explicit=True
    )
    assert len([c for c in claims if c["kind"] == "definition"]) == 2
    assert not rows


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("знак с номером и датой", "знак с номером или датой"),
        ("знак до испытания", "знак после испытания"),
        ("знак перед началом испытания", "знак после завершения испытания"),
        ("знак, включающий номер", "знак, не включающий номер"),
        ("знак только на бумаге", "знак только на металле"),
    ],
)
def test_distinct_criteria_and_operators_are_kept(client, left, right):
    [row], claims = _findings(client, left, right, explicit=True)
    assert len([c for c in claims if c["kind"] == "definition"]) == 2
    assert (row["verdict"], row["type"]) == ("conflict", "terminology")


def test_unresolved_paraphrase_requires_review(client):
    [row], _ = _findings(
        client,
        "документ для регистрации измерений",
        "бумага для записи результатов замера",
    )
    assert (row["verdict"], row["type"]) == (
        "insufficient_data",
        "terminology",
    )
    assert row["resolution"]["requires_expert"]
    assert row["proposal"] is None


def test_generic_defining_clause_outside_glossary(client):
    [row], claims = _findings(
        client,
        "бланк, который подписывают до осмотра",
        "бланк, который подписывают после осмотра",
        term="Карта смены",
    )
    assert all(c["entity"] == "карта смены" for c in claims)
    assert (row["verdict"], row["type"]) == ("conflict", "terminology")


def test_plain_message_is_not_a_definition(client):
    rows, claims = _findings(
        client,
        "бланк получен вчера",
        "бланк доставлен утром",
        term="Итог дня",
    )
    assert not [c for c in claims if c["kind"] == "definition"]
    assert not rows


@pytest.mark.parametrize(
    ("absent", "permitted", "expected"),
    [
        (
            "без действующей привязки к карточке оснастки",
            "даже при действующей привязке карточки",
            "conflict",
        ),
        (
            "без временной блокировки",
            "при временной блокировке",
            "conflict",
        ),
        (
            "без временной блокировки",
            "при постоянной блокировке",
            "insufficient_data",
        ),
        (
            "без действующей привязки к карточке оснастки",
            "даже при действующей привязке карточки сотрудника",
            "insufficient_data",
        ),
        (
            "без активной заявки от мастера",
            "даже при активной заявке мастеру",
            "insufficient_data",
        ),
        (
            "без временной блокировки",
            "даже при отсутствии временной блокировки",
            "insufficient_data",
        ),
    ],
)
def test_classification_with_explicit_presence_or_absence(
    client, absent, permitted, expected
):
    texts = (
        f"Свободная ячейка — физически пустое место {absent}.",
        f"Физически пустая ячейка считается свободной {permitted}.",
    )
    docs = [
        (
            "files",
            (f"{i}.txt", f"Уровень документа: {i+1}\n1.1 {line}".encode()),
        )
        for i, line in enumerate(texts)
    ]
    assert client.post("/api/documents", files=docs).status_code == 201
    run = analyze(client)["run_id"]
    [row] = client.get(f"/api/analyses/{run}/findings").json()
    assert (row["type"], row["verdict"]) == ("terminology", expected)
    assert {row[s]["span"]["quote"] for s in ("claim_a", "claim_b")} == set(
        texts
    )
    assert bool(row["proposal"]) == (expected == "conflict")


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("бланк до печати", "бланк после сборки"),
        ("бланк до окончания осмотра", "бланк после начала осмотра"),
        ("запись до первого осмотра", "запись после повторного осмотра"),
        (
            "перемещение, измеряемое при снятой нагрузке",
            "перемещение при снятой нагрузке",
        ),
    ],
)
def test_inconclusive_conditions_do_not_trigger_auto_replacement(
    client, left, right
):
    rows, _ = _findings(client, left, right, explicit=True)
    assert all(r["verdict"] == "insufficient_data" for r in rows)
    assert all(r["proposal"] is None for r in rows)


@pytest.mark.parametrize("section", ["Термины", "Определения"])
def test_short_glossary_heading_for_single_word_term(client, section):
    [row], claims = _findings(
        client,
        "лист до начала осмотра",
        "лист после осмотра",
        term="Формуляр",
        section=section,
    )
    assert all(c["entity"] == "формуляр" for c in claims)
    assert (row["verdict"], row["type"]) == ("conflict", "terminology")
