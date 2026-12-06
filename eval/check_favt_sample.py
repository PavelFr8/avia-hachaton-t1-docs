"""Benchmark the parser on a fixed 20-PDF sample of Rosaviatsiya files.

The sample is a negative control: original directives must not produce
conflict cards. Direct revocations may appear as ``version`` cards. The
seven gold PDFs are re-analysed separately and scored by
``check_real_gold.evaluate``. A labelled list of real clauses measures
whether the parser names the action of a requirement.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import time
from zipfile import ZipFile

from check_real_gold import evaluate
from corpus_api import run, session, upload

from sbornik.domain.extraction.context import _morphology

HERE = Path(__file__).resolve().parent
SAMPLE = HERE / "favt-sample-20" / "sample.json"
LABELS = HERE / "favt-sample-20" / "actions.json"
GOLDEN_COUNT = 7
BATCH = 7


def extract(archive, documents, folder):
    paths = []
    with ZipFile(archive) as source:
        for record in documents:
            data = source.read(record["name"])
            if sha256(data).hexdigest() != record["sha256"]:
                raise ValueError(f"Checksum mismatch: {record['name']}")
            path = folder / record["name"]
            path.write_bytes(data)
            paths.append(path)
    return paths


def lemmas(text):
    words = re.findall(r"[а-яёa-z0-9-]+", (text or "").casefold())
    return {_morphology().parse(word)[0].normal_form for word in words}


def claim_action(claim):
    """Action text as the analysis keys it: the action or procedure name."""
    return claim["action"] or (
        claim["attribute"]
        if claim["extraction_method"] == "rule:procedure_action"
        else None
    )


def coverage(claims, languages):
    rows = {}
    for language in ("ALL", *sorted(set(languages.values()))):
        selected = [
            c
            for c in claims
            if language == "ALL" or languages[c["doc_id"]] == language
        ]
        modal = [c for c in selected if c["modality"]]
        with_action = [c for c in modal if claim_action(c)]
        rows[language] = {
            "claims": len(selected),
            "by_kind": dict(Counter(c["kind"] for c in selected)),
            "modal_requirements": len(modal),
            "modal_with_action": len(with_action),
            "modal_with_entity": sum(bool(c["entity_key"]) for c in modal),
            "action_share": (
                round(len(with_action) / len(modal), 3) if modal else None
            ),
        }
    return rows


def score_labels(labels, claims, texts, names):
    """Check each labelled clause against claims that quote it."""
    ids = {name: doc_id for doc_id, name in names.items()}
    results = []
    for label in labels:
        doc_id = ids[label["document"]]
        text = " ".join(texts[doc_id].split())
        quote = " ".join(label["quote"].split())
        if quote not in text:
            # Another OCR build may read the clause differently.
            results.append(
                {"id": label["id"], "quote_found": False, "correct": False}
            )
            continue
        covering = [
            c
            for c in claims
            if c["doc_id"] == doc_id
            and quote in " ".join(c["span"]["quote"].split())
        ]
        actions = [claim_action(c) for c in covering if claim_action(c)]
        expected = lemmas(label["action"])
        correct = any(expected <= lemmas(action) for action in actions)
        polarity = label.get("polarity")
        if correct and polarity:
            correct = any(
                expected <= lemmas(claim_action(c))
                and c["modality_details"]
                and c["modality_details"]["polarity"] == polarity
                for c in covering
                if claim_action(c)
            )
        results.append(
            {
                "id": label["id"],
                "quote_found": True,
                "claims": len(covering),
                "actions": actions,
                "filled": bool(actions),
                "correct": correct,
            }
        )
    return {
        "labels": sum(r["quote_found"] for r in results),
        "quote_not_found": sum(not r["quote_found"] for r in results),
        "filled": sum(r.get("filled", False) for r in results),
        "correct": sum(r["correct"] for r in results),
        "cases": results,
    }


def card(finding):
    return {
        "verdict": finding["verdict"],
        "rule": finding["resolution"]["rule"],
        "sides": [
            {
                "doc_id": finding[key]["doc_id"],
                "clause": finding[key]["span"]["clause"],
                "page": finding[key]["span"]["page"],
                "quote": finding[key]["span"]["quote"][:200],
            }
            for key in ("claim_a", "claim_b")
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="full-107.zip")
    parser.add_argument("gold", type=Path, help="golden-set.json")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--texts", type=Path, help="directory for recognised source texts"
    )
    args = parser.parse_args()
    sample = json.loads(SAMPLE.read_text())
    labels = json.loads(LABELS.read_text()) if LABELS.exists() else []
    documents = sample["documents"]
    started = time.monotonic()
    with TemporaryDirectory() as temp, session() as client:
        paths = extract(args.archive, documents, Path(temp))
        docs = []
        for start in range(0, len(paths), BATCH):
            docs.extend(upload(client, paths[start : start + BATCH]))
        uploaded = time.monotonic()
        result = run(client, docs, sample["analysis_date"])
        analysed = time.monotonic()
        golden = run(client, docs[:GOLDEN_COUNT], sample["analysis_date"])
    if result["line_errors"] or golden["line_errors"]:
        raise AssertionError("Incorrect evidence coordinates")
    names = {d["doc_id"]: d["file_name"] for d in result["docs"]}
    by_name = {d["name"]: d for d in documents}
    languages = {i: by_name[n]["language"] for i, n in names.items()}
    findings = result["findings"]
    gold = evaluate(json.loads(args.gold.read_text()), golden)
    report = {
        "documents": len(docs),
        "pages": sum(d["pages"] for d in documents),
        "seconds": {
            "upload": round(uploaded - started, 1),
            "analysis": round(analysed - uploaded, 1),
        },
        "warnings": sum(len(d["warnings"]) for d in result["docs"]),
        "ocr_warnings": sum(
            "OCR" in w for d in result["docs"] for w in d["warnings"]
        ),
        "verified_spans": result["verified_spans"],
        "verdicts": dict(Counter(f["verdict"] for f in findings)),
        "conflicts": [card(f) for f in findings if f["verdict"] == "conflict"],
        "cards": [card(f) for f in findings],
        "coverage": coverage(result["claims"], languages),
        "golden": {
            "passed": sum(item["passed"] for item in gold.values()),
            "checks": len(gold),
            "interval_on_both_pages": gold["N01"][
                "interval_confirmed_on_both_pages"
            ],
            "cases": gold,
        },
        "actions": score_labels(
            labels, result["claims"], result["texts"], names
        ),
        "doc_ids": names,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    )
    if args.texts:
        args.texts.mkdir(parents=True, exist_ok=True)
        for doc_id, text in result["texts"].items():
            (args.texts / f"{doc_id}.txt").write_text(text)
        (args.texts / "claims.json").write_text(
            json.dumps(result["claims"], ensure_ascii=False, indent=1)
        )
    summary = {key: report[key] for key in ("verdicts", "seconds", "warnings")}
    summary["action_share"] = report["coverage"]["ALL"]["action_share"]
    summary["golden"] = f"{report['golden']['passed']}/{len(gold)}"
    summary["labels"] = (
        f"{report['actions']['correct']}/{report['actions']['labels']}"
    )
    print(json.dumps(summary, ensure_ascii=False))
    return int(bool(report["conflicts"]))


if __name__ == "__main__":
    raise SystemExit(main())
