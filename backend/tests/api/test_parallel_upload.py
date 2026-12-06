"""Файлы пакета разбираются одновременно.

Распознавание сканов занимает почти всё время загрузки, а Tesseract
работает в одном потоке. Номера и порядок документов остаются такими же,
как при разборе по одному.
"""

from pathlib import Path
import time

from sbornik.adapters.parsers import parse_document
from sbornik.application.documents import DocumentService

FILES = [
    ("a.txt", "1.1 Первый документ.".encode()),
    ("b.txt", "1.1 Второй документ.".encode()),
]
WAIT_S = 10


def _wait_for(marker: Path) -> None:
    deadline = time.monotonic() + WAIT_S
    while not marker.exists():
        if time.monotonic() > deadline:
            raise TimeoutError(f"{marker.name} не появился: разбор по одному")
        time.sleep(0.01)


def parse_when_both_started(path: Path, doc_id: str):
    # Отметки лежат в общей папке пакета и видны из любого процесса.
    batch = path.parent.parent
    (batch / f"{path.name}.started").touch()
    other = "b.txt" if path.name == "a.txt" else "a.txt"
    _wait_for(batch / f"{other}.started")
    return parse_document(path, doc_id)


def parse_second_first(path: Path, doc_id: str):
    batch = path.parent.parent
    if path.name == "a.txt":
        _wait_for(batch / "b.txt.done")
    parsed = parse_document(path, doc_id)
    if path.name == "b.txt":
        (batch / "b.txt.done").touch()
    return parsed


def service(container, parser) -> DocumentService:
    documents = container.documents
    return DocumentService(
        documents.repository,
        documents.telemetry,
        documents.uploads_dir,
        documents.clock,
        workers=len(FILES),
        parser=parser,
    )


def test_batch_files_are_parsed_concurrently(container):
    documents = service(container, parse_when_both_started).upload_many(FILES)
    assert [d.file_name for d in documents] == ["a.txt", "b.txt"]


def test_slow_first_file_keeps_its_number(container):
    documents = service(container, parse_second_first).upload_many(FILES)
    assert [(d.doc_id, d.file_name) for d in documents] == [
        ("DOC-001", "a.txt"),
        ("DOC-002", "b.txt"),
    ]
