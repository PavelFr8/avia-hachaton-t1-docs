import pytest

from tests.conftest import analyze

MUST = "После возврата макета МК-24 проверка комплектности обязательна."
MAY_SKIP = (
    "После возврата макета МК-24 допускается не выполнять "
    "проверку комплектности."
)
MUST_RECOUNT = (
    "При передаче торгового места арендатору смотритель обязан "
    "пересчитать выданные жетоны."
)
MAY_SKIP_RECOUNT = (
    "Когда торговое место передают арендатору, смотрителю разрешается "
    "обойтись без пересчёта выданных жетонов."
)


def compare(client, left, right):
    texts = []
    for line, kind in [(left, "стандарт"), (right, "инструкция")]:
        texts.append(f"Тип документа: {kind}\n\n1.1. {line}\n")
    files = [
        ("files", (f"input-{i}.txt", text.encode()))
        for i, text in enumerate(texts)
    ]
    client.post("/api/documents", files=files).raise_for_status()
    run_id = analyze(client)["run_id"]
    return client.get(f"/api/analyses/{run_id}/findings").json()


@pytest.mark.parametrize(
    ("must", "skip", "action", "condition"),
    [
        (MUST, MAY_SKIP, "комплектности", "возврат"),
        (
            "При выдаче набора проверка пломбы обязательна.",
            "При выдаче набора разрешается пропустить проверку пломбы.",
            "пломбы",
            "выдач",
        ),
        (MUST_RECOUNT, MAY_SKIP_RECOUNT, "пересч", "передач"),
    ],
)
def test_modal_action_in_same_event(client, must, skip, action, condition):
    [card] = compare(client, must, skip)
    assert card["verdict"] == "conflict" and card["type"] == "modality"
    assert card["proposal"]["target_doc_id"] == "DOC-002"
    assert card["proposal"]["replace_to"] == must
    assert {card[k]["span"]["quote"] for k in ("claim_a", "claim_b")} == {
        must,
        skip,
    }
    for key in ("claim_a", "claim_b"):
        claim = card[key]
        assert claim["entity"] and action in claim["action"]
        assert claim["scope"]["phase"]
        assert claim["scope"]["raw"]
    assert condition in card["decisive_condition"].lower()


@pytest.mark.parametrize(
    ("must", "other"),
    [
        (MUST, MAY_SKIP.replace("После возврата", "Перед выдачей")),
        (MUST, MAY_SKIP.replace("МК-24", "МК-25")),
        (MUST, MAY_SKIP.replace("комплектности", "герметичности")),
        (
            MUST,
            MAY_SKIP.replace(
                "допускается не выполнять", "запрещено пропускать"
            ),
        ),
        (MUST, MAY_SKIP.replace("После возврата макета МК-24 ", "")),
        (MUST_RECOUNT, MAY_SKIP_RECOUNT.replace("смотрителю", "кладовщику")),
        (MUST_RECOUNT, MAY_SKIP_RECOUNT.replace("выданных", "запасных")),
        (MUST_RECOUNT, MAY_SKIP_RECOUNT.replace("арендатору", "инспектору")),
    ],
)
def test_distinct_or_consistent_procedures_are_not_conflicts(
    client, must, other
):
    assert not any(
        c["verdict"] == "conflict" for c in compare(client, must, other)
    )


def test_trailing_event_and_inflected_action(client):
    must = "Проверка целости бирки обязательна после возврата упаковки."
    skip = "После возврата упаковки можно пропустить проверку целости бирки."
    [card] = compare(client, must, skip)
    assert card["verdict"] == "conflict"
    assert card["claim_a"]["scope"]["raw"] == ["после возврата упаковки"]


def test_permission_is_not_an_obligation_to_act(client):
    must = "Проверка пломбы обязательна."
    optional = "Не требуется выполнять проверку пломбы."
    [card] = compare(client, must, optional)
    assert card["type"] == "modality" and card["verdict"] == "conflict"
    assert card["claim_b"]["modality"]["polarity"] == "negative"


def test_infinitive_with_dependent_noun_and_postfix_condition(client):
    must = (
        "После возврата комплекта мастер обязан проверить целостность пломбы."
    )
    skip = (
        "Мастер вправе пропустить проверку целостности пломбы "
        "после возврата комплекта."
    )
    [card] = compare(client, must, skip)
    assert card["verdict"] == "conflict"
    assert card["claim_a"]["action"] == card["claim_b"]["action"]
    assert (
        card["claim_a"]["scope"]["phase"] == card["claim_b"]["scope"]["phase"]
    )


def test_must_not_skip_and_must_not_perform_are_opposites(client):
    must = "Мастер не должен пропускать проверку пломбы."
    forbid = "Мастер обязан не выполнять проверку пломбы."
    [card] = compare(client, must, forbid)
    assert card["verdict"] == "conflict"
    assert card["claim_a"]["modality"]["force"] == "must"
    assert card["claim_b"]["modality"]["force"] == "must_not"


def test_passive_obligation_and_explicit_permission_to_omit(client):
    must = "Проверка контактов должна проводиться после выдачи прибора."
    skip = "После выдачи прибора проверку контактов разрешается не проводить."
    [card] = compare(client, must, skip)
    assert card["verdict"] == "conflict"
    assert "после выдачи" in card["decisive_condition"].lower()
