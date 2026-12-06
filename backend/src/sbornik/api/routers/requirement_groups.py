from fastapi import APIRouter, Depends, HTTPException, status

from sbornik.api.container import Container
from sbornik.api.deps import get_container
from sbornik.application.requirement_groups import (
    group_target_ids,
    RequirementGroup,
    review_requirement_groups,
)
from sbornik.domain.enums import RunStatus
from sbornik.domain.models import FindingFilters

router = APIRouter(prefix="/analyses/{run_id}/groups", tags=["analyses"])


@router.get("")
def list_requirement_groups(
    run_id: str, container: Container = Depends(get_container)
) -> list[RequirementGroup]:
    repo = container.repository
    run = repo.get_run(run_id)
    if run is None:
        raise HTTPException(404, "Проверка не найдена")
    if run.status != RunStatus.DONE:
        raise HTTPException(409, "Сводка доступна после завершения проверки")
    documents, claims = repo.get_run_sources(run_id)
    findings = repo.list_findings(run_id, FindingFilters())
    return review_requirement_groups(
        documents, claims, findings, run.analysis_date
    )


@router.post("/{group_id}/accept", status_code=status.HTTP_201_CREATED)
def accept_requirement_group(
    run_id: str, group_id: str, container: Container = Depends(get_container)
) -> RequirementGroup:
    groups = list_requirement_groups(run_id, container)
    group = next((g for g in groups if g.group_id == group_id), None)
    if group is None:
        raise HTTPException(404, "Группа не найдена")
    targets = group_target_ids(group)
    if not group.actionable or not targets:
        raise HTTPException(409, group.reason)
    if not container.repository.accept_group(
        run_id, group.finding_ids, targets, container.clock.now()
    ):
        raise HTTPException(409, "В группе уже есть другое решение редактора")
    group.accepted = True
    return group
