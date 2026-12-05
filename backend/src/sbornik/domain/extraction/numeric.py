"""Recognize quantity constraints in source text without changing offsets."""

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction
import re
from typing import Any

_DIGITS = r"(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)(?:[.,]\d+)?"
# Unpunctuated Cyrillic «с» can also introduce a noun or a start date.
_SECONDS_FOLLOW = re.compile(
    r"\s*(?:$|[^\w\s]|(?:перед|после|до|при|между|для|"
    r"на|без|или|и|затем)\b)",
    re.I,
)
_HOUR_USAGE = re.compile(
    r"\b(?P<kind>нал[её]т[а-яё]*|наработк[а-яё]*)"
    r"\s*(?:(?:составил[аи]?|составляет|равен|равна)\s+|[:—–]\s*)?$",
    re.I,
)
_AGE_CONTEXT = re.compile(
    r"\b(?:возраст(?:е|а|ом)?|дет(?:и|ей|ям)|реб[её]н(?:ок|к[ау])|"
    r"пассажир(?:ы|ам|ов)?)\s*[:—–]?\s*$",
    re.I,
)
_AGE_END = re.compile(
    r"\s+(?P<open>\(\s*)?(?P<negative>не\s*)?включительно\b" r"(?(open)\s*\))",
    re.I,
)
_SIGN = r"(?:[+−-]\s*|минус\s+|плюс\s+)?"
# Nominal assignments start a statement. Only dependent noun forms may occur
# between the measured attribute and its value, e.g. «толщина стенки трубы».
_NOMINAL_LIMIT = re.compile(
    r"(?:^|[.!?;\n])[ \t]*"
    r"(?P<direction>минимальн|максимальн|предельн|допустим)"
    r"(?:ая|ый|ое|ые)[ \t]+"
    r"(?P<attribute>[а-яё]+)"
    r"(?:[ \t]+[а-яё-]{2,}(?:[аяыи]|ов|ев|ей|ок|ек|ого|его|ой|ых|их)){0,5}"
    r"(?:[ \t]+в[ \t]+(?:год|месяц|неделю|сутки|день))?"
    r"[ \t]*(?:[—–:-]|\bсоставля(?:ет|ют))"
    r"[ \t]*$",
    re.I,
)
_PREFIX_RULES = {
    "period_exact": "qty_periodic",
    "period_each": "qty_periodic",
    "period_upper": "qty_not_less_often",
    "period_lower": "qty_not_more_often",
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
    exact_units: Mapping[str, Unit]
    number_words: Mapping[str, Fraction]
    day_ordinals: Mapping[str, int]
    prefixes: tuple[str, ...]
    attribute_limits: Mapping[str, re.Pattern[str]]
    limit_dimensions: Mapping[str, str]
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
    exact_units: dict[str, Unit] = {}
    aliases: dict[str, str] = {}
    for entry in data["units"]:
        unit = Unit(
            symbol=entry["symbol"],
            dimension=entry["dimension"],
            base_unit=entry["base_unit"],
            scale=Fraction(str(entry.get("scale", 1))),
        )
        for alias in entry["aliases"]:
            spelling = " ".join(alias.split())
            pattern = r"\s+".join(map(re.escape, spelling.split()))
            if entry.get("case_sensitive"):
                exact_units[spelling] = unit
                pattern = f"(?-i:{pattern})"
            else:
                units[_unit_key(spelling)] = unit
            aliases[spelling] = pattern

    unit_pattern = "|".join(
        aliases[alias] for alias in sorted(aliases, key=len, reverse=True)
    )
    number_words = {
        word: Fraction(str(value))
        for word, value in data.get("number_words", {}).items()
    }
    number_pattern = _DIGITS
    if number_words:
        aliases = {
            word: re.escape(word)
            + (r"\.?" if word in {"тыс", "млн", "млрд"} else "")
            for word in sorted(number_words, key=len, reverse=True)
        }
        words = "|".join(aliases.values())
        scales = "|".join(
            pattern
            for key, pattern in aliases.items()
            if number_words[key] >= 1000
        )
        word = rf"(?:{words})(?!\w)"
        number_pattern = rf"{_DIGITS}|{word}(?:\s+{word})*"
        if scales:
            scaled = rf"{_DIGITS}\s+(?:{scales})(?!\w)"
            tail = rf"(?:\s+(?>{_DIGITS}|{word}))*"
            number_pattern = rf"{scaled}{tail}|{number_pattern}"
        number_pattern = rf"(?:{number_pattern})"
    day_ordinals = data.get("day_ordinals", {})
    ordinal_words = "|".join(map(re.escape, day_ordinals))
    day_unit = r"(?:(?:рабоч|календарн)[а-яё]+\s+)?(?:день|дня)\b"
    ordinal_day = rf"(?:{ordinal_words})\s+{day_unit}"
    number_pattern = _SIGN + number_pattern
    if day_ordinals:
        ordinal_number = rf"(?:{ordinal_words})(?=\s+{day_unit})"
        number_pattern = rf"(?:{number_pattern}|{ordinal_number})"
    prefixes = {}
    for name, pattern in data["prefixes"].items():
        pattern = pattern.replace("{ordinal_day}", ordinal_day)
        prefixes[name] = f"(?P<{name}>{pattern})"
    prefix_pattern = "|".join(prefixes.values())
    # Do not silently drop an unknown denominator (e.g. «мм/об»).
    unit_end = r"(?!\w|\s*[/·*]\s*[^\W\d_])"
    first = number_pattern
    # Only periodic prefixes allow an implicit multiplier of one.
    implicit = [
        f"(?({name})(?=\\S)|(?!))"
        for name in ("period_each", "period_upper", "period_lower")
        if name in prefixes
    ]
    if implicit:
        first = "(?:" + "|".join([number_pattern, *implicit]) + ")"
    quantities = re.compile(
        rf"(?<![\w.,‐‑-])(?:(?:{prefix_pattern})\s*)?"
        rf"(?P<first>{first})"
        rf"(?:\s*(?:(?P<first_unit>{unit_pattern}){unit_end}\s*)?"
        rf"(?P<separator>±|[-–—…]|\.\.\.|\bдо\b|\bto\b)\s*"
        rf"(?P<second>{number_pattern}))?\s*"
        rf"(?P<unit>{unit_pattern}){unit_end}",
        flags=re.IGNORECASE,
    )
    return NumericRules(
        quantities=quantities,
        units=units,
        exact_units=exact_units,
        number_words=number_words,
        day_ordinals=day_ordinals,
        prefixes=tuple(prefixes),
        attribute_limits={
            rule: re.compile(pattern, re.IGNORECASE)
            for rule, pattern in data["attribute_limits"].items()
        },
        limit_dimensions={
            name: dimension
            for dimension, names in data.get(
                "named_limit_attributes", {}
            ).items()
            for name in names
        },
        protected=tuple(
            re.compile(pattern, re.IGNORECASE) for pattern in data["protected"]
        ),
    )


def _number(text: str, words: Mapping[str, Fraction]) -> Fraction | None:
    raw = text.strip().casefold()
    sign = -1 if raw.startswith(("−", "-", "минус")) else 1
    unsigned = re.sub(r"^(?:минус|плюс|[+−-])\s*", "", raw)
    if re.fullmatch(_DIGITS, unsigned):
        return sign * Fraction("".join(unsigned.split()).replace(",", "."))

    # Each group has up to three places (hundreds, tens, units).
    # Larger multipliers separate groups: «две тысячи тридцать пять».
    total = group = Fraction(0)
    previous_scale = float("inf")
    next_place = 1000
    tokens = re.findall(rf"{_DIGITS}|[^\W\d_]+", unsigned)
    for token in tokens:
        if token[0].isdigit():
            if next_place != 1000:
                return None
            group = Fraction("".join(token.split()).replace(",", "."))
            next_place = 0
            continue
        value = words[token]
        if value >= 1000:
            if value >= previous_scale:
                return None
            total += (1 if next_place == 1000 else group) * value
            group, next_place, previous_scale = Fraction(0), 1000, value
        else:
            if value >= next_place or (
                len(tokens) > 1 and (value == 0 or value.denominator != 1)
            ):
                return None
            group += value
            if value >= 100:
                next_place = 100
            elif value >= 20:
                next_place = 10
            else:
                next_place = 0
    return sign * (total + group)


def _unit(text: str, rules: NumericRules) -> Unit:
    spelling = " ".join(text.split())
    return rules.exact_units.get(spelling) or rules.units[_unit_key(spelling)]


def _bound_rule(
    text: str, match: re.Match[str], rules: NumericRules, unit: Unit
) -> str:
    prefix = next((name for name in rules.prefixes if match[name]), None)
    if prefix is not None:
        return _PREFIX_RULES[prefix]
    # Emphasis around the value does not end the parameter assignment.
    end = match.start()
    for marker in ("**", "__", "*", "_", "`"):
        if text.endswith(marker, 0, end) and text.startswith(
            marker, match.end()
        ):
            end -= len(marker)
            break
    for rule, pattern in rules.attribute_limits.items():
        if pattern.search(text, max(0, end - 112), end):
            return rule
    named = _NOMINAL_LIMIT.search(text, max(0, end - 150), end)
    if (
        named
        and rules.limit_dimensions.get(named["attribute"].casefold())
        == unit.dimension
    ):
        direction = named["direction"].casefold()
        if (
            direction == "допустим"
            and named["attribute"].casefold() != "износ"
        ):
            return "qty_exact"
        if direction == "предельн" and named["attribute"].casefold() not in {
            "скорость",
            "отклонение",
            "износ",
            "масса",
        }:
            return "qty_exact"
        if direction == "минимальн":
            return "qty_min_allowed"
        return "qty_max_allowed"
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
        "qty_not_more_often",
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
    if match["unit"] == "с" and not _SECONDS_FOLLOW.match(text, match.end()):
        return None
    unit = _unit(match["unit"], rules)
    if unit.base_unit == "occurrence" and not re.search(
        r"\b(?:число|количество|кратность)\b[^.!?;\n]*$",
        text[max(0, match.start() - 125) : match.start()],
        re.I,
    ):
        # «В два раза выше» describes a ratio, not a counted operation.
        return None
    if unit.symbol == "час":
        usage = _HOUR_USAGE.search(
            text, max(0, match.start() - 70), match.start()
        )
        if usage:
            key = (
                "лётный час"
                if usage["kind"].lower().startswith("нал")
                else "час наработки"
            )
            unit = rules.units[key]
    ordinal = rules.day_ordinals.get(match["first"].casefold())
    if not match["first"]:
        if match["second"] is not None:
            return None
        if unit.dimension != "calendar_time" and unit.base_unit not in {
            "flight_day",
            "FH",
            "FC",
            "landing",
            "operating_hour",
        }:
            return None
        first = Fraction(1)
    elif ordinal is not None:
        if not (match["exact"] or match["upper"] or match["lower"]):
            return None
        first = Fraction(ordinal)
    else:
        first = _number(match["first"], rules.number_words)
    if first is None:
        return None
    if match["first_unit"]:
        first_unit = _unit(match["first_unit"], rules)
        if (
            first_unit.dimension != unit.dimension
            or first_unit.base_unit != unit.base_unit
        ):
            return None
        first = first * first_unit.scale / unit.scale

    periodic = any(
        match.groupdict().get(name)
        for name in (
            "period_each",
            "period_upper",
            "period_lower",
            "period_exact",
        )
    )
    rule_id = _bound_rule(text, match, rules, unit)
    if match["second"] is None:
        low, high = _bounds(first, rule_id)
    else:
        if match["second"].casefold() in rules.day_ordinals:
            return None
        second = _number(match["second"], rules.number_words)
        if second is None:
            return None
        if match["separator"] == "±":
            low, high = first - second, first + second
            rule_id = "qty_tolerance"
        else:
            low, high = first, second
            rule_id = "qty_range"
        if low > high:
            return None

    end = match.end()
    high_inclusive = rule_id != "qty_strict_upper_bound"
    if (
        unit.base_unit == "month"
        and rule_id in {"qty_range", "qty_strict_upper_bound"}
        and _AGE_CONTEXT.search(
            text, max(0, match.start() - 48), match.start()
        )
    ):
        endpoint = _AGE_END.match(text, end)
        if endpoint:
            end = endpoint.end()
            high_inclusive = not endpoint["negative"]
            if high_inclusive and rule_id == "qty_strict_upper_bound":
                rule_id = "qty_upper_bound"
            unit = Unit(unit.symbol, "count", "year_of_age", unit.scale / 12)
        elif rule_id == "qty_range":
            # The contract cannot represent an unspecified endpoint.
            return None

    return Quantity(
        start=match.start(),
        end=end,
        rule_id=rule_id,
        dimension=unit.dimension,
        raw=text[match.start() : end],
        kind="exact" if low == high else "range",
        low=_convert(low, Fraction(1)),
        high=_convert(high, Fraction(1)),
        low_inclusive=rule_id != "qty_strict_lower_bound",
        high_inclusive=high_inclusive,
        unit=unit.symbol,
        base_low=_convert(low, unit.scale),
        base_high=_convert(high, unit.scale),
        base_unit=unit.base_unit,
        periodic=periodic,
    )


def _without_parallel_units(text, rules):
    if "(" not in text:
        return text
    # Match the printed resolution of the original and the parenthetical
    # conversion. Keep both values if the printed intervals cannot overlap.
    view = list(text)
    previous = None
    for current in rules.quantities.finditer(text):
        left = previous
        previous = current
        if not left or current["second"]:
            continue
        opening = text[left.end() : current.start()]
        closing = re.match(r"\s*\)", text[current.end() :])
        if not re.fullmatch(r"\s*\(\s*", opening) or not closing:
            continue
        a, b = _unit(left["unit"], rules), _unit(current["unit"], rules)
        if a.base_unit != b.base_unit or a.symbol == b.symbol:
            continue
        readings = []
        for raw, unit in (
            (left["second"] or left["first"], a),
            (current["first"], b),
        ):
            if not re.fullmatch(r"[+−-]?\d{1,18}(?:[.,]\d{1,18})?", raw):
                break
            number = raw.replace(",", ".").replace("−", "-")
            decimals = len(number.partition(".")[2])
            readings.append(
                (
                    Fraction(number) * unit.scale,
                    unit.scale / (2 * 10**decimals),
                )
            )
        if len(readings) != 2:
            continue
        (first, error_a), (second, error_b) = readings
        if (
            bool(first) == bool(second)
            and abs(first - second) <= error_a + error_b
        ):
            start = left.end() + opening.index("(")
            stop = current.end() + closing.end()
            view[start:stop] = " " * (stop - start)
    return "".join(view)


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
    for match in rules.quantities.finditer(
        _without_parallel_units(text, rules)
    ):
        if any(
            start < match.end() and match.start() < end
            for start, end in protected
        ):
            continue
        try:
            quantity = _quantity(text, match, rules)
        except (OverflowError, ValueError):
            # The JSON contract holds finite floats. Skip a corrupt number
            # while continuing to extract the rest of the document.
            continue
        if quantity is not None:
            quantities.append(quantity)
    return quantities
