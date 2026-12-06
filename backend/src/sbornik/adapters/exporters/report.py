"""Общее содержание отчёта для экспорта HTML и DOCX. Владелец — Максим.

Здесь только перевод моделей в подписи для человека. Вердикт, правило и
победителя вычисляет анализ; отчёт их не меняет.
"""

from dataclasses import dataclass
import datetime as dt

from sbornik.application.requirement_groups import (
    RequirementGroup,
    review_requirement_groups,
)
from sbornik.domain.enums import (
    ContradictionType,
    DecisionAction,
    DocType,
    RuleId,
    Severity,
    Subtype,
    Verdict,
)
from sbornik.domain.models import (
    AnalysisRun,
    Claim,
    Decision,
    Document,
    Finding,
    Span,
)

DISCLAIMER = (
    "Материал для проверки экспертом, а не официальное заключение. "
    "Вердикт и правило вычислены кодом по правилам раздела 6 задания; "
    "окончательное решение принимает эксперт."
)

VERDICT_LABELS = {
    Verdict.CONFLICT: "Противоречие",
    Verdict.COMPATIBLE: "Не противоречие",
    Verdict.VERSION: "Редакция",
    Verdict.INSUFFICIENT_DATA: "Не хватает данных",
    Verdict.ANOMALY: "Ошибка в документе",
}

SUBTYPE_LABELS = {
    Subtype.INCOMPATIBLE: "требования несовместимы",
    Subtype.LIMITS_DIFFER: "разные пределы",
    Subtype.MODALITY_CLASH: "обязательно против «допускается не»",
    Subtype.DEFINITION_DIFFERS: "разные определения термина",
    Subtype.EQUAL_AFTER_CONVERSION: "равны после пересчёта единиц",
    Subtype.DISJOINT_SCOPE: "разные условия применения",
    Subtype.SPECIAL_SCOPE: "частное требование в своей области",
    Subtype.MODALITY_COMPATIBLE: "модальности совместимы",
    Subtype.EDITION_CHANGE: "смена редакции",
    Subtype.OUTDATED_REFERENCE: "ссылка на заменённую редакцию",
    Subtype.UNRESOLVED_SCOPE: "условия применения не определены",
    Subtype.INCOMPARABLE_BASIS: "несопоставимые основания",
    Subtype.EXTERNAL_REFERENCE: "нужен внешний документ",
    Subtype.MISSING_METADATA: "нет метаданных документа",
    Subtype.DIMENSION_ERROR: "ошибка размерности",
}

TYPE_LABELS = {
    ContradictionType.NUMERIC: "Числовое значение",
    ContradictionType.UNITS: "Единицы измерения",
    ContradictionType.DATES: "Даты и сроки",
    ContradictionType.TERMINOLOGY: "Терминология",
    ContradictionType.REFERENCE: "Ссылки на редакции",
    ContradictionType.MODALITY: "Логика требований",
}

SEVERITY_LABELS = {
    Severity.HIGH: "высокая",
    Severity.MEDIUM: "средняя",
    Severity.LOW: "низкая",
}

RULE_LABELS = {
    RuleId.ACTIVE_EDITION: "R1 · действующая редакция на дату анализа",
    RuleId.EXPLICIT_SUPERSEDE: "R2 · явная замена документа",
    RuleId.SPECIAL_SCOPE: "R3 · частное требование в своей области",
    RuleId.HIERARCHY: "R4 · иерархия: норматив > стандарт > регламент",
    RuleId.EXPLICIT_LINK: "R5 · явно указанная связь документов",
    RuleId.EXPERT: "R6 · правила не дают ответа — решение эксперта",
    RuleId.NEWER_VERSION: "более поздняя редакция (флаг конфигурации)",
}

DECISION_LABELS = {
    DecisionAction.ACCEPT: "Принято",
    DecisionAction.REJECT: "Отклонено",
    DecisionAction.EDIT: "Изменено",
}

