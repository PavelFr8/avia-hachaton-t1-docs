import pytest

from tests.conftest import analyze

OBLIGATION = "Запись номера изделия в журнал выдачи обязательна."
EXCEPTION = (
    "Для режима показа допускается исключение, установленное "
    "инструкцией по выдаче изделий."
)


@pytest.mark.parametrize(
    ("title", "mode", "expected"),
    [
        ("Инструкция по выдаче изделий", "показа", "compatible"),
        ("Инструкция по приёмке изделий", "показа", "conflict"),
        ("Инструкция по выдаче изделий", "приёмки", "conflict"),
    ],
)
def test_delegation_requires_its_named_instruction_and_mode(
    client, title, mode, expected
):
    recording = "запись номера изделия в журнал выдачи"
    skip = f"В режиме {mode} разрешается не выполнять {recording}."
    docs = [
        f"Тип документа: стандарт\n1.1 {OBLIGATION} {EXCEPTION}",
        f"Название: {title}\nТип документа: инструкция\n2.2 {skip}",
    ]
    files = [
        ("files", (f"doc{i}.txt", text.encode()))
        for i, text in enumerate(docs)
    ]
    client.post("/api/documents", files=files).raise_for_status()
    run = analyze(client)
    [card] = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    assert card["type"] == "modality" and card["verdict"] == expected
    assert card["claim_a"]["span"]["quote"] == f"{OBLIGATION} {EXCEPTION}"
    if expected == "compatible":
        assert card["resolution"]["rule"] == "special_scope"
        assert "показа" in card["decisive_condition"]
        assert title.casefold() in card["explanation"].casefold()
        assert card["proposal"] is None
