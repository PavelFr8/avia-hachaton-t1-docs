"""Черновик согласованной редакции. Владелец — Максим.

Правки по решениям эксперта вносятся в копии текста документа в
``data/drafts/<run_id>/``. Исходные файлы и загруженные копии не
меняются. Замена делается только внутри цитаты утверждения, к которому
относится правка: так одинаковое значение в другом пункте не заденется.
"""

from dataclasses import dataclass
import difflib
from pathlib import Path
import re

from sbornik.domain.enums import DecisionAction
from sbornik.domain.models import (
    Decision,
    DraftFile,
    DraftResult,
    Finding,
    FindingFilters,
    Proposal,
)
from sbornik.domain.ports import Repository

# «В п. 3.1 заменить «0,8 мм» на «0,5 мм».» — так выглядит шаблон правки;
# эксперт правит в нём значения, а код берёт пару «что → на что».
_REPLACEMENT = re.compile(
    r"заменить\s+«(?P<old>[^»]+)»\s+на\s+«(?P<new>[^»]+)»"
)
# «В п. 1.2 заменить ссылку на «СТО-ТО-02 (редакция 2)».» — шаблон для
# ссылки называет только новый текст; старый берётся из предложения.
_NEW_TEXT = re.compile(r"заменить\s+[^«]*\bна\s+«(?P<new>[^»]+)»")


@dataclass(frozen=True)
class DraftEdit:
    finding_id: str
    start: int
    end: int
    replace_from: str
    replace_to: str


@dataclass(frozen=True)
class SkippedEdit:
    finding_id: str
    reason: str


def apply_edits(
    source_text: str, edits: list[DraftEdit]
) -> tuple[str, list[SkippedEdit]]:
    """Внести замены, каждую — только внутри своего среза текста."""
    skipped: list[SkippedEdit] = []
    applied: list[tuple[int, int, str]] = []
    for edit in edits:
        fragment = source_text[edit.start : edit.end]
        offset = fragment.find(edit.replace_from)
        if offset < 0:
            skipped.append(
                SkippedEdit(edit.finding_id, "заменяемый текст не найден")
            )
            continue
        start = edit.start + offset
        end = start + len(edit.replace_from)
        change = (start, end, edit.replace_to)
        if change in applied:
            continue
        if any(
            start < done_end and done_start < end
            for done_start, done_end, _ in applied
        ):
            skipped.append(
                SkippedEdit(edit.finding_id, "пересекается с другой правкой")
            )
            continue
        applied.append(change)
    draft = source_text
    for start, end, replacement in sorted(applied, reverse=True):
        draft = draft[:start] + replacement + draft[end:]
    return draft, skipped


def _proposal(finding: Finding) -> Proposal | None:
    """Правка по правилу, а при решении эксперта — из рекомендации."""
    if finding.proposal is not None:
        return finding.proposal
    if finding.recommendation is not None:
        return finding.recommendation.proposal
    return None


def _edited_quote_value(finding: Finding, text: str) -> tuple[str, str] | None:
    """Recognize the target quote with just its proposed value edited."""
    proposal = _proposal(finding)
    if not proposal or not proposal.replace_from:
        return None
    old = proposal.replace_from
    for claim in (finding.claim_a, finding.claim_b):
        if claim.doc_id != proposal.target_doc_id or (
            proposal.target_clause
            and claim.span.clause != proposal.target_clause
        ):
            continue
        quote = claim.span.quote
        if quote.count(old) != 1:
            continue
        before, _, after = quote.partition(old)
        if not any(ch.isalpha() for ch in before + after):
            continue
        if text.startswith(before) and text.endswith(after):
            new = text.removeprefix(before).removesuffix(after)
            if new.strip() and quote.replace(old, new) == text:
                return old, new
    return None


def _replacement(
    finding: Finding, decision: Decision
) -> tuple[str, str] | None:
    proposal = _proposal(finding)
    if decision.action == DecisionAction.ACCEPT and proposal is not None:
        if proposal.replace_from and proposal.replace_to:
            return proposal.replace_from, proposal.replace_to
        return None
    if decision.action == DecisionAction.EDIT and decision.final_text:
        pair = _REPLACEMENT.search(decision.final_text)
        if pair:
            return pair["old"], pair["new"]
        new_text = _NEW_TEXT.search(decision.final_text)
        if new_text and proposal is not None and proposal.replace_from:
            return proposal.replace_from, new_text["new"]
        return _edited_quote_value(finding, decision.final_text.strip())
    return None


