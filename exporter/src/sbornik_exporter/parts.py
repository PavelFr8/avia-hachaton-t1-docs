"""Части архива. Новая часть — класс с key и collect() в реестре PARTS."""

from dataclasses import dataclass
from functools import cached_property
import json
from pathlib import Path
from typing import Protocol

from sbornik_exporter.backend import (
    BackendClient,
    BackendUnavailableError,
    DraftFile,
    RunInfo,
)

# формат отчёта → расширение файла в архиве
REPORT_FORMATS = {"json": "json", "html": "html", "docx": "docx"}


@dataclass(frozen=True)
class ArchiveFile:
    path: str  # путь внутри папки архива
    content: bytes


class ExportContext:
    """Что знают части архива: запуск, бэкенд и папка данных."""

    def __init__(self, run: RunInfo, backend: BackendClient, data_dir: Path):
        self.run = run
        self.backend = backend
        self.data_dir = data_dir.resolve()

    @cached_property
    def drafts(self) -> list[DraftFile]:
        # копии и diff берутся из одного вызова, даже если нужны обе части
        return self.backend.drafts(self.run.run_id)

    def read(self, path: str) -> bytes:
        """Прочитать файл бэкенда; за пределами папки данных — отказ."""
        file = Path(path).resolve()
        if not file.is_relative_to(self.data_dir):
            raise BackendUnavailableError(
                "Бэкенд вернул путь вне папки данных"
            )
        return file.read_bytes()


def report_file(context: ExportContext, report_format: str) -> ArchiveFile:
    content = context.backend.report(context.run.run_id, report_format)
    if report_format == "json":
        # отчёт тот же, но с отступами: его будет читать человек
        report = json.loads(content)
        content = json.dumps(report, ensure_ascii=False, indent=2).encode()
    return ArchiveFile(f"отчёт.{REPORT_FORMATS[report_format]}", content)


class ArchivePart(Protocol):
    key: str

    def collect(self, context: ExportContext) -> list[ArchiveFile]: ...


class DraftsPart:
    key = "drafts"

    def collect(self, context: ExportContext) -> list[ArchiveFile]:
        return [
            ArchiveFile(
                f"согласованные/{Path(draft.path).name}",
                context.read(draft.path),
            )
            for draft in context.drafts
        ]


class DiffsPart:
    key = "diffs"

    def collect(self, context: ExportContext) -> list[ArchiveFile]:
        return [
            ArchiveFile(
                f"diff/{Path(draft.diff_path).name}",
                context.read(draft.diff_path),
            )
            for draft in context.drafts
        ]


# порядок реестра — порядок частей в архиве
PARTS: dict[str, ArchivePart] = {
    part.key: part for part in (DraftsPart(), DiffsPart())
}
