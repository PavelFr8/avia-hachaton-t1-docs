"""Recognize printed document headers without relying on the upload name."""

from datetime import date
import re

from sbornik.domain.extraction.directives import canonical_directive_id

MONTHS = (
    "января февраля марта апреля мая июня июля августа сентября октября "
    "ноября декабря"
).split()
MONTH = "(?:" + "|".join(MONTHS) + ")"
DATE = rf"(?:\d{{1,2}}\.\d{{1,2}}\.\d{{4}}|\d{{1,2}}\s+{MONTH}\s+\d{{4}})"
DIRECTIVE = re.compile(r"директива\s+л[её]тной\s+годности", re.I)
DIRECTIVE_NUMBER = re.compile(
    rf"(?P<version_date>{DATE})(?:\s+г(?:ода|\.)?)?\s*(?:№|N[eo°])\s*"
    r"(?P<designation>\d{4}\s*[-‑–]\s*[\w.]+(?:\s*[-‑–,]\s*[\w.]+)+)",
    re.I,
)
PROVENANCE = re.compile(
    r"(?:^|[|:])[ \t]*created_for_testing[ \t]*:[ \t]*(true|false)"
    r"[ \t]*(?=[|.]|$)",
    re.I,
)
ORDER = re.compile(
    rf"(?P<title>приказ)\s+№\s*(?P<designation>[\w/-]+)\s+от\s+"
    rf"(?P<version_date>{DATE})(?:\s+г(?:ода|\.)?)?",
    re.I,
)
OFFICIAL_TITLE = re.compile(
    r"(?P<title>Распоряжение[^.\n]{0,80}?)\s+"
    rf"(?P<designation>[А-ЯЁA-Z]{{1,8}}[-‑–]\d+[А-ЯЁA-Z0-9-]*)\s+от\s+"
    rf"(?P<version_date>{DATE})(?:\s+г(?:ода|\.)?)?$",
    re.I,
)
TITLE_CODE = re.compile(
    r"(?:^|\.\s+)шифр\s+([А-ЯЁA-Z]{1,8}[-‑–]\d+[А-ЯЁA-Z\d-]*)\b", re.I
)
CODE_TITLE = re.compile(
    r"(?P<designation>[А-ЯЁA-Z]{1,8}[-‑–]\d+(?:[-‑–/][\w]+)*)"
    r"(?:\.\s+|\s+«)(?P<title>[А-ЯЁA-Z][^«»\n]+)»?$"
)
EDITION = re.compile(r"(?:^|[.,/]\s*)редакция\s+(\d+|[A-Z])\b", re.I)
SOURCE_DATE = re.compile(
    rf"\b(?:дата\s+(?:выпуска|редакции)|выпуск(?:\s+от)?|"
    rf"выпущен[ао]?\s+для\s+тиражирования)\s+({DATE})",
    re.I,
)
EFFECTIVE = re.compile(
    rf"\b(?:дата\s+введения|введ[её]н[ао]?(?:\s+в\s+действие)?|"
    rf"действует)\s+(?:с\s+)?({DATE})",
    re.I,
)
DAY_HEADER = re.compile(rf"^{MONTH}\s+\d{{4}}\b", re.I)


def printed_fields(row, metadata):
    text = row.strip()
    if DIRECTIVE.fullmatch(text):
        return {"title": text, "doc_type": "норматив"}
    if DIRECTIVE.fullmatch(metadata.get("title", "")):
        issued = DIRECTIVE_NUMBER.fullmatch(text)
        if issued:
            fields = issued.groupdict()
            fields["designation"] = canonical_directive_id(
                fields["designation"]
            )
            return fields
    if re.match(r"^(?:применимость|applicability)\s*[-—–]\s*\S", text, re.I):
        return {"applicability": text}
    if (
        len(text) <= 150
        and text.isupper()
        and re.match(r"^(ПАСПОРТ|МАРШРУТ)\s", text)
    ):
        return {"title": text}
    order = ORDER.fullmatch(text) or OFFICIAL_TITLE.fullmatch(text)
    if order:
        return order.groupdict()
    header = CODE_TITLE.fullmatch(text)
    fields = header.groupdict() if header else {}
    if header and SOURCE_DATE.match(fields["title"]):
        fields.pop("title")
    code = TITLE_CODE.search(text)
    if code:
        fields["designation"] = code[1]
    for key, pattern in (
        ("edition", EDITION),
        ("version_date", SOURCE_DATE),
        ("effective_date", EFFECTIVE),
    ):
        match = pattern.search(text)
        if match:
            fields[key] = match[1]
    return fields


def written_date(text):
    match = re.fullmatch(rf"(\d{{1,2}})\s+({MONTH})\s+(\d{{4}})", text, re.I)
    if not match:
        return None
    try:
        return date(
            int(match[3]), MONTHS.index(match[2].lower()) + 1, int(match[1])
        )
    except ValueError:
        return None
