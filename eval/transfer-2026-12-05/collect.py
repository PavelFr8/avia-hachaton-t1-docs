"""Validate blind judgements, unmask versions and tabulate paired outcomes."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata


def load(path):
    return json.loads(path.read_bytes())


def rows_from_key(gold):
    entries = {}
    for section in ("facts", "negative_controls", "pairs"):
        for item in gold.get(section, []):
            key = item["id"]
            if key in entries:
                raise ValueError(f"Duplicate frozen ID {key}")
            entries[key] = item
    return entries


def source_text(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    text = re.sub(r"(?<=\w)[\-\u00ad][ \t]*\n\s*(?=\w)", "", text)
    text = re.sub(r"[‐‑–—−]", "-", text.replace("\u00ad", ""))
    return " ".join(text.split())


def grade(fact, entry, label, api):
    value = entry[label]
    key, kind = entry["id"], entry["kind"]
    if not value.get("reason"):
        raise ValueError(f"{key}/{label}: no evidence rationale")
    if kind == "pair":
        allowed = {
            "matched",
            "wrong_verdict",
            "missing_upstream",
            "analysis_unlinked",
            "clean",
            "false_alert",
            "unobservable",
            "manual",
        }
        if value["relation"] not in allowed:
            raise ValueError(f"{key}/{label}: invalid relation")
        ids = set(value.get("card_ids", []))
        present = {f["finding_id"] for f in api["findings"]}
        if not ids <= present or (
            not ids
            and value["relation"]
            in {"matched", "false_alert", "wrong_verdict"}
        ):
            raise ValueError(f"{key}/{label}: invalid card identities")
        return
    if value["reading"] not in {"match", "missing", "unverified"} or value[
        "locator"
    ] not in {"match", "mismatch", "no_claim", "unverified", "not_applicable"}:
        raise ValueError(f"{key}/{label}: invalid source status")
    allowed = {
        "fact": {"matched", "partial", "missing", "manual"},
        "negative_extraction": {
            "clean",
            "false_extraction",
            "unobservable",
            "manual",
        },
    }
    if value["extraction"] not in allowed[kind]:
        raise ValueError(f"{key}/{label}: invalid extraction status")
    if value["extraction"] == "clean" and value["reading"] != "match":
        raise ValueError(f"{key}/{label}: unread negative example")
    claims = {c["claim_id"]: c for c in api["claims"]}
    ids = value.get("claim_ids", [])
    supporting = value.get("support_ids", [])
    if not ids and value["extraction"] in {"matched", "false_extraction"}:
        raise ValueError(f"{key}/{label}: evidence omitted")
    located = ids or supporting
    if value["locator"] == "match" and not located:
        raise ValueError(f"{key}/{label}: missing located claim")
    doc_id = api["source_ids"][fact["doc"]]
    pages = api["physical_pages"][doc_id]
    if pages and value["reading"] != "unverified":
        page = pages[fact["page"] - 1]
        if page["page"] != fact["page"]:
            raise ValueError(f"{key}/{label}: broken physical page index")
        page_text = api["texts"][doc_id][page["start"] : page["end"]]
        present = source_text(fact["quote"]) in source_text(page_text)
        if present != (value["reading"] == "match"):
            raise ValueError(f"{key}/{label}: reviewed page text differs")
    for n in ids + supporting:
        c = claims[n]
        if c["doc_id"] != doc_id:
            raise ValueError(f"{key}/{label}: unrelated evidence from {n}")
        span = c["span"]
        src = api["texts"][doc_id]
        if src[span["start"] : span["end"]] != span["quote"]:
            raise ValueError(f"{key}/{label}: invalid quoted span {n}")
    if value["locator"] == "match" and any(
        claims[n]["span"]["page"] != fact["page"] for n in located
    ):
        raise ValueError(f"{key}/{label}: incorrect physical page")


def outcomes(rows, field, success, unknown=()):
    counts = {stage: Counter() for stage in ("before", "after")}
    transitions = Counter()
    for r in rows:
        a, b = (r[stage][field] for stage in ("before", "after"))
        counts["before"][a] += 1
        counts["after"][b] += 1
        if a in unknown or b in unknown:
            transition = "unresolved"
        else:
            transition = {
                (True, True): "both",
                (True, False): "before_only",
                (False, True): "after_only",
                (False, False): "neither",
            }[a in success, b in success]
        transitions[transition] += 1
    return {
        "denominator": len(rows),
        "before": dict(counts["before"]),
        "after": dict(counts["after"]),
        "paired": dict(transitions),
    }


def verify_pairs(frozen, rows, apis, assignment):
    for identifier, entry in rows.items():
        if entry["kind"] != "pair":
            continue
        left, right = (rows[k] for k in frozen[identifier]["facts"])
        expected = frozen[identifier]["expected"]
        for label, stage in assignment.items():
            grade = entry[stage]
            if entry["negative_control"]:
                extracted = all(
                    r[stage]["extraction"] == "matched" for r in (left, right)
                )
                grade["control_evidence"] = (
                    (
                        "clean_two_extracted"
                        if extracted
                        else "no_alert_missing_upstream"
                    )
                    if grade["relation"] == "clean"
                    else grade["relation"]
                )
            if grade["relation"] != "matched":
                continue
            if any(r[stage]["extraction"] != "matched" for r in (left, right)):
                raise ValueError(
                    f"{identifier}/{label}: extracted sides incomplete"
                )
            left_ids = set(
                left[stage]["claim_ids"] + left[stage].get("support_ids", [])
            )
            right_ids = set(
                right[stage]["claim_ids"] + right[stage].get("support_ids", [])
            )
            cards = {c["finding_id"]: c for c in apis[label]["findings"]}
            justified = False
            for cid in grade["card_ids"]:
                card = cards[cid]
                a, b = (
                    card[side]["claim_id"] for side in ("claim_a", "claim_b")
                )
                linked = a != b and (
                    (a in left_ids and b in right_ids)
                    or (a in right_ids and b in left_ids)
                )
                verdict = card["verdict"]
                appropriate = (
                    card["resolution"].get("requires_expert")
                    and verdict == "insufficient_data"
                    if expected == "expert_review"
                    else verdict == expected
                )
                justified = justified or (linked and appropriate)
            if not justified:
                raise ValueError(
                    f"{identifier}/{label}: wrong pair or verdict"
                )


def summarize(rows):
    facts = [r for r in rows if r["kind"] == "fact"]
    negatives = [r for r in rows if r["kind"] == "negative_extraction"]
    pairs = [r for r in rows if r["kind"] == "pair"]
    return {
        "reading": outcomes(
            facts + negatives, "reading", {"match"}, {"unverified"}
        ),
        "positive_facts": outcomes(
            facts, "extraction", {"matched"}, {"manual"}
        ),
        "printed_locations": outcomes(
            facts, "locator", {"match"}, {"unverified", "not_applicable"}
        ),
        "negative_extraction": outcomes(
            negatives, "extraction", {"clean"}, {"manual", "unobservable"}
        ),
        "positive_pairs": outcomes(
            [r for r in pairs if not r["negative_control"]],
            "relation",
            {"matched"},
            {"manual", "unobservable"},
        ),
        "negative_pairs": outcomes(
            [r for r in pairs if r["negative_control"]],
            "control_evidence",
            {"clean_two_extracted"},
            {"manual", "unobservable", "no_alert_missing_upstream"},
        ),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("work", type=Path)
    cli.add_argument("gold", type=Path)
    cli.add_argument("--review", nargs="+", type=Path, required=True)
    cli.add_argument("--novelty", nargs="+", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    digest = sha256(args.gold.read_bytes()).hexdigest()
    gold = load(args.gold)
    frozen = rows_from_key(gold)
    key = args.work / "private" / "blind-key.json"
    bind = (args.work / "blind-commitment.txt").read_text().strip()
    if sha256(key.read_bytes()).hexdigest() != bind:
        raise ValueError("Blinded assignment changed")
    assignment = load(key)["versions"]
    apis = {
        label: load(args.work / "review" / (label + ".json"))
        for label in ("U", "V")
    }
    for label, api in apis.items():
        if (
            api["gold_sha256"] != digest
            or api["blind_commitment"] != bind
            or api["label"] != label
        ):
            raise ValueError("Review material was generated for another trial")
    novelty = {}
    for n in args.novelty:
        file = load(n)
        if (
            file["gold_sha256"]
            != gold["groups"][file["group"]]["source_key_sha256"]
        ):
            raise ValueError(f"{n}: novelty belongs to another group key")
        items = file.get("facts")
        if items is None:
            items = {v["id"]: v for v in file["entries"]}
        for i, v in items.items():
            if i in novelty:
                raise ValueError(f"Duplicate novelty ID {i}")
            novelty[i] = v
    rows = {}
    for path in args.review:
        review = load(path)
        if review["gold_sha256"] != digest:
            raise ValueError(f"{path}: wrong freeze")
        for entry in review["entries"]:
            i = entry["id"]
            if i not in frozen or i in rows:
                raise ValueError(f"Unknown or duplicate reviewed ID {i}")
            fact = frozen[i]
            if fact["group"] != review["group"]:
                raise ValueError(f"{i}: wrong annotation group")
            is_pair = "facts" in fact
            expected_kind = (
                "pair"
                if is_pair
                else (
                    "negative_extraction"
                    if fact.get("negative_extraction")
                    else "fact"
                )
            )
            if expected_kind != entry["kind"]:
                raise ValueError(f"{i}: denominator differs from the key")
            row = {"id": i, "group": review["group"], "kind": entry["kind"]}
            if entry["kind"] != "pair":
                row.update(
                    doc=fact["doc"],
                    page=fact["page"],
                    clause=fact.get("clause"),
                    novelty=novelty[i],
                )
                if row["novelty"]["category"] not in {
                    "exact_repeat",
                    "near_repeat",
                    "new_wording_known_task",
                    "new_task",
                    "undetermined",
                }:
                    raise ValueError(f"{i}: invalid novelty class")
            if is_pair:
                row.update(
                    negative_control=bool(fact.get("negative_control")),
                    facts=fact["facts"],
                    expected=fact["expected"],
                    novelty=novelty.get(i),
                )
            docs = (
                {frozen[k]["doc"] for k in fact["facts"]}
                if is_pair
                else {fact["doc"]}
            )
            english = {
                d["id"] for d in gold["documents"] if d.get("language") == "en"
            }
            row["stratum"] = (
                "english_diagnostic" if docs <= english else "main"
            )
            if entry.get("stratum", row["stratum"]) != row["stratum"]:
                raise ValueError(f"{i}: wrong language stratum")
            for label, stage in assignment.items():
                grade(fact, entry, label, apis[label])
                row[stage] = entry[label]
            rows[i] = row
    if set(rows) != set(frozen):
        raise ValueError(
            f"Unscored frozen entries: {sorted(set(frozen)-set(rows))}"
        )
    verify_pairs(frozen, rows, apis, assignment)
    entries = list(rows.values())

    def breakdown(classify):
        groups = sorted({classify(r) for r in entries if classify(r)})
        return {
            g: summarize([r for r in entries if classify(r) == g])
            for g in groups
        }

    result = {
        "gold_sha256": digest,
        "blind_commitment": bind,
        "label_to_version": assignment,
        "source_reviews": {
            p.name + ":" + load(p)["group"]: sha256(p.read_bytes()).hexdigest()
            for p in args.review
        },
        "source_novelty": [
            sha256(p.read_bytes()).hexdigest() for p in args.novelty
        ],
        "total": summarize(entries),
        "by_group": breakdown(lambda r: r["group"]),
        "by_novelty": breakdown(
            lambda r: (r.get("novelty") or {}).get("category")
        ),
        "by_stratum": breakdown(lambda r: r.get("stratum")),
        "entries": rows,
    }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result["total"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
