import pytest

from tests.conftest import analyze


def audit(client, edges, order, future=None):
    files = []
    for code in order:
        when = "01.01.2099" if code == future else "01.01.2025"
        target = edges.get(code)
        text = (
            f"created_for_testing: true\nОбозначение: {code}\n"
            f"Тип документа: стандарт\nДата введения: {when}\n"
        )
        if target:
            text += f"Заменяет: {target}\n"
        text += "\n1.1 Требование учебного стенда."
        files.append(("files", (f"{code}.txt", text.encode())))
    response = client.post("/api/documents", files=files)
    response.raise_for_status()
    names = {d["doc_id"]: d["designation"] for d in response.json()}
    url = f"/api/analyses/{analyze(client)['run_id']}"
    return names, client.get(url + "/findings").json()


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("count", [2, 3])
def test_cycle_is_one_expert_review_with_all_declarations(
    client, reverse, count
):
    codes = ["УЧ-681", "УЧ-682", "УЧ-683"][:count]
    edges = dict(zip(codes, codes[1:] + codes[:1]))
    names, rows = audit(client, edges, codes[::-1] if reverse else codes)
    [card] = rows
    assert (
        card["type"] == "reference" and card["resolution"]["requires_expert"]
    )
    assert card["resolution"]["winner_doc_id"] is None
    assert card["resolution"]["missing_data"]
    assert card["proposal"] is None and card["stale_edition_of"] is None
    cited = [
        card["claim_a"]["span"],
        card["claim_b"]["span"],
        *card["supporting_spans"],
    ]
    assert set(codes) == {names[span["doc_id"]] for span in cited}
    for span in cited:
        assert edges[names[span["doc_id"]]] in span["quote"]


def test_future_backlink_does_not_invalidate_current_declaration(client):
    a, b = "УЧ-671", "УЧ-672"
    names, rows = audit(client, {a: b, b: a}, [a, b], future=b)
    future_id = next(k for k in names if names[k] == b)
    assert all(row["resolution"]["winner_doc_id"] != future_id for row in rows)
    assert all(row["stale_edition_of"] != future_id for row in rows)
    assert all(not row["resolution"]["requires_expert"] for row in rows)


@pytest.mark.parametrize("reverse", [False, True])
def test_cycle_keeps_material_conflict_without_automatic_edits(
    client, reverse
):
    docs = [
        ("УЧ-661", "УЧ-662", "норматив", "100"),
        ("УЧ-662", "УЧ-661", "регламент", "104"),
    ]
    files = []
    for code, previous, kind, value in reversed(docs) if reverse else docs:
        text = (
            "created_for_testing: true\n"
            f"Обозначение: {code}\nТип документа: {kind}\n"
            f"Дата введения: 10.02.2025\nЗаменяет: {previous}\n\n"
            f"5.1 Номинальная длина мерной пластинки составляет {value} мм."
        )
        files.append(("files", (f"{code}.txt", text.encode())))
    client.post("/api/documents", files=files).raise_for_status()
    path = f"/api/analyses/{analyze(client)['run_id']}"
    rows = client.get(path + "/findings").json()
    (conflict,) = [f for f in rows if f["verdict"] == "conflict"]
    assert conflict["type"] == "numeric" and conflict["severity"]
    assert {
        conflict["claim_a"]["value"]["raw"],
        conflict["claim_b"]["value"]["raw"],
    } == {"100 мм", "104 мм"}
    assert all(
        f["resolution"]["requires_expert"] and not f["proposal"] for f in rows
    )
    assert all(f["resolution"]["winner_doc_id"] is None for f in rows)
    assert sorted(f["type"] for f in rows) == ["numeric", "reference"]
