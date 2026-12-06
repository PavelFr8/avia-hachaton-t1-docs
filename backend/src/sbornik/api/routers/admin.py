from fastapi import APIRouter, Depends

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
    return build_admin_metrics(
        container.repository,
        container.telemetry,
        container.settings.eval_results,
        container.clock,
        run_id,
        checkpoint_dir=container.settings.eval_checkpoint_dir,
    )
