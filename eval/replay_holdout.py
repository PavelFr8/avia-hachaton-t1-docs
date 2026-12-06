"""Replay a frozen manifest of six or seven PDF/TXT documents via local HTTP.

--output stores source text, findings and both exports. --summary writes the
same compact JSON printed to stdout; it contains counts, not quality scores.
--download restores missing or damaged inputs from the manifest URLs.
"""

import argparse
from collections import Counter
import csv
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from check_real_pool import backend_digest
from corpus_api import brief, checked_json, run, session


def verified_bytes(path, expected, url, download):
    if path.is_file():
        data = path.read_bytes()
        if sha256(data).hexdigest() == expected:
            return data
        if not download:
            raise ValueError(f"{path.name}: SHA-256 mismatch")
    elif not download:
        raise FileNotFoundError(path)

    parts = urlsplit(url or "")
    if (
        parts.scheme not in {"https", "http"}
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
    ):
        raise ValueError(f"{path.name}: expected an HTTP(S) download URL")
    uri = urlunsplit(
        (
            parts.scheme,
            parts.netloc,
            quote(parts.path, safe="/:@!$&'()*+,;=%"),
            quote(parts.query, safe="?/&=:@!$'()*+,;%"),
            "",
        )
    )
    request = Request(uri, headers={"User-Agent": "sbornik-holdout/1.0"})
    try:
        with urlopen(request, timeout=30) as reply:
            data = reply.read()
    except URLError as error:
        # A standalone Python can have a different CA bundle than the OS.
        curl = shutil.which("curl")
        if (
            not isinstance(error.reason, ssl.SSLCertVerificationError)
            or not curl
        ):
            raise
        data = subprocess.run(
            [
                curl,
                "--disable",
                "--fail",
                "--silent",
                "--show-error",
                "--location",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "--max-time",
                "45",
                "--user-agent",
                "sbornik-holdout/1.0",
                "--",
                uri,
            ],
            check=True,
            stdout=subprocess.PIPE,
        ).stdout
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"{path.name}: downloaded bytes fail SHA-256")
    publish(path, data)
    return data


def load_inputs(gold, directory, download=False):
    rows = gold["documents"]
    if not isinstance(rows, list) or len(rows) not in (6, 7):
        raise ValueError(
            "The frozen manifest must list six or seven documents"
        )
    directory = directory.resolve()
    by_id, by_digest, paths = {}, {}, {}
    for row in rows:
        key, name, url, expected = (
            row[k] for k in ("id", "file", "url", "sha256")
        )
        if not isinstance(key, str) or not key or key in by_id:
            raise ValueError(f"Missing or duplicate document ID: {key!r}")
        if not isinstance(name, str) or not name or Path(name).is_absolute():
            raise ValueError(f"{key}: expected a relative filename")
        path = (directory / name).resolve()
        if not path.is_relative_to(directory) or path.suffix.lower() not in {
            ".pdf",
            ".txt",
        }:
            raise ValueError(
                f"{key}: expected a PDF/TXT inside the input directory"
            )
        if not isinstance(expected, str) or not re.fullmatch(
            r"[0-9a-fA-F]{64}", expected
        ):
            raise ValueError(f"{key}: invalid SHA-256")
        digest = expected.lower()
        if digest in by_digest or path in paths.values():
            raise ValueError(
                f"{key}: duplicate input path or SHA-256 in the manifest"
            )
        by_id[key] = {
            "file": name,
            "url": url,
            "sha256": digest,
        }
        by_digest[digest] = key
        paths[key] = path
    files = []
    for key, path in paths.items():
        info = by_id[key]
        data = verified_bytes(path, info["sha256"], info["url"], download)
        info["bytes"] = len(data)
        mime = (
            "application/pdf"
            if path.suffix.lower() == ".pdf"
            else "text/plain"
        )
        files.append(("files", (Path(info["file"]).name, data, mime)))
    return by_id, by_digest, files


