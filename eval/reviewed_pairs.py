"""Reproduce the two pair-level benchmarks through the standard HTTP API."""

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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=SUITES)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--documents", type=Path, help="Root containing the original files"
    )
    group.add_argument("--raw", type=Path, help="Replay saved with --save-raw")
    parser.add_argument("--revision", default=REVISION)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--save-raw", type=Path)
    args = parser.parse_args()
    key_path = ROOT / "eval" / SUITES[args.suite][0] / "gold.json"
    if args.raw:
        raw = json.loads(args.raw.read_bytes())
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
