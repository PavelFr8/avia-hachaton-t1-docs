from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from sbornik.adapters.parsers.txt import read_txt

if TYPE_CHECKING:
    from sbornik.domain.models import ParsedDocument


class UnsupportedFormatError(ValueError):
    """The document has no registered parser."""


_READERS = {".txt": read_txt}


def parse_document(path: Path, doc_id: str) -> ParsedDocument:
    """Read an input file into the shared document contract."""
    reader = _READERS.get(path.suffix.lower())
    if reader is None:
        raise UnsupportedFormatError(
            f"Не поддерживается формат: {path.suffix or '(без расширения)'}"
        )

    from sbornik.domain.models import ParsedDocument

    return ParsedDocument.model_validate(reader(path, doc_id))
