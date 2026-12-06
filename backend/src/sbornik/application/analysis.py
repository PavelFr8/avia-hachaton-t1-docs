"""Запуск анализа: оркестрация зон и телеметрия. Владелец — Максим."""

from collections import Counter
from collections.abc import Callable
import logging
from pathlib import Path
import time

from sbornik.adapters.parsers.headers import restore_directive_header
from sbornik.application.clock import Clock
from sbornik.application.config import RulesConfig
from sbornik.application.data_policy import check_upload_text
from sbornik.application.legacy_directive_scan import (
    refresh_cited_scans,
    refresh_scanned_header,
)
from sbornik.domain.analysis import analyze, explain
from sbornik.domain.analysis.phrasing import effective_mode
from sbornik.domain.enums import LlmMode, RunStatus, Stage
from sbornik.domain.extraction import extract_claims, Lexicons
from sbornik.domain.extraction.directives import apply_directive_links
from sbornik.domain.extraction.edition_dates import apply_edition_dates
from sbornik.domain.models import (
    AnalysisRequest,
    AnalysisRun,
    AnalysisSettings,
    Claim,
    Finding,
    ParsedDocument,
    RunCounts,
    StageRecord,
)
from sbornik.domain.ports import LLMGateway, Repository, TelemetrySink

logger = logging.getLogger(__name__)

GatewayFactory = Callable[[LlmMode, str], LLMGateway | None]


class UnknownDocumentError(LookupError):
    """В запросе есть doc_id, которого нет в хранилище."""


