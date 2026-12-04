"""Извлечение утверждений. Владелец — Саня.

ЗАГЛУШКА шага 0: возвращает утверждения из contracts/claims.sample.json
для документов set_A. Заменить реализацией по docs/contract.md, раздел 4.
"""

from pathlib import Path
from typing import Any

from pydantic import BaseModel
import yaml

from sbornik.domain.models import Claim, ParsedDocument
from sbornik.domain.ports import LLMGateway
from sbornik.samples import (
    remap_doc_ids,
    sample_claims,
    sample_doc_ids_by_file,
)


class Lexicons(BaseModel):
    """Словари распознавателей. Структуру определяет владелец зоны."""

    files: dict[str, Any] = {}


def load_lexicons(path: Path) -> Lexicons:
    files = {}
    for lexicon_path in sorted(path.glob("*.yaml")):
        content = yaml.safe_load(lexicon_path.read_text(encoding="utf-8"))
        files[lexicon_path.stem] = content
    return Lexicons(files=files)


def extract_claims(
    parsed: ParsedDocument,
    lexicons: Lexicons,
    llm: LLMGateway | None,
) -> list[Claim]:
    """Механическое извлечение утверждений из документа."""
    document = parsed.document
    sample_doc_id = sample_doc_ids_by_file().get(document.file_name)
    if sample_doc_id is None:
        return []
    mapping = {sample_doc_id: document.doc_id}
    return [
        Claim.model_validate_json(
            remap_doc_ids(claim.model_dump_json(), mapping)
        )
        for claim in sample_claims()
        if claim.doc_id == sample_doc_id
    ]
