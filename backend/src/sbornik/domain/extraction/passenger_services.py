"""Extract the distinct quantities in a passenger service entitlement."""

import re

from razdel import sentenize

from sbornik.domain.extraction.flight_schedules import merge_schedules
from sbornik.domain.extraction.numeric import find_quantities


def _pattern(value):
    return re.compile(value, re.I)


# An instrumental complement describes what comes with the accommodation.
# An independent meal joined by «и» remains a separate service candidate.
_INCLUDED_MEAL = (
    r"с\s+(?:(?:завтраком|обедом|ужином)\s+и\s+)?"
    r"(?:(?:обеспечением|предоставлением|организацией)\s+)?"
    r"(?:горяч\w*\s+)?питани(?:ем|я)\b"
)
_HOTEL = (
    r"(?:размещени\w*\s+в\s+гостиниц\w*|"
    r"(?:номера?|мест[оа])\s+в\s+гостинице|"
    r"гостиничн\w*\s+номера?|гостиниц[ау])\b"
    rf"(?:\s+{_INCLUDED_MEAL})?"
)
_HOTEL_OBJECT = _pattern(
    r"\b(?:(?:предостав\w*|выдел\w*)\s+"
    r"(?:(?:пассажирам|пассажиру|бесплатно)\s+)*|(?:и|или|либо)\s+)$"
)
_HOTEL_PASSIVE = _pattern(
    r"^\s+(?:(?:будет|бесплатно)\s+)*(?:предоставляется|предоставлена?|"
    r"предоставлено|выделяется)\b"
)

_SERVICE = _pattern(
    r"\b(?P<water>питьев\w*\s+вод\w*)|"
    rf"\b(?P<hotel>{_HOTEL})|\b(?P<included>{_INCLUDED_MEAL})|"
    r"\b(?P<meal>(?:горяч\w*\s+|последующ\w*\s+)?питани(?:е|ем|ю|я)\b)|"
    r"\b(?P<seats>соседни\w*\s+(?:пассажирск\w*\s+)?мест\w*)"
)
_NAMES = {
    "water": "питьевая вода",
    "hotel": "размещение в гостинице",
    "meal": "питание",
    "seats": "соседние пассажирские места",
}
_OFFER = _pattern(r"\b(?:обеспеч\w*|предостав\w*|выда[её]\w*|выдать)\b")
_NEGATION = _pattern(
    r"\bне\s+(?:(?:обязан\w*|долж\w*)\s+)?"
    r"(?:предостав\w*|обеспеч\w*|выда\w*|размещ\w*)"
)
_AGE = _pattern(r"\bреб[её]нк\w*\s+(?:\(детям\)\s+)?в\s+возрасте\s*$")
_ACCOMPANIED = _pattern(
    r"\bсопровождающ\w*(?:\s+\w+|\s*\(\w+\)){0,4}\s+пассажир"
)
_WAIT = _pattern(
    r"\bожидани\w*\s+(?P<boarding>начала\s+посадки)|"
    r"\bожидани\w*\s+(?:(?:отправления|вылета)\s+)?(?:авиа)?рейса|"
    r"\bзадержк\w*\s+(?:вылета|(?:авиа)?рейса)"
)
_DEADLINE = _pattern(r"\bне\s+позднее\s*,?\s*(?:чем\s+)?(?:в\s+течение\s+)?")
_AFTER = _pattern(r"\s+по\s+истечении\s+(?:первых?\s+)?")
_RECURRENCE = _pattern(r"\b(?:далее|последующ\w*\s+питани\w*|повторн\w*)\b")
_PERIOD = _pattern(r"\b(дневное|ночное)\s+время\b")
_EXCEPTION = _pattern(r"\bза\s+исключением\s+[^;]+")
_THRESHOLD = _pattern(r"\b(?:более|не\s+менее)\s+")
_HOUR = (
    r"(?P<h{0}>\d{{1,2}})(?:[:.](?P<m{0}>\d{{2}})|\s+час\w*"
    r"(?:\s+(?P<mm{0}>\d{{1,2}})\s+минут\w*)?)"
)
_CLOCK = _pattern(r"\bс\s+" + _HOUR.format(1) + r"\s+до\s+" + _HOUR.format(2))
_LIST_BREAK = re.compile(r";|\n[ \t]*[•−\uf02d–-][ \t]+")


