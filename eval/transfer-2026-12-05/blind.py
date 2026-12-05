"""Prepare and verify randomly labelled evidence for the two reviewers."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets


def freeze(work, published=None):
    private = work / "private"
    private.mkdir(parents=True, mode=0o700, exist_ok=True)
    key = private / "blind-key.json"
    if published is not None:
        blob = published.read_bytes()
        value = json.loads(blob)
        if (
            set(value["versions"]) != {"U", "V"}
            or set(value["versions"].values()) != {"before", "after"}
            or not value.get("salt")
        ):
            raise ValueError("Invalid disclosed assignment")
        if key.exists() and key.read_bytes() != blob:
            raise ValueError(
                "This directory already has another blinded assignment"
            )
        if not key.exists():
            with key.open("xb") as file:
                file.write(blob)
            key.chmod(0o600)
    if not key.exists():
        order = ["before", "after"]
        secrets.SystemRandom().shuffle(order)
        value = {
            "salt": secrets.token_hex(32),
            "versions": dict(zip(("U", "V"), order)),
        }
        with key.open("x", encoding="utf-8") as file:
            json.dump(value, file, sort_keys=True)
        key.chmod(0o600)
    digest = sha256(key.read_bytes()).hexdigest()
    commitment = work / "blind-commitment.txt"
    if commitment.exists() and commitment.read_text().strip() != digest:
        raise ValueError(
            "Blinded assignment differs from the pre-run commitment"
        )
    if not commitment.exists():
        commitment.write_text(digest + "\n")
    return key


def pages(text, count, claims):
    ranges = [
        m.span() for m in re.finditer(r"[^\n].*?(?=\n{2,}|$)", text, re.S)
    ]
    if not count or len(ranges) != count:
        return None
    for claim in claims:
        span = claim["span"]
        p = span["page"]
        if not p or not 1 <= p <= count:
            return None
        a, b = ranges[p - 1]
        if not a <= span["start"] < b:
            return None
    return [
        {"page": p, "start": a, "end": b} for p, (a, b) in enumerate(ranges, 1)
    ]


def emit(work, gold_path, results, published=None):
    key = freeze(work, published)
    commitment = (work / "blind-commitment.txt").read_text().strip()
    gold_bytes = gold_path.read_bytes()
    gold_sha = sha256(gold_bytes).hexdigest()
    gold = json.loads(gold_bytes)
    output = work / "review"
    output.mkdir(exist_ok=True)
    for label, actual in json.loads(key.read_bytes())["versions"].items():
        detail = json.loads((results / f"{actual}.json").read_bytes())
        if detail["summary"]["gold_sha256"] != gold_sha:
            raise ValueError(
                "Full API replay belongs to a different gold file"
            )
        docs = detail["full"]["documents"]
        ids = detail["source_ids"]
        claims = detail["full"]["claims"]
        text = detail["texts"]
        page_offsets = {}
        for d in gold["documents"]:
            doc_id = ids[d["id"]]
            subset = [c for c in claims if c["doc_id"] == doc_id]
            page_offsets[doc_id] = pages(text[doc_id], d.get("pages"), subset)
        review = {
            "label": label,
            "gold_sha256": gold_sha,
            "blind_commitment": commitment,
            "source_ids": ids,
            "docs": docs,
            "texts": text,
            "physical_pages": page_offsets,
            "claims": claims,
            "findings": detail["findings"],
            "judge": detail["judge"],
        }
        (output / f"{label}.json").write_text(
            json.dumps(review, ensure_ascii=False), encoding="utf-8"
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work", type=Path)
    cli.add_argument("--gold", type=Path)
    cli.add_argument("--results", type=Path)
    cli.add_argument(
        "--assignment", type=Path, help="reuse a disclosed assignment"
    )
    args = cli.parse_args()
    if args.gold is None:
        freeze(args.work, args.assignment)
    elif args.results:
        emit(args.work, args.gold, args.results, args.assignment)
    else:
        cli.error("--gold requires --results from a completed paired replay")
