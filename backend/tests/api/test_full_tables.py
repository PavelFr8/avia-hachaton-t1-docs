from tests.conftest import analyze, SET_A_FILES, upload


def test_full_tables_retain_source_semantics_and_resolution(client):
    documents = upload(client, SET_A_FILES)
    doc_id = documents[0]["doc_id"]
    metadata = {
        "source_url": "https://example.invalid/synthetic-source",
        "retrieved_at": "2026-12-03",
    }
    client.patch(f"/api/documents/{doc_id}", json=metadata).raise_for_status()
    url = "/api/analyses/" + analyze(client)["run_id"]
    client.patch(
        f"/api/documents/{doc_id}", json={"retrieved_at": "2026-12-05"}
    ).raise_for_status()
    report = client.get(url + "/export?format=full").json()
    docs = {d["doc_id"]: d for d in report["documents"]}
    claims = {c["claim_id"]: c for c in report["claims"]}
    findings = {
        f["finding_id"]: f for f in client.get(url + "/findings").json()
    }
    assert docs[doc_id]["retrieved_at"] == metadata["retrieved_at"]
    assert docs[doc_id]["source_url"] == metadata["source_url"]
    assert any(c["term"] for c in claims.values())
    assert any(c["action"] for c in claims.values())
    for row in report["conflicts"]:
        finding = findings[row["conflict_id"]]
        assert row["resolution"] == finding["resolution"]
        assert row["proposal_details"] == finding["proposal"]
        assert row["confidence_parts"] == finding["confidence_parts"]
        for side in ("claim_a", "claim_b"):
            source = finding[side]
            claim = claims[row[side]]
            assert source["doc_id"] == claim["doc_id"] in docs
            assert source["span"] == claim["span"]
            assert f"строка {source['span']['line']}" in claim["location"]
            for key in (
                "action",
                "term",
                "dimension",
                "entity_key",
                "attribute_key",
                "extraction_method",
                "extraction_confidence",
                "warnings",
            ):
                assert claim[key] == source[key]
            assert claim["modality_details"] == source["modality"]


def test_review_rows_distinguish_editions_and_measured_evidence(set_a_run):
    _, _, findings, _ = set_a_run
    change = next(f for f in findings if f["subtype"] == "edition_change")
    assert change["severity"] is None
    resource = next(
        f
        for f in findings
        if f["verdict"] == "conflict"
        and "500 лётных часов"
        in (f["claim_a"]["span"]["quote"] + f["claim_b"]["span"]["quote"])
    )
    assert resource["type"] == "numeric"
    external_interval = next(
        f for f in findings if f["subtype"] == "external_reference"
    )
    assert external_interval["type"] == "dates"
    term = next(f for f in findings if f["type"] == "terminology")
    assert term["confidence_parts"]["check"] <= 0.8
    quantity = next(f for f in findings if f["subtype"] == "limits_differ")
    assert quantity["confidence_parts"]["check"] == 1
    assert quantity["confidence_parts"]["extraction"] == 1
    assert quantity["confidence"] > term["confidence"]
