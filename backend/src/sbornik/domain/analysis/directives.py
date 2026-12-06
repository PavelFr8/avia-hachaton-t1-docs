"""Link an operative revocation to the uploaded directive it names."""

from collections import defaultdict
from dataclasses import replace
import re

from sbornik.domain.enums import (
    ContradictionType,
    RuleId,
    Subtype,
    TraceOutcome,
    Verdict,
)
from sbornik.domain.extraction.directives import issue_trigger
from sbornik.domain.models import Resolution, TraceStep


def _identifier(value):
    return (
        value.upper()
        .translate(str.maketrans("‑–АВЕКМНОРСТХ", "--ABEKMHOPCTX"))
        .strip()
    )


def directive_evaluations(documents, claims, day):
    from sbornik.domain.analysis import _compatible_evaluation, _Evaluation

    by_code = defaultdict(list)
    for claim in claims:
        if claim.extraction_method == "rule:directive_identity":
            by_code[_identifier(claim.value.text)].append(claim)
    seen = set()
    for claim in claims:
        stop_work = claim.extraction_method == "rule:stop_directive_work"
        if (
            not stop_work
            and claim.extraction_method != "rule:revoke_directive"
        ):
            continue
        issuer = documents[claim.doc_id]
        issued = issuer.effective_date or issuer.version_date
        if not issued or not issuer.operative_on(day):
            continue
        if not issuer.title or "директива" not in issuer.title.lower():
            continue
        trigger = issue_trigger(claim.span.quote)
        if trigger and _identifier(trigger) != _identifier(
            issuer.designation or ""
        ):
            continue
        effective = max(issued, claim.value.date_value or issued)
        if effective > day:
            continue
        for ref in claim.references:
            identities = by_code[_identifier(ref.designation)]
            matches = [
                old
                for old in identities
                if old.doc_id != claim.doc_id
                and documents[old.doc_id].version_date
                and documents[old.doc_id].version_date <= issued
                and (
                    not ref.date
                    or ref.date == documents[old.doc_id].version_date
                )
            ]
            if len(matches) != 1:
                continue
            old = matches[0]
            key = (claim.claim_id if stop_work else claim.doc_id, old.doc_id)
            if key in seen:
                continue
            seen.add(key)
            if stop_work:
                reason = (
                    f"Директива {issuer.designation} предписывает с "
                    f"{effective:%d.%m.%Y} прекратить указанные в пункте "
                    f"работы по ДЛГ № {ref.designation}."
                )
                result = _compatible_evaluation(
                    old,
                    claim,
                    ContradictionType.REFERENCE,
                    Subtype.SPECIAL_SCOPE,
                    reason,
                    reason,
                )
                yield old, claim, replace(
                    result,
                    resolution=Resolution(
                        rule=RuleId.SPECIAL_SCOPE, reason=reason
                    ),
                )
                continue
            reason = (
                f"Директива {issuer.designation} прямо отменяет "
                f"ДЛГ № {ref.designation}. Дата начала действия "
                f"{effective:%d.%m.%Y}, дата анализа {day:%d.%m.%Y}."
            )
            yield old, claim, _Evaluation(
                verdict=Verdict.VERSION,
                subtype=Subtype.EDITION_CHANGE,
                finding_type=ContradictionType.REFERENCE,
                severity=None,
                decisive_condition=reason,
                explanation=reason,
                proposal=None,
                resolution=Resolution(
                    rule=RuleId.EXPLICIT_SUPERSEDE,
                    winner_doc_id=issuer.doc_id,
                    winner_claim_id=claim.claim_id,
                    reason=reason,
                ),
                supporting_spans=(
                    [issuer.header_span] if issuer.header_span else []
                ),
                stale_edition_of=old.doc_id,
                rule_trace=[
                    TraceStep(
                        code="edition",
                        title="Прямая отмена",
                        detail=reason,
                        outcome=TraceOutcome.PASS,
                    )
                ],
            )


# A stop of work can affect operative instructions for a maintenance task.
# Nominal specifications and record-keeping remain independently comparable.
_MAINTENANCE_TASK = re.compile(
    r"\b(?:проверк[ауие]|осмотр(?:а|ы)?|испытани[яей]|тестировани[ея]|"
    r"техобслуживани[ея]|ремонт(?:а|ы)?|работ[уы])\b",
    re.I,
)
_MAINTENANCE_VERB = re.compile(
    r"\b(?:провести|провод\w*|выполн\w*|производ\w*|" r"осуществ\w*)\b",
    re.I,
)


def _work_stop_evidence(work, other, stops):
    from sbornik.domain.analysis import _scope_relation

    if not stops or not (
        _MAINTENANCE_TASK.search(work.span.quote)
        and _MAINTENANCE_VERB.search(work.span.quote)
    ):
        return []
    return [
        stop.span
        for stop in stops
        if all(
            _scope_relation(item, stop)[0] != "disjoint"
            for item in (work, other)
        )
    ]


def review_stopped_work(evaluations, directive_links):
    from sbornik.domain.analysis import _insufficient_evaluation

    stops = defaultdict(list)
    for old, order, _ in directive_links:
        if order.extraction_method == "rule:stop_directive_work":
            stops[old.doc_id].append(order)
    if not stops:
        return evaluations
    reviewed = []
    for left, right, result in evaluations:
        if result.verdict == Verdict.CONFLICT:
            evidence = _work_stop_evidence(left, right, stops.get(left.doc_id))
            evidence += _work_stop_evidence(
                right, left, stops.get(right.doc_id)
            )
            if evidence:
                reason = (
                    "В тексте есть предписание прекратить работы. Уточните, "
                    "подпадает ли сравниваемая операция под этот пункт."
                )
                result = replace(
                    _insufficient_evaluation(
                        left,
                        right,
                        Subtype.UNRESOLVED_SCOPE,
                        reason,
                        ["Применимость предписания к работам"],
                    ),
                    finding_type=result.finding_type,
                    supporting_spans=[*result.supporting_spans, *evidence],
                )
        reviewed.append((left, right, result))
    return reviewed
