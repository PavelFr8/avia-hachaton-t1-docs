"""Сборка зависимостей приложения. Владелец — Максим."""

from dataclasses import dataclass

from sbornik.adapters.llm.gateway import build_gateway
from sbornik.adapters.storage.sqlite import SQLiteRepository
from sbornik.adapters.telemetry.memory import InMemoryTelemetry
from sbornik.application.analysis import AnalysisService
from sbornik.application.clock import Clock, SystemClock
from sbornik.application.config import load_rules
from sbornik.application.documents import DocumentService
from sbornik.application.drafts import DraftService
from sbornik.application.help import (
    HelpService,
    load_help_topics,
    TOPICS_PATH,
)
from sbornik.domain.enums import LlmMode
from sbornik.domain.extraction import load_lexicons
from sbornik.domain.ports import Repository
from sbornik.settings import AppSettings


@dataclass
class Container:
    settings: AppSettings
    clock: Clock
    repository: Repository
    telemetry: InMemoryTelemetry
    documents: DocumentService
    analysis: AnalysisService
    drafts: DraftService
    help: HelpService


def build_container(
    settings: AppSettings, clock: Clock | None = None
) -> Container:
    clock = clock or SystemClock()
    repository = SQLiteRepository(settings.data_dir)
    telemetry = InMemoryTelemetry(settings.data_dir / "telemetry")
    return Container(
        settings=settings,
        clock=clock,
        repository=repository,
        telemetry=telemetry,
        documents=DocumentService(
            repository,
            telemetry,
            settings.data_dir / "uploads",
            clock,
            workers=settings.parse_workers,
        ),
        analysis=AnalysisService(
            repository=repository,
            telemetry=telemetry,
            lexicons=load_lexicons(settings.lexicons_dir),
            rules=load_rules(settings.config_dir),
            gateway_factory=lambda mode, run_id: build_gateway(
                mode, telemetry, settings, run_id=run_id
            ),
            server_llm_mode=settings.llm_mode,
            uploads_dir=settings.data_dir / "uploads",
            clock=clock,
        ),
        drafts=DraftService(repository, settings.data_dir / "drafts"),
        help=HelpService(
            load_help_topics(TOPICS_PATH),
            repository,
            gateway_factory=lambda run_id: (
                build_gateway(
                    settings.llm_mode, telemetry, settings, run_id=run_id
                )
                if settings.llm_mode == LlmMode.ONLINE
                else None
            ),
        ),
    )
