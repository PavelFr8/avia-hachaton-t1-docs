"""Resolve a conflict from explicit source instructions in the same run."""

from collections import defaultdict
from dataclasses import replace

from sbornik.domain.enums import (
    ContradictionType,
    DocStatus,
    RuleId,
    TraceOutcome,
    ValueKind,
    Verdict,
)
from sbornik.domain.models import Resolution, TraceStep


def _permitted(claim, other, policy, docs):
    names = {r.designation.casefold() for r in policy.references}
    if policy.extraction_method == "rule:order_precedence":
        return (
            policy.doc_id == claim.doc_id
            and (docs[claim.doc_id].title or "").casefold() == "приказ"
            and (docs[other.doc_id].designation or "").casefold() in names
        )
    if policy.doc_id != other.doc_id:
        return False
    if policy.extraction_method == "rule:source_document":
        return (docs[claim.doc_id].designation or "").casefold() in names
    if policy.extraction_method == "rule:source_parameter":
        kind = (docs[claim.doc_id].title or "").split()
        attribute = (claim.attribute_key or "").casefold()
        return (
            bool(kind)
            and kind[0].casefold() in names
            and any(k in attribute for k in policy.value.text.split(", "))
        )
    return False


def _resolve(row, policies, docs, proposal_for):
    a, b, result = row
    if (
        result.verdict != Verdict.CONFLICT
        or result.resolution.rule != RuleId.EXPERT
    ):
        return row
    choices = defaultdict(list)
    for winner, other in ((a, b), (b, a)):
        for policy in (
            *policies.get(a.doc_id, ()),
            *policies.get(b.doc_id, ()),
        ):
            if _permitted(winner, other, policy, docs):
                choices[winner.claim_id].append(policy.span)
    if len(choices) != 1:
        return row
    ((winner_id, spans),) = choices.items()
    winner = a if a.claim_id == winner_id else b
    reason = f"Основание выбора источника: «{spans[0].quote}»"
    resolution = Resolution(
        rule=RuleId.EXPLICIT_LINK,
        winner_doc_id=winner.doc_id,
        winner_claim_id=winner_id,
        reason=reason,
    )
    trace = [step for step in result.rule_trace if step.code != "resolve"]
    trace.append(
        TraceStep(
            code="resolve",
            title="Явно заданный источник",
            detail=reason,
            outcome="pass",
        )
    )
    return (
        a,
        b,
        replace(
            result,
            resolution=resolution,
            proposal=proposal_for(a, b, resolution),
            explanation=reason,
            decisive_condition=reason,
            rule_trace=trace,
            supporting_spans=[*result.supporting_spans, *spans],
        ),
    )


def _covers(general, specific):
    if general.unresolved or specific.unresolved:
        return False
    if (
        general.exception != specific.exception
        or general.delegation != specific.delegation
    ):
        return False
    for field in ("aircraft", "engine", "mode", "environment", "phase"):
        allowed = set(getattr(general, field))
        disputed = set(getattr(specific, field))
        if allowed and (not disputed or not disputed <= allowed):
            return False
    return True


def _equivalent(a, b):
    if not a.value or not b.value or not a.value.base_unit:
        return False
    return (
        a.entity_key,
        a.attribute_key,
        a.value.periodic,
        a.value.approximate,
        a.value.base_unit,
        a.value.base_low,
        a.value.base_high,
        a.value.low_inclusive,
        a.value.high_inclusive,
    ) == (
        b.entity_key,
        b.attribute_key,
        b.value.periodic,
        b.value.approximate,
        b.value.base_unit,
        b.value.base_low,
        b.value.base_high,
        b.value.low_inclusive,
        b.value.high_inclusive,
    )


_MEASURED_TYPES = {
    ContradictionType.NUMERIC,
    ContradictionType.DATES,
    ContradictionType.UNITS,
}


