"""Score the published seven-PDF gold standard against a local API replay."""

import argparse
import json
from pathlib import Path
import re


def simplified(value):
    return " ".join(value.casefold().replace("ё", "е").split())


def words(value):
    return " ".join(re.findall(r"[^\W_]+", simplified(value)))


def cites(span, evidence, ids):
    # Gold clause labels sometimes include an annex name or paragraph note.
    clause = re.search(r"\b\d+(?:\.\d+)*(?:[а-я])?\b", evidence["clause"])
    actual = re.sub(r"(?<=\d)\.(?=[а-я])", "", (span["clause"] or "").lower())
    return (
        span["doc_id"] == ids[evidence["document"]]
        and span["page"] == evidence["page"]
        and clause is not None
        and actual == clause[0]
        and f" {words(evidence['quote'])} " in f" {words(span['quote'])} "
    )


def false_revocation(finding, evidence, ids):
    # The 2023 decision is referenced, but is not itself an uploaded PDF.
    if finding["verdict"] not in {"version", "conflict"}:
        return False
    claims = (finding["claim_a"], finding["claim_b"])
    cited = [
        c
        for c in claims
        if any(cites(c["span"], ref, ids) for ref in evidence)
    ]
    if not cited:
        return False
    identifier = re.search(r"№\s*([^\s]+)", evidence[0]["quote"])[1]
    target = words(identifier)
    resolution = finding["resolution"]
    if (
        resolution["rule"] == "explicit_supersede"
        and resolution["winner_doc_id"] == ids[evidence[0]["document"]]
        and any(
            c.get("extraction_method") == "rule:revoke_directive"
            and any(words(r["designation"]) == target for r in c["references"])
            for c in cited
        )
    ):
        return True

    # A true statement about the directive ending after fulfilment, or a
    # quotation of «не отменяет», does not assert that the 2023 act ended.
    name = re.escape(target)
    qualifier = r"(?:(?:действие|ранее|выпущенн\w*|техническ\w*|решени\w*) )*"
    active = (
        r"(?<!не )\b(?:отменяет|отменила|отменить|аннулирует|"
        r"(?:признать|считать) утратившим силу) " + qualifier + name + r"\b"
    )
    passive = (
        r"\b" + name + r"(?: от \d{1,2} \d{1,2} \d{4})? "
        r"(?:(?:признано|считается) )?(?:отменен\w*|отменяется|"
        r"утратило силу|аннулирован\w*)\b"
    )
    return any(
        re.search(active, words(text)) or re.search(passive, words(text))
        for text in (
            finding["explanation"],
            finding["decisive_condition"],
            resolution["reason"],
            (finding.get("proposal") or {}).get("text", ""),
        )
    )