DOC_TYPE_LABELS = {
    DocType.NORMATIVE: "норматив",
    DocType.STANDARD: "стандарт",
    DocType.REGULATION: "регламент",
    DocType.INSTRUCTION: "инструкция",
    DocType.NOTICE: "извещение",
    DocType.DRAWING: "чертёж",
    DocType.OTHER: "другое",
}

OUTCOME_LABELS = {"pass": "✓", "fail": "✗", "info": "i"}


@dataclass(frozen=True)
class QuoteView:
    caption: str
    file_name: str
    document: str
    location: str
    quote: str


@dataclass(frozen=True)
class FindingView:
    finding_id: str
    verdict: str
    verdict_code: str
    subtype: str
    type: str
    severity: str | None
    title: str
    quotes: list[QuoteView]
    decisive_condition: str
    rule: str | None
    winner: str | None
    requires_expert: bool
    expert_reason: str
    hints: list[str]
    missing_data: list[str]
    proposal: str | None
    replace_from: str | None
    replace_to: str | None
    explanation: str
    trace: list[tuple[str, str, str]]
    confidence: str
    llm_used: bool
    decision: str | None


@dataclass(frozen=True)
class GroupView:
    subject: str
    reason: str
    rows: list[tuple[str, str, str, str]]


def _group_view(
    group: RequirementGroup, decisions: dict[str, Decision]
) -> GroupView:
    actions = {
        "agrees": "Соответствует",
        "source": "Источник",
        "review": "Нужна проверка",
    }
    rows = []
    for member in group.members:
        if member.status == "change":
            decision = decisions.get(member.finding_id)
            label = (
                DECISION_LABELS[decision.action] if decision else "Предложение"
            )
            change = f"{member.replace_from} → {member.replace_to}"
            if decision and decision.action == DecisionAction.EDIT:
                change = decision.final_text
            action = f"{label} · {change}"
        else:
            action = actions[member.status]
        rows.append(
            (
                f"{member.file_name}, {member.span.clause_label}",
                (
                    str(member.priority_level)
                    if member.priority_level is not None
                    else "—"
                ),
                member.value,
                action,
            )
        )
    return GroupView(group.subject, group.reason, rows)


@dataclass(frozen=True)
class ReportView:
    run_id: str
    analysis_date: str
    generated_at: str
    llm_mode: str
    llm_invariance: str
    disclaimer: str
    documents: list[tuple[str, str, str, str]]
    sources: list[tuple[str, str]]
    counts: list[tuple[str, int]]
    findings: list[FindingView]
    groups: list[GroupView]


def _document_label(document: Document | None) -> str:
    if document is None:
        return ""
    parts = [
        document.designation,
        DOC_TYPE_LABELS.get(document.doc_type) if document.doc_type else None,
        (
            f"ур. {document.priority_level}"
            if document.priority_level is not None
            else None
        ),
        (f"ред. {document.edition}" if document.edition is not None else None),
    ]
    return " · ".join(part for part in parts if part)


def _source_details(document: Document) -> str:
    parts = [document.source_url] if document.source_url else []
    if document.retrieved_at:
        parts.append(f"получен {document.retrieved_at:%d.%m.%Y}")
    return " · ".join(parts)


def source_location(span: Span) -> str:
    parts = [span.clause_label]
    if span.line is not None:
        parts.append(f"строка {span.line}")
    if span.page is not None:
        parts.append(f"стр. {span.page}")
    return ", ".join(filter(None, parts)) or f"символы {span.start}–{span.end}"


def _quote(caption: str, span: Span, documents: dict[str, Document]):
    document = documents.get(span.doc_id)
    return QuoteView(
        caption=caption,
        file_name=document.file_name if document else span.doc_id,
        document=_document_label(document),
        location=source_location(span),
        quote=span.quote,
    )


def _title(claim: Claim) -> str:
    if claim.term:
        return f"Термин «{claim.term}»"
    parts = [claim.attribute or claim.action, claim.entity]
    title = " · ".join(part for part in parts if part)
    return title[:1].upper() + title[1:] if title else ""