def _environment(body):
    period = _PERIOD.search(body)
    if not period:
        return []
    result = [" ".join(period[0].lower().split())]
    clock = _CLOCK.search(body)
    if clock:
        times = []
        for i in ("1", "2"):
            h = int(clock[f"h{i}"])
            m = int(clock[f"m{i}"] or clock[f"mm{i}"] or 0)
            if h > 23 or m > 59:
                return result
            times.append(f"{h:02}:{m:02}")
        result.append("–".join(times))
    return result


def _claim(subject, attribute, value, scope, dimension="calendar_time"):
    return {
        "entity": subject,
        "entity_key": subject,
        "attribute": attribute,
        "attribute_key": attribute,
        "kind": "quantity",
        "value": value,
        "scope": scope,
        "dimension": dimension,
        "extraction_method": "rule:passenger_service",
    }


def _age(text, quantities):
    if not _ACCOMPANIED.search(text) or not _OFFER.search(text):
        return
    for q in quantities:
        if q.unit != "год" or not _AGE.search(text[: q.start]):
            continue
        value = q.constraint_fields()
        value.update(base_unit="year_of_age", base_low=q.low, base_high=q.high)
        yield _claim(
            _NAMES["seats"],
            "возраст ребёнка",
            value,
            {"mode": ["с сопровождающим пассажиром"]},
            "count",
        )


def _upper_bound(q):
    value = q.constraint_fields()
    value.update(kind="range", low=None, base_low=None)
    return value


def _windows(text, subject, phase, numeric):
    markers = list(_DEADLINE.finditer(text))
    for i, marker in enumerate(markers):
        stop = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        branch = text[marker.end() : stop]
        quantities = find_quantities(branch, rules=numeric)
        if len(quantities) < 2:
            continue
        window, offset = quantities[:2]
        if (
            branch[: window.start].strip()
            or not _AFTER.fullmatch(branch[window.end : offset.start])
            or not all(
                q.base_unit == "day" and q.kind == "exact"
                for q in (window, offset)
            )
            or not re.match(r"\s+ожидани\w*\b", branch[offset.end :], re.I)
        ):
            continue
        # Subsequently recurring service has a separate time window.
        condition = _RECURRENCE.split(branch[offset.end :], maxsplit=1)[0]
        scope = {"phase": [phase], "environment": _environment(condition)}
        exception = _EXCEPTION.search(condition)
        if exception:
            scope["exception"] = re.split(
                r",\s*(?:предусмотренн\w*|и\s*$)",
                exception[0],
                maxsplit=1,
                flags=re.I,
            )[0].rstrip(" .")
        yield _claim(
            subject,
            "срок предоставления после порога",
            _upper_bound(window),
            scope,
        )
        yield _claim(
            subject,
            "отсчёт срока предоставления",
            offset.constraint_fields(),
            scope,
        )
        total = _upper_bound(window)
        base_high = window.base_high + offset.base_high
        total.update(
            raw=branch[window.start : offset.end],
            base_high=base_high,
            high=base_high / float(numeric.units[window.unit].scale),
        )
        yield _claim(
            subject, "предельное время от начала ожидания", total, scope
        )


def _waiting_thresholds(text, wait, repeat, quantities):
    if not wait:
        return
    previous = None
    for q in quantities:
        if repeat and q.start >= repeat.start():
            break
        if (
            q.base_unit != "day"
            or q.low is None
            or q.high is not None
            or q.start < wait.end()
            or not _THRESHOLD.match(q.raw)
        ):
            continue
        if previous is None:
            # Only words completing the waiting event may precede its bound.
            if not re.fullmatch(
                r"(?:\s+(?:пассажир\w*|в|на|борт|воздушное|судно|"
                r"самол[её]т))*\s*",
                text[wait.end() : q.start],
                re.I,
            ):
                continue
        elif not re.search(
            r"\b(?:и|или)\s*$", text[previous.end : q.start], re.I
        ):
            continue
        yield q
        previous = q


