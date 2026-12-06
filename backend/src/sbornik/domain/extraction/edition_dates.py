"""Dated declarations identifying an edition and its commencement."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date
import re

from sbornik.domain.enums import DocStatus
from sbornik.domain.extraction.dates import DATE, source_date
from sbornik.domain.models import Claim, Document

# A designation must be printed as a code. Never infer it from a filename.
CODE = (
    r"(?-i:[А-ЯЁA-Z]{1,12}(?:[-‑–]\d+[А-ЯЁA-Z0-9]*(?:[-‑–][А-ЯЁA-Z0-9]+)*"
    r"|(?:\.\d+){1,6}))(?![\w‑–-]|\.\w)"
)
_DOC_TYPE = (
    r"(?:стандарт|инструкци|регламент|руководств|норматив|документ)[а-яё]*"
)
_DATE = rf"(?:{DATE}|\d{{4}}-\d{{2}}-\d{{2}})"
_NUMBER = r"\s+(?:№\s*)?"
_DECLARATION = re.compile(
    rf"(?:с\s+(?P<leading>{_DATE})(?:\s+года)?\s+)?"
    rf"(?P<issue>редакция{_NUMBER}(?P<edition>\d+)\s+{_DOC_TYPE}\s+"
    rf"(?P<code>{CODE}))\s+"
    r"(?:введена\s+в\s+действие|вступает\s+в\s+силу|применяется)"
    rf"(?:\s+(?:с\s+)?(?P<trailing>{_DATE})(?:\s+года)?)?"
    rf"(?:\s+(?P<replacement>(?:взамен|и с этого дня заменяет)\s+"
    rf"редакци[ию]{_NUMBER}(?P<old>\d+)))?\.?",
    re.I,
)
_TRANSITION = re.compile(
    rf"(?P<replacement>редакция{_NUMBER}(?P<old>\d+)\s+{_DOC_TYPE}\s+"
    rf"(?P<code>{CODE}))\s+(?:прекращает действие|утрачивает силу)\s+"
    rf"(?:с\s+)?(?P<date>{_DATE})(?:\s+года)?\.\s+"
    r"С этой даты применяется "
    rf"(?P<issue>редакция{_NUMBER}(?P<edition>\d+))\.?",
    re.I,
)
_OPERATIVE = r"\b(?:по|согласно|применя(?:ют|ть|ется)|руководствоваться)\s+"
_POINT = r"пункт[уыеа]?\s+\d+(?:\.\d+)*\s+"
_CODE_THEN_EDITION = (
    rf"(?P<designation>{CODE}),?\s+(?:в\s+)?редакци[ия]{_NUMBER}"
    r"(?P<edition>\d+)\b"
)
_PINNED = [
    re.compile(
        rf"{_OPERATIVE}(?P<raw>{_POINT}(?:{_DOC_TYPE}\s+)?"
        rf"{_CODE_THEN_EDITION})",
        re.I,
    ),
    re.compile(
        rf"{_OPERATIVE}(?:{_DOC_TYPE}\s+)?(?P<raw>{_CODE_THEN_EDITION})",
        re.I,
    ),
    re.compile(
        rf"{_OPERATIVE}(?P<raw>редакции{_NUMBER}(?P<edition>\d+)\s+"
        rf"{_DOC_TYPE}\s+(?P<designation>{CODE}))",
        re.I,
    ),
]
EDITION_NUMBER = re.compile(rf"\bредакци[яию]{_NUMBER}(\d+)\b", re.I)


def pinned_editions(text):
    for pattern in _PINNED:
        yield from pattern.finditer(text)


def _declaration_fields(match, raw):
    when = source_date(raw)
    if not when or match["old"] == match["edition"]:
        return []
    refs = [
        dict(
            designation=match["code"],
            edition=match["edition"],
            raw=match["issue"],
        )
    ]
    if match["old"]:
        refs.append(
            dict(
                designation=match["code"],
                edition=match["old"],
                raw=match["replacement"],
            )
        )
    return [
        dict(
            kind="metadata",
            attribute="дата введения редакции",
            value=dict(kind="date", date_value=when, raw=raw),
            references=refs,
            extraction_method="rule:edition_declaration",
        )
    ]


def edition_transition(text):
    """Keep both sentences when the second explicitly dates the successor."""
    match = _TRANSITION.fullmatch(text)
    return _declaration_fields(match, match["date"]) if match else []


def edition_declaration(text):
    match = _DECLARATION.fullmatch(text)
    if not match or bool(match["leading"]) == bool(match["trailing"]):
        return []
    return _declaration_fields(match, match["leading"] or match["trailing"])


def effective_order_ids(
    documents: Iterable[Document], analysis_date: date
) -> set[str]:
    return {
        doc.doc_id
        for doc in documents
        if doc.title
        and doc.title.strip().casefold().partition(" ")[0] == "приказ"
        and doc.status not in {DocStatus.CANCELLED, DocStatus.SUPERSEDED}
        and doc.version_date
        and doc.version_date <= analysis_date
        and (doc.effective_date is None or doc.effective_date <= analysis_date)
    }


def apply_edition_dates(
    documents: list[Document], claims: list[Claim], analysis_date: date
) -> list[Document]:
    orders = effective_order_ids(documents, analysis_date)
    dates = defaultdict(set)
    for claim in claims:
        if (
            claim.doc_id not in orders
            or claim.extraction_method != "rule:edition_effective"
        ):
            continue
        if claim.value is None or claim.value.date_value is None:
            continue
        for ref in claim.references:
            dates[ref.designation.casefold(), ref.edition].add(
                claim.value.date_value
            )
    result = []
    for doc in documents:
        matches = dates.get(((doc.designation or "").casefold(), doc.edition))
        if doc.effective_date is None and matches and len(matches) == 1:
            doc = doc.model_copy(
                update={"effective_date": next(iter(matches))}
            )
        result.append(doc)
    return result
