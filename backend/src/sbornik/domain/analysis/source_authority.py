"""Resolve a conflict from explicit source instructions in the same run."""

from collections import defaultdict
from dataclasses import replace

from sbornik.domain.enums import DocStatus, RuleId, Verdict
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
