"""Preserve an aircraft serial-number union and the dates attached to it."""

from datetime import datetime
import re

_AIRCRAFT = re.compile(
    r"\b(?:ВС|самол[её]т[а-яё]*|вертол[её]т[а-яё]*|aircraft)\s+"
    r"(?:типа\s+|type\s+)?(?P<model>(?-i:[А-ЯЁA-Z]{2,8}[-‑–][А-ЯЁA-Z\d-]+))"
    r"\s+(?:зав\.|заводск\w*|серийн\w*|serial)\s*(?:номера\w*|numbers?)?"
    r"\s*(?:№{1,2}|No\.?|Nos\.?)?\s*",
    re.I,
)
_ITEM = re.compile(
    r"(?:(?:с|from)\s+)?(?:№\s*)?(?P<low>\d{1,10})\b"
    r"(?:\s*(?:по|through|[–—-])\s*(?:№\s*)?(?P<high>\d{1,10})\b)?",
    re.I,
)
_SEPARATOR = re.compile(r"\s*(?:,\s*(?:и\s+)?|;\s*|(?:и|and)\s+)", re.I)
_DATE = r"(?P<date>\d{2}\.\d{2}\.\d{4})\b"
_START = re.compile(r"\bначиная\s+с\s+" + _DATE, re.I)
_PLANNED = re.compile(
    r"\bпланируем(?:ая\s+дата|ый\s+срок)\s+(?:выпуска|издания)"
    r"(?:\s+(?:СБ|бюллетеня|документа))?\s*[-–—:]?\s*" + _DATE,
    re.I,
)


def serial_scope_records(source, start, end):
    text = source[start:end]
    subjects = list(_AIRCRAFT.finditer(text))
    for subject in subjects:
        pos = subject.end()
        items = []
        while item := _ITEM.match(text, pos):
            items.append(item)
            pos = item.end()
            separator = _SEPARATOR.match(text, pos)
            if not separator:
                break
            pos = separator.end()
        if not items or any(
            item["high"] and int(item["low"]) > int(item["high"])
            for item in items
        ):
            continue
        model = subject["model"].replace("‑", "-").replace("–", "-")
        scope = {
            "aircraft": [model],
            "raw": [text[subject.start() : items[-1].end()]],
        }
        base = {
            "kind": "metadata",
            "entity": model,
            "entity_key": model.casefold(),
            "scope": scope,
            "extraction_method": "rule:aircraft_serial",
        }
        for item in items:
            if item["high"]:
                label = "включительный диапазон заводских номеров"
                value = {
                    "kind": "range",
                    "low": int(item["low"]),
                    "high": int(item["high"]),
                    "raw": item[0],
                }
            else:
                label = "заводской номер"
                value = {
                    "kind": "text",
                    "text": item["low"],
                    "raw": item["low"],
                }
            yield start + subject.start(), start + items[-1].end(), [
                dict(base, attribute=label, attribute_key=label, value=value)
            ]
        if len(subjects) != 1:
            continue
        for pattern, label in [
            (_START, "дата начала применения требования"),
            (_PLANNED, "плановая дата выпуска документа"),
        ]:
            for date_match in pattern.finditer(text):
                try:
                    value = datetime.strptime(
                        date_match["date"], "%d.%m.%Y"
                    ).date()
                except ValueError:
                    continue
                yield start + date_match.start(), start + date_match.end(), [
                    dict(
                        base,
                        attribute=label,
                        attribute_key=label,
                        value={
                            "kind": "date",
                            "date_value": value,
                            "raw": date_match["date"],
                        },
                    )
                ]