def _target_doc_id(finding: Finding) -> str | None:
    proposal = _proposal(finding)
    if proposal is not None:
        return proposal.target_doc_id
    return None


def plan_edit(
    finding: Finding, decision: Decision
) -> tuple[str, DraftEdit] | SkippedEdit | None:
    """Правка для документа или причина, почему её нельзя внести."""
    if decision.action == DecisionAction.REJECT:
        return None
    replacement = _replacement(finding, decision)
    proposal = _proposal(finding)
    if replacement is None or proposal is None:
        return SkippedEdit(finding.finding_id, "правку нужно внести вручную")
    replace_from, replace_to = replacement
    for claim in (finding.claim_a, finding.claim_b):
        if (
            claim.doc_id == proposal.target_doc_id
            and (
                not proposal.target_clause
                or claim.span.clause == proposal.target_clause
            )
            and replace_from in claim.span.quote
        ):
            edit = DraftEdit(
                finding.finding_id,
                claim.span.start,
                claim.span.end,
                replace_from,
                replace_to,
            )
            return claim.doc_id, edit
    return SkippedEdit(
        finding.finding_id, "заменяемый текст не найден в цитате"
    )


def _diff(name: str, before: str, after: str, notes: list[str]) -> str:
    lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile=name,
        tofile=f"{name} (черновик)",
    )
    header = "".join(f"# {note}\n" for note in notes)
    return header + "".join(lines)


class DraftService:
    def __init__(self, repository: Repository, drafts_dir: Path):
        self._repository = repository
        self._drafts_dir = drafts_dir

    def create(self, run_id: str) -> DraftResult:
        decisions = {
            decision.finding_id: decision
            for decision in self._repository.list_decisions(run_id)
        }
        edits: dict[str, list[DraftEdit]] = {}
        notes: dict[str, list[str]] = {}
        findings = self._repository.list_findings(run_id, FindingFilters())
        for finding in findings:
            decision = decisions.get(finding.finding_id)
            if decision is None:
                continue
            planned = plan_edit(finding, decision)
            if isinstance(planned, tuple):
                doc_id, edit = planned
                edits.setdefault(doc_id, []).append(edit)
            elif isinstance(planned, SkippedEdit):
                doc_id = _target_doc_id(finding)
                if doc_id is not None:
                    notes.setdefault(doc_id, []).append(
                        f"{planned.finding_id}: {planned.reason}"
                    )
        documents, _ = self._repository.get_run_sources(run_id)
        stems = {doc.doc_id: Path(doc.file_name).stem for doc in documents}
        if len({s.casefold() for s in stems.values()}) < len(stems):
            stems = {doc_id: f"{doc_id}-{s}" for doc_id, s in stems.items()}
        return DraftResult(
            files=[
                self._write(
                    run_id,
                    doc_id,
                    doc_edits,
                    notes.get(doc_id, []),
                    stems[doc_id],
                )
                for doc_id, doc_edits in sorted(edits.items())
            ]
        )

    def _write(
        self,
        run_id: str,
        doc_id: str,
        doc_edits: list[DraftEdit],
        notes: list[str],
        stem: str,
    ) -> DraftFile:
        parsed = self._repository.get_run_parsed(run_id, doc_id)
        if parsed is None:
            raise LookupError(f"Нет текста документа {doc_id}")
        draft, skipped = apply_edits(parsed.source_text, doc_edits)
        notes = notes + [
            f"{item.finding_id}: {item.reason}" for item in skipped
        ]
        folder = self._drafts_dir / run_id
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{stem}.согласовано.txt"
        diff_path = folder / f"{stem}.diff"
        path.write_text(draft, encoding="utf-8")
        diff_path.write_text(
            _diff(parsed.document.file_name, parsed.source_text, draft, notes),
            encoding="utf-8",
        )
        return DraftFile(
            doc_id=doc_id, path=str(path), diff_path=str(diff_path)
        )
