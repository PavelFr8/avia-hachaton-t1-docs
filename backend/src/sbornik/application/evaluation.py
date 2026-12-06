"""Оценка качества анализа по gold.json (docs/contract.md, раздел 7).

Находка совпадает с записью gold.json, если совпала пара (файл, пункт)
без учёта порядка, совпал вердикт, а для вердикта version — и подтип.
Precision = совпавшие / все находки системы,
recall = совпавшие / все записи gold.json.
"""

from collections import Counter
from collections.abc import Callable
import datetime as dt
from functools import cache
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Literal

from sbornik.adapters.parsers import parse_document
from sbornik.application.directive_quality import evaluate_directives
from sbornik.application.organizer_quality import evaluate_organizer
from sbornik.domain.enums import ContradictionType, LlmMode, RunStatus, Verdict
from sbornik.domain.models import (
    AnalysisRequest,
    AnalysisRun,
    Document,
    DocumentPatch,
    Finding,
    FindingFilters,
    PairBenchmark,
    QualityReport,
    TypeQuality,
)
from sbornik.domain.ports import Repository
from sbornik.settings import REPO_DIR

logger = logging.getLogger(__name__)

Dataset = Literal["set_A", "set_B", "demo"]
REFERENCE_DATASETS: tuple[Dataset, ...] = ("demo", "set_A", "set_B")
REFERENCE_DATE = dt.date(2026, 12, 6)
PairKey = frozenset[tuple[str, str]]
AnswerKey = tuple[PairKey, str, str | None]


def _share(part: int, whole: int) -> float | None:
    if whole == 0:
        return None
    return round(part / whole, 4)


def type_quality(
    kind: ContradictionType | None, tp: int, fp: int, fn: int
) -> TypeQuality:
    precision = _share(tp, tp + fp)
    recall = _share(tp, tp + fn)
    f1 = (
        _share(2 * tp, 2 * tp + fp + fn)
        if precision is not None and recall is not None
        else None
    )
    return TypeQuality(
        type=kind,
        tp=tp,
        fp=fp,
        fn=fn,
        precision=precision,
        recall=recall,
        f1=f1,
    )


def _finding_key(finding: dict, file_by_doc: dict[str, str]) -> PairKey:
    return frozenset(
        (file_by_doc[claim["doc_id"]], claim["span"]["clause"])
        for claim in (finding["claim_a"], finding["claim_b"])
    )


def _gold_key(entry: dict) -> PairKey:
    return frozenset(
        (claim["file"], claim["clause"]) for claim in entry["claims"]
    )


def _count_answers(
    rows: list[dict], pair_key: Callable[[dict], PairKey]
) -> dict[ContradictionType, Counter[AnswerKey]]:
    by_type = {kind: Counter() for kind in ContradictionType}
    for row in rows:
        verdict = row["verdict"]
        subtype = row["subtype"] if verdict == Verdict.VERSION else None
        by_type[ContradictionType(row["type"])][
            (pair_key(row), verdict, subtype)
        ] += 1
    return by_type


def _citation_exactness(
    findings: list[dict], texts: dict[str, str]
) -> float | None:
    spans = [
        span
        for finding in findings
        for span in (
            finding["claim_a"]["span"],
            finding["claim_b"]["span"],
            *finding["supporting_spans"],
        )
    ]
    exact = 0
    for span in spans:
        text = texts.get(span["doc_id"], "")
        start, end = span["start"], span["end"]
        if 0 <= start < end <= len(text) and text[start:end] == span["quote"]:
            exact += 1
    return _share(exact, len(spans))


def _verdict_count(counts: Counter[AnswerKey], verdict: Verdict) -> int:
    return sum(n for (_, answer, _), n in counts.items() if answer == verdict)


