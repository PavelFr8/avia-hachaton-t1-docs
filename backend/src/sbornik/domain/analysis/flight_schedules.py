"""Expert checks for pairs of branches within one operating instruction."""

from collections import defaultdict

from sbornik.domain.enums import (
    ContradictionType,
    RuleId,
    Subtype,
    TraceOutcome,
    Verdict,
)
from sbornik.domain.extraction.flight_schedules import BRANCH, branch_guard
from sbornik.domain.models import Resolution, TraceStep


def _review(a, b, reason, question, supporting):
    from sbornik.domain.analysis import _Evaluation

    return (
        a,
        b,
        _Evaluation(
            verdict=Verdict.INSUFFICIENT_DATA,
            subtype=Subtype.UNRESOLVED_SCOPE,
            finding_type=ContradictionType.DATES,
            severity=None,
            decisive_condition=reason,
            explanation=f"{reason} {question}",
            proposal=None,
            resolution=Resolution(
                rule=RuleId.EXPERT,
                requires_expert=True,
                reason=question,
                missing_data=[question],
            ),
            supporting_spans=[c.span for c in supporting],
            rule_trace=[
                TraceStep(
                    code="scope",
                    title="Условия обслуживания",
                    detail=reason,
                    outcome=TraceOutcome.INFO,
                )
            ],
        ),
    )


def _boundary_reviews(task, alternatives):
    below, above = defaultdict(list), defaultdict(list)
    for condition, claim in alternatives:
        if condition.sign in {"менее", "<"}:
            below[condition.threshold].append(claim)
        if condition.sign in {"более", ">"}:
            above[condition.threshold].append(claim)
    for value in sorted(below.keys() & above.keys()):
        if any(guard.covers(value) for guard, _ in alternatives):
            continue
        # A nearby pair in the annex supports the question from the main
        # instruction. Widely separated, unrelated sections do not make a pair.
        pairs = [
            (lo, hi)
            for lo in below[value]
            for hi in above[value]
            if lo.span.page == hi.span.page
            and min(
                abs(hi.span.start - lo.span.end),
                abs(lo.span.start - hi.span.end),
            )
            < 120
        ]
        if pairs:
            lo, hi = pairs[0]
            supporting = {
                claim.claim_id: claim
                for pair in pairs
                for claim in pair
                if claim.claim_id not in {lo.claim_id, hi.claim_id}
            }
            yield _review(
                lo,
                hi,
                f"{task.capitalize()}, наработка {value} ч. "
                "Оба условия строгие и исключают равенство.",
                f"Какую периодичность применять при наработке "
                f"ровно {value} ч?",
                sorted(supporting.values(), key=lambda c: c.span.start),
            )


def schedule_reviews(claims):
    groups = defaultdict(list)
    for claim in claims:
        if claim.extraction_method != BRANCH:
            continue
        condition = branch_guard(claim)
        if condition:
            scope = claim.scope
            key = (
                claim.doc_id,
                claim.entity,
                condition.fleet,
                tuple(sorted(scope.aircraft)),
                tuple(sorted(scope.mode)),
                tuple(sorted(scope.environment)),
                tuple(sorted(scope.phase)),
            )
            groups[key].append((condition, claim))
    for (_, task, *_), alternatives in groups.items():
        yield from _boundary_reviews(task, alternatives)
        events = defaultdict(dict)
        for condition, claim in alternatives:
            if claim.value.base_unit in {"flight_day", "flight_shift"}:
                events[condition].setdefault(claim.value.base_unit, claim)
        for condition, timings in events.items():
            if "flight_shift" not in timings or "flight_day" not in timings:
                continue
            yield _review(
                timings["flight_day"],
                timings["flight_shift"],
                f"{task.capitalize()}, наработка {condition.sign} "
                f"{condition.threshold} ч. Срок одного пункта — конец каждого "
                "лётного дня, другого — конец каждой лётной смены.",
                "Совпадают ли конец каждой лётной смены и конец "
                "лётного дня по регламенту оператора?",
                [],
            )
