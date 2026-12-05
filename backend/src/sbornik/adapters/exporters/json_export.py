"""Экспорт JSON в схеме ТЗ (docs/contract.md, раздел 6). Владелец —
Максим."""

import datetime as dt

from sbornik.domain.enums import Force, Polarity
from sbornik.domain.models import (
    AnalysisRun,
    Claim,
    CONTRACT_VERSION,
    Decision,
    Document,
    Finding,
)


def export_json(
    run: AnalysisRun,
    documents: list[Document],
    findings: list[Finding],
    decisions: list[Decision],
    generated_at: dt.datetime,
) -> dict:
    claims: dict[str, Claim] = {}
    for finding in findings:
        claims[finding.claim_a.claim_id] = finding.claim_a
        claims[finding.claim_b.claim_id] = finding.claim_b
    return {
        "contract_version": CONTRACT_VERSION,
        "generated_at": generated_at.isoformat(),
        "analysis_date": run.analysis_date.isoformat(),
        "run_id": run.run_id,
        "llm_invariance": run.llm_invariance,
        "documents": [_document(d) for d in documents],
        "claims": [_claim(c) for c in claims.values()],
        "conflicts": [_finding(f) for f in findings],
        "decisions": [d.model_dump(mode="json") for d in decisions],
    }


def _document(document: Document) -> dict:
    return {
        "doc_id": document.doc_id,
        "title": document.title,
        "doc_type": document.doc_type,
        "version_date": (
            document.version_date.isoformat()
            if document.version_date
            else None
        ),
        "priority_level": document.priority_level,
        "source_url": document.source_url,
        "file_name": document.file_name,
    }


def location(claim: Claim) -> str:
    page = claim.span.page if claim.span.page is not None else "—"
    return f"{claim.span.clause_label}, стр. {page}"


def _claim(claim: Claim) -> dict:
    value = claim.value.raw if claim.value else None
    unit = claim.value.unit if claim.value else None
    return {
        "claim_id": claim.claim_id,
        "doc_id": claim.doc_id,
        "location": location(claim),
        "entity": claim.entity,
        "attribute": claim.attribute,
        "value": value,
        "unit": unit,
        "modality": _modality(claim),
        "quote": claim.span.quote,
    }


def _modality(claim: Claim) -> str | None:
    if claim.modality is None:
        return None
    if (
        claim.modality.force == Force.MAY
        and claim.modality.polarity == Polarity.NEGATIVE
    ):
        return "may_not"
    return claim.modality.force.value


def _finding(finding: Finding) -> dict:
    return {
        "conflict_id": finding.finding_id,
        "claim_a": finding.claim_a.claim_id,
        "claim_b": finding.claim_b.claim_id,
        "verdict": finding.verdict,
        "subtype": finding.subtype,
        "type": finding.type,
        "severity": finding.severity,
        "rule_applied": finding.resolution.rule,
        "requires_expert": finding.resolution.requires_expert,
        "proposal": finding.proposal.text if finding.proposal else None,
        "confidence": finding.confidence,
        "decisive_condition": finding.decisive_condition,
        "explanation": finding.explanation,
        "rule_trace": [s.model_dump(mode="json") for s in finding.rule_trace],
        "supporting_quotes": [
            s.model_dump(mode="json") for s in finding.supporting_spans
        ],
        "decision": (
            finding.decision.model_dump(mode="json")
            if finding.decision
            else None
        ),
    }
