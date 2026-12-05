"""Голден-сет demo: сценарии D01-D08 и эталон gold.json."""

import hashlib
import json

from tests.conftest import analyze, DEMO_DIR, DEMO_FILES, upload


def _key(pairs):
    return frozenset((p["file"], p["clause"]) for p in pairs)


def _run_demo(client):
    documents = upload(client, DEMO_FILES)
    run = analyze(client)
    findings = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    return documents, findings


def test_demo_matches_gold(client):
    documents, findings = _run_demo(client)
    file_by_doc = {d["doc_id"]: d["file_name"] for d in documents}
    gold = json.loads((DEMO_DIR / "gold.json").read_text(encoding="utf-8"))
    found = {}
    for finding in findings:
        pairs = [
            {"file": file_by_doc[c["doc_id"]], "clause": c["span"]["clause"]}
            for c in (finding["claim_a"], finding["claim_b"])
        ]
        found[_key(pairs)] = finding
    assert len(gold) == 8
    for expected in gold:
        finding = found.get(_key(expected["claims"]))
        assert finding is not None, f"{expected['scenario']} не найден"
        name = expected["scenario"]
        assert finding["verdict"] == expected["verdict"], name
        assert finding["subtype"] == expected["subtype"], name
        assert finding["type"] == expected["type"], name
        assert finding["severity"] == expected["severity"], name
        resolution = finding["resolution"]
        assert resolution["rule"] == expected["rule"], name
        winner = resolution["winner_doc_id"]
        assert file_by_doc.get(winner) == expected["winner"], name
    assert len(findings) == len(gold), "лишние находки"
    for name in ("D03", "D07"):
        expected = next(g for g in gold if g["scenario"] == name)
        assert found[_key(expected["claims"])]["verdict"] != "conflict"


def test_demo_quotes_are_slices(client):
    documents, findings = _run_demo(client)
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


def test_demo_sources_unchanged(client):
    before = {
        p: hashlib.sha256(p.read_bytes()).hexdigest() for p in DEMO_FILES
    }
    _run_demo(client)
    after = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in DEMO_FILES}
    assert len(DEMO_FILES) == 2
    assert before == after
