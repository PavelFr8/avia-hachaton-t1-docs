"""Link an operative revocation to the uploaded directive it names."""

from collections import defaultdict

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
    from sbornik.domain.analysis import _Evaluation

    by_code = defaultdict(list)
    for claim in claims:
        if claim.extraction_method == "rule:directive_identity":
            by_code[_identifier(claim.value.text)].append(claim)
    seen = set()
    for claim in claims:
        if claim.extraction_method != "rule:revoke_directive":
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
            key = (claim.doc_id, old.doc_id)
            if key in seen:
                continue
            seen.add(key)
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
