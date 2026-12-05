import pytest

from tests.conftest import analyze


def findings(client, left, right, parent):
    docs = [
        f"2.3. {left}",
        f"4.2. {parent}\n4.2.1. {right}",
    ]
    files = [
        ("files", (f"doc{i}.txt", text.encode()))
        for i, text in enumerate(docs)
    ]
    client.post("/api/documents", files=files).raise_for_status()
    run = analyze(client)
    return client.get(f"/api/analyses/{run['run_id']}/findings").json()


EVENT = "при передаче плёнки в архив"
PARENT = f"Этот порядок действует {EVENT}."
MUST = f"{EVENT.capitalize()} регистрация поступившего пакета обязательна."
SKIP = "Регистрацию поступившего пакета разрешается не проводить."


def test_permission_to_skip_in_the_same_inherited_event(client):
    [card] = findings(client, MUST, SKIP, PARENT)
    assert card["verdict"] == "conflict"
    assert card["subtype"] == "modality_clash"
    assert EVENT in card["decisive_condition"].lower()
    scope = next(
        step for step in card["rule_trace"] if step["code"] == "scope"
    )
    assert EVENT in scope["detail"] and scope["outcome"] == "pass"
    assert "пропуст" in card["explanation"]
    assert {card[k]["span"]["quote"] for k in ("claim_a", "claim_b")} == {
        MUST,
        SKIP,
    }
    [source] = card["supporting_spans"]
    assert (source["clause"], source["quote"]) == ("4.2", PARENT)
    [row] = client.get(
        f"/api/analyses/{card['run_id']}/export?format=json"
    ).json()["findings"]
    assert len(row) == 10
    assert EVENT in row["rule_applied"] and "п. 4.2" in row["rule_applied"]


@pytest.mark.parametrize(
    ("must", "skip", "parent"),
    [
        (MUST, SKIP, "Этот порядок действует при получении плёнки из архива."),
        (MUST, SKIP.replace("пакета", "журнала"), PARENT),
        (MUST, SKIP.replace("Регистрацию", "Маркировку"), PARENT),
        (MUST, SKIP.replace("разрешается не", "разрешается"), PARENT),
        (MUST, SKIP, "Пункт применяется, если руководитель подпишет акт."),
        (MUST.replace("обязательна", "не обязательна"), SKIP, PARENT),
    ],
)
def test_distinct_or_conditional_obligations_do_not_conflict(
    client, must, skip, parent
):
    assert not findings(client, must, skip, parent)


def test_closer_condition_does_not_inherit_the_outer_event_alone(client):
    restriction = "Только для вскрытой упаковки:"
    docs = [
        f"2.3. {MUST}",
        f"4.2. {PARENT}\n4.2.1. {restriction}\n4.2.1.1. {SKIP}",
    ]
    files = [
        ("files", (f"doc{i}.txt", text.encode()))
        for i, text in enumerate(docs)
    ]
    client.post("/api/documents", files=files).raise_for_status()
    run = analyze(client)
    cards = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    assert not any(c["verdict"] == "conflict" for c in cards)
