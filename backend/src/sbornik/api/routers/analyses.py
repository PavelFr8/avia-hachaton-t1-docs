from typing import Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    status,
)
from fastapi.responses import JSONResponse, Response

from sbornik.adapters.exporters.docx_export import export_docx
from sbornik.adapters.exporters.html_export import export_html
from sbornik.adapters.exporters.json_export import export_json, export_judge
from sbornik.adapters.exporters.report import build_report
from sbornik.api.container import Container
from sbornik.api.deps import get_container
from sbornik.application.analysis import UnknownDocumentError
from sbornik.application.data_policy import RestrictedDocumentError
from sbornik.domain.enums import ContradictionType, Severity, Verdict
from sbornik.domain.models import (
    AnalysisRequest,
    AnalysisRun,
    CascadeItem,
    Decision,
    DecisionIn,
    DraftResult,
    Finding,
    FindingFilters,
)

router = APIRouter(tags=["analyses"])

NOT_IMPLEMENTED = status.HTTP_501_NOT_IMPLEMENTED
DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


@router.post(
    "/analyses", status_code=status.HTTP_202_ACCEPTED, tags=["analyses"]
)
def start_analysis(
    request: AnalysisRequest,
    background: BackgroundTasks,
    container: Container = Depends(get_container),
) -> AnalysisRun:
    try:
        run = container.analysis.start(request)
    except RestrictedDocumentError as error:
        raise HTTPException(422, str(error)) from error
    except UnknownDocumentError as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Нет документов: {error}",
        ) from error
    background.add_task(container.analysis.execute, run.run_id)
    return run


@router.get("/analyses")
def list_analyses(
    container: Container = Depends(get_container),
) -> list[AnalysisRun]:
    return container.repository.list_runs()


@router.get("/analyses/{run_id}")
def get_analysis(
    run_id: str, container: Container = Depends(get_container)
) -> AnalysisRun:
    return _run_or_404(container, run_id)


@router.get("/analyses/{run_id}/findings")
def list_findings(
    run_id: str,
    verdict: Verdict | None = None,
    type: ContradictionType | None = None,
    severity: Severity | None = None,
    doc_id: str | None = None,
    container: Container = Depends(get_container),
) -> list[Finding]:
    _run_or_404(container, run_id)
    filters = FindingFilters(
        verdict=verdict, type=type, severity=severity, doc_id=doc_id
    )
    return container.repository.list_findings(run_id, filters)


@router.get("/analyses/{run_id}/findings/{finding_id}")
def get_finding(
    run_id: str,
    finding_id: str,
    container: Container = Depends(get_container),
) -> Finding:
    return _finding_or_404(container, run_id, finding_id)


@router.get("/analyses/{run_id}/findings/{finding_id}/cascade")
def get_cascade(
    run_id: str,
    finding_id: str,
    container: Container = Depends(get_container),
) -> list[CascadeItem]:
    _finding_or_404(container, run_id, finding_id)
    raise HTTPException(NOT_IMPLEMENTED, "Каскад правок ещё не реализован")


@router.post(
    "/analyses/{run_id}/findings/{finding_id}/decisions",
    status_code=status.HTTP_201_CREATED,
)
def decide(
    run_id: str,
    finding_id: str,
    decision_in: DecisionIn,
    container: Container = Depends(get_container),
) -> Decision:
    finding = _finding_or_404(container, run_id, finding_id)
    decision = Decision(
        **decision_in.model_dump(),
        decision_id=container.repository.next_decision_id(),
        run_id=run_id,
        finding_id=finding_id,
        original_text=finding.proposal.text if finding.proposal else None,
        at=container.clock.now(),
    )
    container.repository.save_decision(decision)
    return decision


@router.get("/decisions", tags=["decisions"])
def list_decisions(
    run_id: str | None = None,
    container: Container = Depends(get_container),
) -> list[Decision]:
    return container.repository.list_decisions(run_id)


@router.get("/analyses/{run_id}/export")
def export_analysis(
    run_id: str,
    format: Literal["json", "full", "html", "docx"] = "full",
    container: Container = Depends(get_container),
) -> Response:
    run = _run_or_404(container, run_id)
    repository = container.repository
    documents, claims = repository.get_run_sources(run_id)
    findings = repository.list_findings(run_id, FindingFilters())
    generated_at = container.clock.now()
    extension = "json" if format == "full" else format
    disposition = {
        "Content-Disposition": (
            f'attachment; filename="sbornik_{run_id}.{extension}"'
        )
    }
    if format == "json":
        return JSONResponse(
            export_judge(documents, claims, findings), headers=disposition
        )
    if format == "full":
        report = export_json(
            run,
            documents,
            claims,
            findings,
            repository.list_decisions(run_id),
            generated_at,
        )
        return JSONResponse(report, headers=disposition)
    view = build_report(run, documents, findings, generated_at, claims)
    if format == "html":
        return Response(
            export_html(view),
            media_type="text/html; charset=utf-8",
            headers=disposition,
        )
    return Response(
        export_docx(view), media_type=DOCX_MIME, headers=disposition
    )


@router.post("/analyses/{run_id}/draft", status_code=status.HTTP_201_CREATED)
def create_draft(
    run_id: str, container: Container = Depends(get_container)
) -> DraftResult:
    _run_or_404(container, run_id)
    return container.drafts.create(run_id)


def _run_or_404(container: Container, run_id: str) -> AnalysisRun:
    run = container.repository.get_run(run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Запуск не найден")
    return run


def _finding_or_404(
    container: Container, run_id: str, finding_id: str
) -> Finding:
    _run_or_404(container, run_id)
    finding = container.repository.get_finding(run_id, finding_id)
    if finding is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Находка не найдена")
    return finding
