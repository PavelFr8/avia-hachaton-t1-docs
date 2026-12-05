"""Audit the selected originals and an optional full pool in batches of 6–7."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from corpus_api import brief, run, session, upload
import pdfplumber

# These public attachments exposed missing operative clauses during the stress
# run. They are separate regression checks, outside the independent golden 7.
OPERATIONS = {
    "resh-24-05-17-RRJ0000-OR-470-0295-RU.pdf": ("выполнить демонтаж",),
    "resh-24-05-17-RRJ0000-OR-470-0296-RU.pdf": ("выполнить демонтаж",),
    "resh-12-07-2017-RRJ0000-OR-470-0505.pdf": (
        "провести осмотр",
        "направить",
    ),
}


def backend_digest():
    """Fingerprint parser, rules and API actually used for the replay."""
    backend = Path(__file__).resolve().parents[1] / "backend"
    files = [
        *backend.joinpath("src").rglob("*.py"),
        *backend.joinpath("lexicons").rglob("*.yaml"),
        *backend.joinpath("config").rglob("*.yaml"),
    ]
    digest = sha256()
    for path in sorted(files):
        digest.update(path.relative_to(backend).as_posix().encode() + b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def batches(items):
    count = (len(items) + 6) // 7
    if count == 0:
        return
    width, large = divmod(len(items), count)
    offset = 0
    for i in range(count):
        size = width + (i < large)
        yield items[offset : offset + size]
        offset += size


def audit(rows, directory, column, *, capture_findings=False):
    summary = {"batches": [], "files": [], "errors": []}
    for batch in batches(rows):
        paths = [directory / r[column] for r in batch]
        for path, row in zip(paths, batch):
            if sha256(path.read_bytes()).hexdigest() != row["SHA-256"]:
                raise ValueError(f"PDF digest mismatch: {path.name}")
            with pdfplumber.open(path) as original:
                if len(original.pages) != int(row["Страниц"]):
                    raise ValueError(f"PDF page count mismatch: {path.name}")
        try:
            with session() as client:
                docs = upload(client, paths)
                result = run(client, docs)
        except Exception as error:
            summary["errors"].append(
                {"files": [p.name for p in paths], "error": str(error)}
            )
            continue
        summary["batches"].append(brief(result))
        if capture_findings:
            summary["findings"] = result["judge"]["findings"]
            summary["finding_sources"] = [
                {
                    "verdict": f["verdict"],
                    "subtype": f["subtype"],
                    "rule": f["resolution"]["rule"],
                    "winner": f["resolution"]["winner_doc_id"],
                    "a": f["claim_a"]["span"],
                    "b": f["claim_b"]["span"],
                    "support": f["supporting_spans"],
                }
                for f in result["findings"]
            ]
        claims = Counter(c["doc_id"] for c in result["claims"])
        for row, doc in zip(batch, docs):
            pages = int(row["Страниц"])
            warnings = doc["warnings"]
            doc_id = doc["doc_id"]
            empty = set()
            weak = set()
            ocr_read = set()
            ocr_failed = set()
            captions = set()
            partial = set()
            for warning in warnings:
                match = re.match(r"Страница (\d+): (.*)", warning)
                if match:
                    if "текст получен OCR" in match[2]:
                        ocr_read.add(int(match[1]))
                    if "OCR не завершён" in match[2]:
                        ocr_failed.add(int(match[1]))
                    if "OCR распознал только подписи" in match[2]:
                        captions.add(int(match[1]))
                    if "частичный текстовый слой" in match[2]:
                        partial.add(int(match[1]))
                    if "нет текстового слоя" in match[2]:
                        empty.add(int(match[1]))
                    if "поврежд" in match[2]:
                        weak.add(int(match[1]))
            entry = {
                "doc_id": doc_id,
                "file": doc["file_name"],
                "sha256": doc["sha256"],
                "pages": pages,
                "characters": len(result["texts"][doc_id]),
                "claims": claims[doc_id],
                "quantity_claims": sum(
                    c["doc_id"] == doc_id and c["kind"] == "quantity"
                    for c in result["claims"]
                ),
                "empty_pages": len(empty),
                "weak_pages": len(weak),
                "ocr_pages": len(ocr_read),
                "ocr_failed_pages": len(ocr_failed),
                "ocr_caption_only_pages": len(captions),
                "caption_only": [
                    warning
                    for warning in warnings
                    if "OCR распознал только подписи" in warning
                ],
                "ocr_failures": [
                    warning
                    for warning in warnings
                    if "OCR не завершён" in warning
                ],
                "partial_layer_pages": len(partial),
                "warnings": len(warnings),
            }
            if doc["file_name"] in OPERATIONS:
                actions = OPERATIONS[doc["file_name"]]
                spans = [
                    c["span"]
                    for c in result["claims"]
                    if c["doc_id"] == doc_id and c["kind"] == "requirement"
                ]
                entry["procedure_examples"] = {
                    action: next(
                        (
                            s
                            for s in spans
                            if action in " ".join(s["quote"].lower().split())
                        ),
                        None,
                    )
                    for action in actions
                }
            summary["files"].append(entry)
    summary["totals"] = totals(summary)
    return summary


def totals(summary):
    files = summary["files"]
    return {
        "accepted": len(files),
        "failed_batches": len(summary["errors"]),
        "failed_batch_files": sum(len(e["files"]) for e in summary["errors"]),
        **{
            field: sum(f[field] for f in files)
            for field in (
                "pages",
                "empty_pages",
                "weak_pages",
                "ocr_pages",
                "ocr_failed_pages",
                "ocr_caption_only_pages",
                "partial_layer_pages",
                "claims",
                "quantity_claims",
                "warnings",
            )
        },
        "no_extracted_text": sum(f["characters"] == 0 for f in files),
        "with_claims": sum(f["claims"] > 0 for f in files),
        "with_warnings": sum(f["warnings"] > 0 for f in files),
        "mixed_scan_and_text": sum(
            0 < f["empty_pages"] < f["pages"] for f in files
        ),
        "line_errors": sum(len(r["line_errors"]) for r in summary["batches"]),
        "verified_spans": sum(r["verified_spans"] for r in summary["batches"]),
    }


def audit_pool(rows, directory, jobs):
    if jobs == 1:
        return audit(rows, directory, "Файл в пуле")
    summary = {"batches": [], "files": [], "errors": []}
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        tasks = [
            pool.submit(audit, group, directory, "Файл в пуле")
            for group in batches(rows)
        ]
        for task in tasks:
            part = task.result()
            for key, values in summary.items():
                values.extend(part[key])
    summary["totals"] = totals(summary)
    return summary


def revocation_checks(selected):
    """Check both named revocations against the operative clauses."""
    names = {row["doc_id"]: row["file"] for row in selected["files"]}
    expected = (
        ("2017-322-02", "2021-FATA-01020A-07", "2", "отменяется"),
        ("2018-322-04", "2020-FATA-02074-14", "1", "утратившей силу"),
    )
    matches = {}
    for old, new, section, action in expected:
        count = 0
        for f in selected.get("finding_sources", []):
            if f["verdict"] != "version" or f["rule"] != "explicit_supersede":
                continue
            for prior, successor in ((f["a"], f["b"]), (f["b"], f["a"])):
                phrase = " ".join(successor["quote"].lower().split())
                if (
                    old in names[prior["doc_id"]]
                    and new in names[successor["doc_id"]]
                    and old in prior["quote"]
                    and old in phrase
                    and action in phrase
                    and prior["page"] == successor["page"] == 1
                    and successor["clause"] == section
                    and f["winner"] == successor["doc_id"]
                ):
                    count += 1
        matches[old + " → " + new] = count
    return matches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--pool", action="store_true")
    parser.add_argument(
        "--require-revocations",
        action="store_true",
        help="Require both dated revocations in the selected OCR run",
    )
    parser.add_argument(
        "--require-procedures",
        action="store_true",
        help="Require a cited operation in each of the three stress cases",
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=1,
        help="Independent worker processes for PDF batches",
    )
    parser.add_argument(
        "--registry", type=Path, help="Use a separate source register"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--summary", type=Path, help="Write a compact shareable checkpoint"
    )
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.require_procedures and not args.pool:
        parser.error("--require-procedures needs the full pool")
    source_sha = backend_digest()
    registry = args.registry or args.folder / "Реестр.csv"
    with registry.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    selected = [r for r in rows if r["Файл в выборке"]]
    if len(selected) != 7:
        raise ValueError("Expected seven selected originals")
    report = {
        "selected": audit(
            selected,
            args.folder / "Выборка — 7 PDF",
            "Файл в выборке",
            capture_findings=True,
        )
    }
    report["selected"]["revocations"] = revocation_checks(report["selected"])
    if args.pool:
        if len({r["SHA-256"] for r in rows}) != len(rows):
            raise ValueError("Duplicate pool digests")
        report["pool"] = audit_pool(rows, args.folder, args.jobs)
    executable = shutil.which(os.environ.get("TESSERACT_CMD", "tesseract"))
    version = None
    if executable:
        version = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()[0]
    report["provenance"] = {
        "registry_sha256": sha256(registry.read_bytes()).hexdigest(),
        "registered_files": len(rows),
        "ocr_version": version,
        "backend_sha256": source_sha,
    }
    if backend_digest() != source_sha:
        raise RuntimeError("Backend source changed during this replay")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    audits = {k: v for k, v in report.items() if k != "provenance"}
    if args.summary:
        compact = {"provenance": report["provenance"]}
        for name, result in audits.items():
            compact[name] = {
                "totals": result["totals"],
                "batch_sizes": [b["documents"] for b in result["batches"]],
                "ocr_failures": {
                    row["file"]: row["ocr_failures"]
                    for row in result["files"]
                    if row["ocr_failures"]
                },
                "ocr_captions_only": {
                    row["file"]: row["caption_only"]
                    for row in result["files"]
                    if row["caption_only"]
                },
            }
            if name == "selected":
                compact[name]["revocations"] = result["revocations"]
                compact[name]["files"] = result["files"]
                compact[name]["findings"] = result["findings"]
                compact[name]["finding_sources"] = result["finding_sources"]
            if name == "pool":
                compact[name]["procedure_examples"] = {
                    row["file"]: row["procedure_examples"]
                    for row in result["files"]
                    if "procedure_examples" in row
                }
        args.summary.parent.mkdir(exist_ok=True, parents=True)
        args.summary.write_text(
            json.dumps(compact, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    for name, value in audits.items():
        print(name, value["totals"])
    invalid = any(
        result["errors"] or result["totals"]["line_errors"]
        for result in audits.values()
    )
    missing = any(n != 1 for n in report["selected"]["revocations"].values())
    missing_procedures = args.require_procedures and (
        {
            r["file"]
            for r in report["pool"]["files"]
            if "procedure_examples" in r
            and all(r["procedure_examples"].values())
        }
        != OPERATIONS.keys()
    )
    return int(
        bool(
            invalid
            or (args.require_revocations and missing)
            or missing_procedures
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
