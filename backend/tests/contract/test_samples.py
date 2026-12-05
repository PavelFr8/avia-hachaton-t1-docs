"""Обязательный тест 9: примеры из contracts/ валидны моделями."""

import hashlib
import json

from sbornik.domain.models import AdminMetrics, Claim, Document, Finding
from sbornik.samples import contracts_dir
from tests.conftest import SET_A_DIR


def _load(name: str):
    return json.loads((contracts_dir() / name).read_text(encoding="utf-8"))


def test_documents_sample_is_valid_and_matches_set_a():
    documents = [
        Document.model_validate(d) for d in _load("documents.sample.json")
    ]
    for document in documents:
        raw = (SET_A_DIR / document.file_name).read_bytes()
        source = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        assert hashlib.sha256(source.encode("utf-8")).hexdigest() == document.sha256


def test_claims_sample_is_valid():
    claims = [Claim.model_validate(c) for c in _load("claims.sample.json")]
    assert len({claim.claim_id for claim in claims}) == len(claims)


def test_findings_sample_is_valid():
    findings = [
        Finding.model_validate(f) for f in _load("findings.sample.json")
    ]
    assert len({f.finding_id for f in findings}) == len(findings)


def test_admin_metrics_sample_is_valid():
    AdminMetrics.model_validate(_load("admin-metrics.sample.json"))


def test_sample_quotes_are_exact_slices():
    texts = {
        d["doc_id"]: (SET_A_DIR / d["file_name"]).read_text(encoding="utf-8")
        for d in _load("documents.sample.json")
    }
    for finding in _load("findings.sample.json"):
        spans = [finding["claim_a"]["span"], finding["claim_b"]["span"]]
        spans += finding["supporting_spans"]
        for span in spans:
            quote = texts[span["doc_id"]][span["start"] : span["end"]]
            assert quote == span["quote"]
