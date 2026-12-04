from pathlib import Path

from sbornik.adapters.parsers.txt import read_txt
from sbornik.domain.enums import FileFormat
from sbornik.domain.models import ParsedDocument


class UnsupportedFormatError(ValueError):
    """The document has no registered parser."""


_READERS = {FileFormat.TXT: read_txt}
SUPPORTED_SUFFIXES = {f".{fmt.value}": fmt for fmt in _READERS}


def parse_document(path: Path, doc_id: str) -> ParsedDocument:
    """Read an input file into the shared document contract."""
    file_format = SUPPORTED_SUFFIXES.get(path.suffix.lower())
    if file_format is None:
        raise UnsupportedFormatError(
            f"Не поддерживается формат: {path.suffix or '(без расширения)'}"
        )
    return ParsedDocument.model_validate(_READERS[file_format](path, doc_id))
