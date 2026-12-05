import json
from pathlib import Path

from sbornik.adapters.parsers import parse_document
from sbornik.domain.extraction import extract_claims
from sbornik.settings import REPO_DIR
from tests.conftest import analyze, upload
from tests.parsing.test_formats import pdf_bytes

GOLD = REPO_DIR / "corpus" / "synthetic" / "parser_golden"
EXPECTED = json.loads((GOLD / "expected.json").read_text(encoding="utf-8"))
JUDGE_FIELDS = {
    "doc_a",
    "section_a",
    "doc_b",
    "section_b",
    "object",
    "type",
    "rule_applied",
    "unification",
    "quote_a",
    "quote_b",
}


def test_golden_quantities(container):
    actual = []
    for index, path in enumerate(sorted((GOLD / "input").glob("*.txt")), 1):
        parsed = parse_document(path, f"DOC-{index:03}")
        assert parsed.document.created_for_testing
        for claim in extract_claims(parsed, container.analysis.lexicons, None):
            assert (
                claim.span.quote
                == parsed.source_text[claim.span.start : claim.span.end]
            )
            if claim.value and claim.value.base_unit:
                actual.append(
                    dict(
                        document=path.stem,
                        section=claim.span.clause,
                        quote=claim.span.quote,
                        base_low=claim.value.base_low,
                        base_high=claim.value.base_high,
                        base_unit=claim.value.base_unit,
                    )
                )
    assert actual == EXPECTED["quantities"]


def test_golden_export_keeps_all_claims_and_judge_evidence(client):
    docs = upload(client, sorted((GOLD / "input").glob("*.txt")))
    run = analyze(client)
    url = f"/api/analyses/{run['run_id']}/export"
    full = client.get(url).json()
    assert len(full["claims"]) == run["counts"]["claims"]
    names = {d["doc_id"]: Path(d["file_name"]).stem for d in docs}
    findings = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    assert [
        dict(
            documents=[
                names[f["claim_a"]["doc_id"]],
                names[f["claim_b"]["doc_id"]],
            ],
            sections=[
                f["claim_a"]["span"]["clause"],
                f["claim_b"]["span"]["clause"],
            ],
            verdict=f["verdict"],
            rule=f["resolution"]["rule"],
        )
        for f in findings
    ] == EXPECTED["pairs"]
    judge = client.get(url, params={"format": "json"}).json()
    assert set(judge) == {"findings"}
    records = judge["findings"]
    assert full["findings"] == records
    assert len(records) == len(EXPECTED["pairs"]) + len(EXPECTED["spelling"])
    for record in records:
        assert set(record) == JUDGE_FIELDS
        for side in ("a", "b"):
            name = record[f"doc_{side}"]
            if name:
                source = (GOLD / "input" / f"{name}.txt").read_text()
                assert record[f"quote_{side}"] in source
    conflict, compatible, typo = records
    assert conflict["type"] == "числовое значение"
    assert conflict["section_a"] == "4.1" and conflict["section_b"] == "2.3"
    assert conflict["rule_applied"] == "иерархия: ФАП выше СТО"
    assert (
        "5 мм" in conflict["unification"] and "7 мм" in conflict["unification"]
    )
    assert "правка не требуется" in compatible["unification"].lower()
    (spelling,) = EXPECTED["spelling"]
    assert (typo["doc_a"], typo["section_a"]) == (
        spelling["document"],
        spelling["section"],
    )
    assert spelling["surname"] in typo["quote_a"]
    assert spelling["replacement"] in typo["unification"]
    assert (typo["doc_b"], typo["section_b"], typo["quote_b"]) == ("", "", "")
    assert any("иванов" in warning for warning in docs[4]["warnings"])
    for doc in docs:
        client.delete(f"/api/documents/{doc['doc_id']}")
    assert client.get(url, params={"format": "json"}).json() == judge


def test_judge_export_empty(client):
    upload(client, [next((GOLD / "input").glob("doc_06*"))])
    run = analyze(client)
    response = client.get(f"/api/analyses/{run['run_id']}/export?format=json")
    assert response.status_code == 200 and response.json() == {"findings": []}


def test_judge_doc_names_do_not_collide_with_another_stem(container):
    from sbornik.adapters.exporters.json_export import export_judge

    paths = sorted((GOLD / "input").glob("doc_05*"))
    parsed = parse_document(paths[0], "DOC-001")
    docs, claims = [], []
    for i, name in enumerate(["акт.pdf", "акт.txt", "акт.pdf.txt"], 1):
        doc = parsed.document.model_copy(
            update={"doc_id": f"DOC-{i:03}", "file_name": name}
        )
        docs.append(doc)
        typo = next(
            c
            for c in extract_claims(parsed, container.analysis.lexicons, None)
            if c.extraction_method == "rule:surname_case"
        )
        claims.append(typo.model_copy(update={"doc_id": doc.doc_id}))
    labels = [r["doc_a"] for r in export_judge(docs, claims, [])["findings"]]
    assert len(set(labels)) == len(docs)


def test_page_evidence_without_printed_clause_uses_the_page(client, tmp_path):
    path = tmp_path / "dimensions.pdf"
    path.write_bytes(pdf_bytes([["Length exactly 15 mm."]]))
    upload(client, [path])
    run = analyze(client)
    url = f"/api/analyses/{run['run_id']}/export?format=full"
    (claim,) = client.get(url).json()["claims"]
    assert claim["location"] == "стр. 1"
