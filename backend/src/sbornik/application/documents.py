"""Загрузка и проверка документов."""

from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
import hashlib
import multiprocessing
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
    check_access,
    check_office_notes,
    check_upload_text,
    hide_personal_data,
)
from sbornik.domain.enums import Stage
from sbornik.domain.models import Document, ParsedDocument, StageRecord
from sbornik.domain.ports import Repository, TelemetrySink

Parser = Callable[[Path, str], ParsedDocument]


class DocumentService:
    def __init__(
        self,
        repository: Repository,
        telemetry: TelemetrySink,
        uploads_dir: Path,
        clock: Clock,
        workers: int = 1,
        parser: Parser = parse_document,
    ) -> None:
        self.repository = repository
        self.telemetry = telemetry
        self.uploads_dir = uploads_dir
        self.clock = clock
        # Сколько файлов пакета разбирать одновременно. Почти всё время
        # уходит на однопоточный Tesseract.
        self.workers = workers
        self.parser = parser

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
            staged: dict[str, tuple[str, Path]] = {}
            for file_name, content in files:
                name = Path(file_name).name
                if Path(name).suffix.lower() not in SUPPORTED_SUFFIXES:
                    raise UnsupportedFormatError(
                        "Формат файла не поддерживается"
                    )
                check_access(Path(name).stem.replace("_", " "))
                digest = hashlib.sha256(content).hexdigest()
                order.append(digest)
                if digest in documents or digest in staged:
                    continue
                existing = self.repository.find_by_sha256(digest)
                if existing:
                    old = self.repository.get_parsed(existing.doc_id)
                    if old:
                        check_upload_text(old.source_text, digest=digest)
                        documents[digest] = existing
                        continue
                staged[digest] = self._reserve(staging, name, content)
            pending: dict[str, ParsedDocument] = {}
            for digest, parsed in zip(
                staged, self._parse_all(list(staged.values()))
            ):
                check_access(parsed.source_text)
                parsed = hide_personal_data(parsed, digest=digest)
                # Страховка: после скрытия текст проходит прежнюю проверку.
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

    def _reserve(
        self, staging: Path, name: str, content: bytes
    ) -> tuple[str, Path]:
        """Номер выдаётся по порядку файлов в пакете, до разбора."""
        doc_id = self.repository.next_doc_id()
        directory = staging / doc_id
        directory.mkdir()
        path = directory / name
        path.write_bytes(content)
        return doc_id, path

    def _parse_all(
        self, reserved: list[tuple[str, Path]]
    ) -> list[ParsedDocument]:
        """Результаты в порядке файлов; первая ошибка отменяет остальные.

        Файлы разбираются в отдельных процессах: PDFium, которым
        pdfplumber рисует страницу для OCR, нельзя вызывать из двух потоков.
        """
        workers = min(self.workers, len(reserved))
        started_at = self.clock.now()
        if workers <= 1:
            results = [
                _parse_file(self.parser, doc_id, path)
                for doc_id, path in reserved
            ]
        else:
            pool = ProcessPoolExecutor(
                max_workers=workers,
                mp_context=multiprocessing.get_context("spawn"),
            )
            try:
                results = list(
                    pool.map(
                        _parse_file,
                        [self.parser] * len(reserved),
                        *zip(*reserved),
                    )
                )
            finally:
                pool.shutdown(cancel_futures=True)
        parsed_documents = []
        for (_, path), (parsed, duration_ms) in zip(reserved, results):
            check_office_notes(path)
            self.telemetry.record_stage(
                StageRecord(
                    run_id=None,
                    stage=Stage.PARSE,
                    started_at=started_at,
                    duration_ms=duration_ms,
                    items_in=1,
                    items_out=len(parsed.blocks),
                )
            )
            parsed_documents.append(parsed)
        return parsed_documents


def _parse_file(
    parser: Parser, doc_id: str, path: Path
) -> tuple[ParsedDocument, int]:
    started = time.perf_counter()
    parsed = parser(path, doc_id)
    return parsed, round((time.perf_counter() - started) * 1000)
