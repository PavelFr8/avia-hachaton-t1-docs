from pathlib import Path
from zipfile import BadZipFile

from docx.opc.exceptions import PackageNotFoundError
from lxml.etree import XMLSyntaxError
from openpyxl.utils.exceptions import InvalidFileException
from pdfplumber.utils.exceptions import PdfminerException

from sbornik.adapters.parsers.office import (
    InvalidOfficeFile,
    read_docx,
    read_pdf,
    read_xlsx,
)
from sbornik.adapters.parsers.txt import read_txt
from sbornik.domain.enums import FileFormat
from sbornik.domain.models import ParsedDocument


class UnsupportedFormatError(ValueError):
    """The document has no registered parser."""


_READERS = {
    FileFormat.TXT: read_txt,
    FileFormat.DOCX: read_docx,
    FileFormat.PDF: read_pdf,
    FileFormat.XLSX: read_xlsx,
    # Markdown читается как текст: цитаты остаются дословными
    FileFormat.MD: read_txt,
}
SUPPORTED_SUFFIXES = {f".{fmt.value}": fmt for fmt in _READERS}


def parse_document(path: Path, doc_id: str) -> ParsedDocument:
    """Read an input file into the shared document contract."""
    file_format = SUPPORTED_SUFFIXES.get(path.suffix.lower())
    if file_format is None:
        raise UnsupportedFormatError(
            f"Не поддерживается формат: {path.suffix or '(без расширения)'}"
        )
    try:
        payload = _READERS[file_format](path, doc_id)
    except (
        BadZipFile,
        InvalidFileException,
        InvalidOfficeFile,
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