class AnalysisService:
    def __init__(
        self,
        repository: Repository,
        telemetry: TelemetrySink,
        lexicons: Lexicons,
        rules: RulesConfig,
        gateway_factory: GatewayFactory,
        server_llm_mode: LlmMode,
        clock: Clock,
        uploads_dir: Path,
    ) -> None:
        self.repository = repository
        self.telemetry = telemetry
        self.lexicons = lexicons
        self.rules = rules
        self.gateway_factory = gateway_factory
        self.server_llm_mode = server_llm_mode
        self.clock = clock
        self.uploads_dir = uploads_dir
        self._claims_cache: dict[str, tuple[str, list[Claim]]] = {}

    def start(self, request: AnalysisRequest) -> AnalysisRun:
        """Создаёт запуск в статусе queued. Считает его execute()."""
        if request.doc_ids is None:
            documents = self.repository.list_documents()
        else:
            documents = []
            missing = []
            for doc_id in request.doc_ids:
                document = self.repository.get_document(doc_id)
                if document is None:
                    missing.append(doc_id)
                else:
                    documents.append(document)
            if missing:
                raise UnknownDocumentError(", ".join(missing))
        # Earlier releases accepted documents before the intake check existed.
        for document in documents:
            parsed = self.repository.get_parsed(document.doc_id)
            if parsed:
                check_upload_text(parsed.source_text, digest=document.sha256)
        now = self.clock.now()
        run = AnalysisRun(
            run_id=self.repository.next_run_id(),
            status=RunStatus.QUEUED,
            created_at=now,
            analysis_date=request.analysis_date or now.date(),
            llm_mode=effective_mode(
                self.server_llm_mode, request.llm_mode, documents
            ),
            doc_ids=[document.doc_id for document in documents],
        )
        self.repository.save_run(run)
        return run

    def execute(self, run_id: str) -> AnalysisRun:
        run = self.repository.get_run(run_id)
        if run is None:
            raise LookupError(run_id)
        try:
            run = self._execute(run)
        except Exception as error:
            logger.exception("Анализ %s упал", run_id)
            run = run.model_copy(
                update={
                    "status": RunStatus.FAILED,
                    "finished_at": self.clock.now(),
                    "stage": None,
                    "error": str(error),
                }
            )
        self.repository.save_run(run)
        return run

    def _execute(self, run: AnalysisRun) -> AnalysisRun:
        run = self._set_stage(run, Stage.EXTRACT)
        parsed_documents = [
            self.repository.get_parsed(doc_id) for doc_id in run.doc_ids
        ]
        parsed_documents = [
            refresh_scanned_header(
                restore_directive_header(p), self.uploads_dir
            )
            for p in parsed_documents
            if p is not None
        ]
        mode = effective_mode(
            self.server_llm_mode,
            run.llm_mode,
            [parsed.document for parsed in parsed_documents],
        )
        run = run.model_copy(update={"llm_mode": mode})
        gateway = self.gateway_factory(mode, run.run_id)
        claims = self._timed(
            run,
            Stage.EXTRACT,
            lambda: self._extract(parsed_documents),
            items_in=len(parsed_documents),
        )
        documents = apply_directive_links(
            parsed_documents,
            claims,
            self.lexicons.patterns["directive_works_stopped"],
        )
        documents = apply_edition_dates(documents, claims, run.analysis_date)
        settings = AnalysisSettings(
            run_id=run.run_id,
            analysis_date=run.analysis_date,
            llm_mode=run.llm_mode,
            limits_differ_is_conflict=self.rules.limits_differ_is_conflict,
        )
        run = self._set_stage(run, Stage.CHECK)
        findings = self._timed(
            run,
            Stage.CHECK,
            lambda: analyze(
                documents,
                claims,
                settings,
                None,
                source_documents=parsed_documents,
            ),
            items_in=len(claims),
        )
        run = self._set_stage(run, Stage.EXPLAIN)
        findings = self._timed(
            run,
            Stage.EXPLAIN,
            lambda: explain(findings, documents, gateway),
            items_in=len(findings),
        )
        llm_invariance = None
        if any(finding.llm_used for finding in findings):
            baseline = analyze(
                documents,
                claims,
                settings,
                None,
                source_documents=parsed_documents,
            )
            llm_invariance = invariance_key(findings) == invariance_key(
                baseline
            )
        self.repository.save_results(
            run.run_id, documents, claims, findings, parsed_documents
        )
        return run.model_copy(
            update={
                "status": RunStatus.DONE,
                "finished_at": self.clock.now(),
                "stage": None,
                "counts": RunCounts(
                    documents=len(documents),
                    blocks=sum(len(p.blocks) for p in parsed_documents),
                    claims=len(claims),
                    claims_llm_assist=sum(
                        1
                        for c in claims
                        if c.extraction_method == "llm-assist"
                    ),
                    findings=len(findings),
                ),
                "findings_by_verdict": dict(
                    Counter(f.verdict for f in findings)
                ),
                "llm_invariance": llm_invariance,
            }
        )

    def _extract(
        self,
        parsed_documents: list[ParsedDocument],
    ) -> list[Claim]:
        claims = []
        for index, parsed in enumerate(parsed_documents):
            document = parsed.document
            cached = self._claims_cache.get(document.sha256)
            # Identity claims depend on the upload ID and its current metadata.
            metadata = document.model_dump_json()
            if cached is None or cached[0] != metadata:
                document_claims = extract_claims(parsed, self.lexicons, None)
                self._claims_cache[document.sha256] = (
                    metadata,
                    document_claims,
                )
            else:
                document_claims = cached[1]
            refreshed = refresh_cited_scans(
                parsed, document_claims, self.uploads_dir
            )
            if refreshed is not parsed:
                parsed_documents[index] = refreshed
                document_claims = extract_claims(
                    refreshed, self.lexicons, None
                )
            claims.extend(document_claims)
        return claims

    def _set_stage(self, run: AnalysisRun, stage: Stage) -> AnalysisRun:
        run = run.model_copy(
            update={"status": RunStatus.RUNNING, "stage": stage}
        )
        self.repository.save_run(run)
        return run

    def _timed(self, run, stage, action, items_in):
        started_at = self.clock.now()
        started = time.perf_counter()
        result = action()
        self.telemetry.record_stage(
            StageRecord(
                run_id=run.run_id,
                stage=stage,
                started_at=started_at,
                duration_ms=round((time.perf_counter() - started) * 1000),
                items_in=items_in,
                items_out=len(result),
            )
        )
        return result


def invariance_key(findings: list[Finding]) -> list[tuple]:
    """Что обязано совпасть при прогоне с LLM и без (contract.md, §4)."""
    return sorted(
        (
            f.claim_a.claim_id,
            f.claim_b.claim_id,
            f.verdict.value,
            f.resolution.rule.value if f.resolution.rule else "",
            f.resolution.winner_doc_id or "",
        )
        for f in findings
    )
