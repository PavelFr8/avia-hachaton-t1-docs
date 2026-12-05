"""Inject only the known JS02 candidate into the normal transfer analysis.

Run from repository root with PYTHONPATH=backend/src:eval, e.g.
backend/.venv/bin/python eval/jury-txt-checkpoint/probe_known_pairs.py
"""

from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from check_real_pool import backend_digest
from corpus_api import run, session, upload
from replay_jury_txt import manifest_inputs
from sbornik.domain import analysis

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "corpus/synthetic/jury-txt-transfer-2026-12-05"


def main():
    assert (
        Path(analysis.__file__).resolve().is_relative_to(ROOT / "backend/src")
    )
    key = (PACK / "gold.json").read_bytes()
    gold = json.loads(key)
    cases = {s["id"]: s for s in gold["scenarios"]}
    paths, _ = manifest_inputs(gold, PACK)
    snapshot = backend_digest()
    originals = analysis._candidate_pairs
    trace = {}

    with session() as client:
        docs = upload(client, paths.values())
        ids = {k: d["doc_id"] for k, d in zip(paths, docs, strict=True)}
        ordinary = run(client, docs, gold["analysis_date"])

        def known_pair(claims, covered_refs, keys):
            def matches(side):
                return [
                    c
                    for c in claims
                    if c.doc_id == ids[side["doc"]]
                    and c.span.clause == side["clause"]
                    and c.span.quote == side["quote"]
                ]

            pair = []
            for side in cases["JS02"]["sides"]:
                [original] = matches(side)
                pair.append(original)
            trace["native_candidate"] = tuple(pair) in originals(
                claims, covered_refs, keys
            )
            trace["claims"] = [
                {
                    "claim_id": c.claim_id,
                    "doc_id": c.doc_id,
                    "clause": c.span.clause,
                    "quote": c.span.quote,
                    "action": c.action,
                    "entity": c.entity,
                    "attribute": c.attribute,
                    "modality": c.modality.model_dump(mode="json"),
                }
                for c in pair
            ]
            trace["JS01_claims_by_gold_side"] = {
                f"{s['doc']} {s['clause']}": [c.claim_id for c in matches(s)]
                for s in cases["JS01"]["sides"]
            }
            trace["all_reference_or_metadata_claims"] = [
                c.claim_id
                for c in claims
                if c.kind in {"reference", "metadata"} or c.references
            ]
            return [tuple(pair)]

        with patch.object(analysis, "_candidate_pairs", known_pair):
            oracle = run(client, docs, gold["analysis_date"])

    assert snapshot == backend_digest()
    assert ordinary["claims"] == oracle["claims"]
    trace["expected_verdict"] = cases["JS02"]["expected_verdict"]
    trace["findings"] = [
        {
            "verdict": f["verdict"],
            "subtype": f["subtype"],
            "claim_ids": [f[k]["claim_id"] for k in ("claim_a", "claim_b")],
            "decisive_condition": f["decisive_condition"],
        }
        for f in oracle["findings"]
    ]
    return {
        "analysis_date": gold["analysis_date"],
        "backend_sha256": snapshot,
        "gold_sha256": sha256(key).hexdigest(),
        "end_to_end": {
            "claims": len(ordinary["claims"]),
            "findings": [f["verdict"] for f in ordinary["findings"]],
        },
        "oracle_only": {
            "intervention": "Единственное вмешательство — заранее заданная пара JS02 "
            "вместо штатного списка кандидатов.",
            **trace,
        },
    }


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2))
