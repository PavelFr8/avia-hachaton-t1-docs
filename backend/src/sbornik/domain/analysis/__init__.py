"""Детерминированное сравнение утверждений и безопасные объяснения LLM."""

from __future__ import annotations

from dataclasses import dataclass, replace
import datetime as dt
import math
import re
from typing import Iterable

from pydantic import BaseModel

from sbornik.domain.analysis import filing
from sbornik.domain.analysis.dated_references import (
    dated_reference_evaluations,
    nonoperative_reference,
)
from sbornik.domain.analysis.definitions import definition_difference
from sbornik.domain.analysis.directives import directive_evaluations
from sbornik.domain.analysis.flight_schedules import schedule_reviews
from sbornik.domain.analysis.numeric_evidence import explain_exact_values
from sbornik.domain.analysis.observations import observation_evaluation
from sbornik.domain.analysis.proposals import proposal_for
from sbornik.domain.analysis.recommendations import recommend
from sbornik.domain.analysis.source_authority import (
    apply_source_instructions,
    review_disputed_priorities,
)
from sbornik.domain.analysis.within_document import sibling_pairs
from sbornik.domain.enums import (
    ClaimKind,
    ContradictionType,
    Dimension,
    DocStatus,
    FileFormat,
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
from sbornik.domain.extraction import measurements
from sbornik.domain.extraction.edition_dates import EDITION_NUMBER
from sbornik.domain.extraction.named_quantities import variant_relation
from sbornik.domain.extraction.nominal_obligations import (
    named_delegation,
    obligation_key,
    parent_event,
    PROCEDURE_METHOD,
)
from sbornik.domain.extraction.observations import OBSERVED
from sbornik.domain.extraction.passenger_terms import UNSPECIFIED_THRESHOLD
from sbornik.domain.extraction.subject_phrases import has_subject
from sbornik.domain.models import (
    AnalysisSettings,
    Claim,
    Constraint,
    Document,
    Finding,
    ParsedDocument,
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
    recommendation_text: str | None = None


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
    "па": ("pressure", 1.0),
    "kpa": ("pressure", 1_000.0),
    "кпа": ("pressure", 1_000.0),
    "MPa": ("pressure", 1_000_000.0),
    "mPa": ("pressure", 0.001),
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
    "износ",
)
_MEDIUM_WORDS = ("масса", "давление")


def analyze(
    documents: list[Document],
    claims: list[Claim],
    settings: AnalysisSettings,
    llm: LLMGateway | None,
    *,
    source_documents: Iterable[ParsedDocument] = (),
) -> list[Finding]:
    """Сравнивает пары утверждений без чтения sample-файлов и без LLM."""
    del llm
    documents_by_id = _enrich_documents_from_claims(
        documents, claims, settings.analysis_date
    )
    filing_authorities = filing.authority_evidence(
        claims, documents_by_id, settings.analysis_date
    )
    sources = {p.document.doc_id: p for p in source_documents}
    evaluations, covered_refs = dated_reference_evaluations(
        documents_by_id,
        claims,
        settings.analysis_date,
        sources,
    )
    evaluations.extend(
        directive_evaluations(documents_by_id, claims, settings.analysis_date)
    )
    evaluations.extend(schedule_reviews(claims))
    keys = {
        claim.claim_id: _claim_key(
            claim, comparison_quote(claim, documents_by_id.get(claim.doc_id))
        )
        for claim in claims
    }
    pairs = _candidate_pairs(claims, covered_refs, keys)

    issue_spans = {}
    for claim in claims:
        if claim.extraction_method != "rule:printed_edition":
            continue
        doc = documents_by_id.get(claim.doc_id)
        if doc is None or claim.value is None:
            continue
        matches = (
            claim.value.date_value == doc.version_date
            and claim.value.text == doc.edition
        )
        issue_spans[doc.doc_id] = claim.span if matches else None
    for claim_a, claim_b in pairs:
        evaluation = _evaluate_pair(
            claim_a,
            claim_b,
            documents_by_id,
            settings,
            filing_authorities,
            issue_spans,
        )
        if evaluation is not None:
            evaluations.append((claim_a, claim_b, evaluation))

    evaluations = apply_source_instructions(
        evaluations,
        documents_by_id,
        claims,
        settings.analysis_date,
        proposal_for,
    )
    evaluations = review_disputed_priorities(
        evaluations,
        documents_by_id,
        settings.analysis_date,
        lambda claim: keys.get(claim.claim_id),
        proposal_for,
    )
    known = {frozenset((a.claim_id, b.claim_id)) for a, b, _ in evaluations}
    for a, b in sibling_pairs(
        sources.values(), claims, keys, comparison_quote
    ):
        if frozenset((a.claim_id, b.claim_id)) in known:
            continue
        doc = documents_by_id[a.doc_id]
        if not _operative_document(doc, settings.analysis_date):
            continue
        result = _evaluate_pair(
            a, b, documents_by_id, settings, filing_authorities, issue_spans
        )
        if result is not None and result.verdict == Verdict.CONFLICT:
            evaluations.append((a, b, result))
    evaluations.sort(
        key=lambda item: (
            item[2].proposal is None,
            item[0].doc_id,
            item[0].span.start,
            item[1].doc_id,
            item[1].span.start,
        )
    )

    file_names = {
        doc_id: document.file_name
        for doc_id, document in documents_by_id.items()
    }
    findings: list[Finding] = []
    for index, (claim_a, claim_b, evaluation) in enumerate(
        evaluations, start=1
    ):
        finding = _to_finding(
            index=index,
            claim_a=claim_a,
            claim_b=claim_b,
            evaluation=evaluation,
            settings=settings,
        )
        recommendation = recommend(
            claim_a,
            claim_b,
            finding.verdict,
            finding.resolution,
            file_names,
        )
        findings.append(
            finding.model_copy(update={"recommendation": recommendation})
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
        document_labels = _evidence_document_labels(finding, documents)
        payload = _explanation_payload(finding, document_labels)
        try:
            response = llm.complete_json(
                LlmTask.EXPLANATION,
                "explain_v2",
                payload,
                ExplanationOutput,
            )
        except Exception:
            response = None

        if not isinstance(response, ExplanationOutput):
            explained.append(finding)
            continue
        response = _verified_response(response, finding, document_labels)
        if response is None:
            explained.append(finding)
            continue

        proposal = finding.proposal
        # A draft applies the structured replacement. Keep the same direction
        # and wording on screen even if the model swaps two genuine quotes.
        if (
            proposal is not None
            and proposal.replace_from is None
            and response.proposal_text
        ):
            proposal = proposal.model_copy(
                update={
                    "text": response.proposal_text,
                    "source": "llm",
                }
            )
        recommendation = finding.recommendation
        if recommendation is not None and response.recommendation_text:
            recommendation = recommendation.model_copy(
                update={
                    "text": response.recommendation_text,
                    "text_source": "llm",
                }
            )
        explained.append(
            finding.model_copy(
                update={
                    "explanation": response.explanation,
                    "explanation_source": "llm",
                    "llm_used": True,
                    "proposal": proposal,
                    "recommendation": recommendation,
                }
            )
        )
    return explained


def _candidate_pairs(
    claims: list[Claim], covered_refs, keys
) -> list[tuple[Claim, Claim]]:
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
        key = keys[claim.claim_id]
        if key is not None:
            groups.setdefault(key, []).append(claim)
        if not claim.entity_key and not claim.entity:
            procedure = obligation_key(claim)
            if procedure:
                groups.setdefault(
                    ("nominal_obligation", procedure), []
                ).append(claim)

    pairs: dict[frozenset[str], tuple[Claim, Claim]] = {}
    for key, group in groups.items():
        for index, claim_a in enumerate(group):
            for claim_b in group[index + 1 :]:
                if claim_a.doc_id == claim_b.doc_id:
                    continue
                if key[0] == "nominal_obligation" and (
                    not (claim_a.scope.evidence or claim_b.scope.evidence)
                    or claim_a.modality.force == claim_b.modality.force
                ):
                    continue
                if key[0] == "wording" and _repeated_generic_modality(
                    claim_a, claim_b
                ):
                    continue
                pair = _ordered_pair(claim_a, claim_b)
                pairs[frozenset((claim_a.claim_id, claim_b.claim_id))] = pair

    references = [
        claim for claim in ordered if claim.kind == ClaimKind.REFERENCE
    ]
    metadata = [claim for claim in ordered if _declares_replacement(claim)]
    for reference in references:
        for meta in metadata:
            if reference.doc_id == meta.doc_id:
                continue
            if _references_overlap(reference, meta, covered_refs):
                pair = _ordered_pair(reference, meta)
                pairs[frozenset((reference.claim_id, meta.claim_id))] = pair

    return sorted(
        pairs.values(),
        key=lambda pair: (
            keys[pair[0].claim_id] or (),
            pair[0].doc_id,
            pair[0].span.start,
            pair[1].doc_id,
            pair[1].span.start,
        ),
    )


def _repeated_generic_modality(left: Claim, right: Claim) -> bool:
    for claim in (left, right):
        if (
            claim.kind != ClaimKind.REQUIREMENT
            or not claim.modality
            or not claim.modality.explicit
            or claim.entity_key
            or claim.entity
            or claim.attribute_key
            or claim.attribute
            or claim.action
        ):
            return False
    return (
        left.modality.force == right.modality.force
        and left.modality.polarity == right.modality.polarity
    )


_INLINE_MARKUP = re.compile(
    r"(?<![\w\\])(?P<mark>\*\*|__|\*|_|`)(?=\S)"
    r"(?P<body>[^\r\n]+?)(?<=\S)(?P=mark)(?!\w)"
)


def comparison_quote(claim: Claim, document: Document | None) -> str:
    """Ignore paired Markdown emphasis in matching, keeping evidence exact."""
    quote = claim.span.quote
    if document and document.format == FileFormat.MD:
        return _INLINE_MARKUP.sub(r"\g<body>", quote)
    return quote


def _claim_key(claim: Claim, quote: str) -> tuple[str, ...] | None:
    if claim.extraction_method == PROCEDURE_METHOD:
        # Keep a qualified request separate from an unqualified one. These
        # phases contain the full event arguments, including equipment IDs.
        return (
            "procedure",
            claim.entity_key,
            claim.attribute_key,
            *claim.scope.phase,
        )
    if claim.extraction_method == "rule:operating_time_schedule":
        return None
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
        # Exact surrounding wording can identify the proposition even if
        # the extractor has no separate name for the object or action.
        raw = claim.value.raw if claim.value else None
        if claim.modality and claim.modality.explicit:
            raw = claim.modality.raw
        quote = _normalise(quote)
        slot = _normalise(raw or "")
        if slot and quote.count(slot) == 1:
            before, after = quote.split(slot)
            if has_subject(before + " " + after, entity, attribute):
                return (
                    "wording",
                    claim.kind,
                    claim.dimension,
                    entity,
                    attribute,
                    before,
                    after,
                )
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
    filing_authorities: dict,
    issue_spans: dict[str, Span | None],
) -> _Evaluation | None:
    if claim_a.kind == ClaimKind.REFERENCE:
        return _evaluate_reference(
            claim_a, claim_b, documents, settings.analysis_date
        )
    if claim_b.kind == ClaimKind.REFERENCE:
        return _evaluate_reference(
            claim_b, claim_a, documents, settings.analysis_date
        )

    document_a = documents.get(claim_a.doc_id)
    document_b = documents.get(claim_b.doc_id)
    if document_a is None or document_b is None:
        return None
    same_family = _same_family(document_a, document_b)
    issues = _printed_issues(document_a, document_b, issue_spans)
    if issues and issues[1].version_date > settings.analysis_date:
        return None
    if not same_family and any(
        doc.status == DocStatus.SUPERSEDED
        or (doc.effective_date and doc.effective_date > settings.analysis_date)
        for doc in (document_a, document_b)
    ):
        return None

    if (
        claim_a.extraction_method in measurements.METHODS
        or claim_b.extraction_method in measurements.METHODS
    ):
        return _evaluate_accepted_measurement(
            claim_a, claim_b, documents, settings
        )

    variant = variant_relation(claim_a, claim_b)
    if variant == "disjoint":
        evidence = [*claim_a.scope.evidence, *claim_b.scope.evidence]
        condition = " ".join(s.quote for s in evidence)
        result = _compatible_evaluation(
            claim_a,
            claim_b,
            ContradictionType.NUMERIC,
            Subtype.DISJOINT_SCOPE,
            condition,
            f"Условия требуют наличия и отсутствия признака. {condition}",
        )
        return replace(result, supporting_spans=evidence)
    scope_relation = variant or _scope_relation(claim_a, claim_b)
    if _special_scope(claim_a, claim_b, document_a, document_b):
        return _special_scope_evaluation(claim_a, claim_b)
    excluding_claim = _claim_excluding_other(claim_a, claim_b)
    if excluding_claim is not None:
        return _excluded_scope_evaluation(claim_a, claim_b, excluding_claim)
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

    if OBSERVED in (claim_a.extraction_method, claim_b.extraction_method):
        return observation_evaluation(claim_a, claim_b)

    document_a = documents[claim_a.doc_id]
    document_b = documents[claim_b.doc_id]
    if issues and _threshold_form_changed(claim_a, claim_b):
        return _threshold_edition_review(
            claim_a, claim_b, issues, issue_spans, settings
        )
    if claim_a.kind == ClaimKind.DEFINITION:
        return _evaluate_definition(
            claim_a,
            claim_b,
            document_a,
            document_b,
            settings,
        )
    if filing.mutually_exclusive(claim_a, claim_b):
        return _evaluate_filing(
            claim_a,
            claim_b,
            document_a,
            document_b,
            settings,
            filing_authorities,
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
    if (
        issues
        and result.verdict == Verdict.CONFLICT
        and claim_a.kind == claim_b.kind == ClaimKind.QUANTITY
    ):
        return _threshold_edition_review(
            claim_a, claim_b, issues, issue_spans, settings
        )
    resolved = _with_resolution(
        result,
        claim_a,
        claim_b,
        document_a,
        document_b,
        settings,
    )
    return explain_exact_values(resolved, claim_a, claim_b)


def _threshold_form_changed(left: Claim, right: Claim) -> bool:
    for qualitative, numeric in ((left, right), (right, left)):
        if (
            qualitative.kind == ClaimKind.REQUIREMENT
            and qualitative.value
            and qualitative.value.kind == ValueKind.TEXT
            and qualitative.value.text == UNSPECIFIED_THRESHOLD
            and numeric.kind == ClaimKind.QUANTITY
            and numeric.value
            and numeric.value.kind == ValueKind.RANGE
            and (
                numeric.value.low is not None or numeric.value.high is not None
            )
        ):
            return True
    return False


_COMPANY_LINE = re.compile(
    r'(?:ООО|ПАО|ОАО|ЗАО|АО|ФГУП|ГУП)\s+[«"„“].+[»"“”]', re.I
)
_QUOTES = str.maketrans({ch: '"' for ch in "«»„“”"})
_ISSUER_ROLES = {"издатель", "организация-издатель", "выпускающая организация"}


def _printed_publisher(document: Document) -> str | None:
    if document.header_span is None:
        return None
    explicit, unlabelled = set(), set()
    preceding_role = ""
    for line in document.header_span.quote.splitlines():
        prefix, colon, value = line.strip().partition(":")
        role = _normalise(prefix) if colon else preceding_role
        candidate = value.strip() if colon else prefix
        if _COMPANY_LINE.fullmatch(candidate):
            name = _normalise(candidate.translate(_QUOTES))
            if role in _ISSUER_ROLES:
                explicit.add(name)
            elif not role:
                unlabelled.add(name)
        preceding_role = role if colon and not value.strip() else ""
    names = explicit or unlabelled
    return next(iter(names)) if len(names) == 1 else None


def _printed_issues(doc_a, doc_b, issue_spans):
    # Older uploads may retain the running edition fields without its span.
    seen = doc_a.doc_id in issue_spans or doc_b.doc_id in issue_spans
    legacy = all(
        doc.header_span is None
        and doc.status == DocStatus.UNKNOWN
        and not doc.supersedes
        and doc.effective_date is None
        and re.fullmatch(
            r"(?:РД|СТП)\s+\d+(?:[-–./]\d+)+", doc.designation or "", re.I
        )
        for doc in (doc_a, doc_b)
    )
    if not (seen or legacy):
        return None
    if (
        doc_a.format != "pdf"
        or doc_b.format != "pdf"
        or not doc_a.designation
        or _normalise(doc_a.designation) != _normalise(doc_b.designation or "")
        or not doc_a.edition
        or not doc_b.edition
        or doc_a.edition == doc_b.edition
        or not doc_a.version_date
        or not doc_b.version_date
        or doc_a.version_date == doc_b.version_date
    ):
        return None
    return sorted((doc_a, doc_b), key=lambda doc: doc.version_date)


def _threshold_edition_review(claim_a, claim_b, issues, issue_spans, settings):
    earlier, later = issues
    publisher_a, publisher_b = map(_printed_publisher, issues)
    if publisher_a and publisher_b and publisher_a != publisher_b:
        return None
    if (
        not publisher_a
        or not publisher_b
        or any(not issue_spans.get(doc.doc_id) for doc in issues)
    ):
        return _insufficient_evaluation(
            claim_a,
            claim_b,
            Subtype.MISSING_METADATA,
            "Нужно подтвердить издателя и сведения об обоих изданиях.",
            ["сверить титульные листы и даты издания"],
        )
    if claim_a.scope.model_dump(exclude={"raw"}) != claim_b.scope.model_dump(
        exclude={"raw"}
    ):
        return _insufficient_evaluation(
            claim_a,
            claim_b,
            Subtype.UNRESOLVED_SCOPE,
            "Редакции указывают разные условия применения.",
            ["проверить применимость общего и частного требования"],
        )

    by_doc = {claim.doc_id: claim for claim in (claim_a, claim_b)}
    history = []
    for doc in issues:
        claim = by_doc[doc.doc_id]
        value = claim.value
        wording = (
            value.text if value.kind == ValueKind.TEXT else f"«{value.raw}»"
        )
        history.append(
            f"Издание {doc.edition} от {doc.version_date:%d.%m.%Y}: {wording}."
        )
    detail = " ".join(history)
    evaluation = _base_evaluation(
        claim_a,
        claim_b,
        Verdict.VERSION,
        Subtype.EDITION_CHANGE,
        ContradictionType.NUMERIC,
        "Изменилось числовое требование между изданиями.",
        detail,
        TraceOutcome.INFO,
    )
    explicit = _supersedes(later, earlier)
    confirmed = (
        later.status == DocStatus.ACTIVE
        and earlier.status == DocStatus.SUPERSEDED
    )
    effective = later.effective_date
    effective_now = (
        effective is not None and effective <= settings.analysis_date
    )
    support = [doc.header_span for doc in issues] + [
        issue_spans[doc.doc_id] for doc in issues
    ]
    if later.status not in {DocStatus.CANCELLED, DocStatus.SUPERSEDED} and (
        explicit
        and effective_now
        or confirmed
        and (not effective or effective_now)
    ):
        resolution = Resolution(
            rule=(
                RuleId.EXPLICIT_SUPERSEDE
                if explicit
                else RuleId.ACTIVE_EDITION
            ),
            winner_doc_id=later.doc_id,
            winner_claim_id=by_doc[later.doc_id].claim_id,
            reason=(
                "В новой редакции прямо указана замена прежней."
                if explicit
                else "Статусы редакций подтверждают действующий документ."
            ),
        )
        resolved = _version_evaluation(
            evaluation, claim_a, claim_b, resolution, earlier.doc_id, later
        )
        return replace(
            resolved,
            finding_type=ContradictionType.NUMERIC,
            explanation=detail,
            supporting_spans=support,
        )
    resolution = Resolution(
        rule=RuleId.EXPERT,
        requires_expert=True,
        reason=detail
        + " Сверьте основание применимости редакции на дату анализа.",
    )
    trace = [
        (
            step.model_copy(
                update={
                    "detail": f"Общий издатель и шифр {earlier.designation}."
                }
            )
            if step.code == "edition"
            else step
        )
        for step in evaluation.rule_trace
    ]
    return replace(
        evaluation,
        resolution=resolution,
        rule_trace=trace + _resolution_trace(resolution),
        supporting_spans=support,
    )


def _evaluate_filing(
    claim_a, claim_b, document_a, document_b, settings, filing_authorities
):
    reason = "Единственному подлиннику назначены два места хранения"
    discrepancy = _base_evaluation(
        claim_a,
        claim_b,
        Verdict.CONFLICT,
        Subtype.INCOMPATIBLE,
        ContradictionType.MODALITY,
        reason,
        f"{reason}: «{claim_a.value.text}» и «{claim_b.value.text}».",
        TraceOutcome.FAIL,
    )
    discrepancy = replace(discrepancy, severity=Severity.MEDIUM)
    parties = frozenset((document_a.designation, document_b.designation))
    evidence = [
        span
        for span in filing_authorities.get(parties, ())
        if span.doc_id not in {claim_a.doc_id, claim_b.doc_id}
    ]
    if evidence:
        resolution = Resolution(
            rule=RuleId.EXPERT,
            requires_expert=True,
            reason="Документ-основание устанавливает равную силу "
            "предписаний. Нужно решение ответственного о месте хранения.",
        )
        return replace(
            discrepancy,
            resolution=resolution,
            explanation=discrepancy.explanation + " " + resolution.reason,
            supporting_spans=evidence,
            rule_trace=discrepancy.rule_trace + _resolution_trace(resolution),
        )
    return _with_resolution(
        discrepancy, claim_a, claim_b, document_a, document_b, settings
    )


def _declares_replacement(claim: Claim) -> bool:
    return claim.kind == ClaimKind.METADATA and claim.extraction_method in {
        "rule:header_supersedes",
        "rule:body_supersedes",
    }


def _enrich_documents_from_claims(
    documents: list[Document], claims: list[Claim], day: dt.date
) -> dict[str, Document]:
    """Восстанавливает минимум метаданных из разобранной шапки документа."""
    result = {document.doc_id: document for document in documents}
    for metadata in claims:
        if not _declares_replacement(metadata):
            continue
        successor = result.get(metadata.doc_id)
        if successor is None or not _operative_document(successor, day):
            continue
        for reference in metadata.references:
            previous = result.get(reference.target_doc_id or "")
            if previous is None:
                previous = next(
                    (
                        document
                        for document in result.values()
                        if _normalise(document.designation or "")
                        == _normalise(reference.designation)
                        and document.edition == reference.edition
                    ),
                    None,
                )
            if previous is None:
                continue
            successor_updates: dict[str, object] = {
                "designation": successor.designation or reference.designation,
                "supersedes": list(
                    dict.fromkeys(successor.supersedes + [reference.raw])
                ),
                "status": (
                    successor.status
                    if successor.status != DocStatus.UNKNOWN
                    else DocStatus.ACTIVE
                ),
            }
            result[successor.doc_id] = successor.model_copy(
                update=successor_updates
            )
            result[previous.doc_id] = previous.model_copy(
                update={
                    "designation": previous.designation
                    or reference.designation,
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
    difference = definition_difference(text_a, text_b)
    if difference == "":
        return None
    if not difference or claim_a.scope.raw != claim_b.scope.raw:
        reason = (
            "Требуется установить, различаются ли критерии определения "
            "в одинаковых условиях."
        )
        result = _insufficient_evaluation(
            claim_a,
            claim_b,
            Subtype.INCOMPARABLE_BASIS,
            reason,
            ["подтвердить смысл и область применения определений"],
        )
        return replace(result, finding_type=ContradictionType.TERMINOLOGY)
    result = _base_evaluation(
        claim_a,
        claim_b,
        Verdict.CONFLICT,
        Subtype.DEFINITION_DIFFERS,
        ContradictionType.TERMINOLOGY,
        difference,
        f"Определения термина «{claim_a.term}» различаются. {difference}",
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
    decisive = "Одинаковое действие одновременно предписано и запрещено"
    explanation = "Одинаковое действие имеет несовместимую модальность"
    evidence = []
    conditions = []
    if (
        modality_a.polarity == Polarity.NEGATIVE
        or modality_b.polarity == Polarity.NEGATIVE
    ):
        decisive = (
            "Один пункт требует выполнить действие, "
            "другой разрешает его пропустить"
        )
        explanation = decisive
        if (
            claim_a.extraction_method
            == claim_b.extraction_method
            == PROCEDURE_METHOD
        ):
            key = claim_a.action
            conditions = [v[:1].lower() + v[1:] for v in claim_a.scope.raw]
        else:
            key = obligation_key(claim_a)
            if key and key != obligation_key(claim_b):
                key = None
        if key:
            evidence = [*claim_a.scope.evidence, *claim_b.scope.evidence]
            if not conditions:
                conditions = [parent_event(s.quote) for s in evidence]
            if conditions:
                decisive += ". Общее условие — " + ", ".join(
                    dict.fromkeys(conditions)
                )
            explanation = (
                f"Обе формулировки описывают одно действие «{key}». "
                "Один пункт требует его выполнить, другой разрешает пропустить"
            )
    result = _base_evaluation(
        claim_a,
        claim_b,
        Verdict.CONFLICT,
        Subtype.MODALITY_CLASH,
        ContradictionType.MODALITY,
        decisive,
        explanation,
        TraceOutcome.FAIL,
    )
    result = _with_resolution(
        replace(result, supporting_spans=evidence),
        claim_a,
        claim_b,
        document_a,
        document_b,
        settings,
    )
    if conditions and result.verdict == Verdict.CONFLICT:
        trace = [
            (
                step.model_copy(
                    update={"detail": decisive, "outcome": TraceOutcome.PASS}
                )
                if step.code == "scope"
                else step
            )
            for step in result.rule_trace
        ]
        return replace(result, decisive_condition=decisive, rule_trace=trace)
    return result


def _evaluate_accepted_measurement(
    claim_a: Claim,
    claim_b: Claim,
    documents: dict[str, Document],
    settings: AnalysisSettings,
) -> _Evaluation | None:
    limit, observation = claim_a, claim_b
    if claim_b.extraction_method == measurements.LIMIT:
        limit, observation = claim_b, claim_a
    if not measurements.accepted_difference_exceeds(limit, observation):
        return None
    document = documents[limit.doc_id]
    if document.status in (DocStatus.SUPERSEDED, DocStatus.CANCELLED) or (
        document.effective_date
        and document.effective_date > settings.analysis_date
    ):
        return None
    cap = limit.value.base_high
    delta = observation.value.base_low
    unit = limit.value.base_unit
    operator = ">" if delta > cap else "="
    comparison = f"{delta} {unit} {operator} {cap} {unit}".replace(".", ",")
    detail = (
        f"Показания «{observation.value.raw}». Модуль разности: {comparison}. "
        "Предел нарушен, хотя в журнале записан допуск."
    )
    evaluation = _base_evaluation(
        claim_a,
        claim_b,
        Verdict.CONFLICT,
        Subtype.INCOMPATIBLE,
        ContradictionType.NUMERIC,
        detail,
        detail,
        TraceOutcome.FAIL,
    )
    resolution = Resolution(
        rule=RuleId.EXPERT,
        requires_expert=True,
        reason="Решение о допуске требует проверки по журналу измерений.",
    )
    return replace(
        evaluation,
        severity=Severity.HIGH,
        resolution=resolution,
        rule_trace=evaluation.rule_trace + _resolution_trace(resolution),
        proposal=Proposal(
            text=(
                "Сохранить оба исходных показания. Пересмотреть решение о "
                "допуске, повторить измерение и записать результат контроля."
            ),
            target_doc_id=observation.doc_id,
            target_clause=observation.span.clause,
        ),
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

    bases = {value_a.base_unit, value_b.base_unit}
    if "business_day" in bases and len(bases) > 1:
        return _insufficient_evaluation(
            claim_a,
            claim_b,
            Subtype.INCOMPARABLE_BASIS,
            "Рабочие и календарные дни требуют производственного календаря",
            ["указать календарь и дату начала срока"],
        )
    if (
        value_a.base_unit
        and value_b.base_unit
        and value_a.base_unit != value_b.base_unit
    ):
        return _insufficient_evaluation(
            claim_a,
            claim_b,
            Subtype.INCOMPARABLE_BASIS,
            f"Для единиц {value_a.unit} и {value_b.unit} не задан общий базис",
            ["уточнить единицы или основание для пересчёта"],
        )

    interval_a = _interval(value_a)
    interval_b = _interval(value_b)
    if interval_a is None or interval_b is None:
        return None
    units_differ = _units_differ(value_a, value_b)
    finding_type = (
        ContradictionType.UNITS if units_differ else _value_type(claim_a)
    )
    if _interval_equal(interval_a, interval_b, value_a, value_b):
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

    if _disjoint_intervals(interval_a, interval_b, value_a, value_b):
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


def _operative_document(document: Document, day: dt.date) -> bool:
    start = document.effective_date or document.version_date
    return document.status not in {
        DocStatus.SUPERSEDED,
        DocStatus.CANCELLED,
    } and (start is None or start <= day)


def _evaluate_reference(
    reference: Claim,
    metadata: Claim,
    documents: dict[str, Document],
    day: dt.date,
) -> _Evaluation | None:
    if metadata.kind != ClaimKind.METADATA or nonoperative_reference(
        reference.span.quote
    ):
        return None
    reference_data = _matching_reference(reference, metadata)
    if reference_data is None:
        return None
    target_doc = documents.get(reference_data.target_doc_id or "")
    if target_doc is None:
        target_doc = next(
            (
                document
                for document in documents.values()
                if _normalise(document.designation or "")
                == _normalise(reference_data.designation)
                and document.edition == reference_data.edition
            ),
            None,
        )
    successor = documents.get(metadata.doc_id)
    citing = documents.get(reference.doc_id)
    if target_doc is None or successor is None or citing is None:
        return None
    if not _operative_document(citing, day) or not _operative_document(
        successor, day
    ):
        return None
    if not _is_successor(successor, target_doc):
        return None

    if not successor.edition:
        reason = (
            "Замена редакции указана явно. Номер действующей редакции "
            "отсутствует."
        )
        result = _base_evaluation(
            reference,
            metadata,
            Verdict.VERSION,
            Subtype.OUTDATED_REFERENCE,
            ContradictionType.REFERENCE,
            reason,
            reason,
            TraceOutcome.INFO,
        )
        return replace(
            result,
            stale_edition_of=target_doc.doc_id,
            resolution=Resolution(
                rule=RuleId.EXPERT,
                requires_expert=True,
                reason=reason,
                missing_data=["номер редакции документа, введённого взамен"],
            ),
        )
    return _replacement_evaluation(
        reference, reference_data, target_doc, successor
    )


def _replacement_evaluation(
    reference,
    reference_data,
    target_doc,
    successor,
    *,
    prior_declaration=None,
    effective_date=None,
):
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
    replace_to = f"{reference_data.designation} (редакция {target_edition})"
    condition = (
        f"{successor.designation or successor.file_name}: документ "
        f"введён взамен редакции {reference_data.edition or '?'}"
    )
    if effective_date is not None:
        condition += f" с {effective_date:%d.%m.%Y}"
        resolution = resolution.model_copy(update={"reason": condition})
        match = EDITION_NUMBER.search(replace_from)
        if match:
            replace_to = (
                replace_from[: match.start(1)]
                + target_edition
                + replace_from[match.end(1) :]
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
        decisive_condition=condition,
        rule_trace=trace,
        resolution=resolution,
        proposal=proposal,
        explanation=(
            f"Ссылка на редакцию {reference_data.edition or '?'} устарела. "
            f"Действует редакция {target_edition}."
        ),
        supporting_spans=[
            s for s in (prior_declaration, support) if s is not None
        ],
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

    if document_a.doc_id == document_b.doc_id:
        reason = (
            "Оба пункта относятся к одной редакции одного документа. "
            "Эксперту нужно выбрать согласованную формулировку."
        )
        resolution = Resolution(
            rule=RuleId.EXPERT, requires_expert=True, reason=reason
        )
        return replace(
            evaluation,
            resolution=resolution,
            proposal=None,
            explanation=f"{evaluation.explanation} {reason}",
            rule_trace=evaluation.rule_trace + _resolution_trace(resolution),
        )

    same_family = _same_family(document_a, document_b)
    content_differs = _claim_content_differs(claim_a, claim_b)
    if (
        same_family
        and content_differs
        and document_a.edition != document_b.edition
    ):
        winner = _active_edition(
            document_a, document_b, settings.analysis_date
        )
        if winner is not None:
            stale = (
                document_b
                if winner.doc_id == document_a.doc_id
                else document_a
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
    proposal = proposal_for(claim_a, claim_b, resolution)
    explanation = _explanation_for(evaluation, resolution)
    return _Evaluation(
        verdict=evaluation.verdict,
        subtype=evaluation.subtype,
        finding_type=evaluation.finding_type,
        severity=evaluation.severity,
        decisive_condition=_decisive_condition(
            evaluation, document_a, document_b, resolution
        ),
        rule_trace=evaluation.rule_trace + _resolution_trace(resolution),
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
        stale_claim.value.raw if stale_claim.value else stale_claim.span.quote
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
    trace = [
        (
            step.model_copy(
                update={"detail": "Сопоставлены две редакции одного документа"}
            )
            if step.code == "edition"
            else step
        )
        for step in evaluation.rule_trace
    ] + [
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
        severity=None,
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
        named = named_delegation(delegation.raw)
        if named:
            kind, title, mode = named
            if (
                specific.scope.unresolved
                or general.scope.unresolved
                or specific_document.doc_type != kind
                or (specific_document.title or "").casefold() != title
                or specific.scope.mode != [mode]
            ):
                continue
        if _scope_has_condition(specific.scope):
            return True
    return False


def _special_scope_evaluation(claim_a: Claim, claim_b: Claim) -> _Evaluation:
    detail = "Частное требование действует в делегированной области"
    explanation = (
        "Общий документ разрешает регламенту установить отдельное условие"
    )
    finding_type = _value_type(claim_a)
    if claim_a.kind == claim_b.kind == ClaimKind.REQUIREMENT:
        finding_type = ContradictionType.MODALITY
        for claim in (claim_a, claim_b):
            delegation = claim.scope.delegation
            named = named_delegation(delegation.raw) if delegation else None
            if named:
                _, title, mode = named
                detail = f"Установлено исключение для режима {mode}"
                explanation = (
                    f"В режиме {mode} действует исключение, которое вводит "
                    f"«{title}» по прямому разрешению общего документа. "
                    "В остальных случаях действует общее требование."
                )
    result = _compatible_evaluation(
        claim_a,
        claim_b,
        finding_type,
        Subtype.SPECIAL_SCOPE,
        detail,
        explanation,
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


def _claim_excluding_other(claim_a: Claim, claim_b: Claim) -> Claim | None:
    """Return the claim whose «кроме …» names the other claim's condition."""
    for general, specific in ((claim_a, claim_b), (claim_b, claim_a)):
        exception_text = general.scope.exception
        if not exception_text:
            continue
        specific_conditions = (
            specific.scope.aircraft
            + specific.scope.engine
            + specific.scope.mode
            + specific.scope.environment
            + specific.scope.phase
        )
        if any(
            _mentions(exception_text, condition)
            for condition in specific_conditions
        ):
            return general
    return None


def _mentions(text: str, value: str) -> bool:
    # «RRJ-95» must not match inside «RRJ-95LR».
    pattern = rf"(?<![\w-]){re.escape(_normalise(value))}(?![\w-])"
    return re.search(pattern, _normalise(text)) is not None


def _excluded_scope_evaluation(
    claim_a: Claim,
    claim_b: Claim,
    excluding_claim: Claim,
) -> _Evaluation:
    exception_text = excluding_claim.scope.exception
    detail = (
        f"Общее требование содержит оговорку «{exception_text}»"
        " — частный случай из него исключён"
    )
    result = _compatible_evaluation(
        claim_a,
        claim_b,
        _value_type(claim_a),
        Subtype.SPECIAL_SCOPE,
        detail,
        "Частное требование действует в исключённой из общего правила "
        "области",
    )
    return replace(
        result,
        resolution=Resolution(
            rule=RuleId.SPECIAL_SCOPE,
            reason="Документ сам устанавливает исключение для этого случая",
        ),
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


def _scope_detail(claim_a: Claim, claim_b: Claim) -> str:
    conditions = []
    for claim in (claim_a, claim_b):
        scope = claim.scope
        conditions.extend(
            scope.raw
            or (
                scope.aircraft
                + scope.engine
                + scope.mode
                + scope.environment
                + scope.phase
                + ([scope.exception] if scope.exception else [])
            )
        )
    if conditions:
        return "Условия применения: " + "; ".join(dict.fromkeys(conditions))
    return "Условия не указаны ни в одном пункте"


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
        high = _convert(constraint.high, constraint.unit, constraint.base_unit)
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
    left: tuple[float, float],
    right: tuple[float, float],
    a: Constraint,
    b: Constraint,
) -> bool:
    return (
        _close(left[0], right[0])
        and _close(left[1], right[1])
        and a.low_inclusive == b.low_inclusive
        and a.high_inclusive == b.high_inclusive
    )


def _close(left: float, right: float) -> bool:
    if math.isinf(left) or math.isinf(right):
        return left == right
    return math.isclose(left, right, rel_tol=0.005, abs_tol=1e-9)


def _disjoint_intervals(left, right, a, b):
    for upper, lower, closed in (
        (left[1], right[0], a.high_inclusive and b.low_inclusive),
        (right[1], left[0], b.high_inclusive and a.low_inclusive),
    ):
        if upper < lower and not _close(upper, lower):
            return True
        if not closed and math.isclose(
            upper, lower, rel_tol=1e-12, abs_tol=0.0
        ):
            return True
    return False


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
    detail = f"Пределы различаются: «{left.raw}» и «{right.raw}»."
    lower_a = (interval_left[0], not left.low_inclusive)
    lower_b = (interval_right[0], not right.low_inclusive)
    upper_a = (interval_left[1], left.high_inclusive)
    upper_b = (interval_right[1], right.high_inclusive)
    if lower_b <= lower_a and upper_a <= upper_b:
        return f"{detail} Более строгое требование — «{left.raw}»"
    if lower_a <= lower_b and upper_b <= upper_a:
        return f"{detail} Более строгое требование — «{right.raw}»"
    return f"{detail} Интервалы частично пересекаются."


def _value_type(claim: Claim) -> ContradictionType:
    # An interval between maintenance actions can be expressed in accumulated
    # hours/cycles or by reference to a table. A component's service life
    # expressed in the very same unit is a numeric limit.
    schedule = (
        (claim.attribute or "")
        .casefold()
        .startswith(("интервал ", "периодичность "))
    )
    if schedule and claim.dimension in {
        Dimension.NONE,
        Dimension.FLIGHT_HOURS,
        Dimension.FLIGHT_CYCLES,
        Dimension.LANDINGS,
    }:
        return ContradictionType.DATES
    if claim.dimension in {Dimension.CALENDAR_TIME, Dimension.DATE} or (
        claim.value and claim.value.periodic
    ):
        return ContradictionType.DATES
    return ContradictionType.NUMERIC


def _modality_conflict(
    force_a: Force,
    polarity_a: Polarity,
    force_b: Force,
    polarity_b: Polarity,
) -> bool:
    if {force_a, force_b} == {Force.MUST_NOT, Force.MAY} and (
        polarity_a == polarity_b == Polarity.POSITIVE
    ):
        return True

    def prohibited(force: Force, polarity: Polarity) -> bool:
        return force == Force.MUST_NOT or (
            force == Force.MAY and polarity == Polarity.NEGATIVE
        )

    def required(force: Force, polarity: Polarity) -> bool:
        return force == Force.MUST and polarity == Polarity.POSITIVE

    return (
        required(force_a, polarity_a) and prohibited(force_b, polarity_b)
    ) or (required(force_b, polarity_b) and prohibited(force_a, polarity_a))


def _resolve_priority(
    document_a: Document,
    document_b: Document,
    claim_a: Claim,
    claim_b: Claim,
    settings: AnalysisSettings,
) -> Resolution:
    unknown_levels = [
        f"уровень документа «{_doc_label(document)}»"
        for document in (document_a, document_b)
        if document.priority_level is None
    ]
    if unknown_levels:
        return Resolution(
            rule=RuleId.EXPERT,
            requires_expert=True,
            reason="Для выбора по иерархии нужно указать уровень документов",
            missing_data=unknown_levels,
        )
    if document_a.priority_level != document_b.priority_level:
        winner, lower = sorted(
            (document_a, document_b), key=lambda doc: doc.priority_level
        )
        winner_claim = (
            claim_a if winner.doc_id == document_a.doc_id else claim_b
        )
        return Resolution(
            rule=RuleId.HIERARCHY,
            winner_doc_id=winner.doc_id,
            winner_claim_id=winner_claim.claim_id,
            reason=(
                f"«{_doc_label(winner)}» (уровень {winner.priority_level}) "
                f"имеет приоритет перед «{_doc_label(lower)}» "
                f"(уровень {lower.priority_level})"
            ),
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
            detail=_scope_detail(claim_a, claim_b),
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
        TraceOutcome.INFO if resolution.requires_expert else TraceOutcome.PASS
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
        if resolution.missing_data:
            return (
                resolution.reason + ": " + ", ".join(resolution.missing_data)
            )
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
    if evaluation.subtype == Subtype.UNRESOLVED_SCOPE or (
        claim_a.scope.unresolved or claim_b.scope.unresolved
    ):
        scope = 0.7
    elif evaluation.subtype in {
        Subtype.DISJOINT_SCOPE,
        Subtype.SPECIAL_SCOPE,
    } or (
        _scope_has_condition(claim_a.scope)
        and _scope_has_condition(claim_b.scope)
    ):
        scope = 1.0
    else:
        scope = 0.9
    check = evaluation.check_confidence
    if evaluation.finding_type == ContradictionType.TERMINOLOGY:
        check = min(check, 0.8)
    confidence_parts = {
        "extraction": extraction,
        "scope": scope,
        "check": check,
    }
    confidence = round(extraction * scope * check, 4)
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
        (
            claim.span.quote
            if claim.extraction_method == "rule:period_from_action"
            else claim.attribute or ""
        )
        + " "
        + (claim.value.raw if claim.value else "")
        for claim in (claim_a, claim_b)
    ).casefold()
    # Pressure is normally medium. A brake circuit is safety critical.
    if "давлени" in text and any(
        "тормозной систем" in claim.span.quote.casefold()
        for claim in (claim_a, claim_b)
    ):
        return Severity.HIGH
    if any(word in text for word in _HIGH_WORDS):
        return Severity.HIGH
    if any(word in text for word in _MEDIUM_WORDS):
        return Severity.MEDIUM
    return Severity.LOW


def _same_family(left: Document, right: Document) -> bool:
    if not left.designation or not right.designation:
        return False
    if _normalise(left.designation) != _normalise(right.designation):
        return False
    left_name, right_name = _printed_publisher(left), _printed_publisher(right)
    return not (left_name and right_name and left_name != right_name)


def _active_edition(
    left: Document,
    right: Document,
    analysis_date: dt.date,
) -> Document | None:
    candidates = [
        document
        for document in (left, right)
        if document.status != DocStatus.CANCELLED
        and (document.effective_date or document.version_date or dt.date.min)
        <= analysis_date
    ]
    if not candidates:
        return None
    active = [
        document
        for document in candidates
        if document.status == DocStatus.ACTIVE
    ]
    return max(
        active or candidates,
        key=lambda document: (
            document.effective_date or document.version_date or dt.date.min,
            document.edition or "",
        ),
    )


def _explicit_successor(left: Document, right: Document) -> Document | None:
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
        _normalise(f"{previous.designation} редакция {previous.edition}"),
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
        if (
            left_interval
            and right_interval
            and not _interval_equal(
                left_interval, right_interval, left.value, right.value
            )
        ):
            return True
    return left.span.quote != right.span.quote


def _references_overlap(left: Claim, right: Claim, covered_refs) -> bool:
    left_refs = {
        (ref.designation, ref.edition)
        for ref in left.references
        if (left.claim_id, ref.designation, ref.edition) not in covered_refs
    }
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
            "line": (
                header.line + header.quote.count("\n", 0, match.start())
                if header.line is not None
                else None
            ),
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
    # The SI prefixes M and m differ by nine orders of magnitude.
    spelling = value.strip()
    if spelling in {"МПа", "MPa"}:
        return "MPa"
    if spelling in {"мПа", "mPa"}:
        return "mPa"
    return _normalise(value).replace(".", "")


def _evidence_document_labels(
    finding: Finding, documents: list[Document]
) -> dict[str, str]:
    involved = {finding.claim_a.doc_id, finding.claim_b.doc_id}
    involved.update(span.doc_id for span in finding.supporting_spans)
    return {
        document.doc_id: document.designation or document.file_name
        for document in documents
        if document.doc_id in involved
    }


def _explanation_payload(
    finding: Finding, document_labels: dict[str, str]
) -> dict[str, object]:
    return {
        "verdict": finding.verdict.value,
        "type": finding.type.value,
        "rule": (
            finding.resolution.rule.value if finding.resolution.rule else None
        ),
        "decisive_condition": finding.decisive_condition,
        "baseline_explanation": finding.explanation,
        "documents": document_labels,
        "claims": [
            {
                "doc_id": claim.doc_id,
                "clause": claim.span.clause,
                "quote": claim.span.quote,
                "entity": claim.entity,
                "attribute": claim.attribute,
                "raw_value": claim.value.raw if claim.value else None,
            }
            for claim in (finding.claim_a, finding.claim_b)
        ],
        "supporting_spans": [
            {"doc_id": span.doc_id, "clause": span.clause, "quote": span.quote}
            for span in finding.supporting_spans
        ],
        "proposal": (
            finding.proposal.model_dump() if finding.proposal else None
        ),
        "recommendation": (
            finding.recommendation.text if finding.recommendation else None
        ),
    }


def _verified_response(
    response: ExplanationOutput,
    finding: Finding,
    document_labels: dict[str, str],
) -> ExplanationOutput | None:
    spans = [
        finding.claim_a.span,
        finding.claim_b.span,
        *finding.supporting_spans,
    ]
    evidence = " ".join(
        [
            *(span.quote for span in spans),
            finding.decisive_condition,
            finding.explanation,
            finding.proposal.text if finding.proposal else "",
            finding.recommendation.text if finding.recommendation else "",
        ]
    )
    evidence_terms = _topic_terms(evidence)
    clauses_by_label: dict[str, set[str]] = {}
    for span in spans:
        label = document_labels.get(span.doc_id, "")
        clauses = clauses_by_label.setdefault(label, set())
        if span.clause:
            clauses.add(span.clause)
    all_clauses = {span.clause for span in spans if span.clause}
    labels = sorted(
        (s for s in clauses_by_label if any(c.isalpha() for c in s)),
        key=len,
        reverse=True,
    )
    names = "|".join(re.escape(label) for label in labels) or "(?!)"
    label_pattern = rf"(?<![\w-])(?:{names})(?![\w-]|[.,]\d)"
    designation = re.compile(label_pattern)
    clause_ref = re.compile(
        rf"(?:(?P<label>{label_pattern})[\s,]*)?"
        r"(?<!\w)(?i:п\.\s*|пункт(?:е|а|у|ом)?\s+)"
        r"(?P<clause>\d+(?:\.\d+)*)(?!\w|\.\d)"
    )

    def content_numbers(text: str) -> set[str]:
        return _numbers(designation.sub(" ", clause_ref.sub(" ", text)))

    allowed_numbers = content_numbers(evidence)
    recommendation_text = (
        response.recommendation_text if finding.recommendation else None
    )
    texts = [response.explanation]
    if response.proposal_text:
        texts.append(response.proposal_text)
    if recommendation_text:
        texts.append(recommendation_text)
    for index, text in enumerate(texts):
        if len(re.findall(r"[а-яё]{2,}", text, re.IGNORECASE)) < 2:
            return None
        if _RESPONSE_FORMAT_COMMENT.search(text):
            return None
        if not evidence_terms.intersection(_topic_terms(text)):
            return None
        for ref in clause_ref.finditer(text):
            permitted = clauses_by_label.get(ref["label"], all_clauses)
            if ref["clause"] not in permitted:
                return None
        if not content_numbers(text).issubset(allowed_numbers):
            return None
        text = _restore_quote_case(text, spans)
        for match in _QUOTED_TEXT.finditer(text):
            direct_quote = match.group()[1:-1]
            if not any(direct_quote in span.quote for span in spans):
                return None
        texts[index] = text
    checked = iter(texts[1:])
    return ExplanationOutput(
        explanation=texts[0],
        proposal_text=next(checked) if response.proposal_text else None,
        recommendation_text=(next(checked) if recommendation_text else None),
    )


_RESPONSE_FORMAT_COMMENT = re.compile(
    r"\b(?:формат\w*|схем\w*|только|верн\w*|вот)\s+json\b"
    r"|\bjson[- ]?схем\w*|\b(?:payload|промпт\w*)\b",
    re.IGNORECASE,
)
_QUOTED_TEXT = re.compile(r'«[^«»]+»|“[^“”]+”|"[^"\n]+"')


def _restore_quote_case(text: str, spans: list[Span]) -> str:
    def restore(match: re.Match[str]) -> str:
        raw = match.group()
        quote = raw[1:-1]
        if any(quote in span.quote for span in spans):
            return raw
        corrected = quote[0].swapcase() + quote[1:]
        if any(corrected in span.quote for span in spans):
            return raw[0] + corrected + raw[-1]
        return raw

    return _QUOTED_TEXT.sub(restore, text)


def _topic_terms(text: str) -> set[str]:
    # Сопоставляем и разные окончания: «зазор», «зазоре».
    words = re.findall(r"[а-яёa-z]{4,}", text.lower().replace("ё", "е"))
    return {word[:5] for word in words}


def _numbers(text: str) -> set[str]:
    # Дефис в обозначении КК-7 не означает отрицательное число.
    values = re.findall(r"(?:(?<!\w)[+−-])?\d+(?:[.,]\d+)?", text)
    return {value.replace(",", ".").replace("−", "-") for value in values}
