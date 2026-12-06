"""Recognize printed document headers without relying on the upload name."""

import re

from sbornik.domain.extraction.context import _morphology
from sbornik.domain.extraction.dates import DATE, MONTH
from sbornik.domain.extraction.directives import canonical_directive_id
from sbornik.domain.extraction.edition_dates import CODE
from sbornik.domain.extraction.printed_edition import confirmed_edition

# OCR of scanned FAVT directives may read «ГОДНОСТИ» as «ГОДИОСТИ».
DIRECTIVE = re.compile(r"директива\s+л[её]тной\s+год[ни]ости", re.I)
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
TYPED_CODE_TITLE = re.compile(
    r"^(?i:(?:внутренний\s+)?(?:стандарт|инструкция|регламент|"
    r"руководство|норматив))"
    rf"\s+(?P<code>{CODE})"
    r"\.\s+[А-ЯЁA-Z«]"
)
EDITION = re.compile(r"(?:^|[.,/]\s*)редакция\s+(?:№\s*)?(\d+|[A-Z])\b", re.I)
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
EFFECTIVE_UNTIL = re.compile(
    rf"\bдействует\s+(?:с\s+{DATE}\s+)?по\s+({DATE})", re.I
)
DAY_HEADER = re.compile(rf"^{MONTH}\s+\d{{4}}\b", re.I)


def cover_identity(row, source, end, patterns):
    """Recognize the document's own heading before the first provision."""
    title = row.strip()
    coded = patterns["coded_cover"].fullmatch(title)
    if coded:
        return coded.groupdict()
    named = patterns["named_cover"].fullmatch(title)
    if named and patterns["designation_follows"].match(source, end):
        # A following identifier confirms a heading; a sentence about
        # applying some other standard can also start with «Стандарт».
        if not any(
            _morphology().parse(word)[0].tag.POS in {"VERB", "PRTS"}
            for word in title.split()
        ):
            return {"title": title, "doc_type": named["doc_type"]}
    return {}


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
    titled = TYPED_CODE_TITLE.match(text)
    if titled and not metadata.get("designation"):
        fields.setdefault("designation", titled["code"])
    code = TITLE_CODE.search(text)
    if code:
        fields["designation"] = code[1]
    for key, pattern in (
        ("edition", EDITION),
        ("version_date", SOURCE_DATE),
        ("effective_date", EFFECTIVE),
        ("effective_until", EFFECTIVE_UNTIL),
    ):
        match = pattern.search(text)
        if match:
            fields[key] = match[1]
    return fields


def running_edition(pages):
    """Read an issue only when the cover and repeated footers identify it."""
    evidence = confirmed_edition(pages)
    return evidence.metadata() if evidence else {}
