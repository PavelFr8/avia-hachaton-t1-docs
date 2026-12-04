"""Recognize quantity constraints in source text without changing offsets."""

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
import re
from typing import Any

_NUMBER = (
    r"(?:[+−-]\s*|минус\s+|плюс\s+)?"
    r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d+)?"
)
_PREFIX_RULES = {
    "period_exact": "qty_periodic",
    "period_upper": "qty_not_less_often",
    "upper": "qty_upper_bound",
    "lower": "qty_lower_bound",
    "strict_upper": "qty_strict_upper_bound",
    "strict_lower": "qty_strict_lower_bound",
    "exact": "qty_exact",
}


@dataclass(frozen=True)
class Unit:
    symbol: str
    dimension: str
    base_unit: str
    scale: Fraction


@dataclass(frozen=True)
class NumericRules:
    quantities: re.Pattern[str]
    units: Mapping[str, Unit]
    prefixes: tuple[str, ...]
    attribute_limits: Mapping[str, re.Pattern[str]]
    protected: tuple[re.Pattern[str], ...]


@dataclass(frozen=True)
class Quantity:
    start: int
    end: int
    rule_id: str
    dimension: str
    raw: str
    kind: str
    low: float | None
    high: float | None
    low_inclusive: bool
    high_inclusive: bool
    unit: str
    base_low: float | None
    base_high: float | None
    base_unit: str
    periodic: bool

    def constraint_fields(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "low": self.low,
            "high": self.high,
            "low_inclusive": self.low_inclusive,
            "high_inclusive": self.high_inclusive,
            "unit": self.unit,
            "base_low": self.base_low,
            "base_high": self.base_high,
            "base_unit": self.base_unit,
            "periodic": self.periodic,
            "raw": self.raw,
        }


def _unit_key(value: str) -> str:
    return " ".join(value.casefold().split())


def compile_numeric_rules(data: Mapping[str, Any]) -> NumericRules:
    """Compile an already loaded numeric and unit lexicon."""
    units: dict[str, Unit] = {}
    for entry in data["units"]:
        unit = Unit(
            symbol=entry["symbol"],
            dimension=entry["dimension"],
            base_unit=entry["base_unit"],
            scale=Fraction(str(entry.get("scale", 1))),
        )
        for alias in entry["aliases"]:
            units[_unit_key(alias)] = unit

    aliases = "|".join(
        r"\s+".join(map(re.escape, alias.split()))
        for alias in sorted(units, key=len, reverse=True)
    )
    prefixes = {
        name: f"(?P<{name}>{pattern})"
        for name, pattern in data["prefixes"].items()
    }
    prefix_pattern = "|".join(prefixes.values())
    quantities = re.compile(
        rf"(?<![\w.,‐‑-])(?:(?:{prefix_pattern})\s*)?"
        rf"(?P<first>{_NUMBER})"
        rf"(?:\s*(?:(?P<first_unit>{aliases})(?!\w)\s*)?"
        rf"(?P<separator>±|[-–—…]|\.\.\.|\bдо\b|\bto\b)\s*"
        rf"(?P<second>{_NUMBER}))?\s*(?P<unit>{aliases})(?!\w)",
        flags=re.IGNORECASE,
    )
    return NumericRules(
        quantities=quantities,
        units=units,
        prefixes=tuple(prefixes),
        attribute_limits={
            rule: re.compile(pattern, re.IGNORECASE)
            for rule, pattern in data["attribute_limits"].items()
        },
        protected=tuple(
            re.compile(pattern, re.IGNORECASE) for pattern in data["protected"]
        ),
    )


def _number(text: str) -> Fraction:
    compact = "".join(text.casefold().split())
    compact = compact.replace("минус", "-").replace("плюс", "+")
    return Fraction(compact.replace("−", "-").replace(",", "."))


def _bound_rule(text: str, match: re.Match[str], rules: NumericRules) -> str:
    prefix = next((name for name in rules.prefixes if match[name]), None)
    if prefix is not None:
        return _PREFIX_RULES[prefix]
    for rule, pattern in rules.attribute_limits.items():
        if pattern.search(text, max(0, match.start() - 112), match.start()):
            return rule
    return "qty_exact"


def _bounds(
    first: Fraction,
    rule_id: str,
) -> tuple[Fraction | None, Fraction | None]:
    if rule_id in (
        "qty_upper_bound",
        "qty_strict_upper_bound",
        "qty_not_less_often",
        "qty_max_allowed",
    ):
        return None, first
    if rule_id in (
        "qty_lower_bound",
        "qty_strict_lower_bound",
        "qty_min_allowed",
    ):
        return first, None
    return first, first


def _convert(value: Fraction | None, scale: Fraction) -> float | None:
    return float(value * scale) if value is not None else None


def _quantity(
    text: str,
    match: re.Match[str],
    rules: NumericRules,
) -> Quantity | None:
    first = _number(match["first"])
    unit = rules.units[_unit_key(match["unit"])]
    if match["first_unit"]:
        first_unit = rules.units[_unit_key(match["first_unit"])]
        if (
            first_unit.dimension != unit.dimension
            or first_unit.base_unit != unit.base_unit
        ):
            return None
        first = first * first_unit.scale / unit.scale

    periodic = bool(match["period_upper"] or match["period_exact"])
    rule_id = _bound_rule(text, match, rules)
    if match["second"] is None:
        low, high = _bounds(first, rule_id)
    else:
        second = _number(match["second"])
        if match["separator"] == "±":
            low, high = first - second, first + second
            rule_id = "qty_tolerance"
        else:
            low, high = first, second
            rule_id = "qty_range"
        if low > high:
            return None

    return Quantity(
        start=match.start(),
        end=match.end(),
        rule_id=rule_id,
        dimension=unit.dimension,
        raw=match[0],
        kind="exact" if low == high else "range",
        low=_convert(low, Fraction(1)),
        high=_convert(high, Fraction(1)),
        low_inclusive=rule_id != "qty_strict_lower_bound",
        high_inclusive=rule_id != "qty_strict_upper_bound",
        unit=unit.symbol,
        base_low=_convert(low, unit.scale),
        base_high=_convert(high, unit.scale),
        base_unit=unit.base_unit,
        periodic=periodic,
    )


def find_quantities(
    text: str,
    *,
    rules: NumericRules,
    excluded: tuple[tuple[int, int], ...] = (),
) -> list[Quantity]:
    """Recognize quantities outside condition, date, and reference spans."""
    protected = [
        token.span()
        for pattern in rules.protected
        for token in pattern.finditer(text)
    ]
    protected.extend(excluded)
    quantities = []
    for match in rules.quantities.finditer(text):
        if any(
            start < match.end() and match.start() < end
            for start, end in protected
        ):
            continue
        quantity = _quantity(text, match, rules)
        if quantity is not None:
            quantities.append(quantity)
    return quantities
