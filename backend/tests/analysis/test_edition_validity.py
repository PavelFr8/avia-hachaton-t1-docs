import pytest


def compare(
    client, old_header, new_header, *, code="УЧ-714", day="2026-12-05"
):
    files = []
    for number, (mark, header, value) in enumerate(
        [("УЧ-714", old_header, 5), (code, new_header, 8)]
    ):
        text = (
            f"created_for_testing: true\nОбозначение: {mark}\n"
            f"{header}\n\n5.1 Зазор кронштейна КК-709 — не более {value} мм."
        )
        files.append(("files", (f"file{number}.txt", text.encode())))
    docs = client.post("/api/documents", files=files).json()
    run = client.post("/api/analyses", json={"analysis_date": day}).json()
    rows = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    return docs, rows


def test_cancelled_norm_does_not_override_active_regulation(client):
    docs, rows = compare(
        client,
        "Тип документа: норматив\nСтатус: отменён",
        "Тип документа: регламент",
        code="УЧ-705",
    )
    assert docs[0]["status"] == "cancelled"
    assert not any(row["proposal"] for row in rows)


@pytest.mark.parametrize("day", ["2026-12-05", "2027-01-01"])
def test_future_edition_never_becomes_stale_or_wins_early(client, day):
    docs, rows = compare(
        client,
        "Редакция: 1\nДата введения: 01.01.2027",
        "Редакция: 2\nДата введения: 01.01.2028\nЗаменяет: УЧ-714 ред. 1",
        day=day,
    )
    assert not any(
        row["proposal"] or row["stale_edition_of"] == docs[1]["doc_id"]
        for row in rows
    )


def test_lack_of_dates_is_reported_for_two_numbered_editions(client):
    _, rows = compare(client, "Редакция: 1", "Редакция: 2")
    [row] = rows
    assert (
        row["resolution"]["requires_expert"]
        and row["resolution"]["missing_data"]
    )
    assert (
        row["resolution"]["winner_doc_id"] is None and row["proposal"] is None
    )


@pytest.mark.parametrize(
    "day,expected", [("2025-12-31", True), ("2026-01-01", False)]
)
def test_printed_end_date_preserved_inclusively(client, day, expected):
    docs, rows = compare(
        client,
        "Тип документа: норматив\nРедакция 1. Дата утверждения "
        "15.01.2024. Действует с 01.02.2024 по 31.12.2025 включительно.",
        "Тип документа: регламент",
        code="УЧ-715",
        day=day,
    )
    assert docs[0]["effective_until"] == "2025-12-31"
    assert (
        any(
            r["resolution"]["winner_doc_id"] == docs[0]["doc_id"] for r in rows
        )
        == expected
    )


def test_replacement_across_two_codes_is_a_version_event(client):
    docs, rows = compare(
        client,
        "Тип документа: норматив\nДата введения: 01.03.2024",
        "Тип документа: регламент\nДата введения: 01.02.2026\n"
        "Заменяет: УЧ-714",
        code="УЧ-715",
    )
    [row] = rows
    assert row["verdict"] == "version" and row["type"] == "reference"
    assert row["stale_edition_of"] == docs[0]["doc_id"]
    assert row["resolution"]["winner_doc_id"] == docs[1]["doc_id"]
    assert row["resolution"]["rule"] == "explicit_supersede"


def test_replacement_does_not_require_a_quantity_in_the_repealed_document(
    client,
):
    first = (
        "created_for_testing: true\nОбозначение: УЧ-742\nТип "
        "документа: стандарт\n\n1.1 Применяют данный текст."
    )
    second = (
        "created_for_testing: true\nОбозначение: УЧ-748\nТип "
        "документа: стандарт\nДата введения: 10.12.2025\nЗаменяет: УЧ-742"
    )
    docs = client.post(
        "/api/documents",
        files=[
            ("files", ("a.txt", first.encode())),
            ("files", ("b.txt", second.encode())),
        ],
    ).json()
    run = client.post(
        "/api/analyses", json={"analysis_date": "2026-01-01"}
    ).json()
    url = f"/api/analyses/{run['run_id']}"
    [row] = client.get(url + "/findings").json()
    assert row["stale_edition_of"] == docs[0]["doc_id"]
    claims = client.get(url + "/export", params={"format": "full"}).json()[
        "claims"
    ]
    assert row["claim_a"]["claim_id"] in {
        claim["claim_id"] for claim in claims
    }


