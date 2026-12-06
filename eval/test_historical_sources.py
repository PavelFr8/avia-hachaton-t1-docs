"""Recalculate the archived result while keeping original PDFs out of replay."""

from hashlib import sha256
import json
import sys

import pytest

from eval import reviewed_pairs


def example_checkpoint(root):
    key = root / "eval/directive-quality/gold.json"
    key.parent.mkdir(parents=True)
    by_hash = {sha256(name.encode()).hexdigest(): name for name in ("X", "Y")}
    left, right = by_hash
    key.write_text(
        json.dumps(
            {
                "documents": [
                    {"id": name, "sha256": h} for h, name in by_hash.items()
                ],
                "relations": [{"source_id": "X", "target_id": "Y"}],
            }
        )
    )
    checkpoint = root / "eval/checkpoint/directive-pairs-quality.json"
    checkpoint.parent.mkdir(parents=True)
    checkpoint.write_text(
        json.dumps(
            {
                "gold_sha256": sha256(key.read_bytes()).hexdigest(),
                "documents": 2,
                "revision": "fixture",
                "evaluated_at": "2026-01-01",
                "cases": [
                    {
                        "outcome": "fn",
                        "left": {"sha256": left},
                        "right": {"sha256": right},
                    }
                ],
                "tp": 0,
                "fp": 0,
                "fn": 1,
            }
        )
    )
    return key, checkpoint


def test_checkpoint_totals_need_no_engine(tmp_path, monkeypatch):
    example_checkpoint(tmp_path)
    monkeypatch.setattr(reviewed_pairs, "ROOT", tmp_path)
    monkeypatch.setattr(
        reviewed_pairs, "replay", lambda *args: pytest.fail("engine launched")
    )
    output = tmp_path / "report.json"
    monkeypatch.setattr(
        sys, "argv", ["reviewed_pairs", "directives", "--output", str(output)]
    )
    reviewed_pairs.main()
    checked = json.loads(output.read_text())
    assert checked["verification"] == "published_cases"
    assert (
        checked["documents"],
        checked["tp"],
        checked["fp"],
        checked["fn"],
    ) == (2, 0, 0, 1)


@pytest.mark.parametrize("change", ["direction", "outcome_count"])
def test_checkpoint_rejects_mismatched_cases(tmp_path, change):
    key, checkpoint = example_checkpoint(tmp_path)
    report = json.loads(checkpoint.read_text())
    if change == "direction":
        case = report["cases"][0]
        case["left"], case["right"] = case["right"], case["left"]
    else:
        report["fn"] = 0
    checkpoint.write_text(json.dumps(report))
    with pytest.raises(ValueError):
        reviewed_pairs.verify_directive_checkpoint(checkpoint, key)


def test_originals_rejected_before_historical_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "reviewed_pairs",
            "directives",
            "--documents",
            str(tmp_path),
            "--output",
            str(tmp_path / "result.json"),
        ],
    )
    with pytest.raises(SystemExit) as blocked:
        reviewed_pairs.main()
    assert blocked.value.code == 2

    pdf = tmp_path / "different-name.md"
    pdf.write_bytes(b"%PDF-1.6")
    with pytest.raises(ValueError, match="organizer Markdown"):
        reviewed_pairs.replay([pdf], "HEAD")