def _senior_objections(rows, docs, day, claim_key):
    # Index actual numeric conflicts. At most two different top-level values
    # per claim suffice to distinguish a single confirmed answer from a tie.
    objections = defaultdict(list)
    for a, b, result in rows:
        if (
            result.verdict != Verdict.CONFLICT
            or result.finding_type not in _MEASURED_TYPES
            or result.resolution.rule not in (RuleId.HIERARCHY, RuleId.EXPERT)
            or not a.value
            or not b.value
            or a.value.kind not in (ValueKind.EXACT, ValueKind.RANGE)
            or b.value.kind not in (ValueKind.EXACT, ValueKind.RANGE)
            or a.value.approximate
            or b.value.approximate
            or not claim_key(a)
            or claim_key(a) != claim_key(b)
            or not _covers(a.scope, b.scope)
            or not _covers(b.scope, a.scope)
        ):
            continue
        for claim, other in ((a, b), (b, a)):
            doc, other_doc = docs[claim.doc_id], docs[other.doc_id]
            level = other_doc.priority_level
            if (
                doc.priority_level is None
                or level is None
                or level > doc.priority_level
                or other_doc.status
                in (DocStatus.CANCELLED, DocStatus.SUPERSEDED)
                or (other_doc.effective_date or other_doc.version_date or day)
                > day
            ):
                continue
            best = objections[claim.claim_id]
            if best:
                best_level = docs[best[0].doc_id].priority_level
                if level > best_level:
                    continue
                if level < best_level:
                    best.clear()
            if len(best) < 2 and not any(_equivalent(other, c) for c in best):
                best.append(other)
    return objections


def review_disputed_priorities(rows, docs, day, claim_key, proposal_for):
    """Check a proposed numeric edit against other rules for the same scope."""
    objections = _senior_objections(rows, docs, day, claim_key)
    reviewed = []
    for a, b, result in rows:
        if (
            result.verdict == Verdict.CONFLICT
            and result.resolution.rule in (RuleId.HIERARCHY, RuleId.EXPERT)
            and result.finding_type in _MEASURED_TYPES
            and (
                result.resolution.rule == RuleId.HIERARCHY
                or (not result.supporting_spans and not result.proposal)
            )
            and _covers(a.scope, b.scope)
            and _covers(b.scope, a.scope)
        ):
            result = _review_pair(a, b, result, docs, objections, proposal_for)
        reviewed.append((a, b, result))
    return reviewed


def _review_pair(a, b, result, docs, objections, proposal_for):
    levels = (docs[a.doc_id].priority_level, docs[b.doc_id].priority_level)
    if None in levels:
        return result
    top_level = min(levels)
    winner = result.resolution.winner_claim_id
    candidates = {}
    for claim in (a, b):
        for other in objections.get(claim.claim_id, ()):
            if other.doc_id in (a.doc_id, b.doc_id):
                continue
            rank = docs[other.doc_id].priority_level
            if rank < top_level or (
                rank == top_level and winner == claim.claim_id
            ):
                candidates[other.claim_id] = other
    if not candidates:
        return result
    highest = min(docs[c.doc_id].priority_level for c in candidates.values())
    sources = [
        c
        for c in candidates.values()
        if docs[c.doc_id].priority_level == highest
    ]
    confirmed = next(
        (
            claim
            for claim in (a, b)
            if highest < top_level
            and all(_equivalent(claim, c) for c in sources)
        ),
        None,
    )
    if confirmed and winner == confirmed.claim_id:
        return result

    # Cite at least one source for every distinct top-level answer.
    evidence = []
    for source in sources:
        if not any(_equivalent(source, shown) for shown in evidence):
            evidence.append(source)
    citations = "; ".join(
        f"«{docs[c.doc_id].file_name}», {c.span.clause_label} "
        f"(уровень {highest}): «{c.span.quote}»"
        for c in evidence
    )
    if confirmed:
        reason = (
            f"Вариант «{docs[confirmed.doc_id].file_name}» подтверждает "
            f"вышестоящий источник: {citations}."
        )
        resolution = Resolution(
            rule=RuleId.HIERARCHY,
            winner_doc_id=confirmed.doc_id,
            winner_claim_id=confirmed.claim_id,
            reason=reason,
        )
        # The direct comparison with the senior source and this finding can
        # target the very same span. Give the editor one spelling for the edit.
        source = evidence[0]
        target = b if confirmed is a else a
        proposal = proposal_for(
            source,
            target,
            resolution.model_copy(
                update={
                    "winner_doc_id": source.doc_id,
                    "winner_claim_id": source.claim_id,
                }
            ),
        )
    else:
        reason = (
            f"Выбрать одну из двух формулировок по иерархии нельзя. "
            f"Сверьте обе нормы с требованием: {citations}."
        )
        resolution = Resolution(
            rule=RuleId.EXPERT, requires_expert=True, reason=reason
        )
        proposal = None
    return replace(
        result,
        resolution=resolution,
        proposal=proposal,
        explanation=reason,
        decisive_condition=reason,
        supporting_spans=[
            *result.supporting_spans,
            *(c.span for c in evidence),
        ],
        rule_trace=[
            (
                step.model_copy(
                    update={
                        "detail": reason,
                        "outcome": (
                            TraceOutcome.INFO
                            if resolution.requires_expert
                            else TraceOutcome.PASS
                        ),
                    }
                )
                if step.code == "resolve"
                else step
            )
            for step in result.rule_trace
        ],
    )


