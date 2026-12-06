"""Модели контракта (docs/contract.md, разделы 3 и 7).

Меняются только по процедуре из docs/development.md, раздел 3.
"""

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from sbornik.domain.enums import (
    ClaimKind,
    ContradictionType,
    DecisionAction,
    Dimension,
    DocStatus,
    DocType,
    FileFormat,
    Force,
    HelpSource,
    LlmMode,
    LlmTask,
    Polarity,
    RuleId,
    RunStatus,
    Severity,
    Stage,
    Subtype,
    SUBTYPES_BY_VERDICT,
    TraceOutcome,
    ValueKind,
    Verdict,
)

CONTRACT_VERSION = "1.0"


class Span(BaseModel):
    doc_id: str
    clause: str | None
    clause_label: str
    page: int | None = None
    line: int | None = None
    start: int
    end: int
    quote: str


class Document(BaseModel):
    doc_id: str
    file_name: str
    format: FileFormat
    title: str | None = None
    designation: str | None = None
    doc_type: DocType | None = None
    priority_level: int | None = None
    edition: str | None = None
    version_date: dt.date | None = None
    effective_date: dt.date | None = None
    effective_until: dt.date | None = None
    supersedes: list[str] = []
    status: DocStatus = DocStatus.UNKNOWN
    source_url: str | None = None
    retrieved_at: dt.date | None = None
    sha256: str
    created_for_testing: bool = False
    header_span: Span | None = None
    metadata_edited: bool = False
    warnings: list[str] = []
    # страницы, текст которых получен OCR: копию с правками не собираем
    ocr_pages: list[int] = []

    def operative_on(self, day: dt.date) -> bool:
        start = self.effective_date or self.version_date
        return (
            self.status not in {DocStatus.SUPERSEDED, DocStatus.CANCELLED}
            and (start is None or start <= day)
            and (self.effective_until is None or day <= self.effective_until)
        )


class DocumentPatch(BaseModel):
    title: str | None = None
    designation: str | None = None
    doc_type: DocType | None = None
    priority_level: int | None = None
    edition: str | None = None
    version_date: dt.date | None = None
    effective_date: dt.date | None = None
    effective_until: dt.date | None = None
    supersedes: list[str] | None = None
    status: DocStatus | None = None
    source_url: str | None = None
    retrieved_at: dt.date | None = None

    def apply_to(self, document: Document) -> Document:
        fields = self.model_dump(exclude_unset=True)
        if all(
            getattr(document, key) == value for key, value in fields.items()
        ):
            return document
        return document.model_copy(update={**fields, "metadata_edited": True})


class Block(BaseModel):
    block_id: str
    doc_id: str
    kind: Literal[
        "heading", "paragraph", "list_item", "table_row", "header_field"
    ]
    start: int
    end: int
    page: int | None = None
    line: int | None = None


class Clause(BaseModel):
    clause_id: str
    doc_id: str
    label: str
    parent_id: str | None = None
    title: str | None = None
    start: int
    end: int
    line: int | None = None


class ParsedDocument(BaseModel):
    document: Document
    source_text: str
    blocks: list[Block]
    clauses: list[Clause]


class DocumentText(BaseModel):
    doc_id: str
    source_text: str
    clauses: list[Clause]


class Constraint(BaseModel):
    kind: ValueKind
    low: float | None = None
    high: float | None = None
    low_inclusive: bool = True
    high_inclusive: bool = True
    unit: str | None = None
    base_low: float | None = None
    base_high: float | None = None
    base_unit: str | None = None
    periodic: bool = False
    approximate: bool = False
    date_value: dt.date | None = None
    text: str | None = None
    raw: str


class Modality(BaseModel):
    force: Force
    polarity: Polarity = Polarity.POSITIVE
    explicit: bool = True
    raw: str | None = None


class Delegation(BaseModel):
    raw: str
    to_doc_types: list[DocType]


class Scope(BaseModel):
    evidence: list[Span] = Field(default_factory=list)
    aircraft: list[str] = []
    engine: list[str] = []
    mode: list[str] = []
    environment: list[str] = []
    phase: list[str] = []
    exception: str | None = None
    delegation: Delegation | None = None
    unresolved: list[str] = []
    raw: list[str] = []


class Reference(BaseModel):
    designation: str
    edition: str | None = None
    date: dt.date | None = None
    raw: str
    target_doc_id: str | None = None


class Claim(BaseModel):
    claim_id: str
    doc_id: str
    span: Span
    kind: ClaimKind
    entity: str | None = None
    entity_key: str | None = None
    attribute: str | None = None
    attribute_key: str | None = None
    action: str | None = None
    dimension: Dimension = Dimension.NONE
    value: Constraint | None = None
    modality: Modality | None = None
    scope: Scope = Scope()
    references: list[Reference] = []
    term: str | None = None
    extraction_method: str = Field(pattern=r"^(rule:.+|llm-assist)$")
    extraction_confidence: float = Field(ge=0, le=1)
    warnings: list[str] = []


