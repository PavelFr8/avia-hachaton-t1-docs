"""Клиент API бэкенда: запуск, документы, отчёт и черновики."""

from dataclasses import dataclass

import httpx


class ExportError(Exception):
    """Архив собрать нельзя; у каждой причины свой HTTP-код."""


class RunNotFoundError(ExportError):
    pass


class RunNotReadyError(ExportError):
    pass


class BackendUnavailableError(ExportError):
    pass


@dataclass(frozen=True)
class RunInfo:
    run_id: str
    status: str
    analysis_date: str
    doc_ids: list[str]


@dataclass(frozen=True)
class DocumentInfo:
    doc_id: str
    file_name: str
    # страницы, текст которых получен OCR; пусто — текст из файла
    ocr_pages: list[int]


@dataclass(frozen=True)
class DraftFile:
    doc_id: str
    path: str
    diff_path: str


class BackendClient:
    def __init__(self, http: httpx.Client):
        self._http = http

    def run(self, run_id: str) -> RunInfo:
        data = self._send("GET", f"/api/analyses/{run_id}").json()
        return RunInfo(
            run_id=data["run_id"],
            status=data["status"],
            analysis_date=data["analysis_date"],
            doc_ids=data["doc_ids"],
        )

    def documents(self, run: RunInfo) -> list[DocumentInfo]:
        """Документы и страницы OCR из снимка прогона в порядке загрузки."""
        items = self._send(
            "GET", "/api/documents", {"run_id": run.run_id}
        ).json()
        known = {item["doc_id"]: item for item in items}
        return [
            DocumentInfo(
                doc_id=doc_id,
                file_name=known.get(doc_id, {}).get("file_name", doc_id),
                ocr_pages=known.get(doc_id, {}).get("ocr_pages", []),
            )
            for doc_id in run.doc_ids
        ]

    def report(self, run_id: str, report_format: str) -> bytes:
        path = f"/api/analyses/{run_id}/export"
        return self._send("GET", path, {"format": report_format}).content

    def drafts(self, run_id: str) -> list[DraftFile]:
        """Собрать копии с принятыми правками; бэкенд пишет их на диск."""
        data = self._send("POST", f"/api/analyses/{run_id}/draft").json()
        return [DraftFile(**item) for item in data["files"]]

    def _send(
        self, method: str, path: str, params: dict | None = None
    ) -> httpx.Response:
        try:
            response = self._http.request(method, path, params=params)
        except httpx.HTTPError as error:
            raise BackendUnavailableError(f"Бэкенд недоступен: {error}")
        if response.status_code == 404:
            raise RunNotFoundError("Запуск не найден")
        if response.is_error:
            raise BackendUnavailableError(
                f"Бэкенд ответил {response.status_code} на {path}"
            )
        return response
