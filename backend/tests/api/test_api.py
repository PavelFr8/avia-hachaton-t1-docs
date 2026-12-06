"""API на заглушках: загрузка, анализ, фильтры, решения, экспорт,
метрики."""

from hashlib import sha256

from tests.conftest import SET_A_FILES, upload


def test_health(client):
    body = client.get("/api/health").json()
    assert body == {
        "status": "ok",
        "contract_version": "1.0",
        "llm_mode": "off",
        "llm_available": None,
    }


def test_upload_is_idempotent_by_sha256(client):
    first = upload(client, SET_A_FILES[:1])
    second = upload(client, SET_A_FILES[:1])
    assert first[0]["doc_id"] == second[0]["doc_id"] == "DOC-001"
    assert len(client.get("/api/documents").json()) == 1


def test_txt_upload_preserves_distinct_source_bytes(client, container):
    text = "Регламент\n"
    variants = [
        text.encode("utf-8"),
        text.replace("\n", "\r\n").encode("utf-8-sig"),
        text.encode("cp1251"),
    ]
    doc_ids = set()
    for content in variants:
        files = [("files", ("регламент.txt", content, "text/plain"))]
        response = client.post("/api/documents", files=files)
        assert response.status_code == 201
        document = response.json()[0]
        doc_id = document["doc_id"]
        doc_ids.add(doc_id)
        assert document["sha256"] == sha256(content).hexdigest()
        stored = (
            container.settings.data_dir / "uploads" / doc_id / "регламент.txt"
        )
        assert stored.read_bytes() == content
        extracted = client.get(f"/api/documents/{doc_id}/text").json()
        assert extracted["source_text"] == text
        repeated = client.post("/api/documents", files=files).json()[0]
        assert repeated["doc_id"] == doc_id
    assert len(doc_ids) == len(variants)


def test_upload_rejects_unknown_format(client):
    response = client.post(
        "/api/documents", files=[("files", ("a.exe", b"x", "text/plain"))]
    )
    assert response.status_code == 415


def test_patch_marks_metadata_edited(client):
    document = upload(client, SET_A_FILES[:1])[0]
    response = client.patch(
        f"/api/documents/{document['doc_id']}", json={"priority_level": 2}
    )
    assert response.status_code == 200
    assert response.json()["priority_level"] == 2
    assert response.json()["metadata_edited"] is True


def test_run_documents_remain_available_after_source_removal(set_a_run):
    client, run, findings, documents = set_a_run
    snapshot = {"run_id": run["run_id"]}
    claim = findings[0]["claim_a"]
    doc_id = claim["doc_id"]
    path = f"/api/documents/{doc_id}"
    url = path + "/text"
    original = client.get(url).json()
    span = claim["span"]
    assert (
        original["source_text"][span["start"] : span["end"]] == span["quote"]
    )
    client.patch(
        path, json={"title": "Изменено после анализа"}
    ).raise_for_status()
    client.delete(path).raise_for_status()

    sources = client.get("/api/documents", params=snapshot)
    sources.raise_for_status()
    assert sources.json() == documents
    assert client.get(url, params=snapshot).json() == original
    assert client.get(url).status_code == 404
    assert doc_id not in {
        d["doc_id"] for d in client.get("/api/documents").json()
    }

    other_doc = next(d["doc_id"] for d in documents if d["doc_id"] != doc_id)
    response = client.post("/api/analyses", json={"doc_ids": [other_doc]})
    response.raise_for_status()
    other_run = {"run_id": response.json()["run_id"]}
    assert [
        d["doc_id"]
        for d in client.get("/api/documents", params=other_run).json()
    ] == [other_doc]
    assert client.get(url, params=other_run).status_code == 404
    assert (
        client.get("/api/documents", params={"run_id": "missing"}).status_code
        == 404
    )


def test_analysis_with_unknown_document_is_rejected(client):
    response = client.post("/api/analyses", json={"doc_ids": ["DOC-999"]})
    assert response.status_code == 422


def test_findings_are_sorted_and_filterable(set_a_run):
    client, run, findings, _ = set_a_run
    verdicts = [f["verdict"] for f in findings]
    assert verdicts[0] == "conflict" and verdicts[-1] == "compatible"
    assert run["findings_by_verdict"] == {
        "conflict": 8,
        "compatible": 3,
        "version": 2,
        "insufficient_data": 2,
    }
    compatible = client.get(
        f"/api/analyses/{run['run_id']}/findings?verdict=compatible"
    ).json()
    assert {f["subtype"] for f in compatible} == {
        "equal_after_conversion",
        "disjoint_scope",
        "special_scope",
    }


def test_decisions_go_to_journal(set_a_run):
    client, run, findings, _ = set_a_run
    finding = findings[0]
    url = (
        f"/api/analyses/{run['run_id']}/findings/"
        f"{finding['finding_id']}/decisions"
    )
    assert client.post(url, json={"action": "edit"}).status_code == 422
    response = client.post(url, json={"action": "accept"})
    assert response.status_code == 201
    assert response.json()["original_text"] == finding["proposal"]["text"]
    journal = client.get(f"/api/decisions?run_id={run['run_id']}").json()
    assert [d["action"] for d in journal] == ["accept"]
    updated = client.get(url.removesuffix("/decisions")).json()
    assert updated["decision"]["action"] == "accept"


def test_export_json_uses_tz_field_names(set_a_run):
    client, run, findings, _ = set_a_run
    response = client.get(f"/api/analyses/{run['run_id']}/export")
    assert response.status_code == 200
    assert "attachment" in response.headers["content-disposition"]
    report = response.json()
    conflict = report["conflicts"][0]
    assert {"conflict_id", "claim_a", "claim_b", "rule_applied"} <= set(
        conflict
    )
    assert len(report["conflicts"]) == len(findings)


def test_admin_metrics_reflect_last_run(set_a_run):
    client, run, findings, _ = set_a_run
    metrics = client.get("/api/admin/metrics").json()
    assert metrics["run_id"] == run["run_id"]
    assert metrics["pipeline"]["last_run"]["findings"] == len(findings)
    assert metrics["quality"] == []
    assert metrics["llm"]["calls"] == 0
    assert metrics["llm"]["latency_ms_p50"] is None