class TraceStep(BaseModel):
    code: Literal["same_subject", "edition", "scope", "compare", "resolve"]
    title: str
    detail: str
    outcome: TraceOutcome


class Resolution(BaseModel):
    rule: RuleId | None = None
    winner_doc_id: str | None = None
    winner_claim_id: str | None = None
    requires_expert: bool = False
    reason: str = ""
    hints: list[str] = []
    missing_data: list[str] = []


class Proposal(BaseModel):
    text: str
    target_doc_id: str
    target_clause: str | None = None
    replace_from: str | None = None
    replace_to: str | None = None
    source: Literal["template", "llm"] = "template"


class Recommendation(BaseModel):
    """Подсказка эксперту при requires_expert: вариант выбирает код."""

    basis: Literal["stricter", "earliest_of_both"]
    claim_ids: list[str]
    text: str
    text_source: Literal["template", "llm"] = "template"
    proposal: Proposal | None = None


class ConfidenceParts(BaseModel):
    extraction: float = Field(ge=0, le=1)
    scope: float = Field(ge=0, le=1)
    check: float = Field(ge=0, le=1)


class DecisionIn(BaseModel):
    action: DecisionAction
    final_text: str | None = None
    comment: str | None = None
    user: str = "expert"

    @model_validator(mode="after")
    def edit_needs_text(self) -> "DecisionIn":
        if self.action == DecisionAction.EDIT and not self.final_text:
            raise ValueError("Для action=edit нужен final_text")
        return self


class Decision(DecisionIn):
    decision_id: str
    run_id: str
    finding_id: str
    original_text: str | None = None
    at: dt.datetime


class Finding(BaseModel):
    finding_id: str
    run_id: str
    verdict: Verdict
    subtype: Subtype
    type: ContradictionType
    severity: Severity | None = None
    claim_a: Claim
    claim_b: Claim
    supporting_spans: list[Span] = []
    decisive_condition: str
    rule_trace: list[TraceStep]
    resolution: Resolution
    confidence: float = Field(ge=0, le=1)
    confidence_parts: ConfidenceParts
    proposal: Proposal | None = None
    explanation: str
    explanation_source: Literal["template", "llm"] = "template"
    llm_used: bool = False
    stale_edition_of: str | None = None
    recommendation: Recommendation | None = None
    decision: Decision | None = None

    @model_validator(mode="after")
    def subtype_matches_verdict(self) -> "Finding":
        if self.subtype not in SUBTYPES_BY_VERDICT[self.verdict]:
            raise ValueError(
                f"Подтип {self.subtype} не подходит вердикту {self.verdict}"
            )
        return self


class FindingFilters(BaseModel):
    verdict: Verdict | None = None
    type: ContradictionType | None = None
    severity: Severity | None = None
    doc_id: str | None = None


class CascadeItem(BaseModel):
    span: Span
    current_raw: str
    expected_raw: str
    reason: str


class AnalysisSettings(BaseModel):
    run_id: str
    analysis_date: dt.date
    llm_mode: LlmMode = LlmMode.OFF
    limits_differ_is_conflict: bool = True


class AnalysisRequest(BaseModel):
    doc_ids: list[str] | None = None
    analysis_date: dt.date | None = None
    llm_mode: LlmMode = LlmMode.OFF


class RunCounts(BaseModel):
    documents: int
    blocks: int
    requirement_sentences: int | None = None
    claims: int
    claims_llm_assist: int
    candidate_pairs: int | None = None
    findings: int


class AnalysisRun(BaseModel):
    run_id: str
    status: RunStatus
    created_at: dt.datetime
    finished_at: dt.datetime | None = None
    analysis_date: dt.date
    llm_mode: LlmMode
    doc_ids: list[str]
    stage: Stage | None = None
    counts: RunCounts | None = None
    findings_by_verdict: dict[Verdict, int] = {}
    llm_invariance: bool | None = None
    error: str | None = None


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    contract_version: str = CONTRACT_VERSION
    llm_mode: LlmMode
    llm_available: bool | None = None


class DraftFile(BaseModel):
    doc_id: str
    path: str
    diff_path: str


class DraftResult(BaseModel):
    files: list[DraftFile]


# --- телеметрия и метрики (docs/contract.md, раздел 7) ---


class StageRecord(BaseModel):
    run_id: str | None
    stage: Stage
    started_at: dt.datetime
    duration_ms: int
    items_in: int | None = None
    items_out: int | None = None


class LLMCallRecord(BaseModel):
    at: dt.datetime
    run_id: str | None
    task: LlmTask
    model: str
    prompt_version: str
    attempt: int
    cache_hit: bool
    status: Literal[
        "ok",
        "schema_error",
        "rejected_by_verifier",
        "http_error",
        "timeout",
        "skipped_offline",
    ]
    latency_ms: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None


class TypeQuality(BaseModel):
    type: ContradictionType | None
    tp: int
    fp: int
    fn: int
    precision: float | None
    recall: float | None
    f1: float | None


