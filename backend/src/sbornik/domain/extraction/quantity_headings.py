"""Bind quantities in clipped clauses to their printed subject and role."""

from functools import lru_cache
import re

from sbornik.domain.extraction.context import _morphology, recognize_context
from sbornik.domain.extraction.flight_schedules import merge_schedules
from sbornik.domain.extraction.numeric import find_quantities

_HEADING = re.compile(
    r"^\s*(?P<title>(?:[^.;:\n!?]|(?<=\d)\.(?=\d))+?)[.:]\s+(?P<body>\S.*)$"
)
_TOKENS = re.compile(r"\d+(?:\.\d+)+|\w+(?:[-‐‑]\w+)*")
_PROVISION = {
    "предоставление",
    "обеспечение",
    "выдача",
    "предоставлять",
    "выдавать",
}
_WINDOW = re.compile(
    r"\b(?:не\s+позднее\s*,?\s*(?:чем\s+)?(?:в\s+течение\s+)?"
    r"|в\s+течение\s+)$",
    re.I,
)
_OFFSET = re.compile(r"\b(?:по\s+истечении|после)\s+(?:первых?\s+)?$", re.I)
_AGE = re.compile(
    r"\b(?P<person>[а-яё]+)(?:\s*\([а-яё]+\))?\s+в\s+возрасте\s*$", re.I
)
_DELTA = re.compile(
    r"\b(?P<bound>не\s+более|не\s+менее|менее|более)\s+(?:чем\s+)?на\s*$", re.I
)
_WAIT = re.compile(r"\bпри\s+ожидании\s+(?P<event>[^,.;:!?]+?)\s*$", re.I)
_NEGATED = re.compile(
    r"\b(?:не\s+(?!(?:позднее|более|менее)\b)\w+"
    r"|запрещ\w*|кроме|за\s+исключением)\b",
    re.I,
)


@lru_cache(maxsize=2048)
def _reading(token):
    return _morphology().parse(token.casefold())[0]


def _subject(text):
    tokens = _TOKENS.findall(text)
    readings = [_reading(t) for t in tokens]
    if not any(r.tag.POS == "NOUN" for r in readings) or any(
        r.tag.POS in ("VERB", "INFN", "GRND", "PRED") for r in readings
    ):
        return ()
    terms = [r.normal_form for r in readings]
    if terms and terms[0] in _PROVISION:
        terms.pop(0)
    if not any(
        t not in {"общий", "условие", "требование", "пункт", "примечание"}
        for t in terms
    ):
        return ()
    return tuple(terms)


def _same_object(prefix, subject):
    """A distinct operation in the sentence cannot borrow the heading."""
    return not prefix.strip(" ,–—-:") or _subject(prefix) == subject


def _role(body, q, subject, window_end):
    before = body[: q.start]
    age = _AGE.search(before)
    if age and q.unit == "год":
        person = _reading(age["person"]).inflect({"gent", "sing"})
        if person is None:
            return None
        return (
            f"возраст {person.word}",
            {},
            dict(base_unit="year_of_age", base_low=q.low, base_high=q.high),
        )
    if q.base_unit != "day":
        return None
    wait = _WAIT.search(before)
    if wait and q.kind == "range" and q.low is not None:
        if _same_object(before[: wait.start()], subject):
            event = " ".join(_TOKENS.findall(wait["event"].casefold()))
            return "порог ожидания", {"phase": [f"ожидание {event}"]}, {}
    window = _WINDOW.search(before)
    if (
        window
        and _same_object(before[: window.start()], subject)
        and q.kind == "exact"
    ):
        return (
            "срок предоставления",
            {},
            dict(kind="range", low=None, base_low=None),
        )
    offset = _OFFSET.search(before)
    if (
        offset
        and q.kind == "exact"
        and (
            _same_object(before[: offset.start()], subject)
            or (
                window_end is not None
                and not before[window_end : offset.start()].strip()
            )
        )
    ):
        # Explicit origin of a deadline is distinct from the period allowed.
        return "отсчёт срока предоставления", {}, {}
    delta = _DELTA.search(before)
    if delta and q.kind == "exact":
        upper = delta["bound"].casefold() in {"менее", "не более"}
        event = before[: delta.start()].split(",", 1)[0].strip().casefold()
        scope = {"phase": [event]} if event else {}
        bounds = dict(kind="range", raw=body[delta.start() : q.end])
        if upper:
            bounds.update(
                low=None,
                base_low=None,
                high_inclusive=delta["bound"].startswith("не"),
            )
        else:
            bounds.update(
                high=None,
                base_high=None,
                low_inclusive=delta["bound"].startswith("не"),
            )
        return "порог отклонения", scope, bounds
    return None


def merge_quantity_headings(source, pieces, start, end, parents, lexicons):
    labelled = _HEADING.fullmatch(source[start:end])
    if not labelled:
        return pieces
    body = labelled["body"].rstrip(" .")
    # Other independent clauses introduce other subjects or exceptions.
    if re.search(r"[;!?]|\.(?:\s|$)", body) or _NEGATED.search(body):
        return pieces
    name = labelled["title"].strip()
    subject = _subject(name)
    if not subject:
        return pieces
    body_start = start + labelled.start("body")
    fields, covered = [], []
    inherited_scope = None
    window_end = None
    for q in find_quantities(body, rules=lexicons.numeric):
        role = _role(body, q, subject, window_end)
        if role is None:
            continue
        attribute, scope, overrides = role
        if attribute == "срок предоставления":
            window_end = q.end
        if inherited_scope is None:
            inherited_scope = recognize_context(
                body, parents, lexicon=lexicons.context
            ).scope
        combined = dict(inherited_scope)
        for axis, values in scope.items():
            combined[axis] = list(
                dict.fromkeys([*combined.get(axis, []), *values])
            )
        value = q.constraint_fields() | overrides
        fields.append(
            dict(
                kind="quantity",
                entity=name,
                entity_key=" ".join(subject),
                attribute=attribute,
                attribute_key=attribute,
                dimension=(
                    "count"
                    if value["base_unit"] == "year_of_age"
                    else q.dimension
                ),
                value=value,
                scope=combined,
                extraction_method="rule:titled_quantity",
            )
        )
        covered.append((body_start + q.start, body_start + q.end))
    if not fields:
        return pieces
    return merge_schedules(
        source, pieces, [(start, end, fields)], covered_ranges=covered
    )
