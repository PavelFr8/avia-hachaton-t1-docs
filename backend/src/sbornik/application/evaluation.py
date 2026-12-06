"""Оценка качества анализа по gold.json (docs/contract.md, раздел 7).

Находка совпадает с записью gold.json, если совпала пара (файл, пункт)
без учёта порядка, совпал вердикт, а для вердикта version — и подтип.
Precision = совпавшие / все находки системы,
recall = совпавшие / все записи gold.json.
"""

from collections import Counter
from collections.abc import Callable
import datetime as dt
import json
import logging
from pathlib import Path
from typing import Any, Literal

from sbornik.domain.enums import ContradictionType, LlmMode, Verdict
from sbornik.domain.models import (
    AnalysisRequest,
    FindingFilters,
    QualityReport,
    TypeQuality,
)

logger = logging.getLogger(__name__)

Dataset = Literal["set_A", "set_B"]
PairKey = frozenset[tuple[str, str]]
AnswerKey = tuple[PairKey, str, str | None]


def _share(part: int, whole: int) -> float | None:
    if whole == 0:
        return None
    return round(part / whole, 4)


def _type_quality(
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
                _type_quality(
                    kind, hits, actual.total() - hits, reference.total() - hits
                )
            )

    # Overall scores the verdict for a pair regardless of its type.
    # Counter intersection counts a gold card at most once per occurrence.
    all_expected = sum(expected.values(), Counter())
    all_predicted = sum(predicted.values(), Counter())
    matched = all_expected & all_predicted
    hits = matched.total()
    overall = _type_quality(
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
