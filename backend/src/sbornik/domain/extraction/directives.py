"""Recognize statements that revoke an entire numbered directive."""

import re

_LIMITED = re.compile(
    r"\b(?:в\s+части|частичн\w*|только\s+для|за\s+исключением|кроме|"
    r"если|при\s+условии|предлагается|планируется|проект\w*|"
    r"с\s+(?!выходом\b|\d{2}\.\d{2}\.\d{4}\b)момента|"
    r"по\s+истечении|после|через\s+\w+\s+(?:дн\w*|месяц\w*))\b",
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
    for name in ("revoke_directive", "directive_revoked"):
        match = patterns[name].search(text)
        if not match:
            continue
        if _LIMITED.search(text) or re.search(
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
