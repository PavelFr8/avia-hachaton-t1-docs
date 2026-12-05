"""Recognize statements that revoke an entire numbered directive."""

import re

from sbornik.domain.extraction.dates import DATE

_LIMITED = re.compile(
    r"\b(?:в\s+части|частичн\w*|только\s+для|за\s+исключением|кроме|"
    r"если|в\s+случае|при\s+условии|предлагается|планируется|проект\w*|"
    r"с\s+(?!выходом\b|\d{2}\.\d{2}\.\d{4}\b)момента|"
    r"по\s+истечении|после|через\s+\w+\s+(?:дн\w*|месяц\w*))\b",
    re.I,
)
_ON_ISSUE = re.compile(
    r"\b(?:с\s+(?:момента|даты)|со\s+дня)\s+(?:издания|выпуска)\s+"
    r"(?:настоящей|данной|этой)\s+директивы\b",
    re.I,
)
_ENDS = re.compile(
    r"\b(?:директива\s+л[её]тной\s+годности|ДЛГ)\s+"
    r"(?:(?:[а-яa-z-]+\s+){1,3})?(?:№|No)\s*"
    r"(?P<designation>\d{4}(?:[-‑–][\w]+){2,})"
    rf"(?:\s+от\s+(?P<date>{DATE})(?:\s+год[а.]?)?)?\s+"
    r"(?:прекращает\s+(?:сво[её]\s+)?действие|утрачивает\s+силу)\b",
    re.I,
)
_FOLLOW = re.compile(
    r"\b(?P<modal>необходимо|надлежит|следует|долж(?:ен|на|но|ны))\s+"
    r"руководствоваться\s+"
    r"(?:[\w-]+\s+){0,5}?директивой\s+л[её]тной\s+годности\s+"
    r"(?:AD\s*|№\s*)(?P<designation>\d{4}(?:[-‑–][\w]+){2,})\b",
    re.I,
)
_SCHEDULED = re.compile(r"\bс\s+(\d{2}\.\d{2}\.\d{4})\b", re.I)


_ANSAT = re.compile(
    r"(?<!\w)[AА][HН][CС][AА][TТ](?:[-‑–][CС]?[KК])?(?=-|,|\s|$)"
)
_PRINTED_ID = re.compile(r"(?:№|N[eo°])\s*(\d{4}[-‑–][\w., ‑–-]+?)\s*$", re.I)


def canonical_directive_id(value):
    # The Cyrillic model Ансат is also printed with Latin lookalike glyphs.
    table = str.maketrans("AHCTK", "АНСТК")
    return _ANSAT.sub(lambda match: match[0].translate(table), value)


def directive_identity(text, document):
    raw = _PRINTED_ID.search(text)
    identifier = document.get("designation")
    if (
        not raw
        or not re.fullmatch(
            r"директива\s+л[её]тной\s+годности",
            document.get("title") or "",
            re.I,
        )
        or canonical_directive_id(raw[1]) != identifier
    ):
        return []
    return [
        {
            "kind": "metadata",
            "value": {"kind": "text", "raw": raw[1], "text": identifier},
            "extraction_method": "rule:directive_identity",
        }
    ]


def revoked_directive(text, patterns):
    for pattern in (
        patterns["revoke_directive"],
        patterns["directive_revoked"],
        _ENDS,
    ):
        match = pattern.search(text)
        if not match:
            continue
        if _LIMITED.search(_ON_ISSUE.sub("", text)) or re.search(
            r"\bне\s+$", text[: match.start()], re.I
        ):
            return None
        if re.search(r"\bс\s+\d", text, re.I) and not _SCHEDULED.search(text):
            return None
        tail = text[match.end() :].lstrip()
        if re.match(r"^(?:для|при|с)\b", tail, re.I) and not _SCHEDULED.match(
            tail
        ):
            return None
        return match
    return None


def scheduled_date(text):
    date = _SCHEDULED.search(text)
    return date[1] if date else None


def issue_condition(text):
    match = _ON_ISSUE.search(text)
    return match[0] if match else None


def directive_requirement(text):
    match = _FOLLOW.search(text)
    if not match:
        return []
    prefix = text[: match.start()].strip()
    if re.search(r"\bне$", prefix, re.I):
        return []
    condition = prefix if re.match(r"^при\s+", prefix, re.I) else None
    identifier = match["designation"]
    return [
        {
            "kind": "requirement",
            "entity": "директива летной годности",
            "attribute": "применяемая директива",
            "action": "руководствоваться",
            "modality": {
                "force": (
                    "should"
                    if match["modal"].casefold() == "следует"
                    else "must"
                ),
                "raw": match["modal"],
            },
            "value": {"kind": "text", "raw": match[0], "text": identifier},
            "references": [{"designation": identifier, "raw": match[0]}],
            "scope": {"raw": [condition]} if condition else {},
            "extraction_method": "rule:directive_requirement",
        }
    ]
