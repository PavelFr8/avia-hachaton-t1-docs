"""Run five manifest-pinned TXT files together through the public HTTP API.

Usage: python eval/replay_jury_txt.py MANIFEST INPUT_DIR --output full.json
       [--summary summary.json] [--analysis-date YYYY-MM-DD]
MANIFEST requires documents with id, file and sha256. Other fields are ignored
except analysis_date. No test expectations are sent to the application.
"""

import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

from check_real_pool import backend_digest
from corpus_api import brief, checked_json, run, session, upload
from replay_holdout import save

import sbornik


def manifest_inputs(manifest, directory):
    rows = manifest["documents"]
    if not isinstance(rows, list) or len(rows) != 5:
        raise ValueError("Expected exactly five manifest documents")
    directory = directory.resolve()
    paths, digests = {}, {}
    for row in rows:
        key, name, digest = (row[k] for k in ("id", "file", "sha256"))
        if not isinstance(key, str) or not key or key in paths:
            raise ValueError(f"Invalid or duplicate document ID: {key!r}")
        path = (directory / name).resolve()
        if (
            Path(name).is_absolute()
            or not path.is_relative_to(directory)
            or path.suffix.casefold() != ".txt"
            or path in paths.values()
        ):
            raise ValueError(f"{key}: expected a unique relative TXT path")
        if not isinstance(digest, str) or not re.fullmatch(
            r"[a-fA-F0-9]{64}", digest
        ):
            raise ValueError(f"{key}: invalid SHA-256")
        digest = digest.lower()
        if (
            digest in digests
            or sha256(path.read_bytes()).hexdigest() != digest
        ):
            raise ValueError(f"{key}: duplicate input or SHA-256 mismatch")
        paths[key], digests[digest] = path, key
    return paths, digests


