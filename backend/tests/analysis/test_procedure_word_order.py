"""Procedures named by a noun, an object before the verb or «в случае».

The phrasings come from Rosaviatsiya directives and technical decisions.
A named action becomes a pairing key, so each positive case has a near
twin that must not be reported as a conflict.
"""

import pytest

from tests.conftest import analyze

FORBID_BEARING = (
    "Запрещается установка подшипника в случае обнаружения заеданий."
)
REQUIRE_BEARING = "При обнаружении заеданий подшипник необходимо установить."
FORBID_BEARING_AGAIN = (
    "При обнаружении заеданий подшипник устанавливать нельзя."
)
REQUIRE_BEARING_OTHERWISE = (
    "При отсутствии заеданий подшипник необходимо установить."
)
KEEP_PANEL = "Требуется не снимать панель."
PANEL_OPTIONAL = "Не требуется снимать панель."
PANEL_ALLOWED = "Панель разрешается снимать."


def compare(client, left, right):
    texts = [
        f"Тип документа: {kind}\n\n1.1. {line}\n"
        for line, kind in [(left, "стандарт"), (right, "инструкция")]
    ]
    files = [
        ("files", (f"input-{i}.txt", text.encode()))
        for i, text in enumerate(texts)
    ]
    client.post("/api/documents", files=files).raise_for_status()
    run_id = analyze(client)["run_id"]
    return client.get(f"/api/analyses/{run_id}/findings").json()


def claims_of(client, line):
    text = f"Тип документа: инструкция\n\n1.1. {line}\n"
    files = [("files", ("input.txt", text.encode()))]
    client.post("/api/documents", files=files).raise_for_status()
    run_id = analyze(client)["run_id"]
    export = client.get(f"/api/analyses/{run_id}/export?format=full")
    return [c for c in export.json()["claims"] if c["modality"]]


@pytest.mark.parametrize(
    ("line", "action", "polarity"),
    [
        (
            "Снятие панелей допускается не выполнять.",
            "снятие панел",
            "negative",
        ),
        (
            "Требуется выполнение детального осмотра кронштейна.",
            "детальный осмотр кронштейна",
            "positive",
        ),
        (FORBID_BEARING, "установка подшипника", "positive"),
        (REQUIRE_BEARING, "установка подшипника", "positive"),
        (PANEL_ALLOWED, "снятие панели", "positive"),
    ],
)
def test_action_is_named(client, line, action, polarity):
    [claim] = claims_of(client, line)
    assert action in (claim["action"] or "")
    assert claim["modality_details"]["polarity"] == polarity


def test_condition_in_case_of_is_read_as_an_event(client):
    [claim] = claims_of(client, FORBID_BEARING)
    assert claim["scope"]["phase"] == ["при обнаружении заеданий"]
    assert not claim["scope"].get("unresolved")


def test_omitted_detail_is_not_the_permitted_action(client):
    [claim] = claims_of(
        client, "Разрешается провести осмотр без снятия кожуха."
    )
    assert "снятие" not in (claim["action"] or "")


def test_required_and_forbidden_installation_conflict(client):
    [card] = compare(client, FORBID_BEARING, REQUIRE_BEARING)
    assert card["verdict"] == "conflict" and card["type"] == "modality"
    for key in ("claim_a", "claim_b"):
        assert card[key]["scope"]["phase"] == ["при обнаружении заеданий"]


def test_keeping_a_panel_conflicts_with_permission_to_remove(client):
    [card] = compare(client, KEEP_PANEL, PANEL_ALLOWED)
    assert card["verdict"] == "conflict" and card["type"] == "modality"


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (FORBID_BEARING, FORBID_BEARING_AGAIN),
        (FORBID_BEARING, REQUIRE_BEARING_OTHERWISE),
        (PANEL_OPTIONAL, PANEL_ALLOWED),
        (
            FORBID_BEARING,
            REQUIRE_BEARING.replace("подшипник", "уплотнитель"),
        ),
    ],
)
def test_paraphrase_or_other_condition_is_not_a_conflict(client, left, right):
    assert not any(
        c["verdict"] == "conflict" for c in compare(client, left, right)
    )


def test_condition_wrapped_to_the_next_line_stays_out_of_action(client):
    [claim] = claims_of(
        client,
        "Запрещается установка подшипника в случае обнаружения\nзаеданий.",
    )
    assert claim["action"] == "установка подшипника"
    assert claim["scope"]["phase"] == ["при обнаружении заеданий"]


def test_unread_leading_condition_is_kept_open(client):
    condition = "На двигателях, имеющих отверстия напротив заглушек"
    [claim] = claims_of(
        client, f"{condition}, снятие панелей допускается не выполнять."
    )
    assert claim["action"] == "снятие панелей"
    assert claim["scope"]["unresolved"] == [condition]


@pytest.mark.parametrize(
    ("line", "action"),
    [
        (
            "После окончания работ должны быть убраны все посторонние "
            "предметы.",
            "убрать все посторонние предметы",
        ),
        (
            "Для проверки срабатывания необходимо отсоединить соседнюю "
            "параллельную линию.",
            "отсоединить соседнюю параллельную линию",
        ),
    ],
)
def test_other_verbs_name_the_action(client, line, action):
    [claim] = claims_of(client, line)
    assert claim["action"] == action


@pytest.mark.parametrize(
    "line",
    [
        "Получаемое изображение должно быть резким.",
        "Неконтролируемое перемещение может привести к травмированию.",
    ],
)
def test_state_or_warning_has_no_action(client, line):
    assert all(not c["action"] for c in claims_of(client, line))
