"""Bind an explicit commencement order to the edition named in its text."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date

from sbornik.domain.enums import DocStatus
from sbornik.domain.models import Claim, Document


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
