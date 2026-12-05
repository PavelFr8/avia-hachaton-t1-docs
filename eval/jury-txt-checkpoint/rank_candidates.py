"""Rank source clauses for expert review without using extracted claims."""

import argparse
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


def read(path):
    return json.loads(path.read_bytes())


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def calculate(http_path):
    raw = http_path.read_bytes()
    response = json.loads(raw)
    nodes, slices = [], []
    for doc, api_id in sorted(response["source_ids"].items()):
        text = response["texts"][api_id]
        rows = sorted(response["clauses"][api_id], key=lambda c: c["start"])
        for i, row in enumerate(rows):
            next_start = (
                rows[i + 1]["start"] if i + 1 < len(rows) else len(text)
            )
            start, end = row["start"], min(row["end"], next_start)
            if not (row["doc_id"] == api_id and 0 <= start < end <= len(text)):
                raise ValueError(f"Invalid source clause in {doc}")
            nodes.append(
                dict(doc=doc, clause=row["clause_id"], start=start, end=end)
            )
            slices.append(text[start:end])
    matrix = TfidfVectorizer(
        analyzer="char_wb", ngram_range=(3, 5)
    ).fit_transform(slices)
    cosine = cosine_similarity(matrix)
    orders, unique_count = rank_nodes(nodes, cosine)
    return (
        {
            "http_sha256": sha256(raw).hexdigest(),
            "sklearn_version": sklearn.__version__,
            "analyzer": "char_wb",
            "ngram_range": [3, 5],
            "norm": "l2",
            "use_idf": True,
            "smooth_idf": True,
            "sublinear_tf": False,
            "min_df": 1,
            "max_df": 1.0,
            "lowercase": True,
            "top_k": 3,
            "directed_pairs": 3 * len(nodes),
            "unique_pairs": unique_count,
            "nodes": nodes,
        },
        orders,
        slices,
    )


def rank_nodes(nodes, cosine):
    unique, orders = set(), []
    for i, node in enumerate(nodes):
        others = (
            j
            for j, candidate in enumerate(nodes)
            if candidate["doc"] != node["doc"]
        )
        ordered = sorted(
            others,
            key=lambda j: (
                -cosine[i, j],
                nodes[j]["doc"],
                nodes[j]["start"],
                nodes[j]["end"],
            ),
        )
        orders.append(ordered)
        node["top"] = [
            {"node": j, "cosine": float(cosine[i, j])} for j in ordered[:3]
        ]
        if len(node["top"]) != 3:
            raise ValueError("Not enough clauses in other documents")
        unique.update(tuple(sorted((i, j))) for j in ordered[:3])
    return orders, len(unique)


def case_ranks(nodes, orders, slices, gold):
    by_address = {}
    for i, n in enumerate(nodes):
        by_address.setdefault((n["doc"], n["clause"]), []).append(i)
    cases = []
    for case in gold["scenarios"]:
        hits = []
        for side in case["sides"]:
            location = (side["doc"], side["clause"])
            quote = " ".join(side["quote"].split())
            [hit] = [
                i
                for i in by_address.get(location, [])
                if quote in " ".join(slices[i].split())
            ]
            hits.append(hit)
        edges = []
        for a, b in combinations(hits, 2):
            ab, ba = orders[a].index(b) + 1, orders[b].index(a) + 1
            edges.append(
                {
                    "left": [nodes[a]["doc"], nodes[a]["clause"]],
                    "right": [nodes[b]["doc"], nodes[b]["clause"]],
                    "left_to_right_rank": ab,
                    "right_to_left_rank": ba,
                    "any_direction": min(ab, ba) <= 3,
                    "reciprocal": max(ab, ba) <= 3,
                }
            )
        cases.append(
            {
                "id": case["id"],
                "scoring_mode": case["scoring_mode"],
                "edges": edges,
                "all_edges_any_direction": all(
                    e["any_direction"] for e in edges
                ),
                "all_edges_reciprocal": all(e["reciprocal"] for e in edges),
            }
        )
    return cases


def audit(http, frozen, key):
    # All source rankings are computed before reading the scenario key.
    result, orders, slices = calculate(http)
    if result != read(frozen):
        raise ValueError("Source ranking differs from the pre-key freeze")
    nodes = result["nodes"]
    gold = read(key)
    cases = case_ranks(nodes, orders, slices, gold)
    controls = [
        c for c in cases if c["scoring_mode"] == "negative_alert_control"
    ]
    return {
        "meaning": (
            "Top-3 textual suggestions for expert review; "
            "no verdicts or task scores."
        ),
        "frozen_ranking_sha256": sha256(frozen.read_bytes()).hexdigest(),
        "gold_sha256": sha256(key.read_bytes()).hexdigest(),
        "http_sha256": result["http_sha256"],
        "parameters": {
            k: v
            for k, v in result.items()
            if k
            not in {"nodes", "http_sha256", "unique_pairs", "directed_pairs"}
        },
        "printed_clauses": len(nodes),
        "directed_pairs": result["directed_pairs"],
        "unique_pairs": result["unique_pairs"],
        "all_possible_cross_document_pairs": sum(map(len, orders)) // 2,
        "negative_controls": {
            "suggested_any_direction": sum(
                c["all_edges_any_direction"] for c in controls
            ),
            "reciprocal": sum(c["all_edges_reciprocal"] for c in controls),
            "of": len(controls),
        },
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    rank = modes.add_parser("rank", help="Freeze without access to any key")
    rank.add_argument("http", type=Path)
    rank.add_argument("output", type=Path)
    review = modes.add_parser(
        "audit", help="Check a frozen ranking against the key"
    )
    review.add_argument("http", type=Path)
    review.add_argument("frozen", type=Path)
    review.add_argument("gold", type=Path)
    review.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Use a fresh output path: {args.output}")
    if args.mode == "rank":
        result, _, _ = calculate(args.http)
    else:
        result = audit(args.http, args.frozen, args.gold)
    save(args.output, result)


if __name__ == "__main__":
    main()
