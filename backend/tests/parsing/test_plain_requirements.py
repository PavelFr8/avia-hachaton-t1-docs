import pytest


@pytest.mark.parametrize(
    ("header_a", "text_a", "header_b", "text_b", "winner"),
    [
        (
            "Регламент РЛ-30",
            "Осмотр защёлки ЗЩ-51 обязателен.",
            "Регламент РЛ-31",
            "Осмотр защёлки ЗЩ-51 допускается не выполнять.",
            False,
        ),
        (
            "Норматив НЛ-47",
            "Толщина пластины ПЛ-18 должна составлять 6 мм.",
            "Инструкция ИЛ-12",
            "Толщина пластины ПЛ-18 должна составлять 9 мм.",
            True,
        ),
    ],
    ids=["required-action", "title-priority"],
)
def test_plain_title_and_required_action(
    client, header_a, text_a, header_b, text_b, winner
):
    files = [
        (
            "files",
            (name, f"created_for_testing: true\n{title}\n1.1 {text}".encode()),
        )
        for name, title, text in [
            ("a.txt", header_a, text_a),
            ("b.txt", header_b, text_b),
        ]
    ]
    documents = client.post("/api/documents", files=files).json()
    run = client.post("/api/analyses", json={"llm_mode": "off"}).json()
    (finding,) = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    assert finding["verdict"] == "conflict"
    expected = documents[0]["doc_id"] if winner else None
    assert finding["resolution"]["winner_doc_id"] == expected
    assert finding["resolution"]["requires_expert"] != winner
