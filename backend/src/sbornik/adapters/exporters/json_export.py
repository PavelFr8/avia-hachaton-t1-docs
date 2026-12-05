"""Экспорт JSON в схеме ТЗ (docs/contract.md, раздел 6). Владелец —
Максим."""

from collections import Counter
import datetime as dt
from pathlib import Path
import re

from sbornik.adapters.exporters.report import (
    DOC_TYPE_LABELS,
    RULE_LABELS,
    SUBTYPE_LABELS,
    TYPE_LABELS,
)
from sbornik.domain.enums import (
    DocType,
    Force,
    Polarity,
    RuleId,
    Subtype,
    Verdict,
)
from sbornik.domain.extraction.surnames import SURNAME_METHOD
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
    claims: list[Claim],
    findings: list[Finding],
    decisions: list[Decision],
    generated_at: dt.datetime,
) -> dict:
    return {
        **export_judge(documents, claims, findings),
        "contract_version": CONTRACT_VERSION,
        "generated_at": generated_at.isoformat(),
        "analysis_date": run.analysis_date.isoformat(),
        "run_id": run.run_id,
        "llm_invariance": run.llm_invariance,
        "documents": [_document(d) for d in documents],
        "claims": [_claim(c) for c in claims],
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
        "edition": document.edition,
        "designation": document.designation,
        "effective_date": (
            document.effective_date.isoformat()
            if document.effective_date
            else None
        ),
        "supersedes": document.supersedes,
        "created_for_testing": document.created_for_testing,
        "warnings": document.warnings,
    }


def location(claim: Claim) -> str:
    page = claim.span.page if claim.span.page is not None else "—"
    return ", ".join(filter(None, (claim.span.clause_label, f"стр. {page}")))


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
        "normalized": (
            {
                "low": claim.value.base_low,
                "high": claim.value.base_high,
                "unit": claim.value.base_unit,
                "low_inclusive": claim.value.low_inclusive,
                "high_inclusive": claim.value.high_inclusive,
            }
            if claim.value and claim.value.base_unit
            else None
        ),
        "modality": _modality(claim),
        "quote": claim.span.quote,
        "span": claim.span.model_dump(mode="json"),
        "kind": claim.kind,
        "constraint": (
            claim.value.model_dump(mode="json") if claim.value else None
        ),
        "references": [
            ref.model_dump(mode="json") for ref in claim.references
        ],
        "scope": claim.scope.model_dump(mode="json", exclude_defaults=True),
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


def _section(claim: Claim) -> str:
    span = claim.span
    if span.clause:
        if (
            span.clause == "header"
            or span.clause_label.startswith(("гл. ", "примечание, "))
            or " изменений, " in span.clause_label
        ):
            return span.clause_label
        return span.clause
    if span.page:
        return f"стр. {span.page}"
    return f"строка {span.line}" if span.line else ""


_GENITIVE = {
    DocType.NORMATIVE: "норматива",
    DocType.STANDARD: "стандарта",
    DocType.REGULATION: "регламента",
    DocType.INSTRUCTION: "инструкции",
    DocType.NOTICE: "извещения",
    DocType.DRAWING: "чертежа",
}


def _judge_subject(a, b):
    if a.term or b.term:
        return a.term or b.term
    for claim in (a, b):
        prefix = re.match(
            r"^([^:;—–\n]{2,100}?)\s*(?:[—–]|:)", claim.span.quote
        )
        if (
            prefix
            and claim.attribute
            and claim.attribute.casefold() in prefix[1].casefold()
        ):
            return prefix[1].strip()
    attribute = a.attribute or b.attribute or a.action or b.action
    entity = a.entity or b.entity
    if attribute and entity:
        return f"{attribute} ({entity})"
    return attribute or entity or a.span.quote


def _source_type(doc, *, genitive=False):
    for text in (doc.designation or "", doc.title or ""):
        acronym = re.match(r"^(ФАП|СТО|ГОСТ(?: Р)?)\b", text.strip(), re.I)
        if acronym:
            return acronym[1].upper()
    labels = _GENITIVE if genitive else DOC_TYPE_LABELS
    return labels.get(doc.doc_type, doc.file_name)


def _judge_rule(finding, docs):
    resolution = finding.resolution
    rule = resolution.rule
    if rule == RuleId.HIERARCHY and resolution.winner_doc_id:
        winner = docs[resolution.winner_doc_id]
        other_id = (
            finding.claim_b.doc_id
            if finding.claim_a.doc_id == winner.doc_id
            else finding.claim_a.doc_id
        )
        other = docs[other_id]
        if (
            winner.doc_type == other.doc_type
            or winner.priority_level == other.priority_level
            or any(
                span.doc_id not in (winner.doc_id, other.doc_id)
                for span in finding.supporting_spans
            )
        ):
            return resolution.reason
        higher = _source_type(winner)
        lower = _source_type(other, genitive=True)
        return f"иерархия: {higher} выше {lower}"
    if rule == RuleId.EXPLICIT_LINK and resolution.reason:
        return resolution.reason
    if rule:
        return RULE_LABELS[rule].split(" · ")[-1]
    return finding.decisive_condition or SUBTYPE_LABELS[finding.subtype]


def _judge_unification(finding):
    if finding.proposal:
        return finding.proposal.text
    if finding.resolution.requires_expert:
        return f"Требуется решение эксперта. {finding.resolution.reason}"
    if finding.verdict == Verdict.COMPATIBLE:
        return f"Правка не требуется. {finding.decisive_condition}"
    return finding.decisive_condition


def export_judge(documents, claims, findings) -> dict:
    by_id = {doc.doc_id: doc for doc in documents}
    stems = Counter(Path(doc.file_name).stem for doc in documents)
    labels = {
        doc.doc_id: (
            doc.file_name
            if stems[Path(doc.file_name).stem] > 1
            else Path(doc.file_name).stem
        )
        for doc in documents
    }
    # An expanded filename can itself be another file's stem.
    while duplicates := {
        key for key, n in Counter(labels.values()).items() if n > 1
    }:
        for doc_id, label in labels.items():
            if label in duplicates:
                labels[doc_id] = f"{label} ({doc_id})"

    rows = []
    for finding in findings:
        a, b = finding.claim_a, finding.claim_b
        rule = _judge_rule(finding, by_id)
        if (
            finding.subtype == Subtype.MODALITY_CLASH
            and finding.supporting_spans
        ):
            sources = ", ".join(
                f"{labels[span.doc_id]}, {span.clause_label}"
                for span in finding.supporting_spans
            )
            rule = f"{rule}. {finding.decisive_condition} ({sources})"
        rows.append(
            {
                "doc_a": labels[a.doc_id],
                "section_a": _section(a),
                "doc_b": labels[b.doc_id],
                "section_b": _section(b),
                "object": _judge_subject(a, b),
                "type": TYPE_LABELS[finding.type].lower(),
                "rule_applied": rule,
                "unification": _judge_unification(finding),
                "quote_a": a.span.quote,
                "quote_b": b.span.quote,
            }
        )
    for claim in claims:
        if claim.extraction_method == SURNAME_METHOD:
            rows.append(
                {
                    "doc_a": labels[claim.doc_id],
                    "section_a": _section(claim),
                    "doc_b": "",
                    "section_b": "",
                    "object": "фамилия",
                    "type": "регистр фамилии",
                    "rule_applied": "фамилия пишется с прописной буквы",
                    "unification": (
                        f"Исправить «{claim.value.raw}» "
                        f"на «{claim.value.text}»."
                    ),
                    "quote_a": claim.span.quote,
                    "quote_b": "",
                }
            )
    return {"findings": rows}
