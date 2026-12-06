"""HTTP API сервиса выгрузки (docs/contract.md, раздел 9)."""

from collections.abc import Iterator
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import Response
import httpx

from sbornik_exporter.backend import (
    BackendClient,
    BackendUnavailableError,
    ExportError,
    RunNotFoundError,
    RunNotReadyError,
)
from sbornik_exporter.naming import content_disposition
from sbornik_exporter.parts import PARTS, REPORT_FORMATS
from sbornik_exporter.service import ExportService
from sbornik_exporter.settings import ExporterSettings

ERROR_CODES: dict[type[ExportError], int] = {
    RunNotFoundError: status.HTTP_404_NOT_FOUND,
    RunNotReadyError: status.HTTP_409_CONFLICT,
    BackendUnavailableError: status.HTTP_502_BAD_GATEWAY,
}


def create_app(
    http: httpx.Client | None = None, data_dir: Path | None = None
) -> FastAPI:
    """Приложение; в тестах сюда передают фейковый бэкенд."""
    settings = ExporterSettings()
    folder = data_dir or settings.data_dir
    app = FastAPI(title="Сборщик правок — выгрузка", version="0.1.0")

    def get_service() -> Iterator[ExportService]:
        if http is not None:
            yield ExportService(BackendClient(http), folder)
            return
        with httpx.Client(
            base_url=settings.backend_url, timeout=settings.timeout_s
        ) as client:
            yield ExportService(BackendClient(client), folder)

    @app.get("/api/exports/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/exports/{run_id}")
    def export_archive(
        run_id: str,
        report: list[str] = Query(default=["html"]),
        include: list[str] = Query(default=[]),
        service: ExportService = Depends(get_service),
    ) -> Response:
        _check_choice("report", report, REPORT_FORMATS)
        _check_choice("include", include, PARTS)
        try:
            result = service.build(run_id, report, include)
        except ExportError as error:
            raise HTTPException(ERROR_CODES[type(error)], str(error))
        return Response(
            result.content,
            media_type="application/zip",
            headers={
                "Content-Disposition": content_disposition(run_id, result.name)
            },
        )

    return app


def _check_choice(field: str, values: list[str], allowed) -> None:
    unknown = [value for value in values if value not in allowed]
    if unknown:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{field}: неизвестно {', '.join(unknown)}; "
            f"можно {', '.join(allowed)}",
        )


app = create_app()
