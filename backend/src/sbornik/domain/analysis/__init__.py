"""Анализ: пары, проверки, выбор варианта. Владелец — Пашок.

ЗАГЛУШКА шага 0: возвращает находки из contracts/findings.sample.json,
у которых оба утверждения есть во входе. Заменить реализацией по
docs/contract.md, раздел 4.
"""

from sbornik.domain.models import (
    AnalysisSettings,
    Claim,
    Document,
    Finding,
)
from sbornik.domain.ports import LLMGateway
from sbornik.samples import (
    remap_doc_ids,
    sample_doc_ids_by_file,
    sample_findings,
)


def analyze(
    documents: list[Document],
    claims: list[Claim],
    settings: AnalysisSettings,
    llm: LLMGateway | None,
) -> list[Finding]:
    """Находки по утверждениям комплекта. Вердикт не зависит от LLM."""
    claims_by_id = {claim.claim_id: claim for claim in claims}
    sample_ids = sample_doc_ids_by_file()
    mapping = {
        sample_ids[document.file_name]: document.doc_id
        for document in documents
        if document.file_name in sample_ids
    }
    findings = []
    for sample in sample_findings():
        claim_a = claims_by_id.get(sample.claim_a.claim_id)
        claim_b = claims_by_id.get(sample.claim_b.claim_id)
        if claim_a is None or claim_b is None:
            continue
        finding = Finding.model_validate_json(
            remap_doc_ids(sample.model_dump_json(), mapping)
        )
        findings.append(
            finding.model_copy(
                update={
                    "run_id": settings.run_id,
                    "claim_a": claim_a,
                    "claim_b": claim_b,
                    "decision": None,
                }
            )
        )
    return findings


def explain(
    findings: list[Finding],
    documents: list[Document],
    llm: LLMGateway | None,
) -> list[Finding]:
    """Тексты объяснения и правки. Меняет только текстовые поля."""
    return findings
