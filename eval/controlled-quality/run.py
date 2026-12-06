"""Replay frozen conflict scenarios over the upload and analysis APIs."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from math import isclose
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory

from eval.score_holdout import TIME

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FROZEN_KEY = "0dca2476b2cf48f2046024afb1122c72d7b9b92cd73275f803e5b47b0f1b32ce"
PUBLISHED_ENGINE = "374c117797bb0dc350744fd7cec927a3d5b0cbf8"
AGE = {"year_of_age", "age_year", "год возраста", "год", "year"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read_key():
    key_path = HERE / "cases.json"
    key_sha = digest(key_path)
    if key_sha != FROZEN_KEY:
        raise ValueError("Frozen scenario key SHA-256 mismatch")
    key = read_json(key_path)
    source = ROOT / key["source_gold"]
    if digest(source) != key["source_sha256"]:
        raise ValueError("Source gold SHA-256 mismatch")
    gold = read_json(source)
    facts = {f["id"]: f for f in gold["facts"]}
    controls = {
        p["id"]: p for p in gold["pairs"] if p["expected"] != "version"
    }
    expected = {(p, False) for p in controls} | {
        (p, True) for p in controls if controls[p]["expected"] == "compatible"
    }
    actual = [(c["source_pair"], c["expected_conflict"]) for c in key["cases"]]
    if set(actual) != expected or len(actual) != len(expected):
        raise ValueError("The case list must cover the selection exactly once")
    for case in key["cases"]:
        pair = controls[case["source_pair"]]
        if [case["left"], case["right"]] != pair["facts"]:
            raise ValueError(f"{case['id']}: input facts differ from source")
        if case["expected_conflict"] != bool(case.get("edit")):
            raise ValueError(f"{case['id']}: gold label differs from edit")
    return key, key_sha, facts


def render_inputs(key, case, facts, directory):
    paths, quotes = [], []
    for side in ("left", "right"):
        fact = facts[case[side]]
        quote = fact["quote"]
        edit = case.get("edit")
        if edit:
            number = fact["expect"]
            if (number["value"], number["unit"]) != (
                edit["left_value"],
                edit["unit"],
            ):
                raise ValueError(f"{case['id']}: source quantity differs")
            before = edit["before"]
            if quote.count(before) != 1:
                raise ValueError(f"{case['id']}: anchor must be unique")
            if side == "right":
                if quote.index(before) != edit["right_start"]:
                    raise ValueError(f"{case['id']}: wrong edit offset")
                quote = quote.replace(before, edit["after"], 1)
        subject = fact["expect"].get("subject")
        line = f"{subject}. {quote}" if subject else quote
        path = directory / f"{side}.txt"
        path.write_text(
            key["input_template"].format(subject_and_quote=line),
            encoding="utf-8",
        )
        paths.append(path)
        quotes.append(quote)
    return paths, quotes


def has_quantity(claim, target, unit):
    value = claim["value"] or {}
    for prefix in ("", "base_"):
        source_unit = value.get(prefix + "unit")
        if unit == "year_of_age" and source_unit in AGE:
            expected = target
        elif unit in TIME and source_unit in TIME:
            expected = target * TIME[unit] / TIME[source_unit]
        else:
            continue
        bounds = (value.get(prefix + "low"), value.get(prefix + "high"))
        if any(
            bound is not None and isclose(bound, expected) for bound in bounds
        ):
            return True
    return False


def assess(case, quotes, result):
    ids = [d["doc_id"] for d in result["docs"]]
    if len(set(ids)) != 2 or not all(
        d["created_for_testing"] for d in result["docs"]
    ):
        raise ValueError("Expected two distinct test documents")
    bounds = []
    for doc_id, quote in zip(ids, quotes, strict=True):
        source = result["texts"][doc_id]
        if source.count(quote) != 1:
            raise ValueError("Each source quote must have one exact location")
        start = source.index(quote)
        bounds.append((start, start + len(quote)))
    edit = case.get("edit")
    cards = []
    for card in result["findings"]:
        if card["verdict"] != "conflict":
            continue
        claims = {card[k]["doc_id"]: card[k] for k in ("claim_a", "claim_b")}
        linked = set(claims) == set(ids) and all(
            claims[i]["span"]["start"] < end
            and claims[i]["span"]["end"] > start
            for i, (start, end) in zip(ids, bounds, strict=True)
        )
        matched = linked
        if edit and linked:
            for i, doc_id in enumerate(ids):
                token = edit["before"] if i == 0 else edit["after"]
                amount = edit["left_value"] if i == 0 else edit["right_value"]
                anchor = bounds[i][0] + quotes[i].index(token)
                span = claims[doc_id]["span"]
                matched &= (
                    span["start"] <= anchor
                    and span["end"] >= anchor + len(token)
                    and has_quantity(claims[doc_id], amount, edit["unit"])
                )
        cards.append(
            {
                "type": card["type"],
                "subtype": card["subtype"],
                "linked_quotes": linked,
                "matches_target": matched,
            }
        )
    detected = any(c["matches_target"] for c in cards)
    expected = case["expected_conflict"]
    return {
        "id": case["id"],
        "expected_conflict": expected,
        "detected": detected,
        "outcome": (
            ("tp" if detected else "fn")
            if expected
            else ("fp" if detected else "tn")
        ),
        "claims": len(result["claims"]),
        "claims_by_source": [
            {
                "file": doc["file_name"],
                "quantities": [
                    {
                        "entity": c["entity"],
                        "attribute": c["attribute"],
                        "raw": (c.get("constraint") or {}).get("raw"),
                        "low": (c.get("normalized") or {}).get("low"),
                        "high": (c.get("normalized") or {}).get("high"),
                        "unit": (c.get("normalized") or {}).get("unit"),
                    }
                    for c in result["claims"]
                    if c["doc_id"] == doc["doc_id"] and c["kind"] == "quantity"
                ],
            }
            for doc in result["docs"]
        ],
        "verdicts": dict(
            sorted(Counter(c["verdict"] for c in result["findings"]).items())
        ),
        "conflict_cards": cards,
    }


def replay(key, facts, revision, directory):
    archive = subprocess.check_output(
        [
            "git",
            "-C",
            str(ROOT),
            "archive",
            revision,
            "backend/src",
            "backend/config",
            "backend/lexicons",
            "contracts",
        ]
    )
    with tarfile.open(fileobj=BytesIO(archive)) as bundle:
        bundle.extractall(directory, filter="data")
    sys.path.insert(0, str(directory / "backend/src"))
    from eval.corpus_api import run, session, upload

    rows = []
    for case in key["cases"]:
        with TemporaryDirectory() as work, session() as client:
            paths, quotes = render_inputs(key, case, facts, Path(work))
            output = run(client, upload(client, paths), key["analysis_date"])
            rows.append(assess(case, quotes, output))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--revision", default=PUBLISHED_ENGINE)
    args = parser.parse_args()
    key, key_sha, facts = read_key()
    revision = subprocess.check_output(
        [
            "git",
            "-C",
            str(ROOT),
            "rev-parse",
            "--verify",
            "--end-of-options",
            args.revision + "^{commit}",
        ],
        text=True,
    ).strip()
    with TemporaryDirectory() as code:
        rows = replay(key, facts, revision, Path(code))
    counts = Counter(r["outcome"] for r in rows)
    report = {
        "dataset": key["dataset"],
        "scope": key["scope"],
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "revision": revision,
        "key_sha256": key_sha,
        "source_gold_sha256": key["source_sha256"],
        "llm_mode": "off",
        "positives": counts["tp"] + counts["fn"],
        "negatives": counts["fp"] + counts["tn"],
        **{k: counts[k] for k in ("tp", "fp", "fn", "tn")},
        "cases": rows,
    }
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"{len(rows)} scenarios; {dict(counts)}; {args.output}")


if __name__ == "__main__":
    main()
