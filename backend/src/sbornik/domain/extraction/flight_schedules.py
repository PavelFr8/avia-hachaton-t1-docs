"""Model-specific deadlines and explicitly conditional inspection schedules."""

from dataclasses import dataclass
from decimal import Decimal
import re

from sbornik.domain.extraction.context import recognize_context
from sbornik.domain.extraction.numeric import find_quantities

BRANCH = "rule:operating_time_schedule"
MODEL = "rule:model_deadline"
_HOURS = r"(?:л\.\s*ч\.?|(?:л[её]тн[а-яё]*\s+)?час(?:а|ов)?|FH\b)"
_SIGN = (
    r"(?P<sign>не\s+(?:более|менее)|(?:менее|более|ровно)|от|до|"
    r"равн[а-яё]*|[<>≤≥=])"
)
GUARD = re.compile(
    r"\bДля\s+(?P<fleet>вертол[её]тов|самол[её]тов|двигателей)\s+"
    r"с\s+(?:нал[её]том|наработкой)\s+"
    + _SIGN
    + r"\s*(?P<hours>\d+(?:[.,]\d+)?)\s*"
    + r"(?:до\s+(?P<upper>\d+(?:[.,]\d+)?)\s*)?"
    + _HOURS
    + r"\s*[—–:-]\s*",
    re.I,
)
_TASK = re.compile(
    r"\b(?:по\s+)?(?P<task>осмотр[уа]?|проверк[ауие])\s+"
    r"(?P<object>[а-яё-]{3,})\s+"
    r"(?P<code>№\s*\d+[а-яё]?|(?-i:[А-ЯЁA-Z]{1,6}-\d+[А-ЯЁA-Z0-9-]*))\b",
    re.I,
)
_MODE = re.compile(
    r"\b(?:в|при)\s+[а-яё-]+\s+(?:режиме|условиях)\b|\b(?:дн[её]м|ночью)\b",
    re.I,
)
_NEW_SECTION = re.compile(r"(?m)^[ \t]*\d+[.)][ \t]+(?![Дд]ля\s)(?=\S)")
_NEXT_ITEM = re.compile(r"(?m)^[ \t]*(?:\d+(?:\.\d+)*[.)]|[а-яё]\))\s+")
_MODEL = re.compile(
    r"(?im)^[ \t]*(?:[-–—•][ \t]*)?(?P<scope>модель\s+"
    r"(?P<code>(?-i:[А-ЯЁA-Z0-9][А-ЯЁA-Z0-9‐‑–-]{1,30})))\s*[-–—]\s*"
    r"(?P<timing>незамедлительно(?:\s*\([^);]{1,160}\))?|"
    r"в\s+течени[еи]\s+(?:ближайших\s+)?\d+(?:[,.]\d+)?\s*" + _HOURS + r")"
)
_AMBIGUOUS = re.compile(r"\d+(?:[.,]\d+)?\s*[+:]\s*\d+(?:[.,]\d+)?")
_END_EVENT = re.compile(
    r"в\s+конце\s+кажд(?:ого|ой)\s+л[её]тн(?:ого|ой)\s+"
    r"(?P<event>дня|смены)\b",
    re.I,
)


def _task(source, pos):
    preceding = source[max(0, pos - 1800) : pos]
    matches = list(_TASK.finditer(preceding))
    if not matches:
        return None
    last = matches[-1]
    between = preceding[last.end() :]
    if ":" not in between or _NEW_SECTION.search(between):
        return None
    action = (
        "осмотр" if last["task"].lower().startswith("осмотр") else "проверка"
    )
    code = re.sub(r"\s+", "", last["code"].upper())
    modes = sorted(
        {m[0].lower() for m in _MODE.finditer(between.split(":", 1)[0])}
    )
    return f"{action} {last['object'].lower()} {code}", modes


def _model_deadlines(text, start, numeric):
    for m in _MODEL.finditer(text):
        timing = m["timing"]
        numbers = find_quantities(timing, rules=numeric)
        if numbers:
            value = numbers[0].constraint_fields()
            value.update(kind="range", low=None, base_low=None, raw=timing)
            dimension = numbers[0].dimension
        else:
            value = {"kind": "text", "raw": timing, "text": timing}
            dimension = "none"
        left = start + m.start("scope")
        yield left, start + m.end(), [
            {
                "kind": "quantity" if numbers else "requirement",
                "dimension": dimension,
                "attribute": "срок выполнения",
                "value": value,
                "scope": {
                    "aircraft": [m["code"].upper().replace("‑", "-")],
                    "raw": [m["scope"]],
                },
                "extraction_method": MODEL,
            }
        ]


