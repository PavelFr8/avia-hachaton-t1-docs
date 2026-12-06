"""Внешний выбор стиля для двух проверенных синтетических файлов демо."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from sbornik.domain.analysis.recommendations import recommend
from sbornik.domain.enums import LlmMode, LlmTask, Subtype
from sbornik.domain.models import Document, Finding
from sbornik.domain.ports import LLMGateway

# SHA-256 исходных байтов из corpus/synthetic/demo. Новый файл требует
# проверки происхождения и отсутствия персональных данных перед добавлением.
_DEMO_HASHES = frozenset(
    {
        "141b2764c9fe4ca9df78369599b10c27986f3fc798dbda4d18d207a5eac6f938",
        "873fe3bdb23be76c4dab41374421b6fd6df12d3a90da6d521272833f1360419e",
    }
)


def _demo_documents(documents: list[Document]) -> bool:
    return bool(documents) and all(d.sha256 in _DEMO_HASHES for d in documents)


def effective_mode(
    server: LlmMode, requested: LlmMode, documents: list[Document]
) -> LlmMode:
    if LlmMode.OFF in (server, requested):
        return LlmMode.OFF
    if LlmMode.OFFLINE in (server, requested):
        return LlmMode.OFFLINE
    if _demo_documents(documents):
        return LlmMode.ONLINE
    return LlmMode.OFF


class ProposalStyle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    style: Literal["direct", "instead"]


def explain(
    findings: list[Finding], documents: list[Document], llm: LLMGateway | None
) -> list[Finding]:
    if llm is None or not _demo_documents(documents):
        return findings
    return [_phrase_proposal(finding, llm) for finding in findings]


def _phrase_proposal(finding: Finding, llm: LLMGateway) -> Finding:
    proposal = finding.proposal
    if not proposal or not proposal.replace_from or not proposal.replace_to:
        return finding
    old, new = proposal.replace_from, proposal.replace_to
    suffix = f" заменить «{old}» на «{new}»."
    if not proposal.text.endswith(suffix):
        return finding
    # The provider sees only an enumerated category, never source text,
    # editable document metadata, filenames or user input.
    try:
        choice = llm.complete_json(
            LlmTask.EXPLANATION,
            "proposal_style_v1",
            {"type": finding.type.value},
            ProposalStyle,
        )
    except Exception:
        return finding
    if not isinstance(choice, ProposalStyle):
        return finding
    text = proposal.text
    if choice.style == "instead":
        prefix = text.removesuffix(suffix)
        text = f"{prefix} вместо «{old}» использовать «{new}»."
    proposal = proposal.model_copy(update={"text": text, "source": "llm"})
    return finding.model_copy(update={"proposal": proposal, "llm_used": True})


def restore_legacy_finding(finding: Finding) -> Finding:
    """Восстановить обоснование и убрать подсказку при неизвестных условиях."""
    if finding.subtype == Subtype.UNRESOLVED_SCOPE and finding.recommendation:
        finding = finding.model_copy(update={"recommendation": None})
    if finding.explanation_source != "llm":
        return finding
    reason = finding.decisive_condition
    if finding.resolution.reason and finding.resolution.reason != reason:
        reason = f"{reason} {finding.resolution.reason}".strip()
    proposal = finding.proposal
    if proposal and proposal.source == "llm":
        # Old free-form proposals were only accepted for manual edits.
        proposal = proposal.model_copy(
            update={
                "text": "Согласовать формулировку вручную. " + reason,
                "source": "template",
            }
        )
    recommendation = finding.recommendation
    if recommendation and recommendation.text_source == "llm":
        recommendation = recommend(finding, {})
    return finding.model_copy(
        update={
            "explanation": reason,
            "explanation_source": "template",
            "proposal": proposal,
            "recommendation": recommendation,
            "llm_used": False,
        }
    )
