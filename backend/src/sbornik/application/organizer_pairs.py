"""Score numeric conflict cards in the organizer exercise."""

from math import isclose

# Quantity units in the eight Markdown files and their API representations.
UNIT = {
    "месяц": "month",
    "мм": "mm",
    "кг": "kg",
    "мин": "min",
    "час": "h",
    "км/ч": "km/h",
    "раз": "times",
}


class ReferenceMismatch(ValueError):
    """The snapshot text does not match the reviewed passage offsets."""


CONFLICT_EXPECTED = "Явное расхождение чисел в двух пунктах одного параметра."


def _same_quantity(value, fact):
    if not value:
        return False
    unit = value["unit"]
    if UNIT.get(unit, unit) != fact["unit"]:
        return False
    bounds = [x for x in (value["low"], value["high"]) if x is not None]
    return bool(bounds) and all(isclose(x, fact["value"]) for x in bounds)


def _side(claim, docs, texts, facts):
    doc_id = claim["doc_id"]
    file = docs.get(doc_id, doc_id)
    span = claim["span"]
    clause = span["clause"]
    fact = facts.get((file, clause))
    source = texts.get(doc_id, "")
    start, end = span["start"], span["end"]
    passage = source[start:end] if 0 <= start < end <= len(source) else ""
    valid = (
        fact is not None
        and doc_id == span["doc_id"]
        and start <= fact["quote_start"] < fact["quote_end"] <= end
        and passage
        and passage == span["quote"]
        and source.count("\n", 0, start) + 1 == fact["line"]
        and "\n" not in span["quote"]
        and _same_quantity(claim.get("value"), fact)
    )
    if valid:
        return fact["id"], _source(fact)
    raw_value = (claim.get("value") or {}).get("raw")
    shown = {
        "file": file,
        "location": span.get("clause_label") or clause or "Пункт не указан",
        "quote": (
            raw_value if raw_value and raw_value in passage else passage[:100]
        ),
    }
    return None, shown


def _source(fact):
    return {
        "file": fact["file"],
        "location": f"п. {fact['clause']}, строка {fact['line']}",
        "quote": fact["quote"],
    }


def evaluate(gold, raw):
    """Count each expected pair once and penalize extra conflict cards."""
    docs = {d["doc_id"]: d["file_name"] for d in raw["docs"]}
    texts = raw["texts"]
    text_by_file = {file: texts[doc_id] for doc_id, file in docs.items()}
    by_id = {f["id"]: f for f in gold["facts"]}
    facts = {(f["file"], f["clause"]): f for f in gold["facts"]}
    labels = {p["id"]: p["label"] for p in gold["parameters"]}
    for f in gold["facts"]:
        text = text_by_file[f["file"]]
        if (
            text[f["quote_start"] : f["quote_end"]] != f["quote"]
            or text.count("\n", 0, f["quote_start"]) + 1 != f["line"]
        ):
            raise ReferenceMismatch(
                f"Reference quote no longer matches {f['id']}"
            )

    positives = {
        frozenset((p["left"], p["right"])): p
        for p in gold["pairs"]
        if p["expected"] == "conflict"
    }
    assigned = set()
    results = []
    for card in raw["findings"]:
        if card["verdict"] != "conflict":
            continue
        left_id, left = _side(card["claim_a"], docs, texts, facts)
        right_id, right = _side(card["claim_b"], docs, texts, facts)
        key = frozenset((left_id, right_id))
        label = "Дополнительная карточка конфликта"
        expected = (
            "В эталоне нет явного конфликта для этих двух сторон "
            "с такими значениями."
        )
        outcome = "fp"
        if key in positives:
            parameter = by_id[left_id]["parameter"]
            label = labels[parameter]
            expected = CONFLICT_EXPECTED
            if key not in assigned:
                outcome = "tp"
                assigned.add(key)
            else:
                expected = "Этот конфликт уже засчитан по другой карточке."
        results.append(
            dict(
                outcome=outcome,
                label=label,
                left=left,
                right=right,
                expected=expected,
                observed=(
                    f"Карточка {card['finding_id']} сообщает о конфликте."
                ),
            )
        )

    for key, pair in positives.items():
        if key in assigned:
            continue
        left, right = (by_id[pair[k]] for k in ("left", "right"))
        results.append(
            dict(
                outcome="fn",
                label=labels[left["parameter"]],
                left=_source(left),
                right=_source(right),
                expected=CONFLICT_EXPECTED,
                observed=(
                    "Карточка с обеими верными сторонами "
                    "и значениями отсутствует."
                ),
            )
        )
    return results