def schedule_records(source, start, end, parents, lexicons):
    numeric = lexicons.numeric
    text = source[start:end]
    yield from _model_deadlines(text, start, numeric)
    for match in GUARD.finditer(text):
        left = start + match.start()
        assignment = _task(source, left)
        if not assignment:
            continue
        task, modes = assignment
        next_item = _NEXT_ITEM.search(text, match.end())
        rest = text[
            match.end() : next_item.start() if next_item else len(text)
        ]
        rest = re.split(r"\n\s*\n", rest, maxsplit=1)[0].strip()
        if not rest:
            continue
        right = start + match.end() + len(rest)
        numbers = find_quantities(rest, rules=numeric)
        ambiguous = _AMBIGUOUS.search(rest)
        event = _END_EVENT.match(rest)
        if event:
            unit = (
                "flight_day"
                if event["event"].lower() == "дня"
                else "flight_shift"
            )
            value = {
                "kind": "exact",
                "raw": event[0],
                "unit": unit,
                "base_unit": unit,
                "low": 1,
                "high": 1,
                "base_low": 1,
                "base_high": 1,
                "periodic": True,
            }
            dimension = "count"
        elif not ambiguous and len(numbers) == 1:
            value, dimension = (
                numbers[0].constraint_fields(),
                numbers[0].dimension,
            )
        else:
            value, dimension = {
                "kind": "text",
                "text": rest,
                "raw": rest,
            }, "none"
        scope = recognize_context("", parents, lexicon=lexicons.context).scope
        scope["raw"].append(match[0].rstrip(" \t\n—–:-"))
        if modes:
            scope["mode"] = modes
        # Thresholds are retained for the dedicated comparison. Ordinary
        # pair matching must not assume equivalence to unrelated operations.
        scope.setdefault("unresolved", []).append(scope["raw"][-1])
        yield left, right, [
            {
                "kind": "quantity" if dimension != "none" else "requirement",
                "entity": task,
                "attribute": "периодичность",
                "dimension": dimension,
                "value": value,
                "scope": scope,
                "warnings": (
                    ["ambiguous_numeric_separator"] if ambiguous else []
                ),
                "extraction_method": BRANCH,
            }
        ]


def merge_schedules(source, pieces, records, *, covered_ranges=None):
    records = list(records)
    if not records:
        return pieces
    if covered_ranges is None:
        covered_ranges = [(a, b) for a, b, _ in records]
    result = []
    for left, right, fields in pieces:
        covered = [(a, b) for a, b in covered_ranges if a < right and left < b]
        if covered:
            # Replace only the timing value. A block can contain a separate
            # reference or another operation before a model-specific list.
            keep = []
            for field in fields:
                if field["kind"] not in {"quantity", "requirement"}:
                    keep.append(field)
                    continue
                value = field.get("value", {}).get("raw")
                if value:
                    positions = [
                        (left + m.start(), left + m.end())
                        for m in re.finditer(
                            re.escape(value), source[left:right]
                        )
                    ]
                else:
                    positions = [(left, right)]
                if not positions or any(
                    not any(a <= x and y <= b for a, b in covered)
                    for x, y in positions
                ):
                    keep.append(field)
            fields = keep
        result.append((left, right, fields))
    return result + records


@dataclass(frozen=True)
class OperatingGuard:
    fleet: str
    threshold: Decimal
    sign: str
    end: Decimal | None

    def covers(self, value: Decimal) -> bool:
        if self.end is not None:
            return self.threshold <= value <= self.end
        if self.sign in {"менее", "<"}:
            return value < self.threshold
        if self.sign in {"более", ">"}:
            return value > self.threshold
        if self.sign in {"не более", "≤", "до"}:
            return value <= self.threshold
        if self.sign in {"не менее", "≥", "от"}:
            return value >= self.threshold
        return value == self.threshold


def branch_guard(claim):
    m = GUARD.match(claim.span.quote)
    if not m:
        return None
    return OperatingGuard(
        m["fleet"].casefold(),
        Decimal(m["hours"].replace(",", ".")),
        " ".join(m["sign"].lower().split()),
        Decimal(m["upper"].replace(",", ".")) if m["upper"] else None,
    )
