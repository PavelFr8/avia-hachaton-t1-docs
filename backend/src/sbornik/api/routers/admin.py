import re

from fastapi import APIRouter, Depends, HTTPException, Response

from sbornik.adapters.storage.benchmark_sources import verified_bytes
from sbornik.api.container import Container
from sbornik.api.deps import get_container
from sbornik.application.metrics import build_admin_metrics
from sbornik.domain.models import AdminMetrics

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/metrics")
def admin_metrics(
    run_id: str | None = None,
    container: Container = Depends(get_container),
) -> AdminMetrics:
    metrics = build_admin_metrics(
        container.repository,
        container.telemetry,
        container.settings.eval_results,
        container.clock,
        run_id,
        checkpoint_dir=container.settings.eval_checkpoint_dir,
    )
    directory = container.settings.eval_source_dir
    if directory is None:
        return metrics
    available: dict[str, bool] = {}
    for report in metrics.benchmarks:
        extension = "pdf" if report.source_kind == "original_pdf" else "md"
        for case in report.cases:
            for side in (case.left, case.right):
                if side.sha256 is None:
                    continue
                name = f"{side.sha256}.{extension}"
                if name not in available:
                    available[name] = (
                        verified_bytes(directory, name) is not None
                    )
                if available[name]:
                    page = (side.url or "").partition("#")[2]
                    suffix = (
                        f"#{page}"
                        if re.fullmatch(r"page=[1-9][0-9]*", page)
                        else ""
                    )
                    side.url = f"/api/admin/benchmark-sources/{name}{suffix}"
    return metrics


@router.get(
    "/benchmark-sources/{name}",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}, "text/plain": {}}}},
)
def benchmark_source(
    name: str, container: Container = Depends(get_container)
) -> Response:
    data = verified_bytes(container.settings.eval_source_dir, name)
    if data is None:
        raise HTTPException(404, "Оригинал недоступен")
    media_type = "application/pdf" if name.endswith(".pdf") else "text/plain"
    return Response(
        content=data,
        media_type=media_type,
        headers={"X-Content-Type-Options": "nosniff"},
    )
