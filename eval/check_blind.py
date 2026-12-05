"""Score the dated blind corpus using independent source quotations."""

from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from itertools import permutations
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from corpus_api import brief, run, session, upload

# Citations from «Эталон.json», indexed within each case. Other passages in
# that case give background and cannot substitute for the two decisive ones.
PAIRS = {
    "M01": [(0, 2)],
    "M02": [(0, 1)],
    "M07": [(0, 1)],
    "M10": [(0, 1)],
    "R03": [(0, 2), (0, 1)],
    "R04": [(0, 2), (4, 2)],
    "R13": [(1, 2)],
    "W02": [(0, 1)],
    "W03": [(0, 1)],
}
NUMBERS = {
    "M01": ("mm", 84, 48),
    "M02": ("mm", 0.24, 0.24),
    "M07": ("°C", 0.8, 0.9),
    "M10": ("Pa", 60, 6),
}


def norm(value):
    return " ".join(value.casefold().replace("ё", "е").split())


@contextmanager
def corpus(folder):
    key_dir = folder / "Ключ проверяющего"
    if key_dir.is_dir():
        yield folder, json.loads(
            (key_dir / "Эталон.json").read_text(encoding="utf-8")
        )
        return
    with TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        with ZipFile(folder / "02 — Ключ проверяющего.zip") as archive:
            key = json.loads(archive.read("Эталон.json"))
        with ZipFile(folder / "01 — Документы для загрузки.zip") as archive:
            for doc in key["documents"]:
                path = (root / doc["path"]).resolve()
                if not path.is_relative_to(root):
                    raise ValueError(f"Invalid corpus path: {doc['path']}")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(archive.read(doc["path"]))
        yield root, key


def verify_gold(root, gold):
    sources = {}
    for doc in gold["documents"]:
        path = root / doc["path"]
        data = path.read_bytes()
        if sha256(data).hexdigest() != doc["sha256"]:
            raise AssertionError(f"Gold digest mismatch: {path.name}")
        if path.suffix == ".txt":
            sources[doc["path"]] = data.decode("utf-8")
    count = 0
    for case in gold["cases"]:
        for s in case["sources"]:
            text = sources[s["path"]]
            start, end = s["start"], s["end"]
            if (
                text[start:end] != s["quote"]
                or text.count("\n", 0, start) + 1 != s["line"]
            ):
                raise AssertionError(
                    f"Invalid reference quotation in {case['id']}"
                )
            count += 1
    return count


def same_evidence(part, source, code, index):
    path, claim = part
    if path.stem != Path(source["file"]).stem:
        return False
    span = claim["span"]
    quote = norm(span["quote"])
    if code == "M07" and index == 1 and path.suffix == ".xlsx":
        return span["clause_label"] == "СЖ-28!B16:H16" and all(
            v in quote
            for v in (
                "тп-8",
                "транспортной плите",
                "19.8 | 20.7 | °c",
                "готовность подтверждена",
            )
        )
    return norm(source["quote"]) in quote


def correct_values(code, parts):
    if code not in NUMBERS:
        return True
    unit, a, b = NUMBERS[code]
    for (_, claim), expected in zip(parts, (a, b)):
        value = claim["value"]
        if (
            not value
            or value["base_unit"] != unit
            or value["base_high"] is None
            or abs(value["base_high"] - expected) > 1e-8
        ):
            return False
    return True


def match(f, names, cases):
    parts = [(names[c["doc_id"]], c) for c in (f["claim_a"], f["claim_b"])]
    for code, alternatives in PAIRS.items():
        case = cases[code]
        if f["verdict"] != case["verdict"] and not (
            code == "R03"
            and f["verdict"] == "version"
            and f["subtype"] == "outdated_reference"
        ):
            continue
        for i, j in alternatives:
            for a, b in permutations(parts):
                if not same_evidence(
                    a, case["sources"][i], code, i
                ) or not same_evidence(b, case["sources"][j], code, j):
                    continue
                if not correct_values(code, (a, b)):
                    continue
                if code == "R03":
                    # A mention of the old edition alone is insufficient.
                    answer = " ".join(
                        (
                            f["explanation"],
                            f["decisive_condition"],
                            (f["proposal"] or {}).get("text", ""),
                        )
                    )
                    if not ("ЛВ-2" in answer and "4.3" in answer):
                        continue
                return code
    return None