def _decision(decision: Decision | None) -> str | None:
    if decision is None:
        return None
    label = DECISION_LABELS[decision.action]
    details = [f"{decision.user}, {decision.at:%d.%m.%Y %H:%M}"]
    if decision.final_text:
        details.append(f"итоговый текст: «{decision.final_text}»")
    if decision.comment:
        details.append(f"комментарий: {decision.comment}")
    return f"{label} ({'; '.join(details)})"


def _finding(finding: Finding, documents: dict[str, Document]):
    resolution = finding.resolution
    winner = documents.get(resolution.winner_doc_id or "")
    quotes = [
        _quote("A", finding.claim_a.span, documents),
        _quote("B", finding.claim_b.span, documents),
    ]
    quotes += [
        _quote("Решающий источник", span, documents)
        for span in finding.supporting_spans
    ]
    proposal = finding.proposal
    parts = finding.confidence_parts
    confidence = (
        f"{round(finding.confidence * 100)}% = извлечение "
        f"{parts.extraction:g} × условия {parts.scope:g} × проверка "
        f"{parts.check:g}"
    )
    return FindingView(
        finding_id=finding.finding_id,
        verdict=VERDICT_LABELS[finding.verdict],
        verdict_code=finding.verdict.value,
        subtype=SUBTYPE_LABELS[finding.subtype],
        type=TYPE_LABELS[finding.type],
        severity=(
            SEVERITY_LABELS[finding.severity] if finding.severity else None
        ),
        title=_title(finding.claim_a) or _title(finding.claim_b),
        quotes=quotes,
        decisive_condition=finding.decisive_condition,
        rule=RULE_LABELS[resolution.rule] if resolution.rule else None,
        winner=(winner.designation or winner.file_name if winner else None),
        requires_expert=resolution.requires_expert,
        expert_reason=resolution.reason,
        hints=list(resolution.hints),
        missing_data=list(resolution.missing_data),
        proposal=proposal.text if proposal else None,
        replace_from=proposal.replace_from if proposal else None,
        replace_to=proposal.replace_to if proposal else None,
        explanation=finding.explanation,
        trace=[
            (OUTCOME_LABELS.get(step.outcome, ""), step.title, step.detail)
            for step in finding.rule_trace
        ],
        confidence=confidence,
        llm_used=finding.llm_used,
        decision=_decision(finding.decision),
    )


def build_report(
    run: AnalysisRun,
    documents: list[Document],
    findings: list[Finding],
    generated_at: dt.datetime,
    claims: list[Claim] | None = None,
) -> ReportView:
    """Собрать содержание отчёта; порядок находок — как в API."""
    by_id = {document.doc_id: document for document in documents}
    decisions = {f.finding_id: f.decision for f in findings if f.decision}
    counts = [
        (VERDICT_LABELS[verdict], count)
        for verdict in Verdict
        if (count := sum(f.verdict == verdict for f in findings))
    ]
    invariance = {
        True: "совпадают",
        False: "РАСХОДЯТСЯ",
        None: "не проверялось (LLM не участвовала)",
    }[run.llm_invariance]
    return ReportView(
        run_id=run.run_id,
        analysis_date=f"{run.analysis_date:%d.%m.%Y}",
        generated_at=f"{generated_at:%d.%m.%Y %H:%M}",
        llm_mode=run.llm_mode.value,
        llm_invariance=invariance,
        disclaimer=DISCLAIMER,
        documents=[
            (
                document.file_name,
                document.designation or "—",
                _document_label(document) or "—",
                (
                    f"{document.version_date:%d.%m.%Y}"
                    if document.version_date
                    else "—"
                ),
            )
            for document in documents
        ],
        sources=[
            (document.file_name, _source_details(document))
            for document in documents
            if document.source_url or document.retrieved_at
        ],
        counts=counts,
        findings=[_finding(finding, by_id) for finding in findings],
        groups=[
            _group_view(group, decisions)
            for group in review_requirement_groups(
                documents, claims or [], findings, run.analysis_date
            )
        ],
    )
