from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from docx import Document
import pytest

from tests.conftest import analyze, upload


@pytest.fixture
def grouped_run(client, tmp_path):
    paths = []
    for level, value in [(1, 7), (2, 9), (3, 11)]:
        path = tmp_path / f"source-{level}.txt"
        path.write_text(
            f"Уровень документа: {level}\n\n"
            f"1.2. Диаметр втулки ВТ-17 — {value} мм.\n",
            encoding="utf-8",
        )
        paths.append(path)
    docs = upload(client, paths)
    url = f"/api/analyses/{analyze(client)['run_id']}"
    response = client.get(f"{url}/groups")
    assert response.status_code == 200
    (group,) = response.json()
    assert group["actionable"] and not group["accepted"]
    assert [m["priority_level"] for m in group["members"]] == [1, 2, 3]
    return url, group, docs, paths


def test_group_accepts_each_target_once_and_exports_copies(
    client, grouped_run
):
    url, group, docs, paths = grouped_run
    action = f"{url}/groups/{group['group_id']}/accept"
    # A running analysis keeps its documents even after the upload is removed.
    assert (
        client.delete("/api/documents/" + docs[1]["doc_id"]).status_code == 204
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post(action), range(2)))
    assert all(
        r.status_code == 201 and r.json()["accepted"] for r in responses
    )
    assert client.get(f"{url}/groups").json()[0]["accepted"]
    decisions = client.get(
        "/api/decisions", params={"run_id": url.split("/")[-1]}
    )
    assert decisions.status_code == 200 and len(decisions.json()) == 2
    files = client.post(f"{url}/draft").json()["files"]
    assert {f["doc_id"] for f in files} == {d["doc_id"] for d in docs[1:]}
    for file in files:
        assert "Диаметр втулки ВТ-17 — 7 мм." in Path(file["path"]).read_text()
    assert "9 мм." in paths[1].read_text()
    assert "11 мм." in paths[2].read_text()


def test_group_accept_respects_a_previous_manual_decision(client, grouped_run):
    url, group, _, _ = grouped_run
    target = next(m for m in group["members"] if m["status"] == "change")
    assert (
        client.post(
            f"{url}/findings/{target['finding_id']}/decisions",
            json={"action": "reject"},
        ).status_code
        == 201
    )
    assert (
        client.post(f"{url}/groups/{group['group_id']}/accept").status_code
        == 409
    )
    assert not client.get(f"{url}/groups").json()[0]["actionable"]
    decisions = client.get(
        "/api/decisions", params={"run_id": url.split("/")[-1]}
    )
    assert decisions.status_code == 200 and len(decisions.json()) == 1


def test_group_plan_is_visible_in_both_human_reports(client, grouped_run):
    url, group, _, _ = grouped_run
    html = client.get(f"{url}/export?format=html").text
    assert "Сводка по требованиям" in html and group["subject"] in html
    docx = Document(BytesIO(client.get(f"{url}/export?format=docx").content))
    assert "Сводка по требованиям" in [p.text for p in docx.paragraphs]


def test_group_drafts_keep_both_copies_with_the_same_upload_name(client):
    files = [
        (
            "files",
            (
                "copy.txt",
                (
                    f"Уровень документа: {level}\n"
                    f"1.2. Диаметр втулки ВТ-17 — {value} мм."
                ).encode(),
                "text/plain",
            ),
        )
        for level, value in [(1, 7), (2, 8), (3, 10)]
    ]
    assert client.post("/api/documents", files=files).status_code == 201
    url = f"/api/analyses/{analyze(client)['run_id']}"
    (group,) = client.get(f"{url}/groups").json()
    assert (
        client.post(f"{url}/groups/{group['group_id']}/accept").status_code
        == 201
    )
    drafts = client.post(f"{url}/draft").json()["files"]
    assert len({Path(d["path"]).name for d in drafts}) == 2