def signature(f, names):
    sides = tuple(
        sorted(
            (
                names[c["doc_id"]].name,
                c["span"]["start"],
                c["span"]["end"],
                c["span"]["quote"],
                c["span"]["page"],
                c["span"]["line"],
                c["span"]["clause"],
                (c["value"] or {}).get("base_unit"),
                (c["value"] or {}).get("base_low"),
                (c["value"] or {}).get("base_high"),
            )
            for c in (f["claim_a"], f["claim_b"])
        )
    )
    winner = f["resolution"]["winner_doc_id"]
    support = tuple(
        sorted(
            (names[x["doc_id"]].name, x["start"], x["end"], x["quote"])
            for x in f["supporting_spans"]
        )
    )
    proposal = f["proposal"]
    target = names[proposal["target_doc_id"]].name if proposal else ""
    return (
        sides,
        f["verdict"],
        f["subtype"],
        f["resolution"]["requires_expert"],
        names[winner].name if winner else "",
        f["resolution"]["rule"] or "",
        support,
        target,
        proposal["target_clause"] if proposal else None,
        proposal["replace_from"] if proposal else None,
        proposal["replace_to"] if proposal else None,
    )


# Indexes are independent citations from the bundled gold, not filenames
# inferred by the parser: winner, target document and target clause.
DIRECTED_FIXES = {
    "M01": (0, 2, "1.1"),
    "M10": (0, 1, "2.2"),
    "R03": (2, 0, "2.2"),
    "R04": (4, 2, "3.2"),
    "W02": (0, 1, "2"),
    "W03": (0, 1, "3.2"),
}


def repair_checks(code, row, cases):
    if code == "R13":
        return {
            "expert_without_winner_or_edit": row["requires_expert"]
            and not row["winner"]
            and not row["proposal"],
            "authority_cited": any(
                name.startswith("03 Приказ") and clause == "4.1"
                for name, clause in row["supports"]
            ),
        }
    if code == "M07":
        return {
            "retain_measurements": "сохран" in norm(row["proposal"] or ""),
            "repeat_reading": "повтор" in norm(row["proposal"] or ""),
        }
    if code not in DIRECTED_FIXES:
        return {}
    winner, target, section = DIRECTED_FIXES[code]
    sources = cases[code]["sources"]
    checks = {
        "winner": row["winner"] == sources[winner]["file"],
        "target": row["target"] == sources[target]["file"]
        and row["target_clause"] == section,
    }
    after = norm(row["replace_to"] or "")
    proposal = norm(row["proposal"] or "")
    if code == "M01":
        checks["corrected_nominal"] = after in {"84,0 мм", "84 мм"}
    if code == "M10":
        checks["target_unit_pa"] = after == "60 па"
    if code == "R03":
        checks["active_reference_and_form"] = (
            "4.3 редакции 2 пс-14" in after and "лв-2" in proposal
        )
    if code == "R04":
        checks["deadline"] = after == "не позднее третьего рабочего дня"
        checks["active_order_supported"] = (sources[0]["file"], "5.2") in row[
            "supports"
        ]
    if code == "W02":
        checks["definition"] = (
            "без действующей привязки" in after and "пуст" in after
        )
    if code == "W03":
        checks["sealed_cassette_instruction"] = (
            "при целой пломбе" in proposal and "сверка" in proposal
        ) or ("seal" in after and "check" in after)
        checks["replacement_in_english"] = (
            "seal" in after
            and "check" in after
            and ("shall" in after or "must" in after or "required" in after)
        )
    return checks