# Each code and date belongs to this fictional training exercise.
_FIRST = "2091-TEST-71"
_SECOND = "2091-TEST-72"
_ISSUER = "2092-TEST-90"


def revocations(client, clause):
    files = []
    for i, (code, day, body) in enumerate(
        [
            (_FIRST, "07 марта 2091", ""),
            (_SECOND, "18 мая 2091", ""),
            (_ISSUER, "01 июня 2092", f"2. {clause}"),
        ]
    ):
        text = (
            "created_for_testing: true\nДИРЕКТИВА ЛЕТНОЙ ГОДНОСТИ\n"
            f"{day} года № {code}\n{body}"
        )
        files.append(("files", (f"example-{i}.txt", text.encode())))
    response = client.post("/api/documents", files=files)
    response.raise_for_status()
    docs = {doc["doc_id"]: doc["designation"] for doc in response.json()}
    run = client.post("/api/analyses", json={"analysis_date": "2092-06-02"})
    run.raise_for_status()
    path = f"/api/analyses/{run.json()['run_id']}/findings"
    return {
        docs[row["stale_edition_of"]]
        for row in client.get(path).json()
        if row["resolution"]["rule"] == "explicit_supersede"
    }


@pytest.mark.parametrize(
    "sentence",
    [
        f"Действие ДЛГ № {_FIRST} и № {_SECOND} прекратить.",
        f"Действие ДЛГ № {_FIRST} от 07.03.2091,\n"
        f"№ {_SECOND} от 18.05.2091 отменяется в связи со следующими "
        "изменениями, внесёнными в руководство.",
        "Признать утратившими силу следующие директивы лётной годности: "
        f"от 07.03.2091 № {_FIRST}; от 18.05.2091 № {_SECOND}.",
    ],
)
def test_all_targets_governed_by_the_revoking_verb(client, sentence):
    assert revocations(client, sentence) == {_FIRST, _SECOND}


@pytest.mark.parametrize(
    "sentence",
    [
        f"Действие ДЛГ № {_FIRST} и № {_SECOND} отменяется в связи "
        "с изменениями только для опытных макетов.",
        f"Действие ДЛГ № {_FIRST} и № {_SECOND} отменяется в связи "
        "с изменениями с 01.01.2095.",
        f"Действие ДЛГ № {_FIRST} и № {_SECOND} отменяется в связи "
        "с остановкой стенда на период работ.",
        f"Не прекращать действие ДЛГ № {_FIRST}.",
        f"Прекратить действие ДЛГ № {_FIRST} только для опытных макетов.",
        f"Действие ДЛГ № {_FIRST} сохранить. Прекратить испытания макета.",
    ],
)
def test_preservation_and_partial_revocation(client, sentence):
    assert not revocations(client, sentence)


def test_second_predicate_keeps_its_own_target(client):
    sentence = (
        f"Настоящая директива отменяет действие ДЛГ № {_SECOND} "
        f"и дополняет ДЛГ № {_FIRST}."
    )
    assert revocations(client, sentence) == {_SECOND}


@pytest.mark.parametrize("issuer,applies", [(_ISSUER, True), (_FIRST, False)])
def test_issue_condition_identifies_the_actual_issuer(client, issuer, applies):
    sentence = (
        f"С выходом ДЛГ № {issuer} директиву № {_SECOND} признать "
        "утратившей силу."
    )
    assert revocations(client, sentence) == ({_SECOND} if applies else set())
