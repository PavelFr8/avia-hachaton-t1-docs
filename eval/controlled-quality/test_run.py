"""Exercise the scorer on cards, including branches absent in the snapshot."""

from copy import deepcopy

from run import assess, read_key


def test_binary_scenario_scoring():
    key, _, facts = read_key()
    changed = next(c for c in key["cases"] if c["id"] == "P01-changed")
    control = next(c for c in key["cases"] if c["id"] == "P01-control")
    edit = changed["edit"]
    quotes = [facts[changed[s]]["quote"] for s in ("left", "right")]
    changed_quotes = [
        quotes[0],
        quotes[1].replace(edit["before"], edit["after"]),
    ]
    ids = ("doc-a", "doc-b")
    result = {
        "docs": [
            {"doc_id": i, "file_name": i, "created_for_testing": True}
            for i in ids
        ],
        "texts": dict(zip(ids, changed_quotes, strict=True)),
        "claims": [],
        "findings": [],
    }
    # The card comes in reverse order and uses minutes on one side.
    card = {"verdict": "conflict", "type": "dates", "subtype": "limits_differ"}
    for side, doc, quote, hour in zip(
        ("claim_b", "claim_a"), ids, changed_quotes, (2, 3), strict=True
    ):
        card[side] = {
            "doc_id": doc,
            "span": {"start": 0, "end": len(quote)},
            "value": {"unit": "мин", "low": hour * 60},
        }
    card["claim_a"]["value"] = {"unit": "час", "low": 3}
    result["findings"] = [card, deepcopy(card)]
    row = assess(changed, changed_quotes, result)
    assert row["outcome"] == "tp"
    assert len(row["conflict_cards"]) == 2

    # An alert on the wrong right-hand value misses the injected change.
    result["findings"] = [card]
    card["claim_a"]["value"]["low"] = 2
    assert assess(changed, changed_quotes, result)["outcome"] == "fn"

    # On a control any cross-excerpt conflict is a false alarm.
    result["texts"] = dict(zip(ids, quotes, strict=True))
    card["claim_a"]["span"]["end"] = len(quotes[1])
    assert assess(control, quotes, result)["outcome"] == "fp"
    card["claim_a"]["doc_id"] = ids[0]
    assert assess(control, quotes, result)["outcome"] == "tn"