def check_negative_controls(cases, records):
    controls = {}
    for case in cases.values():
        if case["verdict"] == "conflict":
            continue
        matches = []
        for row in records:
            pairs = row["evidence"]
            # Both sides of the very same card must carry distinct gold
            # quotations. A matching clause, file, or background source alone
            # does not count as an explicit answer.
            for left, right in permutations(case["sources"], 2):
                if left["quote"] == right["quote"]:
                    continue
                if all(
                    src["file"] == side[0]
                    and norm(src["quote"]) in norm(side[3])
                    for side, src in zip(pairs, (left, right))
                ):
                    matches.append(row["verdict"])
                    break
        controls[case["id"]] = {
            "expected": case["verdict"],
            "matched_verdicts": matches,
            "false_conflict": "conflict" in matches,
            "explicit_expected_verdict": case["verdict"] in matches,
        }
    return controls


def photo_measurements(result, names, cases):
    """Verify original/copy scope and numerical bounds against gold quotes."""
    original = "исходное обзорное изображение"
    copy = "уменьшенная копия изображения"
    lamp = "осветитель ЛС-Ф"
    minimum_width = (original, "допустимая ширина", "px", 2400, None)
    expected = {
        "P04": [
            (lamp, "норматив выдержки", "day", 90 / 86400, None),
            (lamp, "фактическая выдержка", "day", 1.5 / 1440, 1.5 / 1440),
        ],
        "P05": [
            minimum_width,
            (original, "измеренная ширина", "px", 2688, 2688),
        ],
        "P06": [
            minimum_width,
            (copy, "допустимая ширина", "px", 1200, 1200),
            (copy, "измеренная ширина", "px", 1200, 1200),
        ],
    }
    checked = {}
    for code, values in expected.items():
        for src, row in zip(cases[code]["sources"], values, strict=True):
            entity, attribute, unit, low, high = row
            matches = [
                c
                for c in result["claims"]
                if names[c["doc_id"]].name == src["file"]
                and norm(src["quote"]) in norm(c["quote"])
                and (c["entity"], c["attribute"]) == (entity, attribute)
            ]
            if len(matches) != 1:
                raise AssertionError(
                    f"{code}: missing or ambiguous {attribute}"
                )
            value = matches[0]["constraint"]
            if not (
                value["base_unit"] == unit
                and value["low_inclusive"]
                and math.isclose(value["base_low"], low, rel_tol=1e-12)
                and value["base_high"] == high
            ):
                raise AssertionError(f"{code}: incorrect {attribute} bounds")
        checked[code] = len(values)
    return checked