def evaluate(gold, result):
    if {d["document"]: d["sha256"] for d in gold["documents"]} != {
        d["file_name"]: d["sha256"] for d in result["docs"]
    }:
        raise ValueError("The gold standard and API result use different PDFs")
    ids = {d["file_name"]: d["doc_id"] for d in result["docs"]}
    cases = {case["id"]: case for case in gold["cases"]}
    findings = result["findings"]
    scores = {}

    def evidence_ids(code):
        return [ids[part["document"]] for part in cases[code]["evidence"]]

    for code, old_number, clause, verb in (
        ("V01", "2017-322-02", "2", "отменяется"),
        ("V02", "2018-322-04", "1", "утратившей силу"),
    ):
        old, successor = evidence_ids(code)[:2]
        matches = []
        for f in findings:
            if (
                f["verdict"] != "version"
                or f["resolution"]["rule"] != "explicit_supersede"
                or f["resolution"]["winner_doc_id"] != successor
                or f["stale_edition_of"] != old
            ):
                continue
            sides = {
                f[key]["doc_id"]: f[key]["span"]
                for key in ("claim_a", "claim_b")
            }
            if set(sides) != {old, successor}:
                continue
            passage = sides[successor]
            if (
                passage["page"] == sides[old]["page"] == 1
                and passage["clause"] == clause
                and verb in simplified(passage["quote"])
                and all(old_number in s["quote"] for s in sides.values())
            ):
                matches.append(f["finding_id"])
        scores[code] = {"passed": len(matches) == 1, "findings": matches}

    for code in ("E01", "E02"):
        doc = evidence_ids(code)[0]
        matches = []
        for f in findings:
            a, b = [f[k] for k in ("claim_a", "claim_b")]
            if (
                f["verdict"] != "insufficient_data"
                or a["doc_id"] != doc
                or b["doc_id"] != doc
                or not f["resolution"]["requires_expert"]
                or f["proposal"]
            ):
                continue
            spans = [a["span"], b["span"]]
            quotes = [simplified(s["quote"]) for s in spans]
            reason = simplified(f["resolution"]["reason"])
            if code == "E01":
                ok = (
                    {(s["page"], s["clause"]) for s in spans}
                    == {(1, "1.б"), (3, "1.2")}
                    and all("более 300" in q for q in quotes)
                    and any("летного дня" in q for q in quotes)
                    and any("летной смены" in q for q in quotes)
                    and "совпадают ли" in reason
                )
            else:
                ok = (
                    {(s["page"], s["clause"]) for s in spans}
                    == {(1, "1.а"), (1, "1.б")}
                    and any("менее 300" in q for q in quotes)
                    and any("более 300" in q for q in quotes)
                    and "ровно 300" in reason
                )
            if ok:
                matches.append(f["finding_id"])
        scores[code] = {"passed": len(matches) == 1, "findings": matches}

    claims = result["claims"]
    serials = [
        c
        for c in claims
        if c["doc_id"] == evidence_ids("D01")[0]
        and c["span"]["page"] == 1
        and c["span"]["clause"] == "1"
        and "RRJ-95" in c["scope"].get("aircraft", [])
    ]
    single = {
        c["value"] for c in serials if c["attribute"] == "заводской номер"
    }
    ranges = [
        c["constraint"]
        for c in serials
        if "диапазон заводских номеров" in (c["attribute"] or "")
    ]
    dates = {
        c["attribute"]: c["constraint"]["date_value"]
        for c in serials
        if c["constraint"] and c["constraint"]["date_value"]
    }
    scores["D01"] = {
        "passed": single == {"95030", "95037"}
        and any(
            (v["low"], v["high"]) == (95116, 95220)
            and v["low_inclusive"]
            and v["high_inclusive"]
            for v in ranges
        )
        and dates.get("дата начала применения требования") == "2019-06-15"
        and dates.get("плановая дата выпуска документа") == "2019-05-23"
    }

    def normalized(c):
        value = c["normalized"] or {}
        return value.get("low"), value.get("high"), value.get("unit")

    models = [
        c
        for c in claims
        if c["doc_id"] == evidence_ids("D02")[0]
        and c["span"]["page"] == 1
        and c["span"]["clause"] == "1"
    ]
    scores["D02"] = {
        "passed": any(
            c["scope"].get("aircraft") == ["АНСАТ-СК"]
            and "ближайшей форме" in simplified(c["value"] or "")
            for c in models
        )
        and any(
            c["scope"].get("aircraft") == ["АНСАТ"]
            and normalized(c) == (None, 25, "FH")
            for c in models
        )
    }
    intervals = [
        c
        for c in claims
        if any(cites(c["span"], ref, ids) for ref in cases["N01"]["evidence"])
        and normalized(c) == (20, 30, "FH")
        and c["constraint"]["periodic"]
    ]
    # The independent key labels these as negative controls. Check the two
    # measured intervals separately from absence of a false alarm.
    for code, split in (("N01", 1), ("N02", 2)):
        evidence = cases[code]["evidence"]
        lhs, rhs = evidence[:split], evidence[split:]
        spurious = [
            f["finding_id"]
            for f in findings
            if f["verdict"] == "conflict"
            and any(
                any(cites(f[a]["span"], ref, ids) for ref in lhs)
                and any(cites(f[b]["span"], ref, ids) for ref in rhs)
                for a, b in (("claim_a", "claim_b"), ("claim_b", "claim_a"))
            )
        ]
        scores[code] = {"passed": not spurious, "false_alerts": spurious}
    cancellations = [
        f["finding_id"]
        for f in findings
        if false_revocation(f, cases["N03"]["evidence"], ids)
    ]
    scores["N03"] = {
        "passed": not cancellations,
        "false_alerts": cancellations,
    }
    scores["N01"]["interval_confirmed_on_both_pages"] = {1, 3} <= {
        c["span"]["page"] for c in intervals
    }
    if set(scores) != set(cases):
        raise ValueError(
            "Unexpected revision of the independent gold standard"
        )
    return scores


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gold", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    checks = evaluate(
        json.loads(args.gold.read_text()),
        json.loads(args.evidence.read_text()),
    )
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    return int(
        not all(item["passed"] for item in checks.values())
        or not checks["N01"]["interval_confirmed_on_both_pages"]
    )


if __name__ == "__main__":
    raise SystemExit(main())
