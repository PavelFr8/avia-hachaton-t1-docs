"""Build a group review from the sources saved with an analysis run."""

from collections import defaultdict
from datetime import date
from hashlib import sha256
import re
from typing import Literal

from pydantic import BaseModel

from sbornik.domain.analysis import _claim_key, comparison_quote
from sbornik.domain.enums import (
    ClaimKind,
    ContradictionType,
    DecisionAction,
    DocStatus,
    RuleId,
    Subtype,
    TraceOutcome,
    ValueKind,
    Verdict,
)
from sbornik.domain.models import Claim, Document, Finding, Span

_MEASURED_TYPES = {
    ContradictionType.NUMERIC,
    ContradictionType.UNITS,
    ContradictionType.DATES,
}
_VALUE_LINK = re.compile(
    r"\s*(?:[—–:]|\b(?:составляет|составляют|равен|равна|равно|равны))"
    r"\s*(?=\{\})"
)


class RequirementMember(BaseModel):
    claim_id: str
    doc_id: str
    file_name: str
    span: Span
    priority_level: int | None
    value: str
    status: Literal["source", "agrees", "change", "review"]
    finding_id: str | None = None
    replace_from: str | None = None
    replace_to: str | None = None


class RequirementGroup(BaseModel):
    group_id: str
    subject: str
    reason: str
    members: list[RequirementMember]
    finding_ids: list[str]
    actionable: bool
    accepted: bool = False


def _group_key(claim: Claim, document: Document):
    value, scope = claim.value, claim.scope
    if (
        claim.kind != ClaimKind.QUANTITY
        or not value
        or value.kind not in (ValueKind.EXACT, ValueKind.RANGE)
        or not value.base_unit
        or (value.base_low is None and value.base_high is None)
        or value.approximate
        or scope.unresolved
        or scope.exception
        or scope.delegation
        or not value.raw
        or claim.span.quote.count(value.raw) != 1
    ):
        return None
    quote = comparison_quote(claim, document)
    subject = _claim_key(claim, quote)
    if subject is None:
        return None
    # Keep qualifiers lost in a coarse entity key (e.g. radial vs axial).
    frame = quote.replace(value.raw, "{}").casefold()
    scope_key = tuple(
        tuple(sorted(field))
        for field in (
            scope.aircraft,
            scope.engine,
            scope.mode,
            scope.environment,
            scope.phase,
            scope.raw,
        )
    )
    return (
        subject,
        " ".join(frame.split()),
        scope_key,
        claim.dimension,
        (
            (claim.modality.force, claim.modality.polarity)
            if claim.modality
            else None
        ),
        value.base_unit,
        value.periodic,
        value.kind,
        value.base_low is not None,
        value.base_high is not None,
    )


def _confirmed_phrasings(keys, findings):
    """Unify an independently compared subject across neutral value links."""
    aliases = {}
    for finding in findings:
        left = keys.get(finding.claim_a.claim_id)
        right = keys.get(finding.claim_b.claim_id)
        if (
            not left
            or not right
            or left == right
            or left[0][0] != "claim"
            or left[0] != right[0]
            or left[2:] != right[2:]
            or finding.type not in _MEASURED_TYPES
            or not (
                finding.verdict == Verdict.CONFLICT
                or finding.subtype == Subtype.EQUAL_AFTER_CONVERSION
            )
            or not any(
                s.code == "same_subject" and s.outcome == TraceOutcome.PASS
                for s in finding.rule_trace
            )
        ):
            continue
        frame = _VALUE_LINK.sub(" ", left[1])
        if frame == _VALUE_LINK.sub(" ", right[1]):
            aliases[left] = aliases[right] = (left[0], frame, *left[2:])
    return aliases


def _limits(claim: Claim):
    value = claim.value
    return (
        value.base_low,
        value.base_high,
        value.low_inclusive,
        value.high_inclusive,
    )


def _uncertainty(claims, documents):
    if any((documents[c.doc_id].priority_level or 0) <= 0 for c in claims):
        return (
            "Не у всех документов указан уровень. Требуется решение эксперта."
        )
    # Multiple copies or unresolved editions of a designation cannot be
    # treated as independent current sources.
    by_designation = defaultdict(set)
    for claim in claims:
        doc = documents[claim.doc_id]
        if doc.designation:
            by_designation[doc.designation.casefold()].add(doc.doc_id)
    if any(len(ids) > 1 for ids in by_designation.values()):
        return "Одинаковые обозначения документов. Сверьте редакции."
    return None


def _direct_edits(findings, source_ids, by_id):
    edits = {}
    for finding in findings:
        resolution, proposal = finding.resolution, finding.proposal
        if (
            finding.verdict != Verdict.CONFLICT
            or finding.type not in _MEASURED_TYPES
            or resolution.rule != RuleId.HIERARCHY
            or resolution.requires_expert
            or resolution.winner_claim_id not in source_ids
            or not proposal
            or not proposal.replace_from
            or not proposal.replace_to
            or proposal.replace_from == proposal.replace_to
        ):
            continue
        for winner, target in (
            (finding.claim_a, finding.claim_b),
            (finding.claim_b, finding.claim_a),
        ):
            if (
                winner.claim_id == resolution.winner_claim_id
                and resolution.winner_doc_id == winner.doc_id
                and target.doc_id != winner.doc_id
                and proposal.target_doc_id == target.doc_id
                and proposal.target_clause == target.span.clause
                and proposal.replace_from
                in (target.value.raw, target.span.quote)
                and target.span.quote.count(proposal.replace_from) == 1
                and by_id[target.claim_id].span == target.span
            ):
                edits.setdefault(target.claim_id, finding)
    return edits


