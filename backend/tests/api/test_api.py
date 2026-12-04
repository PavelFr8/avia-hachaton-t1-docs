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
    unsupported = client.get(
        f"/api/analyses/{run['run_id']}/export?format=docx"
    )
    assert unsupported.status_code == 501


def test_admin_metrics_reflect_last_run(set_a_run):
    client, run, findings, _ = set_a_run
    metrics = client.get("/api/admin/metrics").json()
    assert metrics["run_id"] == run["run_id"]
    assert metrics["pipeline"]["last_run"]["findings"] == len(findings)
    assert metrics["quality"] == []
    assert metrics["llm"]["calls"] == 0
    assert metrics["llm"]["latency_ms_p50"] is None
