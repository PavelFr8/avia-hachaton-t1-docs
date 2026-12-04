from __future__ import annotations

from pathlib import Path
from zipfile import BadZipFile

from docx.opc.exceptions import PackageNotFoundError
from lxml.etree import XMLSyntaxError
from openpyxl.utils.exceptions import InvalidFileException
from pdfplumber.utils.exceptions import PdfminerException

from sbornik.adapters.parsers.office import read_docx, read_pdf, read_xlsx
from sbornik.adapters.parsers.txt import read_txt
from sbornik.domain.enums import FileFormat
from sbornik.domain.models import ParsedDocument

SUPPORTED_SUFFIXES = {f".{fmt.value}": fmt for fmt in FileFormat}


class UnsupportedFormatError(ValueError):
    """The document has no registered parser."""


_READERS = {
    ".txt": read_txt,
    ".docx": read_docx,
    ".pdf": read_pdf,
    ".xlsx": read_xlsx,
}


def parse_document(path: Path, doc_id: str) -> ParsedDocument:
    """Read an input file into the shared document contract."""
    reader = _READERS.get(path.suffix.lower())
    if reader is None:
        raise UnsupportedFormatError(
            f"Не поддерживается формат: {path.suffix or '(без расширения)'}"
        )

    try:
        payload = reader(path, doc_id)
    except (
        BadZipFile,
        InvalidFileException,
        PackageNotFoundError,
        PdfminerException,
        XMLSyntaxError,
        UnicodeDecodeError,
        KeyError,
    ) as error:
        raise UnsupportedFormatError(
            f"Не удалось прочитать файл {path.name}"
        ) from error
    return ParsedDocument.model_validate(payload)
