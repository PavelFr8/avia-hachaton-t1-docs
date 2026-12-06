"""Сбор метрик для дашборда админки (docs/contract.md, раздел 7).
Владелец — Максим."""

from collections import Counter
import logging
import math
from pathlib import Path

from pydantic import BaseModel, TypeAdapter, ValidationError

from sbornik.adapters.telemetry.memory import InMemoryTelemetry
from sbornik.application.clock import Clock
from sbornik.application.evaluation import evaluate_snapshot
from sbornik.domain.enums import DecisionAction, LlmTask, RuleId, Stage
from sbornik.domain.models import (
    AdminMetrics,
    ControlledQuality,
    DecisionMetrics,
    FindingFilters,
    LlmMetrics,
    LlmTaskStats,
    PairBenchmark,
    PipelineMetrics,
    QualityEvidence,
    QualityReport,
    RuleDecisionStats,
    StageTiming,
)
from sbornik.domain.ports import Repository

LLM_FAILURES = {"schema_error", "http_error", "timeout"}


def percentile(values: list[int], share: float) -> int | None:
    """Перцентиль по методу ближайшего ранга; None для пустого списка."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(share * len(ordered)))
    return ordered[rank - 1]


def ratio(part: int, whole: int | None) -> float | None:
    if not whole:
        return None
    return round(part / whole, 4)


def build_admin_metrics(
    repository: Repository,
    telemetry: InMemoryTelemetry,
    eval_results: Path,
    clock: Clock,
    run_id: str | None = None,
    *,
    checkpoint_dir: Path,
) -> AdminMetrics:
    runs = repository.list_runs()
    run = (
        repository.get_run(run_id)
        if run_id is not None
        else next(iter(runs), None)
    )
    run_id = run.run_id if run else None
    stages, calls = telemetry.for_run(run_id)
    findings = (
        repository.list_findings(run_id, FindingFilters()) if run else []
    )
    benchmarks = []
    for name in ("directive-pairs", "organizer-pairs"):
        report = _checkpoint(
            checkpoint_dir / f"{name}-quality.json", PairBenchmark
        )
        if report is not None:
            benchmarks.append(report)
    now = clock.now()
    quality, benchmark = evaluate_snapshot(repository, run, findings, now)
    return AdminMetrics(
        generated_at=now,
        run_id=run.run_id if run else None,
        run_quality=quality,
        run_benchmark=benchmark,
        quality=_quality(
            eval_results
            if eval_results.is_file()
            else checkpoint_dir / "regression-quality.json"
        ),
        evidence=_checkpoint(
            checkpoint_dir / "real-quality.json", QualityEvidence
        ),
        controlled=_checkpoint(
            checkpoint_dir / "controlled-quality.json", ControlledQuality
        ),
        benchmarks=benchmarks,
        pipeline=_pipeline(stages, len(runs), run, findings),
        llm=_llm(calls),
        decisions=_decisions(repository, run_id, findings),
    )


def _quality(eval_results: Path) -> list[QualityReport]:
    try:
        return TypeAdapter(list[QualityReport]).validate_json(
            eval_results.read_bytes()
        )
    except FileNotFoundError:
        return []
    except (OSError, ValidationError):
        logging.getLogger(__name__).exception(
            "Invalid regression results at %s", eval_results
        )
        return []


def _checkpoint[T: BaseModel](path: Path, model: type[T]) -> T | None:
    try:
        return model.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValidationError):
        logging.getLogger(__name__).exception(
            "Invalid quality data at %s", path
        )
        return None


def _pipeline(stages, runs_total, run, findings) -> PipelineMetrics:
    counts = run.counts if run else None
    claims_total = counts.claims if counts else None
    llm_assist = counts.claims_llm_assist if counts else 0
    timings = []
    for stage in Stage:
        durations = [r.duration_ms for r in stages if r.stage == stage]
        timings.append(
            StageTiming(
                stage=stage,
                last_ms=durations[-1] if durations else None,
                p50_ms=percentile(durations, 0.5),
                p95_ms=percentile(durations, 0.95),
            )
        )
    coverage = None
    if counts and counts.requirement_sentences:
        coverage = ratio(counts.claims, counts.requirement_sentences)
    return PipelineMetrics(
        runs_total=runs_total,
        last_run=counts,
        extraction_coverage=coverage,
        rule_share=ratio((claims_total or 0) - llm_assist, claims_total),
        llm_assist_share=ratio(llm_assist, claims_total),
        findings_by_verdict=dict(Counter(f.verdict for f in findings)),
        findings_by_type=dict(Counter(f.type for f in findings)),
        findings_by_severity=dict(
            Counter(f.severity for f in findings if f.severity)
        ),
        stage_timings=timings,
    )


def _llm(records) -> LlmMetrics:
    cached = [r for r in records if r.cache_hit]
    calls = [
        r
        for r in records
        if not r.cache_hit
        and r.status not in {"skipped_offline", "rejected_by_verifier"}
    ]
    schema_checked = [c for c in calls if c.status in {"ok", "schema_error"}]
    tokens_in = [c.tokens_in for c in calls if c.tokens_in is not None]
    tokens_out = [c.tokens_out for c in calls if c.tokens_out is not None]
    latencies = [c.latency_ms for c in calls if c.latency_ms is not None]
    return LlmMetrics(
        calls=len(calls),
        failures=sum(1 for c in calls if c.status in LLM_FAILURES),
        retries=sum(1 for c in calls if c.attempt > 1),
        cache_hits=len(cached),
        tokens_in=(
            sum(tokens_in) if calls and len(tokens_in) == len(calls) else None
        ),
        tokens_out=(
            sum(tokens_out)
            if calls and len(tokens_out) == len(calls)
            else None
        ),
        latency_ms_p50=percentile(latencies, 0.5),
        latency_ms_p95=percentile(latencies, 0.95),
        schema_valid_rate=ratio(
            sum(1 for c in schema_checked if c.status == "ok"),
            len(schema_checked),
        ),
        rejected_by_verifier=sum(
            1 for c in records if c.status == "rejected_by_verifier"
        ),
        cost_rub=None,
        models=sorted({c.model for c in calls}),
        by_task=[
            LlmTaskStats(
                task=task,
                calls=sum(1 for c in calls if c.task == task),
                failures=sum(
                    1
                    for c in calls
                    if c.task == task and c.status in LLM_FAILURES
                ),
                cache_hits=sum(1 for c in cached if c.task == task),
            )
            for task in LlmTask
        ],
    )


def _decisions(repository, run_id, findings) -> DecisionMetrics:
    decisions = repository.list_decisions(run_id) if run_id else []
    rules = {f.finding_id: f.resolution.rule for f in findings}
    actions = Counter(d.action for d in decisions)
    by_rule: dict[RuleId, Counter] = {rule: Counter() for rule in RuleId}
    for decision in decisions:
        rule = rules.get(decision.finding_id)
        if rule is not None:
            by_rule[rule][decision.action] += 1
    return DecisionMetrics(
        accepted=actions[DecisionAction.ACCEPT],
        rejected=actions[DecisionAction.REJECT],
        edited=actions[DecisionAction.EDIT],
        by_rule=[
            RuleDecisionStats(
                rule=rule,
                accepted=counter[DecisionAction.ACCEPT],
                rejected=counter[DecisionAction.REJECT],
                edited=counter[DecisionAction.EDIT],
            )
            for rule, counter in by_rule.items()
        ],
    )
