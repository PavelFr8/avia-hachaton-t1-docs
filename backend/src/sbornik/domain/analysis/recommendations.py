"""Подсказка эксперту, когда правила унификации не выбрали вариант.

Вариант выбирает код по прозрачному правилу:

* одно основание отсчёта — рекомендуем более строгое требование, потому
  что при нём выполняется и второе (чаще осмотр, меньший верхний предел,
  больший нижний предел);
* разные основания (лётные часы и месяцы) — оба условия, что наступит
  раньше.

Рекомендация не меняет вердикт и правило и не становится решением:
решение по-прежнему принимает эксперт.
"""

from sbornik.domain.analysis.proposals import proposal_for
from sbornik.domain.enums import ClaimKind, Subtype, Verdict
from sbornik.domain.models import (
    Claim,
    Constraint,
    Finding,
    Recommendation,
    Resolution,
)

_VERDICTS_FOR_EXPERT = {Verdict.CONFLICT, Verdict.INSUFFICIENT_DATA}


def recommend(
    finding: Finding, file_names: dict[str, str]
) -> Recommendation | None:
    if (
        not finding.resolution.requires_expert
        or finding.verdict not in _VERDICTS_FOR_EXPERT
        or finding.subtype == Subtype.UNRESOLVED_SCOPE
    ):
        return None
    claim_a, claim_b = finding.claim_a, finding.claim_b
    value_a, value_b = claim_a.value, claim_b.value
    if (
        claim_a.kind != ClaimKind.QUANTITY
        or claim_b.kind != ClaimKind.QUANTITY
        or value_a is None
        or value_b is None
        or not value_a.base_unit
        or not value_b.base_unit
    ):
        return None

    if value_a.base_unit != value_b.base_unit:
        if value_a.periodic and value_b.periodic:
            return _earliest_of_both(claim_a, value_a, claim_b, value_b)
        return None

    stricter = _stricter_claim(claim_a, value_a, claim_b, value_b)
    if stricter is None:
        return None
    stricter_value = value_a if stricter is claim_a else value_b
    return _stricter_recommendation(
        stricter, stricter_value, claim_a, claim_b, file_names
    )


def _stricter_claim(
    claim_a: Claim,
    value_a: Constraint,
    claim_b: Claim,
    value_b: Constraint,
) -> Claim | None:
    if value_a.periodic and value_b.periodic:
        # Чем короче интервал, тем чаще работа — это строже.
        interval_a = _periodic_interval(value_a)
        interval_b = _periodic_interval(value_b)
        if interval_a is None or interval_b is None:
            return None
        return _pick(claim_a, interval_a, claim_b, interval_b, smaller=True)
    if value_a.periodic or value_b.periodic:
        return None
    if _upper_bound_only(value_a) and _upper_bound_only(value_b):
        return _pick(
            claim_a, value_a.base_high, claim_b, value_b.base_high, True
        )
    if _lower_bound_only(value_a) and _lower_bound_only(value_b):
        return _pick(
            claim_a, value_a.base_low, claim_b, value_b.base_low, False
        )
    return None


def _periodic_interval(value: Constraint) -> float | None:
    if value.base_high is not None:
        return value.base_high
    return value.base_low


def _upper_bound_only(value: Constraint) -> bool:
    return value.base_high is not None and value.base_low is None


def _lower_bound_only(value: Constraint) -> bool:
    return value.base_low is not None and value.base_high is None


def _pick(
    claim_a: Claim,
    number_a: float | None,
    claim_b: Claim,
    number_b: float | None,
    smaller: bool,
) -> Claim | None:
    if number_a is None or number_b is None or number_a == number_b:
        return None
    a_is_smaller = number_a < number_b
    return claim_a if a_is_smaller == smaller else claim_b


def _stricter_recommendation(
    stricter: Claim,
    stricter_value: Constraint,
    claim_a: Claim,
    claim_b: Claim,
    file_names: dict[str, str],
) -> Recommendation:
    file_name = file_names.get(stricter.doc_id, stricter.doc_id)
    text = (
        f"Рекомендуем более строгое требование «{stricter_value.raw}» "
        f"({file_name}, {stricter.span.clause_label}): при нём "
        "выполняется и второе требование."
    )
    proposal = None
    if claim_a.doc_id != claim_b.doc_id:
        proposal = proposal_for(
            claim_a,
            claim_b,
            Resolution(
                winner_doc_id=stricter.doc_id,
                winner_claim_id=stricter.claim_id,
            ),
        )
    return Recommendation(
        basis="stricter",
        claim_ids=[stricter.claim_id],
        text=text,
        proposal=proposal,
    )


def _earliest_of_both(
    claim_a: Claim,
    value_a: Constraint,
    claim_b: Claim,
    value_b: Constraint,
) -> Recommendation:
    text = (
        "Рекомендуем применять оба условия: "
        f"«{value_a.raw}» или «{value_b.raw}» — что наступит "
        "раньше."
    )
    return Recommendation(
        basis="earliest_of_both",
        claim_ids=[claim_a.claim_id, claim_b.claim_id],
        text=text,
    )
