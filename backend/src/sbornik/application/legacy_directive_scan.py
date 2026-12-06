"""Re-read an archived PDF header without changing its upload."""

from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import multiprocessing
from pathlib import Path
import subprocess
from threading import Lock

import pdfplumber
from pdfplumber.utils.exceptions import PdfminerException

from sbornik.adapters.parsers.headers import directive_issue
from sbornik.adapters.parsers.ocr import (
    ocr_number_candidate,
    OcrError,
    recognize_page,
)
from sbornik.application.data_policy import (
    check_access,
    check_upload_text,
    hide_text,
)
from sbornik.domain.extraction.dates import source_date
from sbornik.domain.text import SOURCE_LINE

_header_lock = Lock()


def _scan_page(content):
    with pdfplumber.open(BytesIO(content)) as pdf:
        return recognize_page(pdf.pages[0])


def _read_first_page(content):
    # PDFium rendering must not share a process with concurrent upload reads.
    with ProcessPoolExecutor(
        max_workers=1, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        return pool.submit(_scan_page, content).result()


@lru_cache(maxsize=32)
def _archived_issue(path, digest):
    content = path.read_bytes()
    if sha256(content).hexdigest() != digest:
        raise OSError("Original PDF checksum differs from the upload")
    raw = _read_first_page(content)
    check_access(raw)
    text = hide_text(raw, digest=digest)
    check_upload_text(text, digest=digest)
    _, fields = directive_issue(text)
    return fields


def refresh_scanned_header(parsed, uploads_dir: Path):
    doc = parsed.document
    expected = ocr_number_candidate(doc.designation or "")
    if (
        doc.metadata_edited
        or doc.format != "pdf"
        or 1 not in doc.ocr_pages
        or not expected
    ):
        return parsed
    start, saved = directive_issue(parsed.source_text)
    span = doc.header_span
    if not span or saved.get("designation") != doc.designation:
        return parsed
    line = SOURCE_LINE.match(parsed.source_text, start)[1]
    if line.count(doc.designation) != 1:
        return parsed
    start += line.index(doc.designation)
    end = start + len(doc.designation)
    if start < span.start or end > span.end:
        return parsed

    path = uploads_dir / doc.doc_id / Path(doc.file_name).name
    try:
        with _header_lock:
            fields = _archived_issue(path, doc.sha256)
    except (
        OcrError,
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        PdfminerException,
    ):
        return parsed
    if (
        fields.get("designation") != expected
        or source_date(fields["version_date"]) != doc.version_date
        or len(expected) != end - start
    ):
        return parsed

    # Only the printed number changes. Equal lengths preserve all blocks,
    # clause positions and previously hidden personal data in the text.
    source = parsed.source_text[:start] + expected + parsed.source_text[end:]
    check_upload_text(source, digest=doc.sha256)
    header = span.model_copy(update={"quote": source[span.start : span.end]})
    document = doc.model_copy(
        update={"designation": expected, "header_span": header}
    )
    return parsed.model_copy(
        update={"document": document, "source_text": source}
    )
