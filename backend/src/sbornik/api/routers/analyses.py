import io
import json
from pathlib import Path
from typing import Literal
import zipfile

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    status,
)
from fastapi.responses import JSONResponse, Response

from sbornik.adapters.exporters.docx_export import export_docx
from sbornik.adapters.exporters.html_export import export_html
from sbornik.adapters.exporters.json_export import export_json
from sbornik.adapters.exporters.report import build_report, ReportView
from sbornik.api.container import Container
from sbornik.api.deps import get_container
from sbornik.application.analysis import UnknownDocumentError
from sbornik.domain.enums import ContradictionType, Severity, Verdict
from sbornik.domain.models import (
    AnalysisRequest,
    AnalysisRun,
    CascadeItem,
    Decision,
    DecisionIn,
    Document,
    DraftResult,
    Finding,
    FindingFilters,
)

router = APIRouter(tags=["analyses"])

NOT_IMPLEMENTED = status.HTTP_501_NOT_IMPLEMENTED
DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)
ZipPart = Literal["json", "html", "docx", "drafts", "diffs"]
DRAFTS_FOLDER = "согласованные"
DIFFS_FOLDER = "diff"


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
    format: Literal["json", "html", "docx"] = "json",
    container: Container = Depends(get_container),
) -> Response:
    run = _run_or_404(container, run_id)
    disposition = _attachment(f"sbornik_{run_id}.{format}")
    if format == "json":
        return JSONResponse(_json_report(container, run), headers=disposition)
    if format == "html":
        return Response(
            export_html(_report_view(container, run)),
            media_type="text/html; charset=utf-8",
            headers=disposition,
        )
    return Response(
        export_docx(_report_view(container, run)),
        media_type=DOCX_MIME,
        headers=disposition,
    )


@router.get("/analyses/{run_id}/export/zip")
def export_zip(
    run_id: str,
    include: list[ZipPart] = Query(min_length=1),
    container: Container = Depends(get_container),
) -> Response:
    """Архив из выбранных частей: отчёты и копии с принятыми правками."""
    run = _run_or_404(container, run_id)
    files: dict[str, bytes] = {}
    if "json" in include:
        report = _json_report(container, run)
        files[f"sbornik_{run_id}.json"] = json.dumps(
            report, ensure_ascii=False, indent=2
        ).encode("utf-8")
    if "html" in include:
        html = export_html(_report_view(container, run))
        files[f"sbornik_{run_id}.html"] = html.encode("utf-8")
    if "docx" in include:
        files[f"sbornik_{run_id}.docx"] = export_docx(
            _report_view(container, run)
        )
    if "drafts" in include or "diffs" in include:
        for draft in container.drafts.create(run_id).files:
            if "drafts" in include:
                path = Path(draft.path)
                files[f"{DRAFTS_FOLDER}/{path.name}"] = path.read_bytes()
            if "diffs" in include:
                path = Path(draft.diff_path)
                files[f"{DIFFS_FOLDER}/{path.name}"] = path.read_bytes()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers=_attachment(f"sbornik_{run_id}.zip"),
    )


@router.post("/analyses/{run_id}/draft", status_code=status.HTTP_201_CREATED)
def create_draft(
    run_id: str, container: Container = Depends(get_container)
) -> DraftResult:
    _run_or_404(container, run_id)
    return container.drafts.create(run_id)


def _attachment(file_name: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{file_name}"'}


def _run_documents(container: Container, run: AnalysisRun) -> list[Document]:
    return [
        document
        for document in container.repository.list_documents()
        if document.doc_id in run.doc_ids
    ]


def _json_report(container: Container, run: AnalysisRun) -> dict:
    repository = container.repository
    return export_json(
        run,
        _run_documents(container, run),
        repository.list_findings(run.run_id, FindingFilters()),
        repository.list_decisions(run.run_id),
        container.clock.now(),
    )


def _report_view(container: Container, run: AnalysisRun) -> ReportView:
    return build_report(
        run,
        _run_documents(container, run),
        container.repository.list_findings(run.run_id, FindingFilters()),
        container.clock.now(),
    )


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
