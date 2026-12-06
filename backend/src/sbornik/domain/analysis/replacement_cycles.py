"""Route circular document replacements to expert review."""

from collections import defaultdict
from dataclasses import replace
from graphlib import CycleError, TopologicalSorter

from sbornik.domain.enums import (
    ClaimKind,
    ContradictionType,
    RuleId,
    Subtype,
    Verdict,
)
from sbornik.domain.models import Resolution, TraceStep


def _reachable(graph, start):
    visited = {start}
    pending = [start]
    while pending:
        for node in graph.get(pending.pop(), ()):
            if node not in visited:
                visited.add(node)
                pending.append(node)
    return visited


def replacement_cycles(documents, claims, day):
    from sbornik.domain.analysis import (
        _declares_replacement,
        _replacement_target,
    )

    graph = defaultdict(set)
    incoming = defaultdict(set)
    evidence = {}
    for claim in claims:
        if not _declares_replacement(claim):
            continue
        issuer = documents[claim.doc_id]
        if not issuer.operative_on(day):
            continue
        for ref in claim.references:
            target = _replacement_target(ref, documents)
            if target is None or issuer.doc_id == target.doc_id:
                continue
            graph[issuer.doc_id].add(target.doc_id)
            incoming[target.doc_id].add(issuer.doc_id)
            evidence[issuer.doc_id, target.doc_id] = claim

    groups = []
    while graph:
        try:
            TopologicalSorter(graph).prepare()
            break
        except CycleError as error:
            start = error.args[1][0]
        # All members of the strongly connected component share one review,
        # including overlapping cycles. Ordinary chains stay independent.
        members = _reachable(graph, start) & _reachable(incoming, start)
        claims_by_id = {
            claim.claim_id: claim
            for (source, target), claim in evidence.items()
            if source in members and target in members
        }
        ordered = sorted(
            claims_by_id.values(),
            key=lambda c: (documents[c.doc_id].file_name, c.span.start),
        )
        groups.append((members, ordered))
        for node in members:
            graph.pop(node, None)
    return groups


def review_replacement_cycles(rows, groups):
    from sbornik.domain.analysis import _insufficient_evaluation

    if not groups:
        return rows
    affected = set().union(*(ids for ids, _ in groups))
    reason = (
        "Документы ссылаются друг на друга как на заменённые. "
        "По этим сведениям нельзя установить, какой документ действует."
    )
    missing = ["подтверждение действующего документа на дату анализа"]
    reviews = []
    for ids, evidence in groups:
        first = evidence[0]
        second = next(c for c in evidence if c.doc_id != first.doc_id)
        extra = [c.span for c in evidence if c not in (first, second)]
        review = _insufficient_evaluation(
            first, second, Subtype.MISSING_METADATA, reason, missing
        )
        reviews.append(
            (
                first,
                second,
                replace(
                    review,
                    finding_type=ContradictionType.REFERENCE,
                    supporting_spans=extra,
                ),
            )
        )

    for a, b, result in rows:
        doc_ids = {a.doc_id, b.doc_id, result.resolution.winner_doc_id}
        doc_ids.update(s.doc_id for s in result.supporting_spans)
        if not affected.intersection(doc_ids):
            reviews.append((a, b, result))
            continue
        # Replace contradicted supersession decisions with the review above.
        if (
            result.subtype == Subtype.EDITION_CHANGE
            and (a.kind == ClaimKind.METADATA or b.kind == ClaimKind.METADATA)
            and any(a.doc_id in ids and b.doc_id in ids for ids, _ in groups)
        ):
            continue
        if result.verdict == Verdict.COMPATIBLE and not result.proposal:
            reviews.append((a, b, result))
            continue
        supporting = [
            c.span
            for ids, evidence in groups
            if ids.intersection(doc_ids)
            for c in evidence
        ]
        if result.verdict == Verdict.VERSION:
            # An external pointer to an edition in the cycle cannot yet be
            # confirmed outdated. Preserve its own quote and point of use.
            review = _insufficient_evaluation(
                a, b, Subtype.MISSING_METADATA, reason, missing
            )
            reviews.append(
                (
                    a,
                    b,
                    replace(
                        review,
                        finding_type=result.finding_type,
                        supporting_spans=[
                            *result.supporting_spans,
                            *supporting,
                        ],
                    ),
                )
            )
            continue
        resolution = Resolution(
            rule=RuleId.EXPERT,
            requires_expert=True,
            reason=reason,
            missing_data=missing,
        )
        trace = [
            s
            for s in result.rule_trace
            if s.code in {"same_subject", "scope", "compare"}
        ]
        observed = next((s.detail for s in trace if s.code == "compare"), "")
        explanation = " ".join(x for x in (observed, reason) if x)
        trace.append(
            TraceStep(
                code="resolve",
                title="Выбор действующего документа",
                detail=reason,
                outcome="info",
            )
        )
        reviews.append(
            (
                a,
                b,
                replace(
                    result,
                    resolution=resolution,
                    proposal=None,
                    stale_edition_of=None,
                    decisive_condition=explanation,
                    explanation=explanation,
                    rule_trace=trace,
                    supporting_spans=[*result.supporting_spans, *supporting],
                ),
            )
        )
    return reviews
