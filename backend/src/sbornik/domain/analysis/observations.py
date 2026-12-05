"""Compare a recorded measurement with a bound without rewriting the record."""

from dataclasses import replace
import math

from sbornik.domain.enums import (
    ContradictionType,
    RuleId,
    Subtype,
    TraceOutcome,
    Verdict,
)
from sbornik.domain.extraction.observations import LIMIT, OBSERVED
from sbornik.domain.models import Resolution


def observation_evaluation(a, b):
    from sbornik.domain.analysis import (
        _base_evaluation,
        _compatible_evaluation,
    )

    limit, measured = (a, b) if a.extraction_method == LIMIT else (b, a)
    if (
        limit.extraction_method != LIMIT
        or measured.extraction_method != OBSERVED
    ):
        return None
    bounds, value = limit.value, measured.value
    if bounds.base_unit != value.base_unit or value.base_low is None:
        return None
    reading = value.base_low
    at_boundary = False
    breached = False
    for bound, inclusive, lower in (
        (bounds.base_low, bounds.low_inclusive, True),
        (bounds.base_high, bounds.high_inclusive, False),
    ):
        if bound is None:
            continue
        if math.isclose(reading, bound, rel_tol=1e-12):
            at_boundary = True
            breached |= not inclusive
        elif (lower and reading < bound) or (not lower and reading > bound):
            breached = True
    detail = f"Измерено «{value.raw}», установлен предел «{bounds.raw}»."
    kind = (
        ContradictionType.UNITS
        if value.unit != bounds.unit
        else ContradictionType.NUMERIC
    )
    if breached:
        reason = detail + " Измерение выходит за допустимые границы."
        return replace(
            _base_evaluation(
                a,
                b,
                Verdict.CONFLICT,
                Subtype.INCOMPATIBLE,
                kind,
                reason,
                reason,
                TraceOutcome.FAIL,
            ),
            resolution=Resolution(
                rule=RuleId.EXPERT,
                requires_expert=True,
                reason="Проверить наблюдение и решение о допуске.",
            ),
        )
    if at_boundary and value.unit != bounds.unit:
        reason = (
            detail + " После пересчёта измерение равно включённой границе."
        )
        return _compatible_evaluation(
            a, b, kind, Subtype.EQUAL_AFTER_CONVERSION, reason, reason
        )
    return None
