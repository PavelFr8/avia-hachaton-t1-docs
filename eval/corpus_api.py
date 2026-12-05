"""Exercise document upload, analysis and JSON export over local ASGI."""

from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from sbornik.api.container import build_container
from sbornik.api.main import create_app
from sbornik.settings import AppSettings

JUDGE_KEYS = {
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


@contextmanager
def session():
    with TemporaryDirectory() as temp:
        settings = AppSettings(data_dir=Path(temp), llm_mode="off")
        with TestClient(create_app(build_container(settings))) as client:
            yield client


def upload(client, paths, *, rename=False):
    files = []
    for i, path in enumerate(paths):
        name = f"input-{i:02d}{path.suffix}" if rename else path.name
        files.append(("files", (name, path.read_bytes())))
    response = client.post("/api/documents", files=files)
    response.raise_for_status()
    docs = response.json()
    for doc, (_, (_, data)) in zip(docs, files, strict=True):
        if doc["sha256"] != sha256(data).hexdigest():
            raise AssertionError(f"Upload digest mismatch: {doc['file_name']}")
    return docs


def checked_json(client, url, **params):
    response = client.get(url, params=params)
    response.raise_for_status()
    return response.json()


def run(client, docs, analysis_date="2026-12-05"):
    ids = list(dict.fromkeys(d["doc_id"] for d in docs))
    response = client.post(
        "/api/analyses",
        json={
            "doc_ids": ids,
            "llm_mode": "off",
            "analysis_date": analysis_date,
        },
    )
    response.raise_for_status()
    url = f"/api/analyses/{response.json()['run_id']}"
    summary = checked_json(client, url)
    if summary["status"] != "done":
        raise ValueError(f"Analysis failed: {summary.get('error')}")
    findings = checked_json(client, url + "/findings")
    full = checked_json(client, url + "/export", format="full")
    judge = checked_json(client, url + "/export", format="json")
    if set(judge) != {"findings"} or full["findings"] != judge["findings"]:
        raise AssertionError("Unexpected curator JSON envelope")
    for row in judge["findings"]:
        if set(row) != JUDGE_KEYS or not all(
            isinstance(v, str) for v in row.values()
        ):
            raise AssertionError("Unexpected curator JSON record")
    texts = {
        i: checked_json(client, f"/api/documents/{i}/text")["source_text"]
        for i in ids
    }
    claims = full["claims"]
    if len(claims) != summary["counts"]["claims"]:
        raise AssertionError("Full export is missing claims")
    spans = [c["span"] for c in claims]
    for f in findings:
        spans.extend(
            [
                f["claim_a"]["span"],
                f["claim_b"]["span"],
                *f["supporting_spans"],
            ]
        )
    line_errors = []
    for span in spans:
        text = texts[span["doc_id"]]
        start, end = span["start"], span["end"]
        if not (
            0 <= start < end <= len(text) and text[start:end] == span["quote"]
        ):
            raise AssertionError(
                f"Invalid quote in {span['doc_id']} at {start}:{end}"
            )
        if (
            span["line"] is not None
            and text.count("\n", 0, start) + 1 != span["line"]
        ):
            line_errors.append(
                {
                    "doc_id": span["doc_id"],
                    "start": start,
                    "line": span["line"],
                    "expected": text.count("\n", 0, start) + 1,
                }
            )
    return {
        "counts": summary["counts"],
        "docs": docs,
        "findings": findings,
        "claims": claims,
        "texts": texts,
        "verified_spans": len(spans),
        "line_errors": line_errors,
        "judge_rows": len(judge["findings"]),
        "judge": judge,
    }


def brief(result):
    return {
        "documents": len(result["docs"]),
        "claims": len(result["claims"]),
        "verdicts": dict(Counter(f["verdict"] for f in result["findings"])),
        "line_errors": result["line_errors"],
        "warnings": sum(len(d["warnings"]) for d in result["docs"]),
        "verified_spans": result["verified_spans"],
        "judge_rows": result["judge_rows"],
    }