def evaluate_run(
    dataset: Dataset,
    findings: list[dict],
    file_by_doc: dict[str, str],
    texts: dict[str, str],
    gold: list[dict],
    verdict_invariance: bool | None,
    evaluated_at: dt.datetime,
    commit: str | None,
) -> QualityReport:
    """Сверить находки одного запуска с gold.json.

    findings — находки в JSON-виде (Finding.model_dump(mode="json")),
    file_by_doc — имя файла по doc_id, texts — source_text по doc_id.
    """
    expected = _count_answers(gold, _gold_key)
    predicted = _count_answers(
        findings, lambda finding: _finding_key(finding, file_by_doc)
    )
    per_type = []
    for kind in ContradictionType:
        actual = predicted[kind]
        reference = expected[kind]
        if actual or reference:
            hits = (actual & reference).total()
            per_type.append(
                type_quality(
                    kind, hits, actual.total() - hits, reference.total() - hits
                )
            )

    # Overall scores the verdict for a pair regardless of its type.
    # Counter intersection counts a gold card at most once per occurrence.
    all_expected = sum(expected.values(), Counter())
    all_predicted = sum(predicted.values(), Counter())
    matched = all_expected & all_predicted
    hits = matched.total()
    overall = type_quality(
        None, hits, all_predicted.total() - hits, all_expected.total() - hits
    )
    return QualityReport(
        dataset=dataset,
        evaluated_at=evaluated_at,
        commit=commit,
        per_type=per_type,
        overall=overall,
        compatible_accuracy=_share(
            _verdict_count(matched, Verdict.COMPATIBLE),
            _verdict_count(all_expected, Verdict.COMPATIBLE),
        ),
        version_accuracy=_share(
            _verdict_count(matched, Verdict.VERSION),
            _verdict_count(all_expected, Verdict.VERSION),
        ),
        citation_exactness=_citation_exactness(findings, texts),
        verdict_invariance=verdict_invariance,
    )


@cache
def _reference_files(dataset: Dataset) -> dict[str, str]:
    directory = REPO_DIR / "corpus" / "synthetic" / dataset
    return {
        hashlib.sha256(path.read_bytes()).hexdigest(): path.name
        for path in directory.glob("*.txt")
    }


@cache
def _reference_metadata(dataset: Dataset, name: str) -> dict:
    path = REPO_DIR / "corpus" / "synthetic" / dataset / name
    document = parse_document(path, "reference").document
    return document.model_dump(include=set(DocumentPatch.model_fields))


@cache
def _reviewed_key(dataset: str) -> tuple[dict, str] | None:
    try:
        data = (REPO_DIR / "eval" / dataset / "gold.json").read_bytes()
    except FileNotFoundError:
        return None
    return json.loads(data), hashlib.sha256(data).hexdigest()


def evaluate_snapshot(
    repository: Repository,
    run: AnalysisRun | None,
    findings: list[Finding],
    evaluated_at: dt.datetime,
    *,
    documents: list[Document] | None = None,
) -> tuple[QualityReport | None, PairBenchmark | None]:
    """Score only the selected run against a gold key covering all inputs."""
    if run is None or run.status != RunStatus.DONE or not run.doc_ids:
        return None, None
    possible = [
        dataset
        for dataset in REFERENCE_DATASETS
        if len(_reference_files(dataset)) == len(run.doc_ids)
    ]
    pdf_key = _reviewed_key("directive-quality")
    md_key = _reviewed_key("expert-pack")
    if not possible and not any(
        key and len(run.doc_ids) <= len(key[0]["documents"])
        for key in (pdf_key, md_key)
    ):
        return None, None
    if documents is None:
        documents, _ = repository.get_run_sources(run.run_id)
    doc_ids = {d.doc_id for d in documents}
    if (
        len(doc_ids) != len(documents)
        or len(doc_ids) != len(run.doc_ids)
        or doc_ids != set(run.doc_ids)
        or any(
            not _same_edition_window(doc, run.analysis_date)
            for doc in documents
        )
        or any(
            claim.doc_id not in doc_ids
            for finding in findings
            for claim in (finding.claim_a, finding.claim_b)
        )
    ):
        return None, None
    if pdf_key is not None and all(doc.format == "pdf" for doc in documents):
        return None, evaluate_directives(
            *pdf_key, documents, findings, run.analysis_date, evaluated_at
        )
    if md_key is not None and all(doc.format == "md" for doc in documents):
        return None, evaluate_organizer(
            *md_key, repository, run.run_id, documents, findings, evaluated_at
        )
    return (
        _synthetic_snapshot(
            repository, run, documents, findings, possible, evaluated_at
        ),
        None,
    )


