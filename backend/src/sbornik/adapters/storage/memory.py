"""Хранилище в памяти. Владелец — Максим.

Для шага 0 и тестов. Дальше — SQLite с тем же интерфейсом Repository.
"""

from datetime import datetime
import threading

from sbornik.domain.enums import DecisionAction, Severity, Verdict
from sbornik.domain.models import (
    AnalysisRun,
    Claim,
    Decision,
    Document,
    DocumentPatch,
    Finding,
    FindingFilters,
    ParsedDocument,
)

VERDICT_ORDER = {
    Verdict.CONFLICT: 0,
    Verdict.VERSION: 1,
    Verdict.INSUFFICIENT_DATA: 2,
    Verdict.ANOMALY: 3,
    Verdict.COMPATIBLE: 4,
}
SEVERITY_ORDER = {Severity.HIGH: 0, Severity.MEDIUM: 1, Severity.LOW: 2}


def finding_sort_key(finding: Finding) -> tuple[int, int, int, str]:
    severity_rank = SEVERITY_ORDER.get(finding.severity, len(SEVERITY_ORDER))
    proposal_rank = 0 if finding.proposal is not None else 1
    return (
        proposal_rank,
        VERDICT_ORDER[finding.verdict],
        severity_rank,
        finding.finding_id,
    )


class InMemoryRepository:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._parsed: dict[str, ParsedDocument] = {}
        self._sources: dict[str, tuple[list[Document], list[Claim]]] = {}
        self._run_parsed: dict[str, dict[str, ParsedDocument]] = {}
        self._runs: dict[str, AnalysisRun] = {}
        self._findings: dict[str, dict[str, Finding]] = {}
        self._decisions: list[Decision] = []
        self._doc_counter = 0
        self._run_counter = 0
        self._decision_counter = 0

    def next_doc_id(self) -> str:
        with self._lock:
            self._doc_counter += 1
            return f"DOC-{self._doc_counter:03d}"

    def save_document(self, parsed: ParsedDocument) -> Document:
        with self._lock:
            self._parsed[parsed.document.doc_id] = parsed
        return parsed.document

    def find_by_sha256(self, sha256: str) -> Document | None:
        for parsed in self._parsed.values():
            if parsed.document.sha256 == sha256:
                return parsed.document
        return None

    def get_document(self, doc_id: str) -> Document | None:
        parsed = self._parsed.get(doc_id)
        return parsed.document if parsed else None

    def get_parsed(self, doc_id: str) -> ParsedDocument | None:
        return self._parsed.get(doc_id)

    def update_document(
        self, doc_id: str, patch: DocumentPatch
    ) -> Document | None:
        with self._lock:
            parsed = self._parsed.get(doc_id)
            if parsed is None:
                return None
            changes = patch.model_dump(exclude_unset=True)
            changes["metadata_edited"] = True
            document = parsed.document.model_copy(update=changes)
            self._parsed[doc_id] = parsed.model_copy(
                update={"document": document}
            )
            return document

    def delete_document(self, doc_id: str) -> bool:
        with self._lock:
            return self._parsed.pop(doc_id, None) is not None

    def list_documents(self) -> list[Document]:
        return [parsed.document for parsed in self._parsed.values()]

    def next_run_id(self) -> str:
        with self._lock:
            self._run_counter += 1
            return f"RUN-{self._run_counter:04d}"

    def save_run(self, run: AnalysisRun) -> None:
        with self._lock:
            self._runs[run.run_id] = run

    def get_run(self, run_id: str) -> AnalysisRun | None:
        return self._runs.get(run_id)

    def list_runs(self) -> list[AnalysisRun]:
        return sorted(
            self._runs.values(), key=lambda run: run.run_id, reverse=True
        )

    def get_run_sources(
        self, run_id: str
    ) -> tuple[list[Document], list[Claim]]:
        return self._sources.get(run_id, ([], []))

    def save_results(
        self,
        run_id: str,
        documents: list[Document],
        claims: list[Claim],
        findings: list[Finding],
        parsed_documents: list[ParsedDocument] | None = None,
    ) -> None:
        with self._lock:
            self._sources[run_id] = (documents, claims)
            if parsed_documents is None:
                parsed_documents = [
                    self._parsed[d.doc_id]
                    for d in documents
                    if d.doc_id in self._parsed
                ]
            self._run_parsed[run_id] = {
                p.document.doc_id: p for p in parsed_documents
            }
            self._findings[run_id] = {f.finding_id: f for f in findings}

    def get_run_parsed(
        self, run_id: str, doc_id: str
    ) -> ParsedDocument | None:
        return self._run_parsed.get(run_id, {}).get(doc_id)

    def list_findings(
        self, run_id: str, filters: FindingFilters
    ) -> list[Finding]:
        with self._lock:
            findings = self._findings.get(run_id, {}).values()
            selected = [f for f in findings if _matches(f, filters)]
        return sorted(selected, key=finding_sort_key)

    def get_finding(self, run_id: str, finding_id: str) -> Finding | None:
        return self._findings.get(run_id, {}).get(finding_id)

    def save_decision(self, decision: Decision) -> None:
        with self._lock:
            self._record_decision(decision)

    def _record_decision(self, decision: Decision) -> None:
        self._decisions.append(decision)
        run_findings = self._findings.get(decision.run_id, {})
        finding = run_findings.get(decision.finding_id)
        if finding is not None:
            run_findings[decision.finding_id] = finding.model_copy(
                update={"decision": decision}
            )

    def accept_group(
        self,
        run_id: str,
        group_findings: list[str],
        target_findings: list[str],
        at: datetime,
    ) -> bool:
        """Accept outstanding replacements in one transaction."""
        with self._lock:
            rows = self._findings[run_id]
            if any(
                rows[f].decision
                and rows[f].decision.action != DecisionAction.ACCEPT
                for f in group_findings
            ):
                return False
            pending = [
                rows[f]
                for f in dict.fromkeys(target_findings)
                if rows[f].decision is None
            ]
            decisions = [
                Decision(
                    run_id=run_id,
                    finding_id=f.finding_id,
                    decision_id=f"DEC-{self._decision_counter + index:04d}",
                    action=DecisionAction.ACCEPT,
                    at=at,
                    original_text=f.proposal.text,
                )
                for index, f in enumerate(pending, 1)
            ]
            self._decision_counter += len(decisions)
            for decision in decisions:
                self._record_decision(decision)
            return True

    def list_decisions(self, run_id: str | None) -> list[Decision]:
        with self._lock:
            if run_id is None:
                return list(self._decisions)
            return [d for d in self._decisions if d.run_id == run_id]

    def next_decision_id(self) -> str:
        with self._lock:
            self._decision_counter += 1
            return f"DEC-{self._decision_counter:04d}"


def _matches(finding: Finding, filters: FindingFilters) -> bool:
    if filters.verdict and finding.verdict != filters.verdict:
        return False
    if filters.type and finding.type != filters.type:
        return False
    if filters.severity and finding.severity != filters.severity:
        return False
    if filters.doc_id and filters.doc_id not in {
        finding.claim_a.doc_id,
        finding.claim_b.doc_id,
    }:
        return False
    return True
