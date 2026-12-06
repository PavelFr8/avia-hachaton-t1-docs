"""Check an external clause reference against a dated commencement order."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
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
from sbornik.domain.extraction.edition_dates import (
    EDITION_NUMBER,
    effective_order_ids,
    pinned_editions,
)
from sbornik.domain.models import (
    Claim,
    Document,
    ParsedDocument,
    Proposal,
    Resolution,
    Span,
    TraceStep,
)

if TYPE_CHECKING:
    from sbornik.domain.analysis import _Evaluation

_CLAUSE = re.compile(r"^(?:пункт[уыеа]?|п\.)\s+(\d+(?:\.\d+)*)\b", re.I)
_NONOPERATIVE = re.compile(
    r"\b(?:ранее|прежде|например|исторически|справочно|для\s+сравнения)\b"
    r"|\bне\s+(?:выда|примен|использ|оформ|руководств|ссыл|следу)\w*",
    re.I,
)
_SECTION = re.compile(
    r"(?:раздел|пункт|приложение)\s+([\dА-ЯЁ]+(?:\.[\dА-ЯЁ]+)*)", re.I
)


def nonoperative_reference(text):
    return bool(_NONOPERATIVE.search(text))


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
    edition = EDITION_NUMBER.search(ref.raw)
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


def _target_clause(source, point):
    if source is None:
        return None
    clauses = [c for c in source.clauses if c.clause_id == point]
    if len(clauses) != 1:
        return None
    clause = clauses[0]
    return Span(
        doc_id=source.document.doc_id,
        clause=point,
        clause_label=clause.label,
        start=clause.start,
        end=clause.end,
        line=clause.line,
        quote=source.source_text[clause.start : clause.end],
    )


def _direct_replacement(claim, ref, declared, active, documents, sources):
    from sbornik.domain.analysis import _replacement_evaluation

    # Direct document references require explicit edition numbers on both
    # sides of a dated transition, plus an identified copy of the old edition.
    if len(active) != 1 or len(active[0].references) != 2:
        return None
    current = active[0]
    if current.references[1].edition != ref.edition:
        return None
    old = [c for c in declared if c.references[0].edition == ref.edition]
    if len(old) != 1 or old[0].value.date_value >= current.value.date_value:
        return None
    if claim.doc_id in {old[0].doc_id, current.doc_id}:
        return None
    successor = documents[current.doc_id]
    if successor.status in {DocStatus.SUPERSEDED, DocStatus.CANCELLED}:
        return None
    evaluation = _replacement_evaluation(
        claim,
        ref,
        documents[old[0].doc_id],
        successor,
        prior_declaration=old[0].span,
        effective_date=current.value.date_value,
    )
    point = _CLAUSE.match(ref.raw)
    if point:
        old_span = _target_clause(sources.get(old[0].doc_id), point[1])
        new_span = _target_clause(sources.get(current.doc_id), point[1])
        if (
            old_span
            and new_span
            and old_span.quote.split() == new_span.quote.split()
        ):
            evaluation = replace(
                evaluation,
                supporting_spans=[
                    *evaluation.supporting_spans,
                    old_span,
                    new_span,
                ],
            )
        else:
            reason = (
                "Редакция заменена. Требуется сверить содержание "
                "указанного пункта в обеих редакциях."
            )
            evaluation = replace(
                evaluation,
                proposal=None,
                explanation=evaluation.explanation + " " + reason,
                resolution=Resolution(
                    rule=RuleId.EXPERT,
                    requires_expert=True,
                    reason=reason,
                    missing_data=["содержание пункта в действующей редакции"],
                ),
            )
    return claim, current, evaluation


def dated_reference_evaluations(
    documents: dict[str, Document],
    claims: list[Claim],
    day: date,
    sources: dict[str, ParsedDocument],
) -> tuple[
    list[tuple[Claim, Claim, _Evaluation]], set[tuple[str, str, str | None]]
]:
    """Return supported corrections and references covered by dated orders."""
    editions = defaultdict(list)
    by_clause = defaultdict(list)
    orders = defaultdict(list)
    declarations = defaultdict(list)
    exceptions = defaultdict(list)
    order_families = defaultdict(set)
    order_ids = effective_order_ids(documents.values(), day)
    for doc in documents.values():
        if doc.designation and doc.edition:
            editions[doc.designation.casefold(), doc.edition].append(doc)
    for claim in claims:
        by_clause[claim.doc_id, claim.span.clause].append(claim)
        if claim.extraction_method == "rule:edition_declaration":
            own = claim.references[0]
            doc = documents[claim.doc_id]
            if (
                (doc.designation or "").casefold()
                == own.designation.casefold()
                and doc.edition == own.edition
                and (
                    not doc.effective_date
                    or doc.effective_date == claim.value.date_value
                )
            ):
                declarations[own.designation.casefold()].append(claim)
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
    declared_active = {
        family: _active_orders(items, day)
        for family, items in declarations.items()
    }
    evaluations, covered, reviewed = [], set(), set()
    for claim in claims:
        source = documents.get(claim.doc_id)
        if source is None or source.status in {
            DocStatus.SUPERSEDED,
            DocStatus.CANCELLED,
        }:
            continue
        if source.effective_date and source.effective_date > day:
            continue
        if claim.kind not in {
            ClaimKind.REFERENCE,
            ClaimKind.QUANTITY,
            ClaimKind.REQUIREMENT,
        }:
            continue
        for ref in claim.references:
            family = ref.designation.casefold()
            if family in declarations and any(
                m["raw"] == ref.raw for m in pinned_editions(claim.span.quote)
            ):
                covered.add((claim.claim_id, ref.designation, ref.edition))
                occurrence = (
                    claim.doc_id,
                    claim.span.start,
                    claim.span.end,
                    ref.raw,
                )
                if (
                    occurrence not in reviewed
                    and family not in orders
                    and not nonoperative_reference(claim.span.quote)
                ):
                    reviewed.add(occurrence)
                    result = _direct_replacement(
                        claim,
                        ref,
                        declarations[family],
                        declared_active[family],
                        documents,
                        sources,
                    )
                    if result:
                        evaluations.append(result)
                continue
            if claim.kind != ClaimKind.REFERENCE:
                continue
            clause = _CLAUSE.match(ref.raw)
            if not clause or not EDITION_NUMBER.search(ref.raw):
                continue
            family = ref.designation.casefold()
            if family in orders:
                covered.add((claim.claim_id, ref.designation, ref.edition))
            if nonoperative_reference(claim.span.quote):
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
                and (
                    ed_match := EDITION_NUMBER.search(c.scope.exception or "")
                )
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
