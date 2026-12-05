"""Explain a comparison when two clauses differ only in one measured value."""

from dataclasses import replace
import re

from sbornik.domain.enums import Subtype, ValueKind

_SI_SYMBOLS = {"mm": "мм", "kg": "кг", "Pa": "Па", "N*m": "Н·м"}


def _exact_frame(claim):
    value = claim.value
    if (
        value is None
        or value.kind != ValueKind.EXACT
        or value.approximate
        or value.base_low is None
        or value.base_low != value.base_high
        or not value.raw
        or claim.span.quote.count(value.raw) != 1
    ):
        return None
    before, _, after = claim.span.quote.partition(value.raw)
    return before.strip(), after.strip()


def explain_exact_values(result, left, right):
    if result.subtype not in {
        Subtype.INCOMPATIBLE,
        Subtype.EQUAL_AFTER_CONVERSION,
    }:
        return result
    frame = _exact_frame(left)
    if (
        frame is None
        or frame != _exact_frame(right)
        or left.dimension != right.dimension
        or not left.value.base_unit
        or left.value.base_unit != right.value.base_unit
    ):
        return result

    # Use original slices on either side of the value. Their order matters,
    # for example when measuring from one edge to another.
    fragments = [part for part in frame if any(c.isalpha() for c in part)]
    if len(re.findall(r"[^\W\d_]{3,}", " ".join(fragments))) < 3:
        return result
    wording = " и ".join(f"«{part}»" for part in fragments)
    subject = f"В обоих пунктах величину задаёт формулировка {wording}"
    left_value, right_value = left.value, right.value
    unit = _SI_SYMBOLS.get(left_value.base_unit, left_value.base_unit)
    left_amount = format(left_value.base_low, ".15g").replace(".", ",")
    right_amount = format(right_value.base_low, ".15g").replace(".", ",")
    conversion = (
        f"После пересчёта получаем {left_amount} {unit} для «{left_value.raw}»"
        f" и {right_amount} {unit} для «{right_value.raw}»"
    )
    if result.subtype == Subtype.INCOMPATIBLE:
        outcome = "Требования задают разные точные значения"
    elif left_value.base_low == right_value.base_low:
        outcome = "Оба требования задают одно значение"
    else:
        outcome = "Значения совпадают в пределах точности сравнения"
    comparison = f"{conversion}. {outcome}."
    condition = f"{subject}. {comparison}"
    resolution = result.resolution
    explanation = condition
    if resolution.reason:
        explanation += " " + resolution.reason.rstrip(".") + "."
        if resolution.requires_expert:
            resolution = resolution.model_copy(update={"reason": explanation})

    details = {"same_subject": subject, "compare": comparison}
    trace = [
        (
            step.model_copy(update={"detail": details[step.code]})
            if step.code in details
            else step
        )
        for step in result.rule_trace
    ]
    return replace(
        result,
        decisive_condition=condition,
        explanation=explanation,
        resolution=resolution,
        rule_trace=trace,
    )
