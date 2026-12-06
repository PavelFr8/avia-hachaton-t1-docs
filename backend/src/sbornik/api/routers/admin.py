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
    if run_id is not None and metrics.run_id is None:
        raise HTTPException(404, "Запуск не найден")
    directory = container.settings.eval_source_dir
    if directory is None:
        return metrics
    available: dict[str, bool] = {}
    for report in metrics.benchmarks:
        if report.source_kind == "original_pdf":
            continue
        for case in report.cases:
            for side in (case.left, case.right):
                if side.sha256 is None:
                    continue
                name = f"{side.sha256}.md"
                if name not in available:
                    available[name] = (
                        verified_bytes(directory, name) is not None
                    )
                if available[name]:
                    side.url = f"/api/admin/benchmark-sources/{name}"
    return metrics


@router.get(
    "/benchmark-sources/{name}",
    response_class=Response,
    responses={200: {"content": {"text/plain": {}}}},
)
def benchmark_source(
    name: str, container: Container = Depends(get_container)
) -> Response:
    data = verified_bytes(container.settings.eval_source_dir, name)
    if data is None:
        raise HTTPException(404, "Оригинал недоступен")
    return Response(
        content=data,
        media_type="text/plain",
        headers={"X-Content-Type-Options": "nosniff"},
    )
