"""Телеметрия в памяти с копией в JSONL. Владелец — Максим.

Дальше — SQLite для дашборда с тем же интерфейсом TelemetrySink.
"""

from pathlib import Path
import threading

from sbornik.domain.models import LLMCallRecord, StageRecord


class InMemoryTelemetry:
    def __init__(self, jsonl_dir: Path | None = None) -> None:
        self._lock = threading.Lock()
        self.stages: list[StageRecord] = []
        self.llm_calls: list[LLMCallRecord] = []
        self._jsonl_dir = jsonl_dir

    def record_stage(self, record: StageRecord) -> None:
        with self._lock:
            self.stages.append(record)
            self._append("stages.jsonl", record.model_dump_json())

    def record_llm_call(self, record: LLMCallRecord) -> None:
        with self._lock:
            self.llm_calls.append(record)
            self._append("llm_calls.jsonl", record.model_dump_json())

    def _append(self, file_name: str, line: str) -> None:
        if self._jsonl_dir is None:
            return
        self._jsonl_dir.mkdir(parents=True, exist_ok=True)
        with (self._jsonl_dir / file_name).open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
