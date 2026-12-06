"""Printed conditions whose alternatives have a known physical meaning."""

from collections import defaultdict
from functools import lru_cache
import re

_SHIFT = re.compile(
    r"\b(?:(?:(?:в|во время|для)\s+)?(?P<period>дневн|ночн)[а-яё]+"
    r"\s+(?:смен[а-яё]*|режим[а-яё]*)|дн[её]м|ночью)\b",
    re.I,
)
_STAGE = re.compile(
    r"\b(?P<side>после|перед|до)\s+"
    r"(?P<event>ремонт|монтаж|демонтаж|испытани|калибровк)[а-яё]*\b"
    r"(?=\s*(?:$|[.,;:]|(?:и|или)\b))",
    re.I,
)
_SURFACE = re.compile(r"\bна\s+(?P<surface>суше|воде)\b", re.I)
_POSITION = re.compile(
    r"\bпри\s+(?:полностью\s+)?(?P<position>открыт|закрыт)[а-яё]+\s+"
    r"(?P<part>створк|клапан|люк|заслонк|двер|крышк|кран)[а-яё]*\b"
    r"(?:\s+(?P<id>№\s*\d+|[а-яёa-z]{1,6}[-‑]\d+[а-яёa-z0-9-]*))?",
    re.I,
)


# A trailing applicability clause after a measured value may use vocabulary
# outside the lexicon. Keep the entire restriction for expert review.
_AFTER_VALUE = re.compile(
    r"[-+−]?\d+(?:[.,]\d+)?\s*(?:°\s*[сcf]|[%‰]|[а-яёa-z]{1,14})"
    r"\.?\s*,?\s*$",
    re.I,
)
_QUALIFIER = re.compile(r"\bпри\s+[^,.;\n]+", re.I)


def trailing_unknown(text, recognized):
    for match in _QUALIFIER.finditer(text):
        if not _AFTER_VALUE.search(text[: match.start()]):
            continue
        if not any(
            match.start() <= m.start() < match.end() for m in recognized
        ):
            yield match


def matches(text):
    for field, pattern in (
        ("mode", _SHIFT),
        ("phase", _STAGE),
        ("environment", _SURFACE),
        ("environment", _POSITION),
    ):
        for match in pattern.finditer(text):
            yield field, match


@lru_cache(maxsize=1024)
def condition_key(value):
    """Compare alternatives only within the same shift, event or part."""
    text = value.casefold()
    if text in {"дневной", "ночной"}:
        return "смена", text
    match = _SHIFT.fullmatch(text)
    if match:
        return "смена", "ночной" if "ноч" in text else "дневной"
    match = _STAGE.fullmatch(text)
    if match:
        return match["event"], "после" if match["side"] == "после" else "до"
    match = _SURFACE.fullmatch(text)
    if match:
        return "среда эксплуатации", match["surface"]
    match = _POSITION.fullmatch(text)
    if match:
        return (match["part"], match["id"]), match["position"]
    return None


def alternatives(values):
    result = defaultdict(set)
    for value in values:
        key = condition_key(value)
        if key:
            dimension, alternative = key
            result[dimension].add(alternative)
    return result


def compare_conditions(left, right):
    """Different limits can be unified only over identical known coverage."""
    for axis in left.keys() & right.keys():
        if left[axis].isdisjoint(right[axis]):
            return "disjoint"
    if left != right:
        return "unknown"
    return "overlap"


def for_scope(scope):
    return alternatives([*scope.mode, *scope.environment, *scope.phase])


_EXCLUDED_MODEL = re.compile(
    r"(?:кроме|за исключением)\s+"
    r"(?P<kind>самол[её]т|вертол[её]т|двигател)[а-яё]*\s+"
    r"(?P<code>[а-яёa-z0-9]+(?:[-‐‑–][а-яёa-z0-9]+)*)",
    re.I,
)


def exception_relation(exception, specific, scope):
    printed = [m for _, m in matches(exception)]
    required = alternatives(m[0] for m in printed)
    if not required:
        model = _EXCLUDED_MODEL.fullmatch(exception.strip())
        if model:
            codes = (
                scope.engine
                if model["kind"].casefold().startswith("двигател")
                else scope.aircraft
            )
            selected = {
                c.casefold().translate(str.maketrans("‐‑–", "---"))
                for c in codes
            }
            excluded = (
                model["code"].casefold().translate(str.maketrans("‐‑–", "---"))
            )
            if selected == {excluded}:
                return "excluded", set()
            if selected and excluded not in selected:
                return "outside", set()
        return "unknown", set()
    if any(
        required[axis].isdisjoint(specific[axis])
        for axis in required.keys() & specific.keys()
    ):
        return "outside", required.keys()
    # Do not silently drop an additional qualifier from an exception.
    remainder = exception
    for m in sorted(printed, key=lambda x: x.start(), reverse=True):
        remainder = remainder[: m.start()] + " " + remainder[m.end() :]
    residual = re.sub(
        r"\b(?:кроме|за\s+исключением|работ[а-яё]*|при|во?|и|"
        r"эксплуатаци[а-яё]*)\b|[\s,-]+",
        "",
        remainder,
        flags=re.I,
    )
    if residual or any(
        axis not in specific or not specific[axis] <= values
        for axis, values in required.items()
    ):
        return "unknown", required.keys()
    return "excluded", required.keys()