def apply_source_instructions(rows, docs, claims, day, proposal_for):
    policies = defaultdict(list)
    for claim in claims:
        if claim.extraction_method not in {
            "rule:order_precedence",
            "rule:source_document",
            "rule:source_parameter",
        }:
            continue
        doc = docs[claim.doc_id]
        if (
            doc.status in {DocStatus.CANCELLED, DocStatus.SUPERSEDED}
            or (doc.effective_date or doc.version_date or day) > day
        ):
            continue
        policies[claim.doc_id].append(claim)
    if not policies:
        return rows
    resolved = [_resolve(row, policies, docs, proposal_for) for row in rows]
    # Two explicitly named documents can corroborate an order on the same
    # disputed value. Keep the controlling clause and attach the other quote.
    excluded = set()
    for i, (a, b, f) in enumerate(resolved):
        if f.resolution.rule != RuleId.EXPLICIT_LINK:
            continue
        winner, loser = (
            (a, b) if f.resolution.winner_claim_id == a.claim_id else (b, a)
        )
        rules = [
            p
            for p in policies.get(winner.doc_id, ())
            if p.extraction_method == "rule:order_precedence"
            and _permitted(winner, loser, p, docs)
        ]
        if not rules:
            continue
        for j, (left, right, other) in enumerate(resolved):
            if (
                i == j
                or other.verdict != Verdict.CONFLICT
                or other.resolution.rule != RuleId.EXPERT
            ):
                continue
            corroborating = (
                right
                if left.claim_id == loser.claim_id
                else left if right.claim_id == loser.claim_id else None
            )
            if (
                corroborating
                and _equivalent(winner, corroborating)
                and _covers(winner.scope, loser.scope)
                and _covers(corroborating.scope, loser.scope)
                and any(
                    _permitted(winner, corroborating, p, docs) for p in rules
                )
            ):
                proposal = f.proposal
                # Preserve the explicit comparator from the equivalent rule.
                if (
                    winner.extraction_method == "rule:qty_max_allowed"
                    and corroborating.extraction_method
                    == "rule:qty_upper_bound"
                ):
                    proposal = proposal_for(
                        winner,
                        loser,
                        f.resolution,
                        replacement=corroborating.value.raw,
                    )
                f = replace(
                    f,
                    proposal=proposal,
                    supporting_spans=[*f.supporting_spans, corroborating.span],
                )
                resolved[i] = (a, b, f)
                excluded.add(j)
    return [row for i, row in enumerate(resolved) if i not in excluded]
