"""Score saved directive findings or replay the organizer Markdown set."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from unicodedata import normalize

from eval import directive_pairs, organizer_pairs

ROOT = Path(__file__).resolve().parents[1]
REVISION = "2bba657076b74ac2b0655eb0ad8f7685247d1322"
ANALYSIS_DATE = "2026-12-06"
SUITES = {
    "directives": (
        "directive-quality",
        "directive-pairs",
        "original_pdf",
        "Прямая отмена директив Росавиации",
        "Все 42 русскоязычные директивы из реестра. Один случай — явно указанная отмена другой директивы из той же выборки. Проверяем, правильно ли определены оба документа и направление отмены. Архив использовался при разработке. Ключ составлен по оригиналам без просмотра выдачи.",
        directive_pairs.evaluate,
    ),
    "organizer": (
        "expert-pack",
        "organizer-pairs",
        "organizer_pack",
        "Числовые расхождения в комплекте организатора",
        "Восемь учебных Markdown. Один случай — два пункта об одном параметре с расходящимися значениями. Ключ команды охватывает все 35 числовых требований. Эти документы уже использовались в проекте. Официальный ключ остался у организатора.",
        organizer_pairs.evaluate,
    ),
}


def manifest(gold):
    return {
        normalize("NFC", d.get("filename") or d["file"]): d["sha256"]
        for d in gold["documents"]
    }


def build_report(suite, key_path, raw):
    source = key_path.read_bytes()
    gold = json.loads(source)
    observed = {
        normalize("NFC", d["file_name"]): d["sha256"] for d in raw["docs"]
    }
    if len(observed) != len(raw["docs"]) or observed != manifest(gold):
        raise ValueError(
            "The uploaded document list or its SHA-256 differs from the key"
        )
    if raw["llm_mode"] != "off" or raw["analysis_date"] != ANALYSIS_DATE:
        raise ValueError("Unexpected LLM mode or analysis date")
    if suite == "directives" and any(
        "ocr не заверш" in w.casefold()
        for d in raw["docs"]
        for w in d["warnings"]
    ):
        raise ValueError(
            "Incomplete PDF recognition: check Tesseract and language packs"
        )
    _, report_id, kind, title, scope, evaluate = SUITES[suite]
    cases = evaluate(gold, raw)
    for case in cases:
        for side in (case["left"], case["right"]):
            side["sha256"] = observed[normalize("NFC", side["file"])]
    counts = Counter(case["outcome"] for case in cases)
    return {
        "id": report_id,
        "source_kind": kind,
        "title": title,
        "scope": scope,
        "evaluated_at": raw["evaluated_at"],
        "revision": raw["revision"],
        "gold_sha256": sha256(source).hexdigest(),
        "documents": len(gold["documents"]),
        **{key: counts[key] for key in ("tp", "fp", "fn")},
        "cases": cases,
    }


def input_paths(directory, gold):
    files = manifest(gold)
    wanted = {name.casefold(): name for name in files}
    paths = {}
    for path in sorted(directory.rglob("*")):
        name = wanted.get(normalize("NFC", path.name).casefold())
        if (
            name
            and path.is_file()
            and sha256(path.read_bytes()).hexdigest() == files[name]
        ):
            paths[name] = path
    missing = files.keys() - paths.keys()
    if missing:
        raise ValueError(
            f"Missing files with the expected name and SHA-256: {sorted(missing)}"
        )
    return [paths[name] for name in files]


def replay(paths, revision):
    # The pinned historical engine predates the upload data checks. This
    # driver may replay only the exact, known organizer Markdown by digest.
    key = json.loads((ROOT / "eval/expert-pack/gold.json").read_bytes())
    expected = manifest(key)
    observed = {
        normalize("NFC", p.name): sha256(p.read_bytes()).hexdigest()
        for p in paths
    }
    if observed != expected or any(p.suffix.lower() != ".md" for p in paths):
        raise ValueError(
            "Historical replay accepts only the organizer Markdown set"
        )
    revision = subprocess.check_output(
        [
            "git",
            "-C",
            str(ROOT),
            "rev-parse",
            "--verify",
            "--end-of-options",
            revision + "^{commit}",
        ],
        text=True,
    ).strip()
    archive = subprocess.check_output(
        [
            "git",
            "-C",
            str(ROOT),
            "archive",
            revision,
            "backend",
            "contracts",
            "eval/corpus_api.py",
        ]
    )
    with TemporaryDirectory() as work:
        with tarfile.open(fileobj=BytesIO(archive)) as bundle:
            bundle.extractall(work, filter="data")
        base = Path(work)
        sys.path[:0] = [str(base / "backend/src"), str(base / "eval")]
        from corpus_api import run, session, upload

        with session() as client:
            raw = run(client, upload(client, paths), ANALYSIS_DATE)
    return {
        **raw,
        "revision": revision,
        "analysis_date": ANALYSIS_DATE,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "llm_mode": "off",
    }


def verify_directive_checkpoint(checkpoint, key_path):
    """Check the published case accounting against its original annotation."""
    gold_bytes = key_path.read_bytes()
    gold = json.loads(gold_bytes)
    report = json.loads(checkpoint.read_bytes())
    documents = {doc["sha256"]: doc["id"] for doc in gold["documents"]}
    if report["gold_sha256"] != sha256(gold_bytes).hexdigest() or report[
        "documents"
    ] != len(documents):
        raise ValueError("Checkpoint does not match the annotation")

    expected = {(r["source_id"], r["target_id"]) for r in gold["relations"]}
    accounted = set()
    counts = Counter()
    for case in report["cases"]:
        outcome = case["outcome"]
        if outcome not in ("tp", "fp", "fn"):
            raise ValueError("Unknown checkpoint outcome")
        counts[outcome] += 1
        pair = tuple(
            documents[case[side]["sha256"]] for side in ("left", "right")
        )
        if outcome in ("tp", "fn"):
            if pair not in expected or pair in accounted:
                raise ValueError("Unexpected or duplicate annotated pair")
            accounted.add(pair)
    if accounted != expected or any(
        report[k] != counts[k] for k in ("tp", "fp", "fn")
    ):
        raise ValueError("Checkpoint totals differ from the published cases")
    return {
        "verification": "published_cases",
        "revision": report["revision"],
        "evaluated_at": report["evaluated_at"],
        "documents": report["documents"],
        **{k: counts[k] for k in ("tp", "fp", "fn")},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=SUITES)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--documents", type=Path, help="Root containing the original files"
    )
    group.add_argument(
        "--saved-result",
        "--raw",
        dest="raw",
        type=Path,
        help="Local saved API output for independent scoring",
    )
    parser.add_argument("--revision", default=REVISION)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--save-raw", type=Path)
    args = parser.parse_args()
    key_path = ROOT / "eval" / SUITES[args.suite][0] / "gold.json"
    if args.suite == "directives" and (args.documents or args.save_raw):
        parser.error(
            "Для директив проверьте опубликованные случаи или укажите --saved-result"
        )
    if args.suite == "directives" and args.raw is None:
        checkpoint = ROOT / "eval/checkpoint/directive-pairs-quality.json"
        report = verify_directive_checkpoint(checkpoint, key_path)
    else:
        if args.raw:
            raw = json.loads(args.raw.read_bytes())
        elif args.documents is None:
            parser.error(
                "Для комплекта организатора укажите --documents или --saved-result"
            )
        else:
            raw = replay(
                input_paths(args.documents, json.loads(key_path.read_bytes())),
                args.revision,
            )
        report = build_report(args.suite, key_path, raw)
    if args.save_raw:
        args.save_raw.write_text(
            json.dumps(raw, ensure_ascii=False), encoding="utf-8"
        )
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"{report['documents']} documents, TP={report['tp']}, FP={report['fp']}, FN={report['fn']}"
    )


if __name__ == "__main__":
    main()
