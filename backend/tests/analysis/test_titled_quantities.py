"""Quantity roles under short nominal headings must survive ellipsis."""

import pytest

from tests.conftest import analyze


def findings(client, left, right):
    texts = [f"created_for_testing: true\n\n1.1 {s}" for s in (left, right)]
    reply = client.post(
        "/api/documents",
        files=[
            ("files", (f"{i}.txt", s.encode())) for i, s in enumerate(texts)
        ],
    )
    reply.raise_for_status()
    run = analyze(client)
    return client.get(f"/api/analyses/{run['run_id']}/findings").json()


@pytest.mark.parametrize(
    ("left", "right", "role"),
    [
        (
            "Разовый пропуск. Не позднее чем в течение "
            "35 минут по истечении двух часов.",
            "Предоставление разового пропуска: в течение "
            "55 минут после двух часов.",
            "срок предоставления",
        ),
        (
            "Место в группе. Обучающимся в возрасте до восьми лет.",
            "Место в группе: для обучающегося в возрасте до 9 лет.",
            "возраст",
        ),
        (
            "Внеплановая проверка. Отклонение от графика "
            "более чем на 25 минут.",
            "Внеплановая проверка: более чем на сорок минут.",
            "порог",
        ),
        (
            "Камера хранения. При ожидании выдачи багажа более 2 часов.",
            "Предоставление камеры хранения: "
            "при ожидании выдачи багажа более 4 часов.",
            "порог ожидания",
        ),
    ],
)
def test_titled_quantity_roles(client, left, right, role):
    cards = findings(client, left, right)
    conflicts = [c for c in cards if c["verdict"] == "conflict"]
    assert len(conflicts) == 1
    for claim in (conflicts[0]["claim_a"], conflicts[0]["claim_b"]):
        assert role in claim["attribute"]
        assert claim["value"]["raw"] in claim["span"]["quote"]


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Узел 7.5. В течение 8 часов.", "Узел 7.6. В течение 12 часов."),
        (
            "Шкаф. В течение 8 часов в дневную смену.",
            "Шкаф. В течение 12 часов в ночную смену.",
        ),
        (
            "Шкаф. В течение 8 часов не проводится выдача.",
            "Шкаф. В течение 12 часов.",
        ),
        (
            "Место. Ребёнку в возрасте до 7 лет.",
            "Место. Помощнику в возрасте до 12 лет.",
        ),
        ("Примечание. В течение 8 часов.", "Примечание. В течение 12 часов."),
        ("В течение 8 часов.", "В течение 12 часов."),
        (
            "Проверка. Стаж водителя после трех часов.",
            "Проверка. После пяти часов.",
        ),
        ("Шкаф. В течение 8 часов.", "Полка. В течение 12 часов."),
        ("Багаж. В течение 8 часов.", "Багаж. По истечении 10 часов."),
        (
            "Служба. При ожидании выдачи товара более 2 часов.",
            "Служба. При ожидании первого осмотра более 3 часов.",
        ),
        (
            "Разовый пропуск. Стоимость хранения багажа в течение 2 часов.",
            "Разовый пропуск. В течение 4 часов.",
        ),
    ],
)
def test_different_objects_roles_or_triggers_stay_separate(
    client, left, right
):
    assert not any(
        c["verdict"] == "conflict" for c in findings(client, left, right)
    )