class QualityReport(BaseModel):
    dataset: Literal["set_A", "set_B", "demo"]
    evaluated_at: dt.datetime
    commit: str | None
    per_type: list[TypeQuality]
    overall: TypeQuality
    compatible_accuracy: float | None
    version_accuracy: float | None
    citation_exactness: float | None
    verdict_invariance: bool | None


class StageTiming(BaseModel):
    stage: Stage
    last_ms: int | None
    p50_ms: int | None
    p95_ms: int | None


class PipelineMetrics(BaseModel):
    runs_total: int
    last_run: RunCounts | None
    extraction_coverage: float | None
    rule_share: float | None
    llm_assist_share: float | None
    findings_by_verdict: dict[Verdict, int]
    findings_by_type: dict[ContradictionType, int]
    findings_by_severity: dict[Severity, int]
    stage_timings: list[StageTiming]


class LlmTaskStats(BaseModel):
    task: LlmTask
    calls: int
    failures: int
    cache_hits: int


class LlmMetrics(BaseModel):
    calls: int
    failures: int
    retries: int
    cache_hits: int
    tokens_in: int | None
    tokens_out: int | None
    latency_ms_p50: int | None
    latency_ms_p95: int | None
    schema_valid_rate: float | None
    rejected_by_verifier: int
    cost_rub: float | None
    models: list[str]
    by_task: list[LlmTaskStats]


class RuleDecisionStats(BaseModel):
    rule: RuleId
    accepted: int
    rejected: int
    edited: int


class DecisionMetrics(BaseModel):
    accepted: int
    rejected: int
    edited: int
    by_rule: list[RuleDecisionStats]


class EvidenceMeasure(BaseModel):
    label: str
    matched: int = Field(ge=0)
    total: int = Field(ge=0)
    description: str

    @model_validator(mode="after")
    def valid_count(self):
        if self.matched > self.total:
            raise ValueError("matched exceeds total")
        return self


class EvidenceExample(BaseModel):
    label: str
    expected: str
    observed: str


class EvidenceDataset(BaseModel):
    id: str
    dataset: str
    documents: int = Field(gt=0)
    pages: int = Field(gt=0)
    gold_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    scope: str
    measures: list[EvidenceMeasure]
    examples: list[EvidenceExample]


class QualityEvidence(BaseModel):
    evaluated_at: dt.datetime
    revision: str
    llm_mode: LlmMode
    datasets: list[EvidenceDataset]


class ControlledQuality(BaseModel):
    dataset: str
    scope: str
    evaluated_at: dt.datetime
    revision: str
    positives: int = Field(ge=0)
    negatives: int = Field(ge=0)
    tp: int = Field(ge=0)
    fp: int = Field(ge=0)
    fn: int = Field(ge=0)
    tn: int = Field(ge=0)

    @model_validator(mode="after")
    def valid_totals(self):
        if (
            self.tp + self.fn != self.positives
            or self.fp + self.tn != self.negatives
        ):
            raise ValueError(
                "Counts disagree with labelled positives or negatives"
            )
        return self


class BenchmarkSide(BaseModel):
    file: str
    location: str
    quote: str
    url: str | None = None
    sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class BenchmarkCase(BaseModel):
    outcome: Literal["tp", "fp", "fn"]
    label: str
    left: BenchmarkSide
    right: BenchmarkSide
    expected: str
    observed: str


class PairBenchmark(BaseModel):
    id: str
    title: str
    source_kind: Literal["original_pdf", "organizer_pack"]
    scope: str
    revision: str
    evaluated_at: dt.datetime
    gold_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    documents: int = Field(gt=0)
    tp: int = Field(ge=0)
    fp: int = Field(ge=0)
    fn: int = Field(ge=0)
    cases: list[BenchmarkCase]

    @model_validator(mode="after")
    def counts_match_cases(self):
        for outcome in ("tp", "fp", "fn"):
            observed = sum(row.outcome == outcome for row in self.cases)
            if observed != getattr(self, outcome):
                raise ValueError(f"{outcome} disagrees with scored cases")
        return self


class AdminMetrics(BaseModel):
    generated_at: dt.datetime
    run_id: str | None
    run_quality: QualityReport | None = None
    run_benchmark: PairBenchmark | None = None
    quality: list[QualityReport]
    evidence: QualityEvidence | None = None
    controlled: ControlledQuality | None = None
    benchmarks: list[PairBenchmark] = Field(default_factory=list)
    pipeline: PipelineMetrics
    llm: LlmMetrics
    decisions: DecisionMetrics


class HelpTopic(BaseModel):
    topic_id: str
    question: str
    answer: str


class HelpTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=1200)


class HelpQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    history: list[HelpTurn] = Field(default_factory=list, max_length=6)
    run_id: str | None = None
    finding_id: str | None = None

    @field_validator("question")
    @classmethod
    def _question_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value


class HelpAnswer(BaseModel):
    answer: str
    source: HelpSource
    topic_ids: list[str]