def _timings(text, subject, phase, wait, quantities):
    repeat = (
        _RECURRENCE.search(text)
        if subject in ("питание", "горячее питание")
        else None
    )
    thresholds = list(_waiting_thresholds(text, wait, repeat, quantities))
    for i, q in enumerate(thresholds):
        end = (
            thresholds[i + 1].start
            if i + 1 < len(thresholds)
            else (repeat.start() if repeat else len(text))
        )
        scope = {
            "phase": [phase],
            "environment": _environment(text[q.end : end]),
        }
        yield _claim(subject, "порог ожидания", q.constraint_fields(), scope)
    if not repeat:
        return
    previous = None
    for q in quantities:
        if (
            q.start < repeat.start()
            or q.kind != "exact"
            or q.base_unit != "day"
        ):
            continue
        # A coordinated second interval can omit «каждые».
        continued = previous is not None and re.search(
            r"\bи\s+через\s*$", text[previous.end : q.start], re.I
        )
        if not (q.periodic or continued):
            continue
        suffix = text[q.end :]
        next_branch = re.search(r"[,;]|\bи\s+(?:через|кажд)", suffix, re.I)
        condition = suffix[: next_branch.start()] if next_branch else suffix
        scope = {
            "phase": [phase, "после первой выдачи"],
            "environment": _environment(condition),
        }
        value = q.constraint_fields()
        value["periodic"] = True
        yield _claim(subject, "периодичность", value, scope)
        previous = q


def _service_fields(text, numeric):
    services = [
        m
        for m in _SERVICE.finditer(text)
        if m.lastgroup != "included"
        and (
            m.lastgroup != "hotel"
            or m[0].lower().startswith("размещени")
            or _HOTEL_OBJECT.search(text[: m.start()])
            or _HOTEL_PASSIVE.match(text[m.end() :])
        )
    ]
    if not services or _NEGATION.search(text):
        return []
    service = services[0]
    kind = service.lastgroup
    if any(m.lastgroup != kind for m in services):
        return []
    if re.search(r"\b(?:стоимость|тариф|плата|цена)\b", text, re.I):
        return []
    if kind != "hotel" and not _OFFER.search(text):
        return []
    quantities = find_quantities(text, rules=numeric)
    if kind == "seats":
        return list(_age(text, quantities))
    wait = _WAIT.search(text)
    if not wait and not (
        kind == "meal" and re.search(r"\bзадержк\w*\b", text, re.I)
    ):
        return []
    phase = (
        "ожидание начала посадки"
        if wait and wait["boarding"]
        else "ожидание отправления рейса"
    )
    subject = _NAMES[kind]
    if kind == "meal" and service[0].lower().startswith("горяч"):
        subject = "горячее питание"
    return [
        *_windows(text, subject, phase, numeric),
        *_timings(text, subject, phase, wait, quantities),
    ]


def passenger_service_records(source, start, end, lexicons):
    text = source[start:end]
    if not _SERVICE.search(text):
        return
    left = 0
    bounds = [(m.start(), m.end()) for m in _LIST_BREAK.finditer(text)]
    for right, following in [*bounds, (len(text), len(text))]:
        for sentence in sentenize(text[left:right]):
            fields = _service_fields(sentence.text, lexicons.numeric)
            if fields:
                offset = start + left
                yield offset + sentence.start, offset + sentence.stop, fields
        left = following


def merge_passenger_services(source, pieces, start, end, lexicons):
    records = list(passenger_service_records(source, start, end, lexicons))
    covered = []
    for left, right, fields in records:
        text = source[left:right]
        values = {f["value"]["raw"] for f in fields}
        clocks = [m.span() for m in _CLOCK.finditer(text)]
        for q in find_quantities(text, rules=lexicons.numeric):
            # A quote may contain more than one service or an unrelated limit.
            # Replace only quantities represented by fields or by clock scopes.
            if any(
                q.raw == v or q.raw.endswith(" " + v) for v in values
            ) or any(a <= q.start and q.end <= b for a, b in clocks):
                covered.append((left + q.start, left + q.end))
    return merge_schedules(source, pieces, records, covered_ranges=covered)