def archived_originals():
    """Identify frozen, unredacted inputs independently of their filename."""
    corpus = Path(__file__).resolve().parents[1] / "corpus" / "real"
    with (corpus / "archive-2026-12-05/Реестр.csv").open(
        encoding="utf-8-sig", newline=""
    ) as source:
        digests = {row["SHA-256"] for row in csv.DictReader(source)}
    for group in ("holdout", "transfer"):
        key = corpus / f"{group}-2026-12-05" / "gold.json"
        digests.update(
            row["sha256"] for row in json.loads(key.read_bytes())["documents"]
        )
    return digests


def ocr_version():
    executable = shutil.which(os.environ.get("TESSERACT_CMD", "tesseract"))
    if not executable:
        return None
    result = subprocess.run(
        [executable, "--version"], capture_output=True, text=True, timeout=10
    )
    return next(iter(result.stdout.splitlines()), None)


def publish(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def save(path, payload):
    publish(
        path,
        (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gold", type=Path)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path)
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify original hashes locally without uploading documents",
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="restore inputs by URL and SHA-256",
    )
    args = parser.parse_args()
    gold_bytes = args.gold.read_bytes()
    gold = json.loads(gold_bytes)
    if not args.verify_only and archived_originals().intersection(
        row["sha256"].lower() for row in gold["documents"]
    ):
        parser.error(
            "Используйте --verify-only для сверки оригиналов; оценка выполняется по сохранённой выдаче"
        )
    documents, by_digest, files = load_inputs(gold, args.inputs, args.download)
    inputs = {(args.inputs / d["file"]).resolve() for d in documents.values()}
    inputs.add(args.gold.resolve())
    outputs = [p.resolve() for p in (args.output, args.summary) if p]
    if inputs.intersection(outputs) or len(set(outputs)) != len(outputs):
        raise ValueError(
            "Use separate paths for the manifest, documents and reports"
        )
    if args.verify_only:
        if args.summary:
            parser.error("--verify-only пишет только отчёт сверки в --output")
        save(
            args.output,
            {
                "gold_sha256": sha256(gold_bytes).hexdigest(),
                "verified_files": len(documents),
                "documents": documents,
            },
        )
        return 0
    analysis_date = date.fromisoformat(gold.get("analysis_date", "2026-12-05"))
    snapshot = backend_digest()
    with session() as client:
        # Upload the very same bytes that passed validation; join the public
        # API reply by content digest rather than filename or list position.
        reply = client.post("/api/documents", files=files)
        reply.raise_for_status()
        docs = reply.json()
        doc_ids = {by_digest[d["sha256"]]: d["doc_id"] for d in docs}
        if (
            doc_ids.keys() != documents.keys()
            or len(docs) != len(documents)
            or len(set(doc_ids.values())) != len(documents)
        ):
            raise ValueError(
                "Uploaded documents do not match the frozen manifest"
            )
        result = run(client, docs, analysis_date.isoformat())
        [analysis] = checked_json(client, "/api/analyses")
        full = checked_json(
            client, f"/api/analyses/{analysis['run_id']}/export", format="full"
        )
    if snapshot != backend_digest():
        raise RuntimeError("Backend changed during the replay; repeat the run")
    claim_counts = Counter(c["doc_id"] for c in result["claims"])
    summary = {
        "gold_sha256": sha256(gold_bytes).hexdigest(),
        "backend_sha256": snapshot,
        "analysis_date": analysis_date.isoformat(),
        "llm_mode": "off",
        "tesseract_version": ocr_version(),
        "source_ids": doc_ids,
        "documents": {
            key: {**d, "claims": claim_counts[doc_ids[key]]}
            for key, d in documents.items()
        },
        "totals": brief(result),
    }
    detail = {
        "summary": summary,
        "source_ids": doc_ids,
        "run": analysis,
        "docs": docs,
        "texts": result["texts"],
        "findings": result["findings"],
        "judge": result["judge"],
        "full": full,
    }
    save(args.output, detail)
    if args.summary:
        save(args.summary, summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return int(bool(result["line_errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
