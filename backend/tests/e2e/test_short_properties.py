import pytest

from tests.conftest import analyze


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        ("Шаг насечки — 4 мм.", "Шаг насечки составляет 7 мм.", True),
        ("Ход штока — 7 мм.", "Ход штока равен 8 мм.", True),
        ("Шаг насечки — 4 мм.", "Шаг резьбы составляет 7 мм.", False),
        ("Ход штока — 7 мм.", "Изгиб штока равен 8 мм.", False),
        (
            "Значение должно составлять 5 мм.",
            "Значение должно составлять 7 мм.",
            False,
        ),
    ],
)
def test_short_named_properties(client, left, right, expected):
    files = [
        ("files", (f"{i}.txt", f"Уровень документа: {i}\n1.1 {s}".encode()))
        for i, s in enumerate((left, right), 1)
    ]
    client.post("/api/documents", files=files).raise_for_status()
    url = "/api/analyses/" + analyze(client)["run_id"]
    report = client.get(url + "/export?format=full").json()
    assert len(report["claims"]) == 2
    if expected:
        conflicts = report["conflicts"]
        assert [f["verdict"] for f in conflicts] == ["conflict"]
        for c in report["claims"]:
            assert c["attribute"] and c["entity"]
            assert c["entity"] in ("насечка", "шток")
            assert c["quote"] in (left, right)
    else:
        assert not any(f["verdict"] == "conflict" for f in report["conflicts"])


def test_resource_compares_only_with_the_same_printed_endpoint(client):
    phrases = (
        "Ресурс до первого ремонта — 2000 часов.",
        "Ресурс до первого ремонта — 3000 часов.",
        "Ресурс после первого ремонта — 1500 часов.",
    )
    files = [
        (
            "files",
            (f"{i}.md", f"# Инструкция {i}\n\n## 1.1 Ресурс\n\n{q}".encode()),
        )
        for i, q in enumerate(phrases, 1)
    ]
    client.post("/api/documents", files=files).raise_for_status()
    url = "/api/analyses/" + analyze(client)["run_id"]
    report = client.get(url + "/export?format=full").json()
    assert len(report["claims"]) == 3
    assert all(not c["entity"] for c in report["claims"])
    assert len(report["conflicts"]) == 1
    finding = report["conflicts"][0]
    assert finding["verdict"] == "conflict"
    assert {finding["claim_a"], finding["claim_b"]} == {
        c["claim_id"] for c in report["claims"] if c["quote"] in phrases[:2]
    }
