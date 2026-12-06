"""Загрузка и проверка документов."""

from collections.abc import Iterable
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from sbornik.adapters.parsers import (
    parse_document,
    SUPPORTED_SUFFIXES,
    UnsupportedFormatError,
)
from sbornik.application.clock import Clock
from sbornik.application.data_policy import (
    check_office_notes,
    check_upload_text,
)
from sbornik.domain.enums import Stage
from sbornik.domain.models import Document, ParsedDocument, StageRecord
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
        return self.upload_many([(file_name, content)])[0]

    def upload_many(
        self, files: Iterable[tuple[str, bytes]]
    ) -> list[Document]:
        """Проверяет весь пакет до помещения копий в постоянное хранилище."""
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=self.uploads_dir) as temp:
            staging = Path(temp)
            order = []
            documents: dict[str, Document] = {}
            pending: dict[str, ParsedDocument] = {}
            for file_name, content in files:
                name = Path(file_name).name
                if Path(name).suffix.lower() not in SUPPORTED_SUFFIXES:
                    raise UnsupportedFormatError(
                        "Формат файла не поддерживается"
                    )
                check_upload_text(Path(name).stem.replace("_", " "))
                digest = hashlib.sha256(content).hexdigest()
                order.append(digest)
                if digest in documents or digest in pending:
                    continue
                existing = self.repository.find_by_sha256(digest)
                if existing:
                    old = self.repository.get_parsed(existing.doc_id)
                    if old:
                        check_upload_text(old.source_text, digest=digest)
                        documents[digest] = existing
                        continue
                parsed = self._stage(staging, name, content)
                check_upload_text(parsed.source_text, digest=digest)
                pending[digest] = parsed
            for digest, parsed in pending.items():
                doc_id = parsed.document.doc_id
                destination = self.uploads_dir / doc_id
                (staging / doc_id).rename(destination)
                try:
                    document = self.repository.save_document(parsed)
                except Exception:
                    destination.rename(staging / doc_id)
                    raise
                if document.doc_id != doc_id:
                    destination.rename(staging / doc_id)
                documents[digest] = document
            return [documents[digest] for digest in order]

    def _stage(
        self, staging: Path, name: str, content: bytes
    ) -> ParsedDocument:
        doc_id = self.repository.next_doc_id()
        directory = staging / doc_id
        directory.mkdir()
        path = directory / name
        path.write_bytes(content)
        started_at = self.clock.now()
        started = time.perf_counter()
        parsed = parse_document(path, doc_id)
        check_office_notes(path)
        self.telemetry.record_stage(
            StageRecord(
                run_id=None,
                stage=Stage.PARSE,
                started_at=started_at,
                duration_ms=round((time.perf_counter() - started) * 1000),
                items_in=1,
                items_out=len(parsed.blocks),
            )
        )
        return parsed
