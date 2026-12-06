import json
from copy import deepcopy
from pathlib import Path

from eval.directive_pairs import evaluate


def test_score_directed_repeals_once_and_only_in_the_correct_direction():
    key_path = Path(__file__).parent / "directive-quality" / "gold.json"
    key = json.loads(key_path.read_bytes())
    relation = key["relations"][0]
    source, target = relation["source_id"], relation["target_id"]
    documents = [d for d in key["documents"] if d["id"] in (source, target)]
    gold = {"documents": documents, "relations": [relation]}
    docs = [{"doc_id": d["id"], "sha256": d["sha256"]} for d in documents]
    span = {"page": 1, "clause": "2", "quote": "цитата"}
    card = {
        "finding_id": "FND-01",
        "claim_a": {"doc_id": target, "span": span},
        "claim_b": {"doc_id": source, "span": span},
        "verdict": "version",
        "subtype": "edition_change",
        "stale_edition_of": target,
        "resolution": {"rule": "explicit_supersede", "winner_doc_id": source},
    }

    def outcomes(cards):
        return [
            r["outcome"]
            for r in evaluate(gold, {"docs": docs, "findings": cards})
        ]

    assert outcomes([card, card]) == ["tp", "fp"]
    assert outcomes([{**card, "subtype": "outdated_reference"}]) == ["fn"]
    reversed_card = deepcopy(card)
    reversed_card["resolution"]["winner_doc_id"] = target
    reversed_card["stale_edition_of"] = source
    assert outcomes([reversed_card]) == ["fp", "fn"]
    inconsistent = {**card, "stale_edition_of": source}
    assert outcomes([inconsistent]) == ["fp", "fn"]
