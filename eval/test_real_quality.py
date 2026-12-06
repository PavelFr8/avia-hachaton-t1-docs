"""Small checks that run on a clean checkout without the original PDFs."""

from datetime import datetime
from hashlib import sha256
import json

import pytest

from real_quality import GOLD, REVISION, ROOT, transfer_scores


def test_published_checkpoint_matches_frozen_manifests():
    report = json.loads(
        (ROOT / "eval/checkpoint/real-quality.json").read_bytes()
    )
    assert report["revision"] == REVISION
    assert report["llm_mode"] == "off"
    assert datetime.fromisoformat(report["evaluated_at"]).tzinfo is not None
    assert [row["id"] for row in report["datasets"]] == ["holdout", "transfer"]
    for row in report["datasets"]:
        key = row["id"]
        raw = (ROOT / f"corpus/real/{key}-2026-12-05/gold.json").read_bytes()
        gold = json.loads(raw)
        assert row["gold_sha256"] == sha256(raw).hexdigest() == GOLD[key]
        assert row["documents"] == len(gold["documents"])
        assert row["pages"] == sum(d["pages"] for d in gold["documents"])
        measured = {m["label"]: m for m in row["measures"]}
        assert len(measured) == len(row["measures"])
        positive = sum(
            not p["expected"].startswith("no_conflict") for p in gold["pairs"]
        )
        assert measured["Пары с ожидаемой карточкой"]["total"] == positive
        assert (
            measured["Контроли без ложной тревоги"]["total"]
            == len(gold["pairs"]) - positive
        )
        for label in (
            "Полностью извлечённые факты",
            "Цитаты на верной странице",
            "Верно определённые пункты",
        ):
            assert measured[label]["total"] == len(gold["facts"])
        assert all(0 <= m["matched"] <= m["total"] for m in measured.values())


def test_transfer_review_rejects_different_source_evidence():
    gold = {"facts": [{"doc": "A01", "page": 1}]}
    changed = {
        "source_ids": {"A01": "DOC-001"},
        "texts": {"DOC-001": "changed"},
        "full": {"claims": []},
        "findings": [],
    }
    with pytest.raises(ValueError, match="Transfer evidence changed"):
        transfer_scores(gold, GOLD["transfer"], changed)
