import pytest


@pytest.mark.parametrize(
    ("left", "right", "planes", "verdicts"),
    [
        (
            "Ни один эксплуатант не может эксплуатировать экземпляр "
            "воздушного судна иначе, как в соответствии с этой директивой.",
            "Ни один эксплуатант не может эксплуатировать экземпляр "
            "воздушного судна иначе, как в соответствии с этой директивой.",
            ("RRJ-95", "Ансат"),
            [],
        ),
        (
            "Мастеру разрешается выдавать опись технику для проверки.",
            "Мастеру запрещается выдавать опись технику для проверки.",
            ("RRJ-95", "RRJ-95"),
            ["conflict"],
        ),
        (
            "Мастеру разрешается выдавать опись технику для проверки.",
            "Технику запрещается выдавать опись мастеру для проверки.",
            ("RRJ-95", "RRJ-95"),
            [],
        ),
        (
            "Давление зарядки гидроаккумулятора ГА-12 — не более 40 Па.",
            "Давление зарядки гидроаккумулятора ГА-12 — не более 45 Па.",
            ("RRJ-95", "RRJ-95"),
            ["conflict"],
        ),
    ],
    ids=["repeated-form", "opposite-modality", "different-actor", "quantity"],
)
def test_wording_pairs(client, left, right, planes, verdicts):
    files = []
    for i, (model, text) in enumerate(zip(planes, [left, right], strict=True)):
        line = f"Применимость: {model}\n1.1 {text}"
        files.append(("files", (f"doc{i}.txt", line.encode())))
    response = client.post("/api/documents", files=files)
    response.raise_for_status()
    run = client.post("/api/analyses", json={"llm_mode": "off"}).json()
    cards = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    assert [card["verdict"] for card in cards] == verdicts
