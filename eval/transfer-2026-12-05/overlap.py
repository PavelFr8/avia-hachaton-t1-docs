"""Locate possible previous wording without consulting either new API run."""

import argparse
from collections import defaultdict
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata


def normalized(text):
    text = unicodedata.normalize("NFKC", text.lower())
    text = re.sub(r"(?<=[^\W\d_])[-‐‑]\s*\n\s*(?=[^\W\d_])", "", text)
    text = text.translate(str.maketrans("ё–—‐‑", "е----")).replace(
        "\u00ad", ""
    )
    return " ".join(text.split())


def tokens(text):
    return re.findall(r"[^\W_]+", text)


def source_pages(old, replay):
    docs = {}
    for d in old["documents"]:
        api_id = replay["source_ids"][d["id"]]
        text = replay["texts"][api_id]
        offsets = [
            m.span() for m in re.finditer(r"[^\n].*?(?=\n{2,}|$)", text, re.S)
        ]
        claims = [c for c in replay["full"]["claims"] if c["doc_id"] == api_id]
        reliable = len(offsets) == d["pages"] and all(
            c["span"]["page"]
            and 1 <= c["span"]["page"] <= len(offsets)
            and offsets[c["span"]["page"] - 1][0]
            <= c["span"]["start"]
            < offsets[c["span"]["page"] - 1][1]
            for c in claims
        )
        if reliable:
            for n, (a, b) in enumerate(offsets, 1):
                docs[d["id"], n] = normalized(text[a:b])
        else:
            docs[d["id"], None] = normalized(text)
    return docs


def candidates(facts, old, baseline):
    pages = source_pages(old, baseline)
    words = {k: tokens(v) for k, v in pages.items()}
    lookup = defaultdict(set)
    size = 8
    for where, text in words.items():
        for j in range(len(text) - size + 1):
            lookup[tuple(text[j : j + size])].add(where)
    result = {}
    for f in facts:
        quote = normalized(f["quote"])
        needle = tokens(quote)
        exact = [
            {"doc": k[0], "page": k[1]}
            for k, text in pages.items()
            if re.search(r"(?<!\w)" + re.escape(quote) + r"(?!\w)", text)
        ]
        possible = {
            loc
            for j in range(len(needle) - size + 1)
            for loc in lookup[tuple(needle[j : j + size])]
        }
        near = []
        for loc in sorted(possible):
            text = words[loc]
            match = SequenceMatcher(
                None, needle, text, autojunk=False
            ).find_longest_match()
            if match.size >= size and match.size >= 0.6 * len(needle):
                near.append(
                    {
                        "doc": loc[0],
                        "page": loc[1],
                        "words": match.size,
                        "common_run": " ".join(
                            needle[match.a : match.a + match.size]
                        ),
                    }
                )
        result[f["id"]] = {
            "words": len(needle),
            "exact_candidates": exact,
            "near_candidates": sorted(near, key=lambda c: -c["words"]),
            "short_quote_needs_context": len(needle) < 5,
        }
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("gold", type=Path)
    cli.add_argument("old_gold", type=Path)
    cli.add_argument("old_detail", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    old_raw = args.old_gold.read_bytes()
    old_detail = json.loads(args.old_detail.read_bytes())
    if old_detail["summary"]["gold_sha256"] != sha256(old_raw).hexdigest():
        raise ValueError("Wrong baseline for the previous benchmark")
    new_raw = args.gold.read_bytes()
    fresh = json.loads(new_raw)
    out = {
        "gold_sha256": sha256(new_raw).hexdigest(),
        "previous_gold_sha256": sha256(old_raw).hexdigest(),
        "facts": candidates(fresh["facts"], json.loads(old_raw), old_detail),
    }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
