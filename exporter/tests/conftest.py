"""Фейковый бэкенд: отвечает как API Сборщика правок, без сети."""

from dataclasses import dataclass, field
import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
import pytest

from sbornik_exporter.main import create_app

RUN_ID = "RUN-0001"
REPORTS = {
    "json": json.dumps({"run_id": RUN_ID, "conflicts": []}).encode(),
    "html": "<h1>Отчёт</h1>".encode(),
    "docx": b"PK\x03\x04docx",
}


@dataclass
class FakeBackend:
    data_dir: Path
    status: str = "done"
    file_names: list[str] = field(
        default_factory=lambda: ["demo1_normativ.txt", "demo2_reglament.txt"]
    )
    drafts: list[dict] = field(default_factory=list)
    # doc_id → страницы, распознанные OCR
    ocr_pages: dict[str, list[int]] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)
    removed_docs: set[str] = field(default_factory=set)
    down: bool = False

    def add_draft(
        self, stem: str, text: str, diff: str, doc_id: str | None = None
    ) -> None:
        folder = self.data_dir / "drafts" / RUN_ID
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{stem}.согласовано.txt"
        diff_path = folder / f"{stem}.diff"
        path.write_text(text, encoding="utf-8")
        diff_path.write_text(diff, encoding="utf-8")
        self.drafts.append(
            {
                "doc_id": doc_id or stem,
                "path": str(path),
                "diff_path": str(diff_path),
            }
        )

    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("нет связи", request=request)
        route = f"{request.method} {request.url.path}"
        self.calls.append(route)
        doc_ids = [f"DOC-{index:03d}" for index in range(len(self.file_names))]
        if route == f"GET /api/analyses/{RUN_ID}":
            return httpx.Response(
                200,
                json={
                    "run_id": RUN_ID,
                    "status": self.status,
                    "analysis_date": "2026-12-06",
                    "doc_ids": doc_ids,
                },
            )
        documents = [
            {
                "doc_id": doc_id,
                "file_name": name,
                "ocr_pages": self.ocr_pages.get(doc_id, []),
            }
            for doc_id, name in zip(doc_ids, self.file_names)
        ]
        if route == "GET /api/documents":
            if request.url.params.get("run_id") == RUN_ID:
                return httpx.Response(200, json=documents)
            return httpx.Response(
                200,
                json=[
                    d
                    for d in documents
                    if d["doc_id"] not in self.removed_docs
                ],
            )
        if route == f"GET /api/analyses/{RUN_ID}/export":
            report_format = request.url.params["format"]
            return httpx.Response(200, content=REPORTS[report_format])
        if route == f"POST /api/analyses/{RUN_ID}/draft":
            return httpx.Response(201, json={"files": self.drafts})
        return httpx.Response(404, json={"detail": "Запуск не найден"})


@pytest.fixture
def backend(tmp_path: Path) -> FakeBackend:
    return FakeBackend(data_dir=tmp_path / "data")


@pytest.fixture
def client(backend: FakeBackend) -> TestClient:
    http = httpx.Client(
        base_url="http://backend",
        transport=httpx.MockTransport(backend.handle),
    )
    return TestClient(create_app(http=http, data_dir=backend.data_dir))
