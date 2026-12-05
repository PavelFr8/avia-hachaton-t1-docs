"""Загрузка документов. Владелец — Максим."""

import hashlib
from pathlib import Path
import time

from sbornik.adapters.parsers import (
    parse_document,
    SUPPORTED_SUFFIXES,
    UnsupportedFormatError,
)
from sbornik.application.clock import Clock
from sbornik.domain.enums import Stage
from sbornik.domain.models import Document, StageRecord
from sbornik.domain.ports import Repository, TelemetrySink


class DocumentService:
    def __init__(
        self,
        repository: Repository,
        telemetry: TelemetrySink,
        uploads_dir: Path,
        clock: Clock,
    ) -> None:
        self.repository = repository
        self.telemetry = telemetry
        self.uploads_dir = uploads_dir
        self.clock = clock

    def upload(self, file_name: str, content: bytes) -> Document:
        """Сохраняет копию файла и разбирает её. Исходник не меняется."""
        safe_name = Path(file_name).name
        if Path(safe_name).suffix.lower() not in SUPPORTED_SUFFIXES:
            raise UnsupportedFormatError(
                f"Формат {safe_name} не поддерживается"
            )
        sha256 = hashlib.sha256(content).hexdigest()
        existing = self.repository.find_by_sha256(sha256)
        if existing is None and safe_name.lower().endswith(".txt"):
            try:
                canonical = content.decode("utf-8-sig")
            except UnicodeDecodeError:
                canonical = content.decode("cp1251")
            canonical = canonical.replace("\r\n", "\n").replace("\r", "\n")
            canonical_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
            existing = self.repository.find_by_sha256(canonical_hash)
        if existing is not None:
            return existing
        doc_id = self.repository.next_doc_id()
        stored_dir = self.uploads_dir / doc_id
        stored_dir.mkdir(parents=True, exist_ok=True)
        stored_path = stored_dir / safe_name
        stored_path.write_bytes(content)
        started_at = self.clock.now()
        started = time.perf_counter()
        parsed = parse_document(stored_path, doc_id)
        self.telemetry.record_stage(
            StageRecord(
                run_id=None,
                stage=Stage.PARSE,
                started_at=started_at,
                duration_ms=_elapsed_ms(started),
                items_in=1,
                items_out=len(parsed.blocks),
            )
        )
        return self.repository.save_document(parsed)


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)
