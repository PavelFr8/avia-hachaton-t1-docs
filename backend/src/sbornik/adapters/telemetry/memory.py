"""Телеметрия одного процесса с восстановлением истории из JSONL."""

import logging
from pathlib import Path
import threading

from pydantic import BaseModel, ValidationError

from sbornik.domain.models import LLMCallRecord, StageRecord


def _read_records[T: BaseModel](
    directory: Path | None, name: str, model: type[T]
) -> list[T]:
    if directory is None or not (directory / name).is_file():
        return []
    records = []
    with (directory / name).open("rb") as stream:
        for line_number, line in enumerate(stream, start=1):
            try:
                records.append(model.model_validate_json(line))
            except ValidationError:
                logging.getLogger(__name__).warning(
                    "Пропущена повреждённая запись %s:%d", name, line_number
                )
    return records


class InMemoryTelemetry:
    def __init__(self, jsonl_dir: Path | None = None) -> None:
        self._lock = threading.Lock()
        self.stages = _read_records(jsonl_dir, "stages.jsonl", StageRecord)
        self.llm_calls = _read_records(
            jsonl_dir, "llm_calls.jsonl", LLMCallRecord
        )
        self._jsonl_dir = jsonl_dir

    def for_run(
        self, run_id: str | None
    ) -> tuple[list[StageRecord], list[LLMCallRecord]]:
        if run_id is None:
            return [], []
        with self._lock:
            return (
                [r for r in self.stages if r.run_id == run_id],
                [r for r in self.llm_calls if r.run_id == run_id],
            )

    def record_stage(self, record: StageRecord) -> None:
        with self._lock:
            self._append("stages.jsonl", record.model_dump_json())
            self.stages.append(record)

    def record_llm_call(self, record: LLMCallRecord) -> None:
        with self._lock:
            self._append("llm_calls.jsonl", record.model_dump_json())
            self.llm_calls.append(record)

    def _append(self, file_name: str, line: str) -> None:
        if self._jsonl_dir is None:
            return
        self._jsonl_dir.mkdir(parents=True, exist_ok=True)
        with (self._jsonl_dir / file_name).open("a+b") as fh:
            if fh.tell():
                fh.seek(-1, 2)
                if fh.read(1) != b"\n":
                    fh.write(b"\n")
            fh.write((line + "\n").encode("utf-8"))
