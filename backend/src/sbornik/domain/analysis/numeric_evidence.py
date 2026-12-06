"""Explain a comparison when two clauses differ only in one measured value."""

from dataclasses import replace

from sbornik.domain.enums import Subtype, ValueKind

_DISPLAY_BASE = {
    "mm": "мм",
    "kg": "кг",
    "Pa": "Па",
    "N*m": "Н·м",
    "m/s": "м/с",
    "month": "мес.",
    "day": "сут.",
}
# Calendar durations are stored in days. For sub-day comparisons use the
# finer of the two source units, so 1 h and 60 min are shown in minutes.
_PER_DAY = {"с": (86400, "с"), "мин": (1440, "мин"), "час": (24, "ч")}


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


def _amounts(left, right):
    source = f"В пунктах указаны «{left.raw}» и «{right.raw}»"
    if left.unit and left.unit == right.unit:
        return source
    base = left.base_unit
    unit = _DISPLAY_BASE.get(base)
    multiplier = 1
    if base == "day":
        multiplier, unit = max(
            (_PER_DAY.get(s, (1, "сут.")) for s in (left.unit, right.unit))
        )
    if not unit:
        return source
    a = format(left.base_low * multiplier, ".15g").replace(".", ",")
    b = format(right.base_low * multiplier, ".15g").replace(".", ",")
    return (
        f"После пересчёта получаем {a} {unit} для «{left.raw}»"
        f" и {b} {unit} для «{right.raw}»"
    )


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
    before, after = frame
    for marker in ("**", "__", "*", "_", "`"):
        if before.endswith(marker) and after.startswith(marker):
            before, after = before[: -len(marker)], after[len(marker) :]
            break
    fragments = [
        part.strip()
        for part in (before, after)
        if any(c.isalpha() for c in part)
    ]
    if not fragments:
        return result
    wording = " и ".join(f"«{part}»" for part in fragments)
    subject = f"В обоих пунктах величину задаёт формулировка {wording}"
    left_value, right_value = left.value, right.value
    conversion = _amounts(left_value, right_value)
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
