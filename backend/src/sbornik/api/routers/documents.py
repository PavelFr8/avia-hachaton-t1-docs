from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Response,
    status,
    UploadFile,
)

from sbornik.adapters.parsers import UnsupportedFormatError
from sbornik.api.container import Container
from sbornik.api.deps import get_container
from sbornik.application.data_policy import RestrictedDocumentError
from sbornik.domain.models import Document, DocumentPatch, DocumentText

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("", status_code=status.HTTP_201_CREATED)
def upload_documents(
    files: list[UploadFile],
    container: Container = Depends(get_container),
) -> list[Document]:
    try:
        return container.documents.upload_many(
            (upload.filename or "", upload.file.read()) for upload in files
        )
    except RestrictedDocumentError as error:
        raise HTTPException(422, str(error)) from error
    except UnsupportedFormatError as error:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(error)
        ) from error


@router.get("")
def list_documents(
    run_id: str | None = None,
    container: Container = Depends(get_container),
) -> list[Document]:
    repository = container.repository
    if run_id is None:
        return repository.list_documents()
    if repository.get_run(run_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Запуск не найден")
    documents, _ = repository.get_run_sources(run_id)
    return documents


@router.get("/{doc_id}")
def get_document(
    doc_id: str, container: Container = Depends(get_container)
) -> Document:
    document = container.repository.get_document(doc_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Документ не найден")
    return document


@router.get("/{doc_id}/text")
def get_document_text(
    doc_id: str,
    run_id: str | None = None,
    container: Container = Depends(get_container),
) -> DocumentText:
    repository = container.repository
    parsed = (
        repository.get_parsed(doc_id)
        if run_id is None
        else repository.get_run_parsed(run_id, doc_id)
    )
    if parsed is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Документ не найден")
    return DocumentText(
        doc_id=doc_id,
        source_text=parsed.source_text,
        clauses=parsed.clauses,
    )


@router.patch("/{doc_id}")
def patch_document(
    doc_id: str,
    patch: DocumentPatch,
    container: Container = Depends(get_container),
) -> Document:
    document = container.repository.update_document(doc_id, patch)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Документ не найден")
    return document


@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    doc_id: str, container: Container = Depends(get_container)
) -> Response:
    if not container.repository.delete_document(doc_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Документ не найден")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
