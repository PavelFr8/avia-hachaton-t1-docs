from pathlib import Path

from tests.conftest import analyze, upload


def test_export_names_the_senior_source_that_backs_a_lower_ranked_side(
    client, tmp_path
):
    paths = []
    for level, doc_type, value in [
        (1, "норматив", 7),
        (2, "стандарт", 9),
        (3, "инструкция", 7),
    ]:
        path = tmp_path / f"source-{level}.txt"
        path.write_text(
            f"Тип документа: {doc_type}\nУровень документа: {level}\n\n"
            f"1.2. Диаметр втулки ВТ-17 — {value} мм.\n",
            encoding="utf-8",
        )
        paths.append(path)
    upload(client, paths)
    run = analyze(client)
    rows = client.get(
        f"/api/analyses/{run['run_id']}/export?format=json"
    ).json()["findings"]
    (row,) = [
        r for r in rows if {r["doc_a"], r["doc_b"]} == {"source-2", "source-3"}
    ]
    assert "source-1.txt" in row["rule_applied"]
    assert "1.2" in row["rule_applied"]
    assert "Диаметр втулки ВТ-17 — 7 мм." in row["rule_applied"]
    assert "9 мм" in row["unification"] and "7 мм" in row["unification"]


def test_printed_levels_drive_recommendation_export_and_draft(
    client, tmp_path
):
    paths = []
    for level, value in [(3, "9 мм"), (1, "7 мм")]:
        path = tmp_path / f"instruction-{level}.txt"
        path.write_text(
            "Тип документа: инструкция\n"
            f"Редакция: 2026-03-01. Уровень документа: {level}.\n\n"
            f"2.4. Зазор кронштейна КК-7 — {value}.\n",
            encoding="utf-8",
        )
        paths.append(path)
    target, source = upload(client, paths)
    assert [target["priority_level"], source["priority_level"]] == [3, 1]
    run = analyze(client)
    url = f"/api/analyses/{run['run_id']}"
    (finding,) = client.get(f"{url}/findings").json()
    assert finding["resolution"]["winner_doc_id"] == source["doc_id"]
    proposal = finding["proposal"]
    assert proposal["target_doc_id"] == target["doc_id"]
    assert proposal["target_clause"] == "2.4"
    assert (proposal["replace_from"], proposal["replace_to"]) == (
        "9 мм",
        "7 мм",
    )
    (row,) = client.get(f"{url}/export?format=json").json()["findings"]
    assert "уровень 1" in row["rule_applied"]
    assert "уровень 3" in row["rule_applied"]
    assert (
        client.post(
            f"{url}/findings/{finding['finding_id']}/decisions",
            json={"action": "accept"},
        ).status_code
        == 201
    )
    (draft,) = client.post(f"{url}/draft").json()["files"]
    original = paths[0].read_text(encoding="utf-8")
    assert "9 мм" in original
    assert Path(draft["path"]).read_text(encoding="utf-8") == original.replace(
        "9 мм", "7 мм"
    )
