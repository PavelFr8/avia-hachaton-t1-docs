"""Оценка прямых отмен по размеченным оригиналам Росавиации."""

from collections import Counter
import datetime as dt
from functools import cache
from hashlib import sha256
import json
import re

from sbornik.application.directive_pairs import evaluate
from sbornik.domain.extraction.dates import DATE, source_date
from sbornik.domain.models import Document, Finding, PairBenchmark
from sbornik.settings import REPO_DIR


@cache
def directive_key() -> tuple[dict, str] | None:
    try:
        data = (REPO_DIR / "eval/directive-quality/gold.json").read_bytes()
    except FileNotFoundError:
        return None
    return json.loads(data), sha256(data).hexdigest()


def evaluate_directives(
    key: dict,
    digest: str,
    documents: list[Document],
    findings: list[Finding],
    analysis_date: dt.date,
    evaluated_at: dt.datetime,
) -> PairBenchmark | None:
    by_sha = {row["sha256"]: row for row in key["documents"]}
    originals = []
    for doc in documents:
        original = by_sha.get(doc.sha256)
        if original is None or doc.metadata_edited:
            return None
        # Older snapshots can lack edition dates. Use the date printed
        # in the reviewed PDF header even when extraction missed it.
        header_date = re.match(DATE, original["header_quote"])
        issue = source_date(header_date[0]) if header_date else None
        if issue is None or analysis_date < issue:
            return None
        originals.append({**original, "filename": doc.file_name})
    selected = {row["id"] for row in originals}
    if len(selected) != len(documents):
        return None
    gold = {
        "documents": originals,
        "relations": [
            r
            for r in key["relations"]
            if r["source_id"] in selected and r["target_id"] in selected
        ],
    }
    raw = {
        "docs": [
            d.model_dump(include={"doc_id", "sha256"}) for d in documents
        ],
        "findings": [f.model_dump(mode="json") for f in findings],
    }
    cases = evaluate(gold, raw)
    counts = Counter(case["outcome"] for case in cases)
    return PairBenchmark(
        id="run-directive-pairs",
        title="Прямые отмены директив Росавиации",
        source_kind="original_pdf",
        scope=(
            "Сверяем карточки явной замены в этой проверке с разметкой "
            "оригиналов Росавиации. Учитываем только пары загруженных "
            "директив и направление полной отмены документа."
        ),
        revision="",  # Historical runs did not record the build revision.
        evaluated_at=evaluated_at,
        gold_sha256=digest,
        documents=len(documents),
        tp=counts["tp"],
        fp=counts["fp"],
        fn=counts["fn"],
        cases=cases,
    )
