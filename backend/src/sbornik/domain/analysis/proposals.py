"""Construct proposed edits from the controlling and disputed quotations."""

from decimal import Decimal, Inexact, localcontext
import re

from sbornik.domain.enums import Force, Polarity, ValueKind
from sbornik.domain.models import Claim, Proposal, Resolution


def _bound_shape(value):
    return (
        value.kind,
        value.base_low is not None,
        value.base_high is not None,
        value.low_inclusive,
        value.high_inclusive,
    )


_NAMED_BOUND = re.compile(
    r"^\s*(?:минимальн|максимальн)(?:ая|ое|ый|ые)\s+", re.IGNORECASE
)


def _bound_frame(claim):
    quote, value = claim.span.quote, claim.value.raw
    if not value or quote.count(value) != 1:
        return None
    return _NAMED_BOUND.sub("", quote.replace(value, "{значение}")).casefold()


def _exact_value_in_target_unit(winner, target):
    if (
        not winner
        or not target
        or not (
            winner.kind == target.kind == ValueKind.EXACT
            and target.unit
            and winner.unit != target.unit
            and winner.base_unit
            and winner.base_unit == target.base_unit
            and not winner.approximate
            and not target.approximate
            and winner.base_low is not None
            and target.base_low
            and target.low
        )
    ):
        return None
    # Keep the spelling used in the destination (e.g. Pa or Па). For a range
    # or an inflected phrase the source wording is the safer replacement.
    number_and_unit = re.fullmatch(
        r"[+−-]?[0-9]+(?:[.,][0-9]+)?(\s*)([^\d\s]+)", target.raw
    )
    if not number_and_unit or number_and_unit[2].casefold() not in {
        target.unit.casefold(),
        target.base_unit.casefold(),
    }:
        return None
    with localcontext() as context:
        context.clear_flags()
        value = (
            Decimal(str(winner.base_low))
            * Decimal(str(target.low))
            / Decimal(str(target.base_low))
        )
        if context.flags[Inexact]:
            return None
        formatted = format(value.normalize(), "f")
    if len(formatted) > 18:
        return None
    if "," in target.raw or re.search(r"[а-яё]", number_and_unit[2], re.I):
        formatted = formatted.replace(".", ",")
    return formatted + number_and_unit[1] + number_and_unit[2]


def proposal_for(
    claim_a: Claim,
    claim_b: Claim,
    resolution: Resolution,
    replacement: str | None = None,
) -> Proposal | None:
    if resolution.requires_expert or resolution.winner_doc_id is None:
        return None
    winner = claim_a if claim_a.doc_id == resolution.winner_doc_id else claim_b
    loser = claim_b if winner is claim_a else claim_a
    winner_raw = winner.value.raw if winner.value else winner.span.quote
    loser_raw = loser.value.raw if loser.value else loser.span.quote
    replacement = replacement or _exact_value_in_target_unit(
        winner.value, loser.value
    )
    nominal = {"rule:qty_max_allowed", "rule:qty_min_allowed"}
    if (
        winner.value
        and loser.value
        and _bound_shape(winner.value) != _bound_shape(loser.value)
        and (
            loser.extraction_method in nominal
            or winner.extraction_method in nominal
            and not replacement
        )
    ):
        # A bare number does not carry the comparator in a nominal limit.
        # Replace the whole sentence only when both frames prove that all of
        # the destination's qualifiers survive.
        winner_raw, loser_raw = winner.span.quote, loser.span.quote
        frame = _bound_frame(winner)
        if not frame or frame != _bound_frame(loser):
            return Proposal(
                text=(
                    f"В {loser.span.clause_label} согласовать формулировку "
                    f"«{loser_raw}» с требованием «{winner_raw}». "
                    "Редактору нужно сохранить условия применения."
                ),
                target_doc_id=loser.doc_id,
                target_clause=loser.span.clause,
                replace_from=loser_raw,
            )
    elif replacement:
        winner_raw = replacement
    elif (
        winner.extraction_method == "rule:qty_max_allowed"
        and winner.value.base_unit == "business_day"
        and loser_raw.casefold().startswith("на ")
    ):
        winner_raw = f"не позднее чем через {winner_raw}"
    if (
        re.search(r"[A-Za-z]{4}", loser_raw)
        and not re.search(r"[А-Яа-яЁё]{2}", loser_raw)
        and re.search(r"[А-Яа-яЁё]{4}", winner_raw)
    ):
        condition = re.search(
            r"\b(?:may|can)\s+be\s+(?:omitted|skipped)\s+(?:if|when)\b",
            loser_raw,
            re.I,
        )
        if (
            condition
            and winner.modality
            and winner.modality.force == Force.MUST
            and winner.modality.polarity == Polarity.POSITIVE
            and loser.modality
            and loser.modality.force == Force.MAY
            and loser.modality.polarity == Polarity.NEGATIVE
            and winner.action
            and winner.action == loser.action
            and not winner.scope.unresolved
            and not loser.scope.unresolved
        ):
            winner_raw = (
                loser_raw[: condition.start()]
                + "must be performed even if"
                + loser_raw[condition.end() :]
            )
        else:
            return Proposal(
                text=(
                    f"Согласовать формулировку в {loser.span.clause_label} "
                    f"с требованием «{winner_raw}», сохранив язык документа."
                ),
                target_doc_id=loser.doc_id,
                target_clause=loser.span.clause,
                replace_from=loser_raw,
            )
    return Proposal(
        text=(
            f"В {loser.span.clause_label} заменить «{loser_raw}» "
            f"на «{winner_raw}»."
        ),
        target_doc_id=loser.doc_id,
        target_clause=loser.span.clause,
        replace_from=loser_raw,
        replace_to=winner_raw,
    )
