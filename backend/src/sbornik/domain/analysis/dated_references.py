"""Check an external clause reference against a dated commencement order."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
import re
from typing import TYPE_CHECKING

from sbornik.domain.enums import (
    ClaimKind,
    ContradictionType,
    DocStatus,
    RuleId,
    Severity,
    Subtype,
    TraceOutcome,
    Verdict,
)
from sbornik.domain.extraction.edition_dates import effective_order_ids
from sbornik.domain.models import (
    Claim,
    Document,
    Proposal,
    Resolution,
    TraceStep,
)

if TYPE_CHECKING:
    from sbornik.domain.analysis import _Evaluation

_CLAUSE = re.compile(r"^(?:пункт[уыеа]?|п\.)\s+(\d+(?:\.\d+)*)\b", re.I)
_EDITION = re.compile(r"\bредакци[яию]\s+(\d+)\b", re.I)
_NONOPERATIVE = re.compile(
    r"\b(?:ранее|прежде|например|исторически|справочно|для\s+сравнения)\b"
    r"|\bне\s+(?:выда|примен|использ|оформ|руководств|ссыл|следу)\w*",
    re.I,
)
_SECTION = re.compile(
    r"(?:раздел|пункт|приложение)\s+([\dА-ЯЁ]+(?:\.[\dА-ЯЁ]+)*)", re.I
)


def _active_orders(family_orders, day):
    dates = defaultdict(set)
    for c in family_orders:
        dates[c.references[0].edition].add(c.value.date_value)
    if any(len(values) != 1 for values in dates.values()):
        return []
    started = [c for c in family_orders if c.value.date_value <= day]
    if not started:
        return []
    latest = max(c.value.date_value for c in started)
    selected = [c for c in started if c.value.date_value == latest]
    if len({c.references[0].edition for c in selected}) != 1:
        return []
    return selected


def _retains(scope, section):
    # If the list cannot be interpreted, an automatic replacement is unsafe.
    provisions = re.split(r"\s+редакции\s+", scope, flags=re.I)[0].strip()
    for item in re.split(r"\s*,\s*|\s+и\s+", provisions):
        match = _SECTION.fullmatch(item)
        if not match:
            return True
        key = match[1].casefold()
        if section == key or section.startswith(key + "."):
            return True
    return False


def _same_requirement(old_items, new_items):
    pairs = [
        (old, new)
        for old in old_items
        for new in new_items
        if old.kind == new.kind
        and old.entity_key
        and old.entity_key == new.entity_key
        and old.attribute_key
        and old.attribute_key == new.attribute_key
        and old.value
        and new.value
        and old.value.raw
        and new.value.raw
    ]
    return pairs[0] if len(pairs) == 1 else None


def _evaluation(claim, ref, old, current, order, exceptions):
    from sbornik.domain.analysis import _Evaluation

    ed = order.references[0].edition
    date = order.value.date_value.strftime("%d.%m.%Y")
    edition = _EDITION.search(ref.raw)
    new_ref = ref.raw[: edition.start(1)] + ed + ref.raw[edition.end(1) :]
    reason = (
        f"Приказ вводит {ref.designation} редакции {ed} с {date}. "
        f"Для пункта {current.span.clause} действует эта редакция."
    )
    if exceptions:
        retained = ", ".join(c.scope.exception for c in exceptions)
        reason += f" Исключение приказа охватывает {retained}."
    detail = (
        f"В редакции {ref.edition} указано «{old.value.raw}», "
        f"в редакции {ed} — «{current.value.raw}»."
    )
    proposal = Proposal(
        target_doc_id=claim.doc_id,
        target_clause=claim.span.clause,
        replace_from=ref.raw,
        replace_to=new_ref,
        text=(
            f"В {claim.span.clause_label} заменить «{ref.raw}» на "
            f"«{new_ref}». Применять «{current.value.raw}»."
        ),
    )
    return _Evaluation(
        verdict=Verdict.VERSION,
        subtype=Subtype.OUTDATED_REFERENCE,
        finding_type=ContradictionType.REFERENCE,
        severity=Severity.MEDIUM,
        decisive_condition=reason,
        supporting_spans=[old.span, order.span, *(c.span for c in exceptions)],
        stale_edition_of=old.doc_id,
        rule_trace=[
            TraceStep(
                code="edition",
                title="Дата введения",
                detail=reason,
                outcome=TraceOutcome.PASS,
            ),
            TraceStep(
                code="compare",
                title="Пункт в двух редакциях",
                detail=detail,
                outcome=TraceOutcome.FAIL,
            ),
        ],
        resolution=Resolution(
            rule=RuleId.ACTIVE_EDITION,
            winner_doc_id=current.doc_id,
            winner_claim_id=current.claim_id,
            reason=reason,
        ),
        proposal=proposal,
        explanation=f"Ссылка ведёт к устаревшей редакции. {detail}",
    )


def dated_reference_evaluations(
    documents: dict[str, Document], claims: list[Claim], day: date
) -> tuple[
    list[tuple[Claim, Claim, _Evaluation]], set[tuple[str, str, str | None]]
]:
    """Return supported corrections and references covered by dated orders."""
    editions = defaultdict(list)
    by_clause = defaultdict(list)
    orders = defaultdict(list)
    exceptions = defaultdict(list)
    order_families = defaultdict(set)
    order_ids = effective_order_ids(documents.values(), day)
    for doc in documents.values():
        if doc.designation and doc.edition:
            editions[doc.designation.casefold(), doc.edition].append(doc)
    for claim in claims:
        by_clause[claim.doc_id, claim.span.clause].append(claim)
        if claim.doc_id not in order_ids or not claim.value:
            continue
        if not claim.value.date_value:
            continue
        if claim.extraction_method == "rule:edition_exception":
            exceptions[claim.doc_id].append(claim)
        if claim.extraction_method == "rule:edition_effective":
            for ref in claim.references:
                family = ref.designation.casefold()
                orders[family].append(claim)
                order_families[claim.doc_id].add(family)

    active = {
        family: _active_orders(items, day) for family, items in orders.items()
    }
    evaluations, covered = [], set()
    for claim in claims:
        source = documents.get(claim.doc_id)
        if source is None or source.status in {
            DocStatus.SUPERSEDED,
            DocStatus.CANCELLED,
        }:
            continue
        if source.effective_date and source.effective_date > day:
            continue
        if claim.kind != ClaimKind.REFERENCE:
            continue
        for ref in claim.references:
            clause = _CLAUSE.match(ref.raw)
            if not clause or not _EDITION.search(ref.raw):
                continue
            family = ref.designation.casefold()
            if family in orders:
                covered.add((claim.claim_id, ref.designation, ref.edition))
            if _NONOPERATIVE.search(claim.span.quote):
                continue
            selected = active.get(family, [])
            if not selected:
                continue
            ed = selected[0].references[0].edition
            old_docs, new_docs = (
                editions[family, ref.edition],
                editions[family, ed],
            )
            if ref.edition == ed or len(old_docs) != 1 or len(new_docs) != 1:
                continue
            old, new = old_docs[0], new_docs[0]
            if (
                not old.effective_date
                or old.effective_date >= selected[0].value.date_value
            ):
                continue
            if new.status in {DocStatus.SUPERSEDED, DocStatus.CANCELLED}:
                continue
            if (
                new.effective_date
                and new.effective_date != selected[0].value.date_value
            ):
                continue
            preserves = [
                c
                for order_id, rules in exceptions.items()
                if family in order_families[order_id]
                for c in rules
                if c.value.date_value >= day
                and (ed_match := _EDITION.search(c.scope.exception or ""))
                and ed_match[1] == ref.edition
            ]
            if any(_retains(c.scope.exception, clause[1]) for c in preserves):
                continue
            match = _same_requirement(
                by_clause[old.doc_id, clause[1]],
                by_clause[new.doc_id, clause[1]],
            )
            if match:
                previous, current = match
                finding = _evaluation(
                    claim, ref, previous, current, selected[0], preserves
                )
                evaluations.append((claim, current, finding))
    return evaluations, covered
