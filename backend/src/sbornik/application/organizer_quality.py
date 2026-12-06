"""Оценка числовых расхождений в снимке комплекта организатора."""

from collections import Counter
import datetime as dt
from urllib.parse import quote, urlencode

from sbornik.application.organizer_pairs import evaluate, ReferenceMismatch
from sbornik.domain.models import Document, Finding, PairBenchmark
from sbornik.domain.ports import Repository


def evaluate_organizer(
    key: dict,
    digest: str,
    repository: Repository,
    run_id: str,
    documents: list[Document],
    findings: list[Finding],
    evaluated_at: dt.datetime,
) -> PairBenchmark | None:
    canonical = {row["sha256"]: row["file"] for row in key["documents"]}
    by_file = {}
    for document in documents:
        file = canonical.get(document.sha256)
        if file is None or file in by_file or document.metadata_edited:
            return None
        by_file[file] = document

    texts = {}
    for doc in documents:
        parsed = repository.get_run_parsed(run_id, doc.doc_id)
        if parsed is None or parsed.document.sha256 != doc.sha256:
            return None
        texts[doc.doc_id] = parsed.source_text

    # Every numeric clause in the pack was reviewed. A pair belongs to a
    # subset's denominator only when both of its clauses were uploaded.
    facts = [fact for fact in key["facts"] if fact["file"] in by_file]
    ids = {fact["id"] for fact in facts}
    gold = {
        "facts": facts,
        "parameters": key["parameters"],
        "pairs": [
            p for p in key["pairs"] if p["left"] in ids and p["right"] in ids
        ],
    }
    raw = {
        "docs": [
            {"doc_id": doc.doc_id, "file_name": name}
            for name, doc in by_file.items()
        ],
        "findings": [f.model_dump(mode="json") for f in findings],
        "texts": texts,
    }
    try:
        cases = evaluate(gold, raw)
    except ReferenceMismatch:
        # Legacy or missing OCR/parser text can disagree with gold offsets.
        return None
    for case in cases:
        for side in (case["left"], case["right"]):
            doc = by_file[side["file"]]
            side["file"] = doc.file_name
            side["sha256"] = doc.sha256
            side["url"] = (
                f"/api/documents/{quote(doc.doc_id, safe='')}/text?"
                + urlencode({"run_id": run_id})
            )
    counts = Counter(case["outcome"] for case in cases)
    return PairBenchmark(
        id="run-organizer-pairs",
        title="Числовые расхождения в комплекте организатора",
        source_kind="organizer_pack",
        scope=(
            "Команда разметила пары пунктов с разными числовыми нормами "
            "одного параметра. Сверяем пункты, значения, единицы и цитаты "
            "каждой карточки конфликта с этими парами в выбранных файлах. "
            "Официальный ключ остался у организатора."
        ),
        revision="",
        evaluated_at=evaluated_at,
        gold_sha256=digest,
        documents=len(documents),
        tp=counts["tp"],
        fp=counts["fp"],
        fn=counts["fn"],
        cases=cases,
    )
