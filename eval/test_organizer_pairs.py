from copy import deepcopy

from organizer_pairs import evaluate


def example():
    texts, facts, claims = {}, [], []
    for file, value in [("A.md", 2), ("B.md", 5), ("C.md", 5)]:
        quote = f"{value} мм"
        text = f"Толщина — **{quote}**."
        pos = text.index(quote)
        texts[file] = text
        facts.append(
            dict(
                id=file,
                file=file,
                clause="1",
                parameter="x",
                line=1,
                quote=quote,
                quote_start=pos,
                quote_end=pos + len(quote),
                value=value,
                unit="mm",
            )
        )
        claims.append(
            dict(
                doc_id=file,
                value=dict(low=value, high=None, unit="мм", raw=quote),
                span=dict(doc_id=file, clause="1", start=0, end=len(text), quote=text),
            )
        )
    gold = dict(
        facts=facts,
        parameters=[dict(id="x", label="Толщина")],
        pairs=[dict(left="A.md", right="B.md", expected="conflict")],
    )
    card = dict(
        verdict="conflict", finding_id="FND-1", claim_b=claims[0], claim_a=claims[1]
    )
    raw = dict(
        texts=texts, docs=[dict(doc_id=f, file_name=f) for f in texts], findings=[card]
    )
    return gold, raw, claims


def test_counts_reverse_order_duplicates_and_missing_cards():
    gold, raw, _ = example()
    assert [r["outcome"] for r in evaluate(gold, raw)] == ["tp"]
    raw["findings"].append(deepcopy(raw["findings"][0]))
    assert [r["outcome"] for r in evaluate(gold, raw)] == ["tp", "fp"]
    raw["findings"].clear()
    assert [r["outcome"] for r in evaluate(gold, raw)] == ["fn"]


def test_counts_extra_and_missed_when_claim_is_misbound():
    gold, raw, claims = example()
    for wrong in [
        claims[2],
        dict(claims[1], value={**claims[1]["value"], "low": 12}),
        dict(claims[1], span={**claims[1]["span"], "quote": "5 мм"}),
        dict(claims[1], span={**claims[1]["span"], "doc_id": "A.md"}),
    ]:
        raw["findings"][0]["claim_a"] = wrong
        assert [r["outcome"] for r in evaluate(gold, raw)] == ["fp", "fn"]


def test_whole_document_is_not_a_precise_quote():
    gold, raw, _ = example()
    raw["texts"]["B.md"] += "\nДругой пункт."
    span = raw["findings"][0]["claim_a"]["span"]
    span.update(end=len(raw["texts"]["B.md"]), quote=raw["texts"]["B.md"])
    assert [r["outcome"] for r in evaluate(gold, raw)] == ["fp", "fn"]
