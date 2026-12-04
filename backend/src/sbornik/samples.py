"""Доступ к примерам из contracts/ — для заглушек и тестов.

Заглушки зон берут отсюда данные, пока владельцы не заменили их
реализацией (docs/development.md, раздел 3).
"""

import json
import os
from pathlib import Path
import re

from sbornik.domain.models import AdminMetrics, Claim, Document, Finding

_DOC_ID = re.compile(r'"(DOC-\d{3})"')


def contracts_dir() -> Path:
    override = os.environ.get("SBORNIK_CONTRACTS_DIR")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[3] / "contracts"


def _read(name: str) -> str:
    return (contracts_dir() / name).read_text(encoding="utf-8")


def sample_documents() -> list[Document]:
    return [
        Document.model_validate(d)
        for d in json.loads(_read("documents.sample.json"))
    ]


def sample_claims() -> list[Claim]:
    return [
        Claim.model_validate(c)
        for c in json.loads(_read("claims.sample.json"))
    ]


def sample_findings() -> list[Finding]:
    return [
        Finding.model_validate(f)
        for f in json.loads(_read("findings.sample.json"))
    ]


def sample_admin_metrics() -> AdminMetrics:
    return AdminMetrics.model_validate_json(_read("admin-metrics.sample.json"))


def sample_doc_ids_by_file() -> dict[str, str]:
    return {d.file_name: d.doc_id for d in sample_documents()}


def remap_doc_ids(model_json: str, mapping: dict[str, str]) -> str:
    """Заменяет doc_id примеров на настоящие в JSON-строке модели."""
    return _DOC_ID.sub(
        lambda match: f'"{mapping.get(match.group(1), match.group(1))}"',
        model_json,
    )