def evaluate_folder(paths, cases, date):
    with session() as client:
        docs = upload(client, paths)
        baseline = run(client, docs, date)
        same_docs = upload(client, paths)
        if docs != same_docs or len(
            client.get("/api/documents").json()
        ) != len(paths):
            raise AssertionError("Document IDs changed after repeat upload")
        repeated = run(client, same_docs, date)
    reversed_paths = list(reversed(paths))
    with session() as client:
        renamed_docs = upload(client, reversed_paths, rename=True)
        swapped = run(client, renamed_docs, date)
    rows = []
    identities = []
    checks = []
    for index, (result, inputs) in enumerate(
        ((baseline, paths), (repeated, paths), (swapped, reversed_paths))
    ):
        if result["line_errors"]:
            raise AssertionError(f"Incorrect source lines in {inputs[0].name}")
        names = {
            d["doc_id"]: p for d, p in zip(result["docs"], inputs, strict=True)
        }
        identities.append(
            Counter(signature(f, names) for f in result["findings"])
        )
        checks.append(result["verified_spans"])
        if index == 0:
            for f in result["findings"]:
                code = match(f, names, cases)
                winner = f["resolution"]["winner_doc_id"]
                rows.append(
                    {
                        "case": code,
                        "label_matches": (
                            cases[code]["verdict"] == f["verdict"]
                            if code
                            else None
                        ),
                        "type": f["type"],
                        "verdict": f["verdict"],
                        "subtype": f["subtype"],
                        "winner": names[winner].name if winner else None,
                        "requires_expert": f["resolution"]["requires_expert"],
                        "evidence": list(signature(f, names)[0]),
                        "proposal": (f["proposal"] or {}).get("text"),
                        "target": (
                            names[f["proposal"]["target_doc_id"]]
                            .with_suffix(".txt")
                            .name
                            if f["proposal"]
                            else None
                        ),
                        "target_clause": (f["proposal"] or {}).get(
                            "target_clause"
                        ),
                        "replace_to": (f["proposal"] or {}).get("replace_to"),
                        "supports": [
                            (
                                names[x["doc_id"]].with_suffix(".txt").name,
                                x["clause"],
                            )
                            for x in f["supporting_spans"]
                        ],
                    }
                )
    if identities[0] != identities[1] or identities[0] != identities[2]:
        raise AssertionError(
            f"Unstable findings after reupload/rename: {paths[0].parent.name}"
        )
    return {
        **brief(baseline),
        "replay_verified_spans": checks,
        "records": rows,
        **(
            {
                "measured_gold_sources": photo_measurements(
                    baseline,
                    {
                        doc["doc_id"]: path
                        for doc, path in zip(docs, paths, strict=True)
                    },
                    cases,
                )
            }
            if paths[0].parent.name == cases["P04"]["set"]
            else {}
        ),
    }


def check_blind(folder):
    with corpus(folder) as (root, gold):
        cases = {c["id"]: c for c in gold["cases"]}
        expected = {
            c["id"] for c in cases.values() if c["verdict"] == "conflict"
        }
        report = {
            "input_hashes": len(gold["documents"]),
            "gold_spans": verify_gold(root, gold),
            "packages": {},
        }
        for package in sorted(
            {Path(d["path"]).parent for d in gold["documents"]}
        ):
            files = sorted(
                p
                for p in (root / package).iterdir()
                if p.suffix.lower() in {".txt", ".docx", ".xlsx", ".pdf"}
            )
            report["packages"][package.as_posix()] = evaluate_folder(
                files, cases, gold["analysis_date"]
            )
        rows = [
            r
            for p, v in report["packages"].items()
            if p.startswith("Входные документы/")
            for r in v["records"]
        ]
        mixed = report["packages"]["Разные форматы/01 Метрология"]["records"]
        report["mixed_case_matches"] = sorted(
            r["case"] for r in mixed if r["case"]
        )
        if report["mixed_case_matches"] != ["M01", "M02", "M07", "M10"] or any(
            r["case"] is None for r in mixed
        ):
            raise AssertionError("Mixed formats changed the metrology cases")
        report["negative_controls"] = check_negative_controls(cases, rows)
        report["repair_checks"] = {
            r["case"]: repair_checks(r["case"], r, cases)
            for r in rows
            if r["case"] in expected
        }
        hits = Counter(r["case"] for r in rows if r["case"] in expected)
        strict = {
            r["case"]
            for r in rows
            if r["case"] in expected and r["label_matches"]
        }
        unclassified = [
            r for r in rows if r["case"] is None and r["verdict"] == "conflict"
        ]
        denom = sum(hits.values()) + len(unclassified)
        report["conflict_evaluation"] = {
            "expected": len(expected),
            "semantic_matches": sorted(hits),
            "missing": sorted(expected - hits.keys()),
            "literal_label_matches": sorted(strict),
            "duplicates": {k: v - 1 for k, v in hits.items() if v > 1},
            "unmatched_conflict_cards": len(unclassified),
            "recall": len(hits) / len(expected),
            "precision_against_key": len(hits) / denom if denom else None,
        }
        return report
