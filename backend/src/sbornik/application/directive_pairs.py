"""Score the direction of explicit whole-document repeals in the FAVT set."""


def evidence(document, page, clause, quote):
    address = []
    if page:
        address.append(f"стр. {page}")
    if clause == "header":
        clause = "шапка документа"
    if clause:
        address.append(f"п. {clause}" if str(clause)[0].isdigit() else clause)
    url = document["archive_url"]
    return {
        "file": document["filename"],
        "sha256": document["sha256"],
        "location": ", ".join(address) or "Адрес в карточке не задан",
        "quote": quote,
        "url": f"{url}#page={page}" if url and page else url,
    }


def is_direct_repeal(verdict, subtype, rule):
    return (
        verdict == "version"
        and subtype == "edition_change"
        and rule == "explicit_supersede"
    )


def evaluate(gold, raw):
    by_id = {doc["id"]: doc for doc in gold["documents"]}
    by_sha = {doc["sha256"]: doc for doc in gold["documents"]}
    api_docs = {item["doc_id"]: by_sha[item["sha256"]] for item in raw["docs"]}
    expected = {(r["source_id"], r["target_id"]): r for r in gold["relations"]}
    if len(expected) != len(gold["relations"]):
        raise ValueError("Duplicate directed relation in the gold key")
    cases = []
    matched = set()
    for finding in raw["findings"]:
        # A citation of an outdated edition is a separate task. An explicit
        # supersession record claims that one entire document replaces another.
        if not is_direct_repeal(
            finding["verdict"],
            finding["subtype"],
            finding["resolution"]["rule"],
        ):
            continue
        winner = finding["resolution"]["winner_doc_id"]
        stale = finding["stale_edition_of"]
        claims = [finding["claim_a"], finding["claim_b"]]
        if winner == claims[1]["doc_id"]:
            claims.reverse()
        sides = []
        for claim in claims:
            doc = api_docs[claim["doc_id"]]
            span = claim["span"]
            sides.append(
                evidence(doc, span["page"], span["clause"], span["quote"])
            )
        key = None
        if (
            winner in api_docs
            and stale in api_docs
            and [c["doc_id"] for c in claims] == [winner, stale]
        ):
            key = (api_docs[winner]["id"], api_docs[stale]["id"])
        hit = key in expected and key not in matched
        if hit:
            matched.add(key)
        left, right = [api_docs[c["doc_id"]]["designation"] for c in claims]
        expectation = "В разметке есть прямая отмена в этом направлении."
        if key not in expected:
            expectation = "В разметке такой направленной отмены нет."
        elif not hit:
            expectation = "Эту связь уже засчитали по другой карточке."
        cases.append(
            {
                "outcome": "tp" if hit else "fp",
                "label": f"{left} → {right}",
                "expected": expectation,
                "observed": (
                    f"Карточка {finding['finding_id']} "
                    "сообщает о замене документа."
                ),
                "left": sides[0],
                "right": sides[1],
            }
        )
    for key, relation in expected.items():
        if key in matched:
            continue
        source, target = (by_id[item] for item in key)
        cases.append(
            {
                "outcome": "fn",
                "label": f"{source['designation']} → {target['designation']}",
                "expected": "Директива слева прямо отменяет директиву справа.",
                "observed": "Карточка явной замены для этой пары отсутствует.",
                "left": evidence(
                    source,
                    relation["page"],
                    relation["clause"],
                    relation["quote"],
                ),
                "right": evidence(
                    target,
                    target["header_page"],
                    "шапка документа",
                    target["header_quote"],
                ),
            }
        )
    return cases