def _same_edition_window(doc: Document, day: dt.date) -> bool:
    # Gold was assessed at REFERENCE_DATE. A different day is comparable
    # while it crosses no known version, effective or expiry date.
    for start in (doc.version_date, doc.effective_date):
        if start and (start <= day) != (start <= REFERENCE_DATE):
            return False
    end = doc.effective_until
    return end is None or (day > end) == (REFERENCE_DATE > end)


def _synthetic_snapshot(
    repository: Repository,
    run: AnalysisRun,
    documents: list[Document],
    findings: list[Finding],
    possible: list[Dataset],
    evaluated_at: dt.datetime,
) -> QualityReport | None:
    digests = {doc.sha256 for doc in documents}
    for dataset in possible:
        filenames = _reference_files(dataset)
        if filenames.keys() == digests:
            break
    else:
        return None
    for doc in documents:
        if doc.metadata_edited:
            # Old clients marked every PATCH as an edit. Compare the input
            # snapshot (before analysis enriches edition dates) to its source.
            parsed = repository.get_run_parsed(run.run_id, doc.doc_id)
            expected = _reference_metadata(dataset, filenames[doc.sha256])
            if parsed is None or any(
                getattr(parsed.document, field) != value
                for field, value in expected.items()
            ):
                return None
    gold_path = REPO_DIR / "corpus" / "synthetic" / dataset / "gold.json"
    if not gold_path.is_file():
        return None
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    if any(
        c["file"] not in filenames.values() for g in gold for c in g["claims"]
    ):
        return None
    texts = {}
    for doc in documents:
        parsed = repository.get_run_parsed(run.run_id, doc.doc_id)
        if parsed is not None:
            texts[doc.doc_id] = parsed.source_text
    report = evaluate_run(
        dataset,
        [finding.model_dump(mode="json") for finding in findings],
        {doc.doc_id: filenames[doc.sha256] for doc in documents},
        texts,
        gold,
        run.llm_invariance,
        evaluated_at,
        commit=None,
    )
    if len(texts) != len(documents):
        report.citation_exactness = None
    return report


def run_dataset(
    dataset: Dataset,
    folder: Path,
    *,
    data_dir: Path,
    clock: Any,
    analysis_date: dt.date,
    commit: str | None,
    llm_mode: LlmMode = LlmMode.OFF,
) -> QualityReport:
    """Прогнать TXT комплекта через тот же конвейер, что и API, и сверить
    результат с folder/gold.json."""
    from sbornik.api.container import build_container
    from sbornik.settings import AppSettings

    settings = AppSettings(data_dir=data_dir, llm_mode=llm_mode)
    container = build_container(settings, clock=clock)
    documents = [
        container.documents.upload(path.name, path.read_bytes())
        for path in sorted(folder.glob("*.txt"))
    ]
    run = container.analysis.start(
        AnalysisRequest(
            doc_ids=[document.doc_id for document in documents],
            analysis_date=analysis_date,
            llm_mode=llm_mode,
        )
    )
    run = container.analysis.execute(run.run_id)
    if run.error:
        raise RuntimeError(f"{dataset}: анализ упал: {run.error}")
    repository = container.repository
    findings = [
        finding.model_dump(mode="json")
        for finding in repository.list_findings(run.run_id, FindingFilters())
    ]
    texts = {}
    for document in documents:
        parsed = repository.get_parsed(document.doc_id)
        texts[document.doc_id] = parsed.source_text if parsed else ""

    gold = json.loads((folder / "gold.json").read_text(encoding="utf-8"))
    logger.info("%s: %d находок, %d в gold", dataset, len(findings), len(gold))
    return evaluate_run(
        dataset,
        findings,
        {document.doc_id: document.file_name for document in documents},
        texts,
        gold,
        run.llm_invariance,
        clock.now(),
        commit,
    )
