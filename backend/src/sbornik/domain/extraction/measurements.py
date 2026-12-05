"""Absolute spread of a pair of readings versus a documented upper limit."""

from decimal import Decimal
import re

from sbornik.domain.extraction.numeric import find_quantities

LIMIT = "rule:pair_difference_limit"
ACCEPTED = "rule:accepted_pair_difference"
METHODS = frozenset((LIMIT, ACCEPTED))

_CODE = re.compile(
    r"\b[A-ZА-ЯЁ]{1,8}[-‐‑][0-9]+[A-ZА-ЯЁ0-9]*(?:[-‐‑][A-ZА-ЯЁ0-9]+)*\b"
)
_ABSOLUTE_DIFFERENCE = re.compile(
    r"\b(?:разност[ьи]\s+(?:показаний|температур)\s+по\s+модулю"
    r"|модул[ьяю]\s+разности\s+(?:показаний|температур))\b",
    re.I,
)
_PHASE = re.compile(
    r"\b(итогов|завершающ|окончательн|первичн|начальн|предварительн)"
    r"\w*\s+(?:отсч[её]т|измерени|замер)\w*",
    re.I,
)
_ACCEPTANCE = re.compile(
    r"(?:готовность\s+подтверждена|допуск\s+подтвержд[её]н"
    r"|работа\s+разрешена|принято|годен)",
    re.I,
)
_NUMBER = re.compile(r"[+−-]?\d+(?:[.,]\d+)?")
_LOCATION = re.compile(
    r"\bна\s+([а-яё-]+\s+)?(?:плите|стенде|столе|площадке)\b", re.I
)


def _phase(text):
    phases = {
        (
            "final"
            if m[1].casefold() in {"итогов", "завершающ", "окончательн"}
            else "initial"
        )
        for m in _PHASE.finditer(text)
    }
    return next(iter(phases)) if len(phases) == 1 else None


def _fields(text, value, method, dimension, phase):
    codes = set(_CODE.findall(text))
    if len(codes) != 1:
        return None
    code = codes.pop()
    location = _LOCATION.search(text)
    return {
        "kind": "quantity",
        "entity": code,
        "entity_key": code.translate(str.maketrans("‐‑", "--")),
        "attribute": "модуль разности показаний",
        "attribute_key": f"measurement_delta:{dimension}",
        "scope": {
            "phase": [phase] if phase else [],
            "environment": [location[0].casefold()] if location else [],
        },
        "value": value,
        "dimension": dimension,
        "extraction_method": method,
    }


def difference_limit(text, rules):
    if not _ABSOLUTE_DIFFERENCE.search(text):
        return None
    if not re.search(
        r"\b(?:допустим|долж|предел|нормир|огранич)\w*", text, re.I
    ):
        return None
    if re.search(r"\b(?:если|пример\w*|предлага\w*|проект\w*)\b", text, re.I):
        return None
    quantities = find_quantities(text, rules=rules)
    if len(quantities) != 1:
        return None
    limit = quantities[0]
    if limit.low is not None or limit.high is None or limit.high < 0:
        return None
    return _fields(
        text, limit.constraint_fields(), LIMIT, limit.dimension, _phase(text)
    )


def _readings(cells, rules):
    # A spreadsheet often puts the shared unit in its own column.
    if len(cells) >= 3 and all(_NUMBER.fullmatch(s) for s in cells[-3:-1]):
        first, second, unit = cells[-3:]
        text = f"{first} {unit} и {second} {unit}"
    else:
        text = " | ".join(cells)
    pair = find_quantities(text, rules=rules)
    if len(pair) != 2 or any(q.rule_id != "qty_exact" for q in pair):
        return None
    first, second = pair
    if not re.fullmatch(
        r"[\s,;/|]*(?:и|and)?[\s,;/|]*", text[first.end : second.start], re.I
    ):
        return None
    if first.base_unit != second.base_unit:
        return None
    # Subtract decimal values before converting to the contract's float.
    delta = abs(Decimal(str(first.base_low)) - Decimal(str(second.base_low)))
    return first.dimension, {
        "kind": "exact",
        "raw": " | ".join(cells),
        "unit": first.base_unit,
        "base_unit": first.base_unit,
        "low": float(delta),
        "high": float(delta),
        "base_low": float(delta),
        "base_high": float(delta),
    }


def accepted_rows(source, start, end, rules):
    for line in re.finditer(r"[^\n]+", source[start:end]):
        cells = [c.strip() for c in line[0].strip(" |").split("|")]
        if len(cells) < 4 or not _ACCEPTANCE.fullmatch(cells[-1]):
            continue
        result = _readings(cells[2:-1], rules)
        if result is None:
            continue
        left = start + line.start()
        # The nearest preceding prose provides table context. Do not borrow
        # phases from earlier sections or different tables.
        introduction = next(
            (
                s
                for s in reversed(
                    source[max(0, left - 6000) : left].splitlines()
                )
                if s.strip() and "|" not in s
            ),
            "",
        )
        phase = _phase(line[0]) or _phase(introduction)
        dimension, value = result
        fields = _fields(cells[1], value, ACCEPTED, dimension, phase)
        if fields is not None:
            fields["table_position"] = cells[0]
            yield left, start + line.end(), [fields]


def accepted_difference_exceeds(limit, observation):
    if (
        limit.extraction_method != LIMIT
        or observation.extraction_method != ACCEPTED
    ):
        return False
    if any(
        required and required != seen
        for required, seen in (
            (limit.scope.phase, observation.scope.phase),
            (limit.scope.environment, observation.scope.environment),
        )
    ):
        return False
    lv, ov = limit.value, observation.value
    if lv is None or ov is None or lv.base_unit != ov.base_unit:
        return False
    cap, observed = lv.base_high, ov.base_low
    if cap is None or observed is None:
        return False
    return observed > cap or (observed == cap and not lv.high_inclusive)
