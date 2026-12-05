"""Compare frozen character TF-IDF and local E5 retrieval on transfer TXT."""

import argparse
from hashlib import file_digest
import os
from pathlib import Path

from rank_candidates import calculate, case_ranks, rank_nodes, read, save

HERE = Path(__file__).resolve().parent
GOLD = (
    HERE.parents[1] / "corpus/synthetic/jury-txt-transfer-2026-12-05/gold.json"
)
MODEL = "intfloat/multilingual-e5-small"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def top_addresses(nodes):
    return [
        (
            n["doc"],
            n["clause"],
            n["start"],
            n["end"],
            [i["node"] for i in n["top"]],
        )
        for n in nodes
    ]


def e5_cosine(texts, snapshot):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    import torch
    import transformers

    snapshot = snapshot.resolve(strict=True)
    if (
        snapshot.name != REVISION
        or not (snapshot / "model.safetensors").is_file()
    ):
        raise ValueError(
            f"Expected a local {MODEL} snapshot at revision {REVISION}"
        )
    torch.set_num_threads(1)
    tokenizer = transformers.AutoTokenizer.from_pretrained(
        snapshot, local_files_only=True, trust_remote_code=False
    )
    model = (
        transformers.AutoModel.from_pretrained(
            snapshot,
            local_files_only=True,
            trust_remote_code=False,
            use_safetensors=True,
        )
        .to("cpu")
        .eval()
    )
    embeddings = []
    with torch.inference_mode():
        for start in range(0, len(texts), 16):
            tokens = tokenizer(
                ["query: " + t for t in texts[start : start + 16]],
                truncation=True,
                max_length=512,
                padding=True,
                return_tensors="pt",
            )
            hidden = model(**tokens).last_hidden_state
            mask = tokens["attention_mask"].unsqueeze(-1)
            pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1)
            embeddings.append(
                torch.nn.functional.normalize(pooled, p=2, dim=1)
            )
        vectors = torch.cat(embeddings)
        scores = (vectors @ vectors.T).numpy()
    return scores, {
        "model": MODEL,
        "revision": REVISION,
        "weights_sha256": digest(snapshot / "model.safetensors"),
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "device": "cpu",
        "threads": 1,
        "prefix_for_both_sides": "query: ",
        "pooling": "attention-mask mean",
        "l2_normalized": True,
        "max_tokens": 512,
        "batch_size": 16,
    }


def coverage(cases, mode):
    selected = [c for c in cases if c["scoring_mode"] == mode]
    edges = [e for c in selected for e in c["edges"]]
    any_hit = sum(e["any_direction"] for e in edges)
    return {
        "edges": len(edges),
        "any_direction_edges": any_hit,
        "any_direction_fraction": any_hit / len(edges) if edges else None,
        "reciprocal_edges": sum(e["reciprocal"] for e in edges),
        "scenarios": len(selected),
        "all_edges_suggested": sum(
            c["all_edges_any_direction"] for c in selected
        ),
        "all_edges_reciprocal": sum(
            c["all_edges_reciprocal"] for c in selected
        ),
    }


def summarize(cases, shortlist):
    return {
        "unique_shortlisted_pairs": shortlist,
        "positive": coverage(cases, "positive"),
        "negative_controls": coverage(cases, "negative_alert_control"),
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(f"Use a fresh output path: {args.output}")
    http = HERE / "transfer-after.json"
    frozen = HERE / "frozen-ranking.json"
    baseline, orders, slices = calculate(http)
    original, audit = read(frozen), read(HERE / "candidates.json")
    if (
        baseline["http_sha256"] != original["http_sha256"]
        or digest(frozen) != audit["frozen_ranking_sha256"]
        or digest(GOLD) != audit["gold_sha256"]
        or top_addresses(baseline["nodes"]) != top_addresses(original["nodes"])
    ):
        raise ValueError(
            "Inputs or top-3 choices differ from the frozen baseline"
        )
    scores, metadata = e5_cosine(slices, args.snapshot)
    nodes = [dict(n) for n in original["nodes"]]
    e5_orders, n_unique = rank_nodes(nodes, scores)
    gold = read(GOLD)
    tf_cases = case_ranks(original["nodes"], orders, slices, gold)
    if tf_cases != audit["cases"]:
        raise ValueError(
            "TF-IDF directional ranks differ from the published audit"
        )
    e5_cases = case_ranks(nodes, e5_orders, slices, gold)
    result = {
        "corpus": "jury-txt-transfer-2026-12-05",
        "gold_sha256": digest(GOLD),
        "http_sha256": digest(http),
        "frozen_tfidf_sha256": digest(frozen),
        "documents": len({n["doc"] for n in nodes}),
        "clauses": len(nodes),
        "top_k": 3,
        "directed_suggestions": 3 * len(nodes),
        "all_possible_cross_document_pairs": sum(map(len, orders)) // 2,
        "interpretation": (
            "Retrospective candidate retrieval on known cases; all pairwise "
            "edges of a multi-document case are required. "
            "Negative suggestions are not parser alerts."
        ),
        "tfidf": {
            "frozen_sklearn": original["sklearn_version"],
            "replay_sklearn": baseline["sklearn_version"],
            **summarize(tf_cases, original["unique_pairs"]),
        },
        "e5": {**metadata, **summarize(e5_cases, n_unique)},
    }
    save(args.output, result)


if __name__ == "__main__":
    main()
