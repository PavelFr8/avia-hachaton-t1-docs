"""Обязательные тесты 2, 3 и 10 на комплекте set_A."""

import hashlib
import json

from tests.conftest import analyze, SET_A_DIR, SET_A_FILES, upload


def _key(pairs):
    return frozenset((p["file"], p["clause"]) for p in pairs)


def test_every_quote_is_exact_slice_of_source(set_a_run):
    client, run, findings, documents = set_a_run
    texts = {
        d["doc_id"]: client.get(f"/api/documents/{d['doc_id']}/text").json()[
            "source_text"
        ]
        for d in documents
    }
    assert findings
    for finding in findings:
        spans = [finding["claim_a"]["span"], finding["claim_b"]["span"]]
        spans += finding["supporting_spans"]
        for span in spans:
            assert texts[span["doc_id"]][span["start"] : span["end"]] == (
                span["quote"]
            )


def test_set_a_matches_gold(set_a_run):
    client, run, findings, documents = set_a_run
    file_by_doc = {d["doc_id"]: d["file_name"] for d in documents}
    gold = json.loads((SET_A_DIR / "gold.json").read_text(encoding="utf-8"))
    found = {}
    for finding in findings:
        pairs = [
            {"file": file_by_doc[c["doc_id"]], "clause": c["span"]["clause"]}
            for c in (finding["claim_a"], finding["claim_b"])
        ]
        found[_key(pairs)] = finding
    for expected in gold:
        finding = found.get(_key(expected["claims"]))
        assert finding is not None, f"{expected['scenario']} не найден"
        assert finding["verdict"] == expected["verdict"], expected["scenario"]
        if expected["verdict"] == "version":
            assert finding["subtype"] == expected["subtype"]
    assert len(findings) == len(gold), "лишние находки (S08c, S15?)"
    traps = {"S03", "S09", "S10"}
    for expected in gold:
        if expected["scenario"] in traps:
            assert found[_key(expected["claims"])]["verdict"] != "conflict"


def test_sources_are_not_modified(client, container):
    before = {
        p: hashlib.sha256(p.read_bytes()).hexdigest() for p in SET_A_FILES
    }
    upload(client, SET_A_FILES)
    run = analyze(client)
    for export_format in ("json", "html", "docx"):
        response = client.get(
            f"/api/analyses/{run['run_id']}/export?format={export_format}"
        )
        assert response.status_code == 200
    findings = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    for finding in findings:
        if finding["proposal"]:
            client.post(
                f"/api/analyses/{run['run_id']}/findings/"
                f"{finding['finding_id']}/decisions",
                json={"action": "accept"},
            )
    draft = client.post(f"/api/analyses/{run['run_id']}/draft")
    assert draft.status_code == 201
    assert draft.json()["files"]
    after = {
        p: hashlib.sha256(p.read_bytes()).hexdigest() for p in SET_A_FILES
    }
    assert before == after
    uploads = (container.settings.data_dir / "uploads").glob("*/*")
    stored = {p.name: p for p in uploads}
    for path in SET_A_FILES:
        assert stored[path.name].read_bytes() == path.read_bytes()


def test_reuploaded_documents_get_fresh_claims_and_same_findings(set_a_run):
    client, first_run, first_findings, original = set_a_run
    old_ids = {d["doc_id"] for d in original}
    assert len(first_findings) == 15
    for doc_id in old_ids:
        assert client.delete(f"/api/documents/{doc_id}").status_code == 204

    uploaded = upload(client, SET_A_FILES)
    current_ids = {d["doc_id"] for d in uploaded}
    assert current_ids.isdisjoint(old_ids)
    run = analyze(client)
    assert set(run["doc_ids"]) == current_ids
    assert run["counts"]["claims"] == first_run["counts"]["claims"]
    findings = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    assert len(findings) == len(first_findings)

    def signatures(rows, documents):
        names = {doc["doc_id"]: doc["file_name"] for doc in documents}
        result = []
        for row in rows:
            locations = sorted(
                (names[c["doc_id"]], c["span"]["clause"])
                for c in (row["claim_a"], row["claim_b"])
            )
            result.append((locations, row["verdict"], row["subtype"]))
        return sorted(result)

    assert signatures(findings, uploaded) == signatures(
        first_findings, original
    )
    texts = {
        doc_id: client.get(f"/api/documents/{doc_id}/text").json()[
            "source_text"
        ]
        for doc_id in current_ids
    }
    for finding in findings:
        spans = list(finding["supporting_spans"])
        for claim in (finding["claim_a"], finding["claim_b"]):
            assert claim["doc_id"] == claim["span"]["doc_id"]
            spans.append(claim["span"])
        for span in spans:
            assert (
                texts[span["doc_id"]][span["start"] : span["end"]]
                == span["quote"]
            )
