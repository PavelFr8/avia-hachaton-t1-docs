"""Сборка архива с итогами проверки."""

from dataclasses import dataclass
from pathlib import Path

from sbornik_exporter.archive import pack
from sbornik_exporter.backend import BackendClient, RunNotReadyError
from sbornik_exporter.naming import archive_name
from sbornik_exporter.parts import ExportContext, PARTS, report_file


@dataclass(frozen=True)
class ExportResult:
    name: str
    content: bytes


class ExportService:
    def __init__(self, backend: BackendClient, data_dir: Path):
        self._backend = backend
        self._data_dir = data_dir

    def build(
        self, run_id: str, report_format: str, include: list[str]
    ) -> ExportResult:
        """Отчёт в одном формате плюс выбранные части архива."""
        run = self._backend.run(run_id)
        if run.status != "done":
            raise RunNotReadyError("Анализ ещё не завершён")
        name = archive_name(
            self._backend.file_names(run.doc_ids), run.analysis_date
        )
        context = ExportContext(run, self._backend, self._data_dir)
        files = [report_file(context, report_format)]
        for key, part in PARTS.items():
            if key in include:
                files.extend(part.collect(context))
        return ExportResult(name, pack(name, files))
