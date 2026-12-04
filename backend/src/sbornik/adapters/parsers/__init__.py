"""Адаптеры форматов. Владелец — Саня.

ЗАГЛУШКА шага 0: читает только TXT в UTF-8, блоки и пункты не строит,
метаданные берёт из contracts/documents.sample.json по имени файла.
Заменить реализацией по docs/contract.md, раздел 4.
"""

import hashlib
from pathlib import Path

from sbornik.domain.enums import FileFormat
from sbornik.domain.models import Document, ParsedDocument
from sbornik.samples import remap_doc_ids, sample_documents

SUPPORTED_SUFFIXES = {f".{fmt.value}": fmt for fmt in FileFormat}


class UnsupportedFormatError(ValueError):
    """Формат файла не поддерживается."""


def parse_document(path: Path, doc_id: str) -> ParsedDocument:
    """Читает файл, строит блоки, дерево пунктов и метаданные."""
    file_format = SUPPORTED_SUFFIXES.get(path.suffix.lower())
    if file_format is None:
        raise UnsupportedFormatError(f"Формат {path.suffix} не поддерживается")
    if file_format != FileFormat.TXT:
        raise UnsupportedFormatError(f"Формат {path.suffix} ещё не реализован")
    raw = path.read_bytes()
    source_text = raw.decode("utf-8").replace("\r\n", "\n")
    sha256 = hashlib.sha256(raw).hexdigest()
    document = _document_from_sample(path.name, sha256, doc_id)
    if document is None:
        document = Document(
            doc_id=doc_id,
            file_name=path.name,
            format=file_format,
            sha256=sha256,
            created_for_testing=source_text.startswith(
                "created_for_testing: true"
            ),
            warnings=["Метаданные не разобраны: заглушка парсера"],
        )
    return ParsedDocument(
        document=document, source_text=source_text, blocks=[], clauses=[]
    )


def _document_from_sample(
    file_name: str, sha256: str, doc_id: str
) -> Document | None:
    for sample in sample_documents():
        if sample.file_name == file_name and sample.sha256 == sha256:
            remapped = remap_doc_ids(
                sample.model_dump_json(), {sample.doc_id: doc_id}
            )
            return Document.model_validate_json(remapped)
    return None