def _make_group(claims, docs, findings):
    claims.sort(
        key=lambda c: (
            docs[c.doc_id].priority_level is None,
            docs[c.doc_id].priority_level,
            c.doc_id,
            c.span.start,
            c.claim_id,
        )
    )
    first = claims[0]
    top_level = docs[first.doc_id].priority_level
    seniors = [c for c in claims if docs[c.doc_id].priority_level == top_level]
    source_ids = {c.claim_id for c in seniors}
    uncertainty = _uncertainty(claims, docs)
    if not uncertainty and any(_limits(c) != _limits(first) for c in seniors):
        uncertainty = "Документы высшего уровня задают разные значения."
    edits = _direct_edits(
        findings, source_ids, {c.claim_id: c for c in claims}
    )
    differs = [c for c in claims if _limits(c) != _limits(first)]
    if not uncertainty and any(c.claim_id not in edits for c in differs):
        uncertainty = "Для части пунктов нет прямой замены по старшей норме."
    members = []
    for c in claims:
        doc = docs[c.doc_id]
        member = RequirementMember(
            claim_id=c.claim_id,
            doc_id=c.doc_id,
            file_name=doc.file_name,
            span=c.span,
            priority_level=doc.priority_level,
            value=c.value.raw,
            status="review",
        )
        if not uncertainty:
            if c is first:
                member.status = "source"
            elif _limits(c) == _limits(first):
                member.status = "agrees"
            else:
                finding = edits[c.claim_id]
                member.status = "change"
                member.finding_id = finding.finding_id
                member.replace_from = finding.proposal.replace_from
                member.replace_to = finding.proposal.replace_to
        members.append(member)
    quote = first.span.quote
    prefix = quote.partition(" — ")[0] if " — " in quote else None
    subject = (
        prefix
        or " ".join(filter(None, (first.attribute, first.entity)))
        or quote
    )
    ids = "\n".join(sorted(c.claim_id for c in claims))
    digest = sha256(ids.encode()).hexdigest()[:16]
    reason = (
        f"Источник — {docs[first.doc_id].file_name}, "
        f"{first.span.clause_label}, уровень {top_level}. "
        "Каждая замена подтверждена прямым сравнением со старшей нормой."
        if differs
        else "Значения совпадают с учётом единиц измерения."
    )
    return RequirementGroup(
        group_id=f"GRP-{digest}",
        subject=subject,
        reason=uncertainty or reason,
        members=members,
        finding_ids=[f.finding_id for f in findings],
        actionable=bool(differs and not uncertainty),
    )


def build_requirement_groups(
    documents: list[Document],
    claims: list[Claim],
    findings: list[Finding],
    analysis_date: date,
) -> list[RequirementGroup]:
    stale = {
        f.stale_edition_of
        for f in findings
        if f.subtype == Subtype.EDITION_CHANGE and f.stale_edition_of
    }
    active = {
        doc.doc_id: doc
        for doc in documents
        if doc.doc_id not in stale
        and doc.status not in (DocStatus.CANCELLED, DocStatus.SUPERSEDED)
        and (doc.effective_date or doc.version_date or date.min)
        <= analysis_date
    }
    keys = {}
    for claim in claims:
        doc = active.get(claim.doc_id)
        if doc is not None and (key := _group_key(claim, doc)) is not None:
            keys[claim.claim_id] = key
    aliases = _confirmed_phrasings(keys, findings)
    buckets = defaultdict(list)
    for c in claims:
        if c.claim_id in keys:
            key = keys[c.claim_id]
            keys[c.claim_id] = aliases.get(key, key)
            buckets[keys[c.claim_id]].append(c)
    related = defaultdict(list)
    for finding in sorted(findings, key=lambda f: f.finding_id):
        key = keys.get(finding.claim_a.claim_id)
        if key is not None and keys.get(finding.claim_b.claim_id) == key:
            related[key].append(finding)
    groups = [
        _make_group(items, active, related[key])
        for key, items in buckets.items()
        if len({c.doc_id for c in items}) > 1
    ]
    return sorted(
        groups,
        key=lambda g: (
            g.members[0].priority_level is None,
            g.members[0].priority_level,
            g.subject.casefold(),
            g.group_id,
        ),
    )


def group_target_ids(group: RequirementGroup) -> list[str]:
    return [
        m.finding_id
        for m in group.members
        if m.status == "change" and m.finding_id is not None
    ]


def review_requirement_groups(
    documents: list[Document],
    claims: list[Claim],
    findings: list[Finding],
    analysis_date: date,
) -> list[RequirementGroup]:
    groups = build_requirement_groups(
        documents, claims, findings, analysis_date
    )
    decisions = {
        f.finding_id: f.decision.action for f in findings if f.decision
    }
    for group in groups:
        if any(
            key in decisions and decisions[key] != DecisionAction.ACCEPT
            for key in group.finding_ids
        ):
            group.actionable = False
            group.reason += (
                " В группе есть отклонённое или изменённое решение редактора."
            )
        targets = group_target_ids(group)
        group.accepted = (
            group.actionable
            and bool(targets)
            and all(
                decisions.get(key) == DecisionAction.ACCEPT for key in targets
            )
        )
    return groups