def decoded_source(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"TXT changed during replay: {path.name}")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1251")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def clause_errors(clauses, result):
    errors = []
    for doc, rows in clauses.items():
        text = result["texts"][doc]
        for c in rows:
            if c["doc_id"] != doc or not 0 <= c["start"] < c["end"] <= len(
                text
            ):
                errors.append(
                    {"doc_id": doc, "invalid_clause": c["clause_id"]}
                )
            elif (
                c["line"] is not None
                and c["line"] != text.count("\n", 0, c["start"]) + 1
            ):
                errors.append(
                    {"doc_id": doc, "incorrect_line": c["clause_id"]}
                )
    spans = [c["span"] for c in result["claims"]]
    for f in result["findings"]:
        spans.extend(
            [
                f["claim_a"]["span"],
                f["claim_b"]["span"],
                *f["supporting_spans"],
            ]
        )
    for span in spans:
        if span["clause"] in (None, "header"):
            continue
        if not any(
            c["clause_id"] == span["clause"]
            and c["start"] <= span["start"] < span["end"] <= c["end"]
            and c["label"] == span["clause_label"]
            for c in clauses[span["doc_id"]]
        ):
            errors.append(
                {
                    k: span[k]
                    for k in ("doc_id", "clause", "line", "start", "end")
                }
            )
    names = {d["doc_id"]: Path(d["file_name"]) for d in result["docs"]}
    evidence = set()
    for claim in result["claims"]:
        span = claim["span"]
        name = names[claim["doc_id"]]
        for label in (
            name.stem,
            name.name,
            f"{name.name} ({claim['doc_id']})",
        ):
            for section in (
                span["clause"],
                span["clause_label"],
                f"строка {span['line']}",
            ):
                evidence.add((label, section, span["quote"]))
    for index, row in enumerate(result["judge"]["findings"]):
        for side in ("a", "b"):
            ref = tuple(
                row[f"{field}_{side}"] for field in ("doc", "section", "quote")
            )
            if ref != ("", "", "") and ref not in evidence:
                errors.append(
                    {"judge_row": index + 1, "side": side, "section": ref[1]}
                )
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--analysis-date", type=date.fromisoformat)
    args = parser.parse_args()
    expected_pkg = Path(__file__).resolve().parents[1] / "backend/src"
    if not Path(sbornik.__file__).resolve().is_relative_to(expected_pkg):
        raise RuntimeError(
            f"Use this checkout's backend (PYTHONPATH={expected_pkg})"
        )

    raw = args.manifest.read_bytes()
    manifest = json.loads(raw)
    paths, digests = manifest_inputs(manifest, args.inputs)
    outputs = [p.resolve() for p in (args.output, args.summary) if p]
    if len(set(outputs)) != len(outputs) or any(
        p in {*paths.values(), args.manifest.resolve()} for p in outputs
    ):
        raise ValueError("Use separate paths for inputs, manifest and reports")
    day = args.analysis_date or date.fromisoformat(
        manifest.get("analysis_date", "2026-12-05")
    )
    snapshot = backend_digest()
    with session() as client:
        if checked_json(client, "/api/documents") or checked_json(
            client, "/api/analyses"
        ):
            raise ValueError("Expected an empty API session")
        docs = upload(client, paths.values())
        inventory = checked_json(client, "/api/documents")
        if len(inventory) != 5 or {d["sha256"] for d in inventory} != set(
            digests
        ):
            raise ValueError(
                "The uploaded inventory differs from the frozen package"
            )
        ids = {digests[d["sha256"]]: d["doc_id"] for d in docs}
        result = run(client, docs, day.isoformat())
        [analysis] = checked_json(client, "/api/analyses")
        full = checked_json(
            client, f"/api/analyses/{analysis['run_id']}/export", format="full"
        )
        if (
            len(set(ids.values())) != 5
            or set(analysis["doc_ids"]) != set(ids.values())
            or {d["doc_id"] for d in full["documents"]} != set(ids.values())
            or analysis["analysis_date"] != day.isoformat()
            or analysis["llm_mode"] != "off"
        ):
            raise ValueError(
                "Unexpected documents or settings in the analysis"
            )
        clauses = {}
        for digest, key in digests.items():
            doc = ids[key]
            payload = checked_json(client, f"/api/documents/{doc}/text")
            source = decoded_source(paths[key], digest)
            if (
                payload["doc_id"] != doc
                or source != payload["source_text"]
                or source != result["texts"][doc]
            ):
                raise ValueError(
                    f"{key}: HTTP source differs from the uploaded TXT"
                )
            clauses[doc] = payload["clauses"]
    if backend_digest() != snapshot:
        raise RuntimeError("Backend changed during replay")
    errors = clause_errors(clauses, result)
    counts = Counter(c["doc_id"] for c in result["claims"])
    summary = {
        "manifest_sha256": sha256(raw).hexdigest(),
        "backend_sha256": snapshot,
        "analysis_date": day.isoformat(),
        "llm_mode": "off",
        "documents": {
            digests[d["sha256"]]: {
                "file": d["file_name"],
                "doc_id": d["doc_id"],
                "sha256": d["sha256"],
                "clauses": len(clauses[d["doc_id"]]),
                "claims": counts[d["doc_id"]],
            }
            for d in docs
        },
        "totals": brief(result),
        "clause_errors": errors,
        "findings": [
            {
                "finding_id": f["finding_id"],
                "verdict": f["verdict"],
                "rule": f["resolution"]["rule"],
                "claim_ids": [
                    f[side]["claim_id"] for side in ("claim_a", "claim_b")
                ],
            }
            for f in result["findings"]
        ],
    }
    save(
        args.output,
        {
            "summary": summary,
            "source_ids": ids,
            "run": analysis,
            "docs": docs,
            "texts": result["texts"],
            "clauses": clauses,
            "findings": result["findings"],
            "full": full,
            "judge": result["judge"],
        },
    )
    if args.summary:
        save(args.summary, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return int(bool(errors or result["line_errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
