"""Оценка качества анализа по gold.json (docs/contract.md, раздел 7).

Находка совпадает с записью gold.json, если совпала пара (файл, пункт)
без учёта порядка, совпал вердикт, а для вердикта version — и подтип.
Precision = совпавшие / все находки системы,
recall = совпавшие / все записи gold.json.
"""

from collections import Counter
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


def _share(part: int, whole: int) -> float | None:
    if whole == 0:
        return None
    return round(part / whole, 4)


def _type_quality(
    kind: ContradictionType | None, tp: int, fp: int, fn: int
) -> TypeQuality:
    precision = _share(tp, tp + fp)
    recall = _share(tp, tp + fn)
    if precision is None or recall is None or precision + recall == 0:
        f1 = None
    else:
        f1 = round(2 * precision * recall / (precision + recall), 4)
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


def _same_answer(finding: dict, entry: dict) -> bool:
    if finding["verdict"] != entry["verdict"]:
        return False
    if entry["verdict"] == Verdict.VERSION:
        return finding["subtype"] == entry["subtype"]
    return True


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
    exact = sum(
        texts[span["doc_id"]][span["start"] : span["end"]] == span["quote"]
        for span in spans
    )
    return _share(exact, len(spans))


def _accuracy(
    gold: list[dict], matched: set[int], verdict: Verdict
) -> float | None:
    indexes = [
        i for i, entry in enumerate(gold) if entry["verdict"] == verdict
    ]
    return _share(sum(i in matched for i in indexes), len(indexes))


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
    tp: Counter = Counter()
    fp: Counter = Counter()
    fn: Counter = Counter()
    unmatched = list(findings)
    matched_gold: set[int] = set()
    for index, entry in enumerate(gold):
        key = _gold_key(entry)
        hit = next(
            (
                finding
                for finding in unmatched
                if _finding_key(finding, file_by_doc) == key
                and _same_answer(finding, entry)
            ),
            None,
        )
        kind = ContradictionType(entry["type"])
        if hit is None:
            fn[kind] += 1
            continue
        unmatched.remove(hit)
        matched_gold.add(index)
        tp[kind] += 1
    for finding in unmatched:
        fp[ContradictionType(finding["type"])] += 1

    per_type = [
        _type_quality(kind, tp[kind], fp[kind], fn[kind])
        for kind in ContradictionType
        if tp[kind] + fp[kind] + fn[kind] > 0
    ]
    overall = _type_quality(
        None, sum(tp.values()), sum(fp.values()), sum(fn.values())
    )
    return QualityReport(
        dataset=dataset,
        evaluated_at=evaluated_at,
        commit=commit,
        per_type=per_type,
        overall=overall,
        compatible_accuracy=_accuracy(gold, matched_gold, Verdict.COMPATIBLE),
        version_accuracy=_accuracy(gold, matched_gold, Verdict.VERSION),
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
