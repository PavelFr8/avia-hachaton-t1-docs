"""Run bundled corpora through the API and check their reference sets."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from check_blind import check_blind
from corpus_api import brief, run, session, upload

from sbornik.adapters.parsers import SUPPORTED_SUFFIXES
from sbornik.application.evaluation import evaluate_run

REPO = Path(__file__).resolve().parents[1]
SYNTHETIC = REPO / "corpus" / "synthetic"


def folder_run(folder):
    paths = sorted(
        p
        for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_SUFFIXES
    )
    if not paths:
        raise ValueError(f"No input documents in {folder}")
    with session() as client:
        return run(client, upload(client, paths))


def scored_set(name):
    folder = SYNTHETIC / name
    result = folder_run(folder)
    quality = evaluate_run(
        name,
        result["findings"],
        {d["doc_id"]: d["file_name"] for d in result["docs"]},
        result["texts"],
        json.loads((folder / "gold.json").read_text(encoding="utf-8")),
        None,
        datetime.now(timezone.utc),
        None,
    )
    return {**brief(result), "quality": quality.overall.model_dump()}


def parser_gold():
    folder = SYNTHETIC / "parser_golden"
    result = folder_run(folder / "input")
    gold = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    names = {d["doc_id"]: Path(d["file_name"]).stem for d in result["docs"]}
    quantities = []
    for c in result["claims"]:
        if c["kind"] != "quantity":
            continue
        quantities.append(
            {
                "document": names[c["doc_id"]],
                "section": c["span"]["clause"],
                "quote": c["quote"],
                **{
                    key: c["constraint"][key]
                    for key in ("base_low", "base_high", "base_unit")
                },
            }
        )
    if len(quantities) != len(gold["quantities"]) or any(
        q not in quantities for q in gold["quantities"]
    ):
        raise AssertionError(
            "Parser golden quantities differ from expected.json"
        )
    if result["judge"] != json.loads(
        (folder / "findings.json").read_text(encoding="utf-8")
    ):
        raise AssertionError("Curator JSON differs from the golden payload")
    return {
        **brief(result),
        "gold_quantities": len(quantities),
        "exact_judge_json": True,
    }


def compact(reports):
    report = {
        name: result for name, result in reports.items() if name != "blind"
    }
    blind = reports["blind"]
    controls = blind["negative_controls"]
    report["blind"] = {
        "input_hashes": blind["input_hashes"],
        "gold_spans": blind["gold_spans"],
        "mixed_case_matches": blind["mixed_case_matches"],
        "packages": {
            name: {k: v for k, v in result.items() if k != "records"}
            for name, result in blind["packages"].items()
        },
        "conflict_evaluation": blind["conflict_evaluation"],
        "repair_checks": blind["repair_checks"],
        "negative_controls": {
            "total": len(controls),
            "false_conflict": sorted(
                k for k, v in controls.items() if v["false_conflict"]
            ),
            "explicit_expected_verdict": sorted(
                k
                for k, v in controls.items()
                if v["explicit_expected_verdict"]
            ),
            "no_conflict_without_expected_card": sorted(
                k
                for k, v in controls.items()
                if not v["false_conflict"]
                and not v["explicit_expected_verdict"]
            ),
        },
    }
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--blind-dir", type=Path, default=SYNTHETIC / "blind-review-2026-12-05"
    )
    cli.add_argument(
        "--folder",
        type=Path,
        action="append",
        default=[],
        help="Additional upload folders, each a separate analysis",
    )
    cli.add_argument(
        "--output", type=Path, default=REPO / "eval/results/corpora.json"
    )
    cli.add_argument(
        "--summary", type=Path, help="Write a compact shareable checkpoint"
    )
    args = cli.parse_args()
    reports = {name: scored_set(name) for name in ("set_A", "set_B")}
    reports["parser_golden"] = parser_gold()
    reports["first_run"] = brief(
        folder_run(REPO / "backend/tests/e2e/fixtures/first_run")
    )
    manual = SYNTHETIC / "manual-review"
    for folder in sorted(p for p in manual.iterdir() if p.is_dir()):
        reports["manual-review/" + folder.name] = brief(folder_run(folder))
    for folder in args.folder:
        reports[str(folder)] = brief(folder_run(folder))
    reports["blind"] = check_blind(args.blind_dir)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(
        json.dumps(reports, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    if args.summary:
        args.summary.parent.mkdir(exist_ok=True, parents=True)
        args.summary.write_text(
            json.dumps(compact(reports), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    for name in ("set_A", "set_B"):
        print(name, reports[name]["quality"])
    evaluation = reports["blind"]["conflict_evaluation"]
    print("Blind", evaluation)
    print(args.output)
    missed = any(
        reports[n]["quality"][key]
        for n in ("set_A", "set_B")
        for key in ("fp", "fn")
    )
    sources = [r for key, r in reports.items() if key != "blind"]
    sources.extend(reports["blind"]["packages"].values())
    repairs = reports["blind"]["repair_checks"]
    controls = reports["blind"]["negative_controls"].values()
    return int(
        bool(
            any(r["line_errors"] for r in sources)
            or missed
            or evaluation["missing"]
            or evaluation["duplicates"]
            or evaluation["unmatched_conflict_cards"]
            or any(not all(checks.values()) for checks in repairs.values())
            or any(control["false_conflict"] for control in controls)
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
