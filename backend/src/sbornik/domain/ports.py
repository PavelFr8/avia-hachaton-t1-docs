"""Интерфейсы между зонами (docs/contract.md, раздел 4).

Доменный код зависит только от этих протоколов, а не от адаптеров.
"""

from datetime import datetime
from typing import Protocol, TypeVar

from pydantic import BaseModel

from sbornik.domain.enums import LlmTask
from sbornik.domain.models import (
    AnalysisRun,
    Claim,
    Decision,
    Document,
    DocumentPatch,
    Finding,
    FindingFilters,
    LLMCallRecord,
    ParsedDocument,
    StageRecord,
)

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class LLMGateway(Protocol):
    """Шлюз к LLM. Владелец — Пашок."""

    def complete_json(
        self,
        task: LlmTask,
        prompt_version: str,
        payload: dict,
        schema: type[SchemaT],
    ) -> SchemaT | None:
        """Ответ по JSON-схеме или None, если ответа нет.

        None: модель недоступна, ответ не прошёл схему за 2 попытки
        или режим off/offline без кэша. Каждый вызов пишет
        LLMCallRecord в TelemetrySink.
        """


class TelemetrySink(Protocol):
    """Приёмник телеметрии. Владелец — Максим."""

    def record_stage(self, record: StageRecord) -> None: ...

    def record_llm_call(self, record: LLMCallRecord) -> None: ...


class Repository(Protocol):
    """Хранилище документов, запусков, находок и решений. Владелец —
    Максим."""

    def next_doc_id(self) -> str: ...

    def save_document(self, parsed: ParsedDocument) -> Document: ...

    def find_by_sha256(self, sha256: str) -> Document | None: ...

    def get_document(self, doc_id: str) -> Document | None: ...

    def get_parsed(self, doc_id: str) -> ParsedDocument | None: ...

    def update_document(
        self, doc_id: str, patch: DocumentPatch
    ) -> Document | None: ...

    def delete_document(self, doc_id: str) -> bool: ...

    def list_documents(self) -> list[Document]: ...

    def next_run_id(self) -> str: ...

    def save_run(self, run: AnalysisRun) -> None: ...

    def get_run(self, run_id: str) -> AnalysisRun | None: ...

    def list_runs(self) -> list[AnalysisRun]: ...

    def get_run_sources(
        self, run_id: str
    ) -> tuple[list[Document], list[Claim]]: ...

    def save_results(
        self,
        run_id: str,
        documents: list[Document],
        claims: list[Claim],
        findings: list[Finding],
        parsed_documents: list[ParsedDocument] | None = None,
    ) -> None: ...

    def get_run_parsed(
        self, run_id: str, doc_id: str
    ) -> ParsedDocument | None: ...

    def list_findings(
        self, run_id: str, filters: FindingFilters
    ) -> list[Finding]: ...

    def get_finding(self, run_id: str, finding_id: str) -> Finding | None: ...

    def save_decision(self, decision: Decision) -> None: ...

    def list_decisions(self, run_id: str | None) -> list[Decision]: ...

    def next_decision_id(self) -> str: ...

    def accept_group(
        self,
        run_id: str,
        group_findings: list[str],
        target_findings: list[str],
        at: datetime,
    ) -> bool: ...
