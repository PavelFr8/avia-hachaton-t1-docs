"""Детерминированное сравнение утверждений и безопасные объяснения LLM."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
import math
import re
from typing import Iterable

from pydantic import BaseModel

from sbornik.domain.enums import (
    ClaimKind,
    ContradictionType,
    Dimension,
    DocStatus,
    Force,
    LlmTask,
    Polarity,
    RuleId,
    Severity,
    Subtype,
    TraceOutcome,
    ValueKind,
    Verdict,
)
from sbornik.domain.models import (
    AnalysisSettings,
    Claim,
    Constraint,
    Document,
    Finding,
    Proposal,
    Resolution,
    Span,
    TraceStep,
)
from sbornik.domain.ports import LLMGateway


class ExplanationOutput(BaseModel):
    """Минимальная схема ответа LLM для вспомогательного текста."""

    explanation: str
    proposal_text: str | None = None


@dataclass(frozen=True)
class _Evaluation:
    verdict: Verdict
    subtype: Subtype
    finding_type: ContradictionType
    severity: Severity | None
    decisive_condition: str
    rule_trace: list[TraceStep]
    resolution: Resolution
    proposal: Proposal | None
    explanation: str
    supporting_spans: list[Span]
    stale_edition_of: str | None = None
    check_confidence: float = 1.0


_UNIT_FACTORS = {
    "mm": ("length", 1.0),
    "millimeter": ("length", 1.0),
    "миллиметр": ("length", 1.0),
    "cm": ("length", 10.0),
    "centimeter": ("length", 10.0),
    "сантиметр": ("length", 10.0),
    "m": ("length", 1000.0),
    "meter": ("length", 1000.0),
    "метр": ("length", 1000.0),
    "in": ("length", 25.4),
    "inch": ("length", 25.4),
    "дюйм": ("length", 25.4),
    "kg": ("mass", 1.0),
    "килограмм": ("mass", 1.0),
    "lb": ("mass", 0.45359237),
    "pound": ("mass", 0.45359237),
    "фунт": ("mass", 0.45359237),
    "pa": ("pressure", 1.0),
    "mpa": ("pressure", 1_000_000.0),
    "мпа": ("pressure", 1_000_000.0),
    "n*m": ("torque", 1.0),
    "nm": ("torque", 1.0),
    "н·м": ("torque", 1.0),
    "н*м": ("torque", 1.0),
    "fh": ("flight_hours", 1.0),
    "flight_hour": ("flight_hours", 1.0),
    "лётный час": ("flight_hours", 1.0),
    "day": ("calendar_time", 1.0),
    "день": ("calendar_time", 1.0),
    "month": ("calendar_time", 30.0),
    "месяц": ("calendar_time", 30.0),
    "year": ("calendar_time", 365.0),
    "год": ("calendar_time", 365.0),
}

_HIGH_WORDS = (
    "ресурс",
    "интервал",
    "периодичность",
    "допуск",
    "зазор",
    "момент затяжки",
    "предель",
    "толщина",
)
_MEDIUM_WORDS = ("масса", "давление")


def analyze(
    documents: list[Document],
    claims: list[Claim],
    settings: AnalysisSettings,
    llm: LLMGateway | None,
) -> list[Finding]:
    """Сравнивает пары утверждений без чтения sample-файлов и без LLM."""
    del llm
    documents_by_id = _enrich_documents_from_claims(documents, claims)
    pairs = _candidate_pairs(claims)
    evaluations: list[tuple[Claim, Claim, _Evaluation]] = []

    for claim_a, claim_b in pairs:
        evaluation = _evaluate_pair(
            claim_a,
            claim_b,
            documents_by_id,
            settings,
        )
        if evaluation is not None:
            evaluations.append((claim_a, claim_b, evaluation))

    evaluations.sort(
        key=lambda item: (
            item[2].proposal is None,
            item[0].doc_id,
            item[0].span.start,
            item[1].doc_id,
            item[1].span.start,
        )
    )

    findings: list[Finding] = []
    for index, (claim_a, claim_b, evaluation) in enumerate(
        evaluations, start=1
    ):
        findings.append(
            _to_finding(
                index=index,
                claim_a=claim_a,
                claim_b=claim_b,
                evaluation=evaluation,
                settings=settings,
            )
        )
    return findings


def explain(
    findings: list[Finding],
    documents: list[Document],
    llm: LLMGateway | None,
) -> list[Finding]:
    """Формулирует объяснение и принимает только проверенный ответ LLM."""
    if llm is None:
        return findings

    explained: list[Finding] = []
    for finding in findings:
        payload = _explanation_payload(finding, documents)
        try:
            response = llm.complete_json(
                LlmTask.EXPLANATION,
                "explain_v1",
                payload,
                ExplanationOutput,
            )
        except Exception:
            response = None

        if not isinstance(response, ExplanationOutput):
            explained.append(finding)
            continue
        if not _is_safe_llm_response(response, finding):
            explained.append(finding)
            continue

        proposal = finding.proposal
        if proposal is not None and response.proposal_text:
            proposal = proposal.model_copy(
                update={
                    "text": response.proposal_text,
                    "source": "llm",
                }
            )
        explained.append(
            finding.model_copy(
                update={
                    "explanation": response.explanation,
                    "explanation_source": "llm",
                    "llm_used": True,
                    "proposal": proposal,
                }
            )
        )
    return explained


def _candidate_pairs(claims: list[Claim]) -> list[tuple[Claim, Claim]]:
    """Build deterministic pairs using canonical claim fields."""
    ordered = sorted(
        claims,
        key=lambda claim: (
            claim.doc_id,
            claim.span.start,
            claim.claim_id,
        ),
    )
    groups: dict[tuple[str, ...], list[Claim]] = {}
    for claim in ordered:
        key = _claim_key(claim)
        if key is not None:
            groups.setdefault(key, []).append(claim)

    pairs: dict[frozenset[str], tuple[Claim, Claim]] = {}
    for group in groups.values():
        for index, claim_a in enumerate(group):
            for claim_b in group[index + 1 :]:
                if claim_a.doc_id == claim_b.doc_id:
                    continue
                pair = _ordered_pair(claim_a, claim_b)
                pairs[frozenset((claim_a.claim_id, claim_b.claim_id))] = pair

    references = [
        claim for claim in ordered if claim.kind == ClaimKind.REFERENCE
    ]
    metadata = [
        claim for claim in ordered if claim.kind == ClaimKind.METADATA
    ]
    for reference in references:
        for meta in metadata:
            if reference.doc_id == meta.doc_id:
                continue
            if _references_overlap(reference, meta):
                pair = _ordered_pair(reference, meta)
                pairs[
                    frozenset((reference.claim_id, meta.claim_id))
                ] = pair

    return sorted(
        pairs.values(),
        key=lambda pair: (
            _claim_key(pair[0]) or (),
            pair[0].doc_id,
            pair[0].span.start,
            pair[1].doc_id,
            pair[1].span.start,
        ),
    )


def _claim_key(claim: Claim) -> tuple[str, ...] | None:
    if claim.kind == ClaimKind.DEFINITION:
        term = _normalise(claim.term or "")
        return ("definition", term) if term else None
    if claim.kind in {ClaimKind.REFERENCE, ClaimKind.METADATA}:
        return None

    entity = _normalise(claim.entity_key or claim.entity or "")
    attribute = _normalise(
        claim.attribute_key or claim.attribute or claim.action or ""
    )
    if not entity or not attribute:
        return None
    return ("claim", entity, attribute)


def _ordered_pair(claim_a: Claim, claim_b: Claim) -> tuple[Claim, Claim]:
    left = (claim_a.doc_id, claim_a.span.start, claim_a.claim_id)
    right = (claim_b.doc_id, claim_b.span.start, claim_b.claim_id)
    return (claim_a, claim_b) if left <= right else (claim_b, claim_a)


def _evaluate_pair(
    claim_a: Claim,
    claim_b: Claim,
    documents: dict[str, Document],
    settings: AnalysisSettings,
) -> _Evaluation | None:
    if claim_a.kind == ClaimKind.REFERENCE:
        return _evaluate_reference(claim_a, claim_b, documents)
    if claim_b.kind == ClaimKind.REFERENCE:
        return _evaluate_reference(claim_b, claim_a, documents)

    document_a = documents.get(claim_a.doc_id)
    document_b = documents.get(claim_b.doc_id)
    if document_a is None or document_b is None:
        return None
    if (
        document_a.status == DocStatus.SUPERSEDED
        or document_b.status == DocStatus.SUPERSEDED
    ) and not _same_family(document_a, document_b):
        return None

    scope_relation = _scope_relation(claim_a, claim_b)
    if _special_scope(claim_a, claim_b, document_a, document_b):
        return _special_scope_evaluation(claim_a, claim_b)
    if scope_relation == "disjoint":
        return _compatible_evaluation(
            claim_a,
            claim_b,
            ContradictionType.NUMERIC,
            Subtype.DISJOINT_SCOPE,
            "Условия применения не пересекаются",
            "Требования относятся к разным областям применения",
        )
    if scope_relation == "unknown":
        return _insufficient_evaluation(
            claim_a,
            claim_b,
            Subtype.UNRESOLVED_SCOPE,
            "Условие применения присутствует, но не разобрано",
            ["уточнить область применения"],
        )

    document_a = documents[claim_a.doc_id]
    document_b = documents[claim_b.doc_id]
    if claim_a.kind == ClaimKind.DEFINITION:
        return _evaluate_definition(
            claim_a,
            claim_b,
            document_a,
            document_b,
            settings,
        )
    if claim_a.kind == ClaimKind.REQUIREMENT:
        return _evaluate_modality(
            claim_a,
            claim_b,
            document_a,
            document_b,
            settings,
        )

    result = _compare_values(claim_a, claim_b, settings)
    if result is None:
        return None
    return _with_resolution(
        result,
        claim_a,
        claim_b,
        document_a,
        document_b,
        settings,
    )


def _enrich_documents_from_claims(
    documents: list[Document], claims: list[Claim]
) -> dict[str, Document]:
    """Восстанавливает минимум метаданных из разобранной шапки документа."""
    result = {document.doc_id: document for document in documents}
    for metadata in claims:
        if metadata.kind != ClaimKind.METADATA:
            continue
        successor = result.get(metadata.doc_id)
        if successor is None:
            continue
        for reference in metadata.references:
            previous = result.get(reference.target_doc_id or "")
            if previous is None:
                continue
            successor_updates: dict[str, object] = {
                "designation": successor.designation or reference.designation,
                "supersedes": list(
                    dict.fromkeys(
                        successor.supersedes + [reference.raw]
                    )
                ),
                "status": (
                    successor.status
                    if successor.status != DocStatus.UNKNOWN
                    else DocStatus.ACTIVE
                ),
            }
            if successor.edition is None and reference.edition.isdigit():
                successor_updates["edition"] = str(int(reference.edition) + 1)
            result[successor.doc_id] = successor.model_copy(
                update=successor_updates
            )
            result[previous.doc_id] = previous.model_copy(
                update={
                    "designation": previous.designation or reference.designation,
                    "edition": previous.edition or reference.edition,
                    "status": (
                        previous.status
                        if previous.status != DocStatus.UNKNOWN
                        else DocStatus.SUPERSEDED
                    ),
                }
            )
    return result


def _evaluate_definition(
    claim_a: Claim,
    claim_b: Claim,
    document_a: Document,
    document_b: Document,
    settings: AnalysisSettings,
) -> _Evaluation | None:
    text_a = _normalise(claim_a.value.text if claim_a.value else "")
    text_b = _normalise(claim_b.value.text if claim_b.value else "")
    if not text_a or not text_b or text_a == text_b:
        return None
    result = _base_evaluation(
        claim_a,
        claim_b,
        Verdict.CONFLICT,
        Subtype.DEFINITION_DIFFERS,
        ContradictionType.TERMINOLOGY,
        "Определения одного термина различаются",
        f"Определения термина «{claim_a.term or claim_b.term}» различаются",
        TraceOutcome.FAIL,
    )
    return _with_resolution(
        result,
        claim_a,
        claim_b,
        document_a,
        document_b,
        settings,
    )


def _evaluate_modality(
    claim_a: Claim,
    claim_b: Claim,
    document_a: Document,
    document_b: Document,
    settings: AnalysisSettings,
) -> _Evaluation | None:
    modality_a = claim_a.modality
    modality_b = claim_b.modality
    if modality_a is None or modality_b is None:
        return None
    if modality_a.force == modality_b.force and (
        modality_a.polarity == modality_b.polarity
    ):
        return None
    conflict = _modality_conflict(
        modality_a.force,
        modality_a.polarity,
        modality_b.force,
        modality_b.polarity,
    )
    if not conflict:
        return _compatible_evaluation(
            claim_a,
            claim_b,
            ContradictionType.MODALITY,
            Subtype.MODALITY_COMPATIBLE,
            "Разная сила требования не запрещает совместное применение",
            "Одно требование задаёт обязательность, второе допускает действие",
        )
    result = _base_evaluation(
        claim_a,
        claim_b,
        Verdict.CONFLICT,
        Subtype.MODALITY_CLASH,
        ContradictionType.MODALITY,
        "Одинаковое действие одновременно предписано и запрещено",
        "Одинаковое действие имеет несовместимую модальность",
        TraceOutcome.FAIL,
    )
    return _with_resolution(
        result,
        claim_a,
        claim_b,
        document_a,
        document_b,
        settings,
    )


def _compare_values(
    claim_a: Claim,
    claim_b: Claim,
    settings: AnalysisSettings,
) -> _Evaluation | None:
    value_a, value_b = claim_a.value, claim_b.value
    if value_a is None or value_b is None:
        return None
    if value_a.kind == ValueKind.TEXT or value_b.kind == ValueKind.TEXT:
        return _insufficient_evaluation(
            claim_a,
            claim_b,
            Subtype.EXTERNAL_REFERENCE,
            "Одно значение задано ссылкой или текстом без раскрытого числа",
            ["добавить документ или таблицу, на которую дана ссылка"],
        )
    if _incomparable_dimensions(claim_a.dimension, claim_b.dimension):
        return _insufficient_evaluation(
            claim_a,
            claim_b,
            Subtype.INCOMPARABLE_BASIS,
            "Наработка и календарный срок не имеют заданного пересчёта",
            ["задать правило пересчёта или условие «что наступит раньше»"],
        )

    interval_a = _interval(value_a)
    interval_b = _interval(value_b)
    if interval_a is None or interval_b is None:
        return None
    low_a, high_a = interval_a
    low_b, high_b = interval_b
    units_differ = _units_differ(value_a, value_b)
    finding_type = (
        ContradictionType.UNITS if units_differ else _value_type(claim_a)
    )
    if _interval_equal(interval_a, interval_b):
        if units_differ:
            return _compatible_evaluation(
                claim_a,
                claim_b,
                finding_type,
                Subtype.EQUAL_AFTER_CONVERSION,
                "Значения равны после приведения к общей единице",
                "Требования совпадают после пересчёта единиц",
            )
        return None

    if _disjoint_intervals(low_a, high_a, low_b, high_b):
        subtype = Subtype.INCOMPATIBLE
        detail = "Интервалы требований не пересекаются"
    else:
        if not settings.limits_differ_is_conflict:
            return None
        subtype = Subtype.LIMITS_DIFFER
        detail = _limits_detail(value_a, value_b, interval_a, interval_b)
    return _base_evaluation(
        claim_a,
        claim_b,
        Verdict.CONFLICT,
        subtype,
        finding_type,
        detail,
        detail,
        TraceOutcome.FAIL,
    )


def _evaluate_reference(
    reference: Claim,
    metadata: Claim,
    documents: dict[str, Document],
) -> _Evaluation | None:
    if metadata.kind != ClaimKind.METADATA:
        return None
    reference_data = _matching_reference(reference, metadata)
    if reference_data is None:
        return None
    target_doc = documents.get(reference_data.target_doc_id or "")
    successor = documents.get(metadata.doc_id)
    if target_doc is None or successor is None:
        return None
    if not _is_successor(successor, target_doc):
        return None

    target_edition = successor.edition or "?"
    support = _edition_support_span(successor)
    trace = [
        TraceStep(
            code="same_subject",
            title="Одна ссылка",
            detail=(
                f"Ссылка на {reference_data.designation} "
                f"редакции {reference_data.edition or '?'}"
            ),
            outcome=TraceOutcome.PASS,
        ),
        TraceStep(
            code="edition",
            title="Редакции",
            detail=(
                f"{successor.designation or successor.file_name} ред. "
                f"{target_edition} заменяет прежнюю редакцию"
            ),
            outcome=TraceOutcome.FAIL,
        ),
        TraceStep(
            code="resolve",
            title="Выбор варианта",
            detail="R2 явная замена редакции",
            outcome=TraceOutcome.PASS,
        ),
    ]
    resolution = Resolution(
        rule=RuleId.EXPLICIT_SUPERSEDE,
        winner_doc_id=successor.doc_id,
        requires_expert=False,
        reason=(
            f"Редакция {reference_data.edition or '?'} заменена "
            f"редакцией {target_edition}"
        ),
    )
    replace_from = reference_data.raw
    replace_to = (
        f"{reference_data.designation} (редакция {target_edition})"
    )
    proposal = Proposal(
        text=(
            f"В {reference.span.clause_label} заменить ссылку на "
            f"«{replace_to}»."
        ),
        target_doc_id=reference.doc_id,
        target_clause=reference.span.clause,
        replace_from=replace_from,
        replace_to=replace_to,
    )
    return _Evaluation(
        verdict=Verdict.VERSION,
        subtype=Subtype.OUTDATED_REFERENCE,
        finding_type=ContradictionType.REFERENCE,
        severity=Severity.MEDIUM,
        decisive_condition=(
            f"{successor.designation or successor.file_name}: документ "
            f"введён взамен редакции {reference_data.edition or '?'}"
        ),
        rule_trace=trace,
        resolution=resolution,
        proposal=proposal,
        explanation=(
            f"Ссылка на редакцию {reference_data.edition or '?'} устарела. "
            f"Действует редакция {target_edition}."
        ),
        supporting_spans=[support] if support else [],
        stale_edition_of=target_doc.doc_id,
    )


def _with_resolution(
    evaluation: _Evaluation,
    claim_a: Claim,
    claim_b: Claim,
    document_a: Document,
    document_b: Document,
    settings: AnalysisSettings,
) -> _Evaluation:
    if evaluation.verdict in {
        Verdict.COMPATIBLE,
        Verdict.INSUFFICIENT_DATA,
    }:
        return evaluation

    same_family = _same_family(document_a, document_b)
    content_differs = _claim_content_differs(claim_a, claim_b)
    if (
        same_family
        and content_differs
        and document_a.edition != document_b.edition
    ):
        winner = _active_edition(document_a, document_b, settings.analysis_date)
        if winner is not None:
            stale = (
                document_b if winner.doc_id == document_a.doc_id else document_a
            )
            resolution = Resolution(
                rule=RuleId.ACTIVE_EDITION,
                winner_doc_id=winner.doc_id,
                winner_claim_id=(
                    claim_a.claim_id
                    if winner.doc_id == claim_a.doc_id
                    else claim_b.claim_id
                ),
                reason="Действует редакция, актуальная на дату анализа",
            )
            return _version_evaluation(
                evaluation,
                claim_a,
                claim_b,
                resolution,
                stale.doc_id,
                winner,
            )

    explicit = _explicit_successor(document_a, document_b)
    if explicit is not None and same_family and content_differs:
        stale = (
            document_b if explicit.doc_id == document_a.doc_id else document_a
        )
        resolution = Resolution(
            rule=RuleId.EXPLICIT_SUPERSEDE,
            winner_doc_id=explicit.doc_id,
            winner_claim_id=(
                claim_a.claim_id
                if explicit.doc_id == claim_a.doc_id
                else claim_b.claim_id
            ),
            reason="Новая редакция явно заменяет прежнюю",
        )
        return _version_evaluation(
            evaluation,
            claim_a,
            claim_b,
            resolution,
            stale.doc_id,
            explicit,
        )

    resolution = _resolve_priority(
        document_a,
        document_b,
        claim_a,
        claim_b,
        settings,
    )
    proposal = _proposal_for(claim_a, claim_b, resolution)
    explanation = _explanation_for(evaluation, resolution)
    return _Evaluation(
        verdict=evaluation.verdict,
        subtype=evaluation.subtype,
        finding_type=evaluation.finding_type,
        severity=evaluation.severity,
        decisive_condition=_decisive_condition(
            evaluation, document_a, document_b, resolution
        ),
        rule_trace=evaluation.rule_trace
            + _resolution_trace(resolution),
        resolution=resolution,
        proposal=proposal,
        explanation=explanation,
        supporting_spans=evaluation.supporting_spans,
        stale_edition_of=evaluation.stale_edition_of,
        check_confidence=evaluation.check_confidence,
    )


def _version_evaluation(
    evaluation: _Evaluation,
    claim_a: Claim,
    claim_b: Claim,
    resolution: Resolution,
    stale_doc_id: str,
    winner: Document,
) -> _Evaluation:
    stale_claim = claim_b if claim_b.doc_id == stale_doc_id else claim_a
    winner_claim = claim_a if claim_a.doc_id == winner.doc_id else claim_b
    stale_raw = (
        stale_claim.value.raw
        if stale_claim.value
        else stale_claim.span.quote
    )
    winner_raw = (
        winner_claim.value.raw
        if winner_claim.value
        else winner_claim.span.quote
    )
    proposal = Proposal(
        text=(
            f"В {stale_claim.span.clause_label} заменить «{stale_raw}» "
            f"на «{winner_raw}»."
        ),
        target_doc_id=stale_claim.doc_id,
        target_clause=stale_claim.span.clause,
        replace_from=stale_raw,
        replace_to=winner_raw,
    )
    support = _edition_support_span(winner)
    trace = evaluation.rule_trace + [
        TraceStep(
            code="resolve",
            title="Выбор варианта",
            detail="Действует выбранная редакция документа",
            outcome=TraceOutcome.PASS,
        )
    ]
    return _Evaluation(
        verdict=Verdict.VERSION,
        subtype=Subtype.EDITION_CHANGE,
        finding_type=ContradictionType.REFERENCE,
        severity=Severity.MEDIUM,
        decisive_condition=(
            f"{winner.designation or winner.file_name} ред. "
            f"{winner.edition or '?'} действует на дату анализа"
        ),
        rule_trace=trace,
        resolution=resolution,
        proposal=proposal,
        explanation="Значение изменилось между редакциями одного документа.",
        supporting_spans=[support] if support else [],
        stale_edition_of=stale_doc_id,
    )


def _resolve_priority(
    document_a: Document,
    document_b: Document,
    claim_a: Claim,
    claim_b: Claim,
    settings: AnalysisSettings,
) -> Resolution:
    if document_a.priority_level != document_b.priority_level:
        winner = min(
            (document_a, document_b),
            key=lambda document: (
                document.priority_level
                if document.priority_level is not None
                else 999,
                document.doc_id,
            ),
        )
        winner_claim = (
            claim_a if winner.doc_id == document_a.doc_id else claim_b
        )
        return Resolution(
            rule=RuleId.HIERARCHY,
            winner_doc_id=winner.doc_id,
            winner_claim_id=winner_claim.claim_id,
            reason="Побеждает документ более высокого уровня",
        )

    if (
        settings.newer_wins_same_level
        and document_a.version_date
        and document_b.version_date
        and document_a.version_date != document_b.version_date
    ):
        winner = max(
            (document_a, document_b),
            key=lambda document: document.version_date or dt.date.min,
        )
        winner_claim = (
            claim_a if winner.doc_id == document_a.doc_id else claim_b
        )
        return Resolution(
            rule=RuleId.NEWER_VERSION,
            winner_doc_id=winner.doc_id,
            winner_claim_id=winner_claim.claim_id,
            reason="Включён флаг выбора более новой версии одного уровня",
        )

    return Resolution(
        rule=RuleId.EXPERT,
        requires_expert=True,
        reason="Документы одного уровня не имеют однозначного приоритета",
        hints=["сравнить дату", "проверить строгость требований"],
    )


def _proposal_for(
    claim_a: Claim,
    claim_b: Claim,
    resolution: Resolution,
) -> Proposal | None:
    if resolution.requires_expert or resolution.winner_doc_id is None:
        return None
    winner = claim_a if claim_a.doc_id == resolution.winner_doc_id else claim_b
    loser = claim_b if winner is claim_a else claim_a
    winner_raw = winner.value.raw if winner.value else winner.span.quote
    loser_raw = loser.value.raw if loser.value else loser.span.quote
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


def _base_evaluation(
    claim_a: Claim,
    claim_b: Claim,
    verdict: Verdict,
    subtype: Subtype,
    finding_type: ContradictionType,
    decisive_condition: str,
    explanation: str,
    outcome: TraceOutcome,
) -> _Evaluation:
    trace = [
        TraceStep(
            code="same_subject",
            title="Один предмет сравнения",
            detail=_subject_detail(claim_a, claim_b),
            outcome=TraceOutcome.PASS,
        ),
        TraceStep(
            code="edition",
            title="Редакции",
            detail="Требования взяты из разных документов",
            outcome=TraceOutcome.INFO,
        ),
        TraceStep(
            code="scope",
            title="Условия применения",
            detail="Условия не указаны ни в одном пункте",
            outcome=TraceOutcome.INFO,
        ),
        TraceStep(
            code="compare",
            title="Сравнение значений",
            detail=decisive_condition,
            outcome=outcome,
        ),
    ]
    return _Evaluation(
        verdict=verdict,
        subtype=subtype,
        finding_type=finding_type,
        severity=_severity(finding_type, claim_a, claim_b, verdict),
        decisive_condition=decisive_condition,
        rule_trace=trace,
        resolution=Resolution(),
        proposal=None,
        explanation=explanation,
        supporting_spans=[],
    )


def _compatible_evaluation(
    claim_a: Claim,
    claim_b: Claim,
    finding_type: ContradictionType,
    subtype: Subtype,
    decisive_condition: str,
    explanation: str,
) -> _Evaluation:
    return _Evaluation(
        verdict=Verdict.COMPATIBLE,
        subtype=subtype,
        finding_type=finding_type,
        severity=None,
        decisive_condition=decisive_condition,
        rule_trace=[
            TraceStep(
                code="same_subject",
                title="Один предмет сравнения",
                detail=_subject_detail(claim_a, claim_b),
                outcome=TraceOutcome.PASS,
            ),
            TraceStep(
                code="scope",
                title="Условия применения",
                detail=decisive_condition,
                outcome=TraceOutcome.PASS,
            ),
            TraceStep(
                code="compare",
                title="Сравнение значений",
                detail=decisive_condition,
                outcome=TraceOutcome.PASS,
            ),
        ],
        resolution=Resolution(),
        proposal=None,
        explanation=explanation,
        supporting_spans=[],
    )


def _insufficient_evaluation(
    claim_a: Claim,
    claim_b: Claim,
    subtype: Subtype,
    decisive_condition: str,
    missing_data: list[str],
) -> _Evaluation:
    finding_type = _value_type(claim_a)
    return _Evaluation(
        verdict=Verdict.INSUFFICIENT_DATA,
        subtype=subtype,
        finding_type=finding_type,
        severity=Severity.MEDIUM,
        decisive_condition=decisive_condition,
        rule_trace=[
            TraceStep(
                code="same_subject",
                title="Один предмет сравнения",
                detail=_subject_detail(claim_a, claim_b),
                outcome=TraceOutcome.PASS,
            ),
            TraceStep(
                code="compare",
                title="Проверка данных",
                detail=decisive_condition,
                outcome=TraceOutcome.INFO,
            ),
        ],
        resolution=Resolution(
            rule=RuleId.EXPERT,
            requires_expert=True,
            reason=decisive_condition,
            missing_data=missing_data,
        ),
        proposal=None,
        explanation=decisive_condition,
        supporting_spans=[],
        check_confidence=0.5,
    )


def _special_scope(
    claim_a: Claim,
    claim_b: Claim,
    document_a: Document,
    document_b: Document,
) -> bool:
    pairs = (
        (claim_a, document_a, claim_b, document_b),
        (claim_b, document_b, claim_a, document_a),
    )
    for general, _, specific, specific_doc in pairs:
        delegation = general.scope.delegation
        if delegation is None:
            continue
        if specific_doc.doc_type not in delegation.to_doc_types:
            continue
        if _scope_has_condition(specific.scope):
            return True
    return False


def _special_scope_evaluation(
    claim_a: Claim, claim_b: Claim
) -> _Evaluation:
    detail = "Частное требование действует в делегированной области"
    result = _compatible_evaluation(
        claim_a,
        claim_b,
        _value_type(claim_a),
        Subtype.SPECIAL_SCOPE,
        detail,
        "Общий документ разрешает регламенту установить отдельное условие",
    )
    return _Evaluation(
        verdict=result.verdict,
        subtype=result.subtype,
        finding_type=result.finding_type,
        severity=result.severity,
        decisive_condition=result.decisive_condition,
        rule_trace=result.rule_trace,
        resolution=Resolution(
            rule=RuleId.SPECIAL_SCOPE,
            reason="Частное требование проверено раньше иерархии",
        ),
        proposal=result.proposal,
        explanation=result.explanation,
        supporting_spans=result.supporting_spans,
    )


def _scope_relation(claim_a: Claim, claim_b: Claim) -> str:
    if claim_a.scope.unresolved or claim_b.scope.unresolved:
        return "unknown"
    for left, right in (
        (claim_a.scope.aircraft, claim_b.scope.aircraft),
        (claim_a.scope.engine, claim_b.scope.engine),
        (claim_a.scope.mode, claim_b.scope.mode),
        (claim_a.scope.environment, claim_b.scope.environment),
        (claim_a.scope.phase, claim_b.scope.phase),
    ):
        if left and right and not _overlap(left, right):
            return "disjoint"
    return "overlap"


def _scope_has_condition(scope) -> bool:
    return bool(
        scope.aircraft
        or scope.engine
        or scope.mode
        or scope.environment
        or scope.phase
        or scope.exception
    )


def _overlap(left: Iterable[str], right: Iterable[str]) -> bool:
    left_set = {_normalise(value) for value in left}
    right_set = {_normalise(value) for value in right}
    return bool(left_set & right_set)


def _incomparable_dimensions(left: Dimension, right: Dimension) -> bool:
    return {left, right} == {
        Dimension.FLIGHT_HOURS,
        Dimension.CALENDAR_TIME,
    }


def _interval(constraint: Constraint) -> tuple[float, float] | None:
    low = constraint.base_low
    high = constraint.base_high
    if low is None and constraint.low is not None:
        low = _convert(constraint.low, constraint.unit, constraint.base_unit)
    if high is None and constraint.high is not None:
        high = _convert(
            constraint.high, constraint.unit, constraint.base_unit
        )
    if low is None and high is None:
        return None
    return (
        -math.inf if low is None else low,
        math.inf if high is None else high,
    )


def _convert(
    value: float, unit: str | None, base_unit: str | None
) -> float | None:
    source = _UNIT_FACTORS.get(_normalise_unit(unit or ""))
    target = _UNIT_FACTORS.get(_normalise_unit(base_unit or ""))
    if source is None:
        return None
    if target is None or source[0] != target[0]:
        return value * source[1]
    return value * source[1] / target[1]


def _normalise_unit(unit: str) -> str:
    return _normalise(unit).replace(".", "")


def _interval_equal(
    left: tuple[float, float], right: tuple[float, float]
) -> bool:
    return _close(left[0], right[0]) and _close(left[1], right[1])


def _close(left: float, right: float) -> bool:
    if math.isinf(left) or math.isinf(right):
        return left == right
    return math.isclose(left, right, rel_tol=0.005, abs_tol=1e-9)


def _disjoint_intervals(
    low_a: float,
    high_a: float,
    low_b: float,
    high_b: float,
) -> bool:
    return (high_a < low_b and not _close(high_a, low_b)) or (
        high_b < low_a and not _close(high_b, low_a)
    )


def _units_differ(left: Constraint, right: Constraint) -> bool:
    left_unit = _normalise_unit(left.unit or left.base_unit or "")
    right_unit = _normalise_unit(right.unit or right.base_unit or "")
    return left_unit != right_unit


def _limits_detail(
    left: Constraint,
    right: Constraint,
    interval_left: tuple[float, float],
    interval_right: tuple[float, float],
) -> str:
    strict = left.raw if _strictness(interval_left, interval_right) else right.raw
    return (
        f"Пределы различаются: «{left.raw}» и «{right.raw}». "
        f"Более строгое требование — «{strict}»"
    )


def _strictness(
    left: tuple[float, float], right: tuple[float, float]
) -> bool:
    if left[1] != right[1]:
        return left[1] < right[1]
    if left[0] != right[0]:
        return left[0] > right[0]
    return True


def _value_type(claim: Claim) -> ContradictionType:
    if claim.dimension in {
        Dimension.CALENDAR_TIME,
        Dimension.FLIGHT_HOURS,
        Dimension.FLIGHT_CYCLES,
        Dimension.LANDINGS,
        Dimension.DATE,
    }:
        return ContradictionType.DATES
    return ContradictionType.NUMERIC


def _modality_conflict(
    force_a: Force,
    polarity_a: Polarity,
    force_b: Force,
    polarity_b: Polarity,
) -> bool:
    def prohibited(force: Force, polarity: Polarity) -> bool:
        return force == Force.MUST_NOT or (
            force == Force.MAY and polarity == Polarity.NEGATIVE
        )

    def required(force: Force, polarity: Polarity) -> bool:
        return force == Force.MUST and polarity == Polarity.POSITIVE

    return (
        required(force_a, polarity_a) and prohibited(force_b, polarity_b)
    ) or (
        required(force_b, polarity_b) and prohibited(force_a, polarity_a)
    )


def _resolve_priority(
    document_a: Document,
    document_b: Document,
    claim_a: Claim,
    claim_b: Claim,
    settings: AnalysisSettings,
) -> Resolution:
    if document_a.priority_level != document_b.priority_level:
        winner = min(
            (document_a, document_b),
            key=lambda document: (
                document.priority_level
                if document.priority_level is not None
                else 999,
                document.doc_id,
            ),
        )
        winner_claim = (
            claim_a if winner.doc_id == document_a.doc_id else claim_b
        )
        return Resolution(
            rule=RuleId.HIERARCHY,
            winner_doc_id=winner.doc_id,
            winner_claim_id=winner_claim.claim_id,
            reason="Побеждает документ более высокого уровня",
        )

    if (
        settings.newer_wins_same_level
        and document_a.version_date
        and document_b.version_date
        and document_a.version_date != document_b.version_date
    ):
        winner = max(
            (document_a, document_b),
            key=lambda document: document.version_date or dt.date.min,
        )
        winner_claim = (
            claim_a if winner.doc_id == document_a.doc_id else claim_b
        )
        return Resolution(
            rule=RuleId.NEWER_VERSION,
            winner_doc_id=winner.doc_id,
            winner_claim_id=winner_claim.claim_id,
            reason="Включён флаг выбора более новой версии одного уровня",
        )

    return Resolution(
        rule=RuleId.EXPERT,
        requires_expert=True,
        reason="Документы одного уровня не имеют однозначного приоритета",
        hints=["сравнить дату", "проверить строгость требований"],
    )


def _proposal_for(
    claim_a: Claim,
    claim_b: Claim,
    resolution: Resolution,
) -> Proposal | None:
    if resolution.requires_expert or resolution.winner_doc_id is None:
        return None
    winner = claim_a if claim_a.doc_id == resolution.winner_doc_id else claim_b
    loser = claim_b if winner is claim_a else claim_a
    winner_raw = winner.value.raw if winner.value else winner.span.quote
    loser_raw = loser.value.raw if loser.value else loser.span.quote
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


def _base_evaluation(
    claim_a: Claim,
    claim_b: Claim,
    verdict: Verdict,
    subtype: Subtype,
    finding_type: ContradictionType,
    decisive_condition: str,
    explanation: str,
    outcome: TraceOutcome,
) -> _Evaluation:
    trace = [
        TraceStep(
            code="same_subject",
            title="Один предмет сравнения",
            detail=_subject_detail(claim_a, claim_b),
            outcome=TraceOutcome.PASS,
        ),
        TraceStep(
            code="edition",
            title="Редакции",
            detail="Требования взяты из разных документов",
            outcome=TraceOutcome.INFO,
        ),
        TraceStep(
            code="scope",
            title="Условия применения",
            detail="Условия не указаны ни в одном пункте",
            outcome=TraceOutcome.INFO,
        ),
        TraceStep(
            code="compare",
            title="Сравнение значений",
            detail=decisive_condition,
            outcome=outcome,
        ),
    ]
    return _Evaluation(
        verdict=verdict,
        subtype=subtype,
        finding_type=finding_type,
        severity=_severity(finding_type, claim_a, claim_b, verdict),
        decisive_condition=decisive_condition,
        rule_trace=trace,
        resolution=Resolution(),
        proposal=None,
        explanation=explanation,
        supporting_spans=[],
    )


def _compatible_evaluation(
    claim_a: Claim,
    claim_b: Claim,
    finding_type: ContradictionType,
    subtype: Subtype,
    decisive_condition: str,
    explanation: str,
) -> _Evaluation:
    return _Evaluation(
        verdict=Verdict.COMPATIBLE,
        subtype=subtype,
        finding_type=finding_type,
        severity=None,
        decisive_condition=decisive_condition,
        rule_trace=[
            TraceStep(
                code="same_subject",
                title="Один предмет сравнения",
                detail=_subject_detail(claim_a, claim_b),
                outcome=TraceOutcome.PASS,
            ),
            TraceStep(
                code="scope",
                title="Условия применения",
                detail=decisive_condition,
                outcome=TraceOutcome.PASS,
            ),
            TraceStep(
                code="compare",
                title="Сравнение значений",
                detail=decisive_condition,
                outcome=TraceOutcome.PASS,
            ),
        ],
        resolution=Resolution(),
        proposal=None,
        explanation=explanation,
        supporting_spans=[],
    )


def _insufficient_evaluation(
    claim_a: Claim,
    claim_b: Claim,
    subtype: Subtype,
    decisive_condition: str,
    missing_data: list[str],
) -> _Evaluation:
    finding_type = _value_type(claim_a)
    return _Evaluation(
        verdict=Verdict.INSUFFICIENT_DATA,
        subtype=subtype,
        finding_type=finding_type,
        severity=Severity.MEDIUM,
        decisive_condition=decisive_condition,
        rule_trace=[
            TraceStep(
                code="same_subject",
                title="Один предмет сравнения",
                detail=_subject_detail(claim_a, claim_b),
                outcome=TraceOutcome.PASS,
            ),
            TraceStep(
                code="compare",
                title="Проверка данных",
                detail=decisive_condition,
                outcome=TraceOutcome.INFO,
            ),
        ],
        resolution=Resolution(
            rule=RuleId.EXPERT,
            requires_expert=True,
            reason=decisive_condition,
            missing_data=missing_data,
        ),
        proposal=None,
        explanation=decisive_condition,
        supporting_spans=[],
        check_confidence=0.5,
    )


def _scope_relation(claim_a: Claim, claim_b: Claim) -> str:
    if claim_a.scope.unresolved or claim_b.scope.unresolved:
        return "unknown"
    for left, right in (
        (claim_a.scope.aircraft, claim_b.scope.aircraft),
        (claim_a.scope.engine, claim_b.scope.engine),
        (claim_a.scope.mode, claim_b.scope.mode),
        (claim_a.scope.environment, claim_b.scope.environment),
        (claim_a.scope.phase, claim_b.scope.phase),
    ):
        if left and right and not _overlap(left, right):
            return "disjoint"
    return "overlap"


def _special_scope(
    claim_a: Claim,
    claim_b: Claim,
    document_a: Document,
    document_b: Document,
) -> bool:
    pairs = (
        (claim_a, document_b),
        (claim_b, document_a),
    )
    for general, specific_document in pairs:
        delegation = general.scope.delegation
        if delegation is None:
            continue
        if (
            specific_document.doc_type is not None
            and specific_document.doc_type not in delegation.to_doc_types
        ):
            continue
        specific = claim_b if general is claim_a else claim_a
        if _scope_has_condition(specific.scope):
            return True
    return False


def _special_scope_evaluation(
    claim_a: Claim, claim_b: Claim
) -> _Evaluation:
    detail = "Частное требование действует в делегированной области"
    result = _compatible_evaluation(
        claim_a,
        claim_b,
        _value_type(claim_a),
        Subtype.SPECIAL_SCOPE,
        detail,
        "Общий документ разрешает регламенту установить отдельное условие",
    )
    return _Evaluation(
        verdict=result.verdict,
        subtype=result.subtype,
        finding_type=result.finding_type,
        severity=result.severity,
        decisive_condition=result.decisive_condition,
        rule_trace=result.rule_trace,
        resolution=Resolution(
            rule=RuleId.SPECIAL_SCOPE,
            reason="Частное требование проверено раньше иерархии",
        ),
        proposal=result.proposal,
        explanation=result.explanation,
        supporting_spans=result.supporting_spans,
    )


def _scope_has_condition(scope) -> bool:
    return bool(
        scope.aircraft
        or scope.engine
        or scope.mode
        or scope.environment
        or scope.phase
        or scope.exception
    )


def _overlap(left: Iterable[str], right: Iterable[str]) -> bool:
    left_set = {_normalise(value) for value in left}
    right_set = {_normalise(value) for value in right}
    return bool(left_set & right_set)


def _incomparable_dimensions(left: Dimension, right: Dimension) -> bool:
    return {left, right} == {
        Dimension.FLIGHT_HOURS,
        Dimension.CALENDAR_TIME,
    }


def _interval(constraint: Constraint) -> tuple[float, float] | None:
    low = constraint.base_low
    high = constraint.base_high
    if low is None and constraint.low is not None:
        low = _convert(constraint.low, constraint.unit, constraint.base_unit)
    if high is None and constraint.high is not None:
        high = _convert(
            constraint.high, constraint.unit, constraint.base_unit
        )
    if low is None and high is None:
        return None
    return (
        -math.inf if low is None else low,
        math.inf if high is None else high,
    )


def _convert(
    value: float, unit: str | None, base_unit: str | None
) -> float | None:
    source = _UNIT_FACTORS.get(_normalise_unit(unit or ""))
    target = _UNIT_FACTORS.get(_normalise_unit(base_unit or ""))
    if source is None:
        return None
    if target is None or source[0] != target[0]:
        return value * source[1]
    return value * source[1] / target[1]


def _interval_equal(
    left: tuple[float, float], right: tuple[float, float]
) -> bool:
    return _close(left[0], right[0]) and _close(left[1], right[1])


def _close(left: float, right: float) -> bool:
    if math.isinf(left) or math.isinf(right):
        return left == right
    return math.isclose(left, right, rel_tol=0.005, abs_tol=1e-9)


def _disjoint_intervals(
    low_a: float,
    high_a: float,
    low_b: float,
    high_b: float,
) -> bool:
    return (high_a < low_b and not _close(high_a, low_b)) or (
        high_b < low_a and not _close(high_b, low_a)
    )


def _units_differ(left: Constraint, right: Constraint) -> bool:
    left_unit = _normalise_unit(left.unit or left.base_unit or "")
    right_unit = _normalise_unit(right.unit or right.base_unit or "")
    return left_unit != right_unit


def _limits_detail(
    left: Constraint,
    right: Constraint,
    interval_left: tuple[float, float],
    interval_right: tuple[float, float],
) -> str:
    strict = left.raw if _strictness(interval_left, interval_right) else right.raw
    return (
        f"Пределы различаются: «{left.raw}» и «{right.raw}». "
        f"Более строгое требование — «{strict}»"
    )


def _strictness(
    left: tuple[float, float], right: tuple[float, float]
) -> bool:
    if left[1] != right[1]:
        return left[1] < right[1]
    if left[0] != right[0]:
        return left[0] > right[0]
    return True


def _value_type(claim: Claim) -> ContradictionType:
    if claim.dimension in {
        Dimension.CALENDAR_TIME,
        Dimension.FLIGHT_HOURS,
        Dimension.FLIGHT_CYCLES,
        Dimension.LANDINGS,
        Dimension.DATE,
    }:
        return ContradictionType.DATES
    return ContradictionType.NUMERIC


def _modality_conflict(
    force_a: Force,
    polarity_a: Polarity,
    force_b: Force,
    polarity_b: Polarity,
) -> bool:
    def prohibited(force: Force, polarity: Polarity) -> bool:
        return force == Force.MUST_NOT or (
            force == Force.MAY and polarity == Polarity.NEGATIVE
        )

    def required(force: Force, polarity: Polarity) -> bool:
        return force == Force.MUST and polarity == Polarity.POSITIVE

    return (
        required(force_a, polarity_a) and prohibited(force_b, polarity_b)
    ) or (
        required(force_b, polarity_b) and prohibited(force_a, polarity_a)
    )


def _resolve_priority(
    document_a: Document,
    document_b: Document,
    claim_a: Claim,
    claim_b: Claim,
    settings: AnalysisSettings,
) -> Resolution:
    if document_a.priority_level != document_b.priority_level:
        winner = min(
            (document_a, document_b),
            key=lambda document: (
                document.priority_level
                if document.priority_level is not None
                else 999,
                document.doc_id,
            ),
        )
        winner_claim = (
            claim_a if winner.doc_id == document_a.doc_id else claim_b
        )
        return Resolution(
            rule=RuleId.HIERARCHY,
            winner_doc_id=winner.doc_id,
            winner_claim_id=winner_claim.claim_id,
            reason="Побеждает документ более высокого уровня",
        )

    if (
        settings.newer_wins_same_level
        and document_a.version_date
        and document_b.version_date
        and document_a.version_date != document_b.version_date
    ):
        winner = max(
            (document_a, document_b),
            key=lambda document: document.version_date or dt.date.min,
        )
        winner_claim = (
            claim_a if winner.doc_id == document_a.doc_id else claim_b
        )
        return Resolution(
            rule=RuleId.NEWER_VERSION,
            winner_doc_id=winner.doc_id,
            winner_claim_id=winner_claim.claim_id,
            reason="Включён флаг выбора более новой версии одного уровня",
        )

    return Resolution(
        rule=RuleId.EXPERT,
        requires_expert=True,
        reason="Документы одного уровня не имеют однозначного приоритета",
        hints=["сравнить дату", "проверить строгость требований"],
    )


def _proposal_for(
    claim_a: Claim,
    claim_b: Claim,
    resolution: Resolution,
) -> Proposal | None:
    if resolution.requires_expert or resolution.winner_doc_id is None:
        return None
    winner = claim_a if claim_a.doc_id == resolution.winner_doc_id else claim_b
    loser = claim_b if winner is claim_a else claim_a
    winner_raw = winner.value.raw if winner.value else winner.span.quote
    loser_raw = loser.value.raw if loser.value else loser.span.quote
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


def _base_evaluation(
    claim_a: Claim,
    claim_b: Claim,
    verdict: Verdict,
    subtype: Subtype,
    finding_type: ContradictionType,
    decisive_condition: str,
    explanation: str,
    outcome: TraceOutcome,
) -> _Evaluation:
    trace = [
        TraceStep(
            code="same_subject",
            title="Один предмет сравнения",
            detail=_subject_detail(claim_a, claim_b),
            outcome=TraceOutcome.PASS,
        ),
        TraceStep(
            code="edition",
            title="Редакции",
            detail="Требования взяты из разных документов",
            outcome=TraceOutcome.INFO,
        ),
        TraceStep(
            code="scope",
            title="Условия применения",
            detail="Условия не указаны ни в одном пункте",
            outcome=TraceOutcome.INFO,
        ),
        TraceStep(
            code="compare",
            title="Сравнение значений",
            detail=decisive_condition,
            outcome=outcome,
        ),
    ]
    return _Evaluation(
        verdict=verdict,
        subtype=subtype,
        finding_type=finding_type,
        severity=_severity(finding_type, claim_a, claim_b, verdict),
        decisive_condition=decisive_condition,
        rule_trace=trace,
        resolution=Resolution(),
        proposal=None,
        explanation=explanation,
        supporting_spans=[],
    )


def _compatible_evaluation(
    claim_a: Claim,
    claim_b: Claim,
    finding_type: ContradictionType,
    subtype: Subtype,
    decisive_condition: str,
    explanation: str,
) -> _Evaluation:
    return _Evaluation(
        verdict=Verdict.COMPATIBLE,
        subtype=subtype,
        finding_type=finding_type,
        severity=None,
        decisive_condition=decisive_condition,
        rule_trace=[
            TraceStep(
                code="same_subject",
                title="Один предмет сравнения",
                detail=_subject_detail(claim_a, claim_b),
                outcome=TraceOutcome.PASS,
            ),
            TraceStep(
                code="scope",
                title="Условия применения",
                detail=decisive_condition,
                outcome=TraceOutcome.PASS,
            ),
            TraceStep(
                code="compare",
                title="Сравнение значений",
                detail=decisive_condition,
                outcome=TraceOutcome.PASS,
            ),
        ],
        resolution=Resolution(),
        proposal=None,
        explanation=explanation,
        supporting_spans=[],
    )


def _insufficient_evaluation(
    claim_a: Claim,
    claim_b: Claim,
    subtype: Subtype,
    decisive_condition: str,
    missing_data: list[str],
) -> _Evaluation:
    finding_type = _value_type(claim_a)
    return _Evaluation(
        verdict=Verdict.INSUFFICIENT_DATA,
        subtype=subtype,
        finding_type=finding_type,
        severity=Severity.MEDIUM,
        decisive_condition=decisive_condition,
        rule_trace=[
            TraceStep(
                code="same_subject",
                title="Один предмет сравнения",
                detail=_subject_detail(claim_a, claim_b),
                outcome=TraceOutcome.PASS,
            ),
            TraceStep(
                code="compare",
                title="Проверка данных",
                detail=decisive_condition,
                outcome=TraceOutcome.INFO,
            ),
        ],
        resolution=Resolution(
            rule=RuleId.EXPERT,
            requires_expert=True,
            reason=decisive_condition,
            missing_data=missing_data,
        ),
        proposal=None,
        explanation=decisive_condition,
        supporting_spans=[],
        check_confidence=0.5,
    )


def _resolution_trace(resolution: Resolution) -> list[TraceStep]:
    if resolution.rule is None:
        return []
    outcome = (
        TraceOutcome.INFO
        if resolution.requires_expert
        else TraceOutcome.PASS
    )
    return [
        TraceStep(
            code="resolve",
            title="Выбор варианта",
            detail=resolution.reason,
            outcome=outcome,
        )
    ]


def _decisive_condition(
    evaluation: _Evaluation,
    document_a: Document,
    document_b: Document,
    resolution: Resolution,
) -> str:
    if resolution.rule == RuleId.HIERARCHY:
        winner = (
            document_a
            if resolution.winner_doc_id == document_a.doc_id
            else document_b
        )
        loser = document_b if winner is document_a else document_a
        return f"{_doc_label(winner)} выше {_doc_label(loser)} по иерархии"
    if resolution.rule == RuleId.EXPERT:
        return (
            f"{_doc_label(document_a)} и {_doc_label(document_b)} "
            "одного уровня, приоритет не определён"
        )
    return evaluation.decisive_condition


def _explanation_for(evaluation: _Evaluation, resolution: Resolution) -> str:
    if resolution.requires_expert:
        return (
            f"{evaluation.explanation}. Оснований выбрать одну "
            "формулировку недостаточно, требуется решение эксперта."
        )
    if resolution.reason:
        return f"{evaluation.explanation}. {resolution.reason}."
    return evaluation.explanation


def _to_finding(
    index: int,
    claim_a: Claim,
    claim_b: Claim,
    evaluation: _Evaluation,
    settings: AnalysisSettings,
) -> Finding:
    extraction = min(
        claim_a.extraction_confidence,
        claim_b.extraction_confidence,
    )
    scope = 1.0 if evaluation.subtype == Subtype.DISJOINT_SCOPE else 0.9
    confidence_parts = {
        "extraction": extraction,
        "scope": scope,
        "check": evaluation.check_confidence,
    }
    confidence = round(extraction * scope * evaluation.check_confidence, 4)
    return Finding(
        finding_id=f"FND-{index:04d}",
        run_id=settings.run_id,
        verdict=evaluation.verdict,
        subtype=evaluation.subtype,
        type=evaluation.finding_type,
        severity=evaluation.severity,
        claim_a=claim_a,
        claim_b=claim_b,
        supporting_spans=evaluation.supporting_spans,
        decisive_condition=evaluation.decisive_condition,
        rule_trace=evaluation.rule_trace,
        resolution=evaluation.resolution,
        confidence=confidence,
        confidence_parts=confidence_parts,
        proposal=evaluation.proposal,
        explanation=evaluation.explanation,
        stale_edition_of=evaluation.stale_edition_of,
    )


def _subject_detail(claim_a: Claim, claim_b: Claim) -> str:
    entity = claim_a.entity or claim_b.entity or claim_a.term or "объект"
    attribute = claim_a.attribute or claim_b.attribute or "требование"
    return f"Объект «{entity}», параметр «{attribute}»"


def _severity(
    finding_type: ContradictionType,
    claim_a: Claim,
    claim_b: Claim,
    verdict: Verdict,
) -> Severity | None:
    if verdict == Verdict.COMPATIBLE:
        return None
    if finding_type in {
        ContradictionType.MODALITY,
        ContradictionType.TERMINOLOGY,
        ContradictionType.REFERENCE,
    }:
        return {
            ContradictionType.MODALITY: Severity.HIGH,
            ContradictionType.TERMINOLOGY: Severity.MEDIUM,
            ContradictionType.REFERENCE: Severity.MEDIUM,
        }[finding_type]
    text = " ".join(
        value
        for value in (
            claim_a.attribute,
            claim_b.attribute,
            claim_a.value.raw if claim_a.value else None,
            claim_b.value.raw if claim_b.value else None,
        )
        if value
    ).lower()
    if any(word in text for word in _HIGH_WORDS):
        return Severity.HIGH
    if any(word in text for word in _MEDIUM_WORDS):
        return Severity.MEDIUM
    return Severity.LOW


def _same_family(left: Document, right: Document) -> bool:
    return bool(
        left.designation
        and right.designation
        and _normalise(left.designation) == _normalise(right.designation)
    )


def _active_edition(
    left: Document,
    right: Document,
    analysis_date: dt.date,
) -> Document | None:
    candidates = [
        document
        for document in (left, right)
        if document.status != DocStatus.CANCELLED
        and (
            document.effective_date
            or document.version_date
            or dt.date.min
        )
        <= analysis_date
    ]
    if not candidates:
        return None
    active = [
        document for document in candidates if document.status == DocStatus.ACTIVE
    ]
    return max(
        active or candidates,
        key=lambda document: (
            document.effective_date or document.version_date or dt.date.min,
            document.edition or "",
        ),
    )


def _explicit_successor(
    left: Document, right: Document
) -> Document | None:
    if _supersedes(right, left):
        return right
    if _supersedes(left, right):
        return left
    return None


def _supersedes(successor: Document, previous: Document) -> bool:
    if not successor.supersedes:
        return False
    targets = {_normalise(value) for value in successor.supersedes}
    candidates = {
        _normalise(previous.designation or ""),
        _normalise(f"{previous.designation} ред. {previous.edition}"),
        _normalise(
            f"{previous.designation} редакция {previous.edition}"
        ),
    }
    return bool(targets & candidates)


def _is_successor(successor: Document, previous: Document) -> bool:
    return bool(
        _supersedes(successor, previous)
        or (
            _same_family(successor, previous)
            and successor.edition != previous.edition
            and successor.version_date
            and previous.version_date
            and successor.version_date > previous.version_date
        )
    )


def _claim_content_differs(left: Claim, right: Claim) -> bool:
    if left.value and right.value:
        left_interval = _interval(left.value)
        right_interval = _interval(right.value)
        if left_interval and right_interval and not _interval_equal(
            left_interval, right_interval
        ):
            return True
    return left.span.quote != right.span.quote


def _references_overlap(left: Claim, right: Claim) -> bool:
    left_refs = {(ref.designation, ref.edition) for ref in left.references}
    right_refs = {(ref.designation, ref.edition) for ref in right.references}
    return bool(left_refs & right_refs)


def _matching_reference(reference: Claim, metadata: Claim):
    for left in reference.references:
        for right in metadata.references:
            if (
                left.designation == right.designation
                and left.edition == right.edition
            ):
                return left
    return None


def _edition_support_span(document: Document) -> Span | None:
    header = document.header_span
    if header is None:
        return None
    match = re.search(
        r"(?:Редакция|Ред\.)\s*:\s*[^\r\n]+",
        header.quote,
        flags=re.IGNORECASE,
    )
    if match is None:
        return header
    return header.model_copy(
        update={
            "start": header.start + match.start(),
            "end": header.start + match.end(),
            "quote": match.group(0),
        }
    )


def _doc_label(document: Document) -> str:
    return document.designation or document.file_name


def _normalise(value: str) -> str:
    return " ".join(value.lower().replace("ё", "е").split())


def _normalise_unit(value: str) -> str:
    return _normalise(value).replace(".", "")


def _explanation_payload(
    finding: Finding, documents: list[Document]
) -> dict[str, object]:
    document_labels = {
        document.doc_id: document.designation or document.file_name
        for document in documents
    }
    return {
        "verdict": finding.verdict.value,
        "type": finding.type.value,
        "rule": finding.resolution.rule.value
        if finding.resolution.rule
        else None,
        "decisive_condition": finding.decisive_condition,
        "documents": document_labels,
        "claims": [
            {
                "doc_id": claim.doc_id,
                "clause": claim.span.clause,
                "quote": claim.span.quote,
                "raw_value": claim.value.raw if claim.value else None,
            }
            for claim in (finding.claim_a, finding.claim_b)
        ],
        "proposal": finding.proposal.model_dump()
        if finding.proposal
        else None,
    }


def _is_safe_llm_response(
    response: ExplanationOutput, finding: Finding
) -> bool:
    if not response.explanation.strip():
        return False
    evidence = " ".join(
        [
            finding.claim_a.span.quote,
            finding.claim_b.span.quote,
            finding.decisive_condition,
            finding.proposal.text if finding.proposal else "",
        ]
    )
    allowed_numbers = {
        _number_token(match.group(0))
        for match in re.finditer(r"\d+(?:[.,]\d+)?", evidence)
    }
    for text in (response.explanation, response.proposal_text or ""):
        for match in re.finditer(r"\d+(?:[.,]\d+)?", text):
            if _number_token(match.group(0)) not in allowed_numbers:
                return False
    return True


def _number_token(value: str) -> str:
    return value.replace(",", ".")
