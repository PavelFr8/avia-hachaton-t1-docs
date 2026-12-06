"""Обязательный тест 9: примеры из contracts/ валидны моделями."""

import hashlib
import json

from sbornik.application.help import load_help_topics, TOPICS_PATH
from sbornik.domain.models import (
    AdminMetrics,
    Claim,
    Document,
    Finding,
    HelpAnswer,
    HelpQuestion,
    HelpTopic,
)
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
        assert hashlib.sha256(raw).hexdigest() == document.sha256


def test_claims_sample_is_valid():
    claims = [Claim.model_validate(c) for c in _load("claims.sample.json")]
    assert len({claim.claim_id for claim in claims}) == len(claims)


def test_findings_sample_is_valid():
    findings = [
        Finding.model_validate(f) for f in _load("findings.sample.json")
    ]
    assert len({f.finding_id for f in findings}) == len(findings)


def test_admin_metrics_sample_is_valid():
    sample = _load("admin-metrics.sample.json")
    metrics = AdminMetrics.model_validate(sample)
    assert metrics.run_quality is None
    assert metrics.run_benchmark is None
    report = {**sample["quality"][0], "dataset": "demo"}
    metrics = AdminMetrics.model_validate({**sample, "run_quality": report})
    assert metrics.run_quality.dataset == "demo"


def test_help_samples_are_valid():
    HelpQuestion.model_validate(_load("help_question.sample.json"))
    HelpAnswer.model_validate(_load("help_answer.sample.json"))


def test_help_topics_sample_matches_yaml():
    yaml_topics = {t.topic_id: t for t in load_help_topics(TOPICS_PATH)}
    for item in _load("help_topics.sample.json"):
        topic = HelpTopic.model_validate(item)
        assert yaml_topics[topic.topic_id].model_dump() == {
            "topic_id": topic.topic_id,
            "question": " ".join(topic.question.split()),
            "answer": " ".join(topic.answer.split()),
        }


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
