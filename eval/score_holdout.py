"""Score frozen passenger-rule and airworthiness facts from a replay JSON.

The gold quotations locate evidence. Only exported claim fields establish
semantics. Numeric bounds are compared in common units with strictness intact.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import re

_LAYOUT = re.compile(
    r"(?<=[^\W\d_])[-‐‑]\s*\n\s*(?=[^\W\d_])|\u00ad|\s+|.", re.S
)
_DASH = str.maketrans("–—‐‑ё", "----е")


def simple(value):
    return " ".join((value or "").casefold().translate(_DASH).split())


def locate(source, quote, start):
    """Match layout-only changes and retain original source offsets."""
    chars, offsets = [], []
    for token in _LAYOUT.finditer(source):
        value = token[0]
        if value.isspace():
            chars.append(" ")
        elif value == "\u00ad" or "\n" in value:
            continue
        else:
            chars.append(value.lower().translate(_DASH))
        offsets.append(start + token.start())
    haystack = "".join(chars)
    needle = simple(quote).replace("\u00ad", "")
    return [
        (offsets[m.start()], offsets[m.end() - 1] + 1)
        for m in re.finditer(re.escape(needle), haystack)
    ]


def page_ranges(source, count, claims):
    """Use a page split only when both the PDF count and API anchors agree."""
    pages = [
        m.span() for m in re.finditer(r"[^\n].*?(?=\n{2,}|$)", source, re.S)
    ]
    if len(pages) != count:
        return None
    for claim in claims:
        span = claim["span"]
        p = span["page"]
        if not p or not 1 <= p <= count:
            return None
        a, b = pages[p - 1]
        if not a <= span["start"] < b:
            return None
    return pages


def text_values(values):
    if isinstance(values, dict):
        return " ".join(text_values(v) for v in values.values())
    if isinstance(values, list):
        return " ".join(text_values(v) for v in values)
    return simple(values) if isinstance(values, str) else ""


# These vocabulary predicates describe the frozen facts, independently of
# implementation rule names. Full quoted text is never included here.
SUBJECTS = {
    "water": r"питьев\w*\s+вод|вод\w*\s+питьев|drinking water",
    "seat": r"соседн\w*\s+(?:пассажирск\w*\s+)?мест|adjacent seat",
    "food": r"(?:питани|прием\w*\s+пищ|meal)",
    "hotel": r"гостиниц|hotel",
    "refusal": r"вынужденн\w*\s+отказ|involuntary (?:refund|refusal)",
    "communications": (
        r"услуг\w*\s+связ|звонк|сообщени|телефонн|электронн\w*\s+почт"
    ),
}
ROLES = {
    "threshold": (
        r"порог|минимальн\w*\s+(?:период|продолжительность)|"
        r"eligibility.threshold"
    ),
    "deadline": (
        r"срок\s+(?:предоставления|исполнения|размещения|выдачи)|"
        r"окно\s+исполнения|maximum.service.delay"
    ),
    "offset": r"отсчет|смещени|начал\w*\s+(?:отсчета|срока)|порог|offset",
    "recurrence": (
        r"периодич|интервал\s+повтор|повторн\w*\s+(?:выдач|предоставл)|"
        r"recurrence"
    ),
    "age": r"возраст|age.limit",
    "delay": r"задержк\w*\s+рейса|порог\s+задержки|flight.delay",
}
BOARDING = r"ожидани\w*\s+(?:начала\s+)?посадки|waiting.for.boarding"
DAY = r"дневн\w*\s+врем|днем\b|\bdaytime\b"
NIGHT = r"ночн\w*\s+врем|ночью\b|\bnight\b"
DELAY = (
    r"задержк\w*\s+рейса|ожидани\w*\s+(?:начала\s+)?(?:посадки|отправления)"
)
TICKET = r"(?:указанн\w*|врем\w*|рейс\w*).{0,55}(?:в\s+)?билет|в\s+билете"


def has(text, pattern):
    return re.search(pattern, text) is not None


def entity(c):
    return simple(c.get("entity"))


def role(c):
    return " ".join(simple(c.get(k)) for k in ("attribute", "action"))


def scope(c):
    return text_values(c.get("scope", {}))


def subject(c, key):
    return has(entity(c), SUBJECTS[key])


def as_role(c, key):
    return has(role(c), ROLES[key])


TIME = {
    "day": 86400,
    "сутки": 86400,
    "s": 1,
    "second": 1,
    "секунда": 1,
    "min": 60,
    "minute": 60,
    "мин": 60,
    "минута": 60,
    "h": 3600,
    "hour": 3600,
    "час": 3600,
}


def numeric(c, op, value, unit):
    n = c.get("normalized") or {}
    unit_found = simple(n.get("unit"))
    if unit == "hours":
        if unit_found not in TIME:
            return False
        target = value * 3600 / TIME[unit_found]
    elif unit == "age":
        if unit_found not in {"year_of_age", "age_year", "год возраста"}:
            return False
        target = value
    else:
        if unit_found not in {
            "count",
            "1",
            "piece",
            "шт",
            "item",
            "call",
            "message",
            "единица",
            "штука",
        }:
            return False
        target = value
    lo, hi = n.get("low"), n.get("high")

    def eq(x):
        return x is not None and isclose(
            x, target, rel_tol=1e-10, abs_tol=1e-12
        )

    if op in {">", ">="}:
        return eq(lo) and hi is None and n.get("low_inclusive") == (op == ">=")
    if op in {"<", "<="}:
        # Age / durations are intrinsically nonnegative.
        return (
            eq(hi)
            and (lo is None or (lo == 0 and n.get("low_inclusive")))
            and n.get("high_inclusive") == (op == "<=")
        )
    if op == "every" and not (c.get("constraint") or {}).get("periodic"):
        return False
    return (
        eq(lo)
        and eq(hi)
        and n.get("low_inclusive")
        and n.get("high_inclusive")
    )


def same_rule(a, b):
    # Shared context alone cannot join arbitrary sentences in a paragraph.
    sa, sb = a["span"], b["span"]
    return (sa["doc_id"], sa["start"], sa["end"]) == (
        sb["doc_id"],
        sb["start"],
        sb["end"],
    )


def time_scope(c):
    return text_values(c.get("scope", {}).get("environment"))


def related(a, b):
    if not same_rule(a, b) or entity(a) != entity(b):
        return False
    env_a, env_b = time_scope(a), time_scope(b)
    return not (
        (has(env_a, NIGHT) and has(env_b, DAY))
        or (has(env_a, DAY) and has(env_b, NIGHT))
    )


def supporting_claims(expect, primaries, peers):
    """Expose the actual linked source records that supply dependent values."""
    ids = set()
    for c in primaries:
        for x in peers:
            if x == c or not related(c, x):
                continue
            initial = expect.get("threshold") or expect.get(
                "initial_threshold"
            )
            if (
                initial
                and as_role(x, "threshold")
                and numeric(x, ">", initial["value"], "hours")
            ):
                ids.add(x["claim_id"])
            offset = expect.get("offset") or expect.get("after")
            if expect.get("operator") == "window_after":
                offset = {"value": expect["value"]}
            if (
                offset
                and as_role(x, "offset")
                and any(
                    numeric(x, op, offset["value"], "hours")
                    for op in ("=", ">=")
                )
            ):
                ids.add(x["claim_id"])
            if offset and has(
                role(x), r"предельн\w* время от начала|maximum.from.start"
            ):
                delay = expect.get("performance_window", {}).get(
                    "value", expect["value"]
                )
                if numeric(x, "<=", offset["value"] + delay, "hours"):
                    ids.add(x["claim_id"])
    return sorted(ids - {c["claim_id"] for c in primaries})


def check_fact(f, c, peers):
    e = f["expect"]
    op = e.get("operator")
    value = e.get("value")
    s = scope(c)
    environment = text_values((c.get("scope") or {}).get("environment")) or s
    ct = c.get("constraint") or {}
    family = next(
        (k for k, p in SUBJECTS.items() if has(simple(e.get("subject")), p)),
        None,
    )
    if e.get("reference"):
        ids = [simple(r.get("designation")) for r in c["references"]]
        target = re.escape(e["reference"])
        governs = e["action"] == "руководствоваться"
        return {
            "reference": any(
                re.search(rf"(?<![\d-]){target}(?![\d-])", i) for i in ids
            ),
            "action": has(
                role(c),
                (
                    r"руководств|применени|применя(?:ем|ть)|"
                    r"действующая отсылка"
                    if governs
                    else r"прекращ|отмен|утрат"
                ),
            ),
            "condition": has(
                s,
                (
                    r"возобновлен\w*\s+эксплуатац"
                    if governs
                    else r"(?:момент|дат|дн[яе]).{0,32}(?:издания|выпуска)"
                ),
            ),
        }
    checks = {"subject": family is not None and subject(c, family)}
    linked = [x for x in peers if related(c, x)]

    def companion(rule, operator, amount):
        return any(
            as_role(x, rule) and numeric(x, operator, amount, "hours")
            for x in linked
        )

    if family == "refusal":
        checks["flight_delay"] = as_role(c, "delay") or has(s, ROLES["delay"])
        checks["ticket_event"] = has(s + " " + role(c), TICKET)
        if op == "no_minimum_stated":
            checks["unspecified_minimum"] = not c.get("normalized") and has(
                simple(ct.get("text")) + " " + role(c),
                r"(?:порог|срок|минимум).{0,24}не\s+"
                r"(?:указан|задан|установлен)|"
                r"без\s+(?:численн\w*\s+)?порога",
            )
        else:
            checks["strict_bound"] = numeric(c, ">", value / 60, "hours")
        return checks
    if family == "seat":
        checks.update(
            age_role=as_role(c, "age"),
            age_bound=numeric(c, op, value, "age"),
            child_and_companion=has(s + " " + entity(c), r"сопровождающ")
            and has(s + " " + role(c) + entity(c), r"ребен|дет"),
        )
        return checks
    if op == "one_of":
        channel = entity(c) + " " + role(c) + " " + s
        checks["alternative"] = has(
            channel, r"альтернатив|на\s+выбор|\bили\b|либо"
        )
        # If both alternatives are explicit in one counted choice, the shared
        # number applies to both. Otherwise require two linked counts.
        options = [x for x in linked if numeric(x, "=", value, "count")]
        channels = " ".join(entity(x) + " " + role(x) for x in options)
        checks["two_each"] = (
            numeric(c, "=", value, "count")
            and has(channels, r"звон")
            and has(channels, r"сообщ|почт")
        )
        checks["waiting_threshold"] = companion(
            "threshold", ">", e["threshold"]["value"]
        )
        return checks
    if op == "every":
        day = "ноч" not in simple(e.get("condition") or e.get("applies"))
        checks.update(
            recurrence_role=as_role(c, "recurrence"),
            periodic_interval=numeric(c, op, value, "hours"),
            time_of_day=has(environment, DAY if day else NIGHT)
            and not has(environment, NIGHT if day else DAY),
            waiting=has(s, DELAY),
            after_first=has(
                s + " " + role(c) + " " + entity(c),
                r"после перв|последующ|повторн",
            ),
        )
        if "initial_threshold" in e:
            checks["initial_threshold"] = companion(
                "threshold", ">", e["initial_threshold"]["value"]
            )
        return checks
    if op == ">":
        checks.update(
            threshold_role=as_role(c, "threshold"),
            strict_bound=numeric(c, op, value, "hours"),
            waiting_for_boarding=has(s, BOARDING),
        )
        if "daytime" in e:
            start, end = e["daytime"]["start"], e["daytime"]["end"]
            checks["daytime"] = has(environment, DAY) and has(
                environment,
                re.escape(start) + r"\s*(?:-|до)\s*" + re.escape(end),
            )
        return checks
    if op in {"<=", "within_after", "window_after"}:
        delay = e.get("performance_window", {}).get("value", value)
        offset = (e.get("after") or e.get("offset") or {"value": value})[
            "value"
        ]
        checks.update(
            deadline_role=as_role(c, "deadline"),
            upper_bound=numeric(c, "<=", delay, "hours"),
            waiting_for_boarding=has(s, BOARDING),
            linked_offset=companion("offset", "=", offset)
            or companion("offset", ">=", offset),
        )
        totals = [
            x
            for x in linked
            if has(role(x), r"предельн\w* время от начала|maximum.from.start")
        ]
        if totals:
            checks["consistent_absolute_limit"] = all(
                numeric(x, "<=", offset + delay, "hours") for x in totals
            )
        if op == "window_after":
            exc = simple(c.get("scope", {}).get("exception"))
            checks["night"] = has(environment, NIGHT) and not has(
                environment, DAY
            )
            checks["boarding_exception"] = has(exc, r"посадк") and has(
                exc, r"до\s+истечения|начал\w*.{0,40}раньше"
            )
        return checks
    raise ValueError(f"Unmapped frozen fact: {f['id']}")


def fact_union(fact, c, evidence):
    """Weak evidence anchors may flag wrong alerts, never establish a fact."""
    e = fact["expect"]
    if "reference" in e:
        return any(
            e["reference"] in (r["designation"] or "") for r in c["references"]
        )
    if e["operator"] == "no_minimum_stated":
        return subject(c, "refusal") and (
            as_role(c, "delay") or has(scope(c), ROLES["delay"])
        )
    unit = {"year_of_age": "age", "сообщения или звонка": "count"}.get(
        e["unit"], "hours"
    )
    expected = e.get("performance_window", {}).get("value", e["value"])
    if e["unit"] == "min":
        expected /= 60
    span = c["span"]
    raw = (c.get("constraint") or {}).get("raw")
    local = locate(span["quote"], raw, span["start"]) if raw else []
    if not local or not all(
        any(a < right and left < b for a, b in evidence)
        for left, right in local
    ):
        return False
    return any(
        numeric(c, op, expected, unit) for op in ("=", ">", "<", ">=", "<=")
    )


# Supplement the inner point in the key with its enclosing amendment. These
# are the printed order items introducing the quoted rule, on PDF pp. 7–10.
_AMENDMENTS = {"84(1)": "22", "99": "26", "99(2)": "28"}
_POINT = r"\d+(?:\.\d+)*(?:\(\d+\))?"


def address(value):
    text = re.sub(r"\s*([()])\s*", r"\1", simple(value))
    note = bool(re.search(r"\bпримечани[ея]\b", text))
    chapter = re.search(r"\bгл(?:ава|\.)\s*(\d+)", text)
    outer = re.search(r"(?:п(?:ункт|\.)\s*)?(\d+)\s+изменений", text)
    # Chapter and enclosing amendment have their own fields, so they cannot
    # stand in for the actual printed clause.
    rest = text
    for context in (chapter, outer):
        if context:
            rest = rest.replace(context[0], "", 1)
    points = re.findall(_POINT, rest)
    return (
        chapter[1] if chapter else None,
        outer[1] if outer else None,
        note,
        points[-1] if points else None,
    )


def printed_location(fact, claim):
    required = list(address(fact["clause"]))
    if fact["doc"] == "MT":
        required[1] = _AMENDMENTS[required[3]]
    reported = address(claim["span"].get("clause_label"))
    leaf = address(claim["span"].get("clause"))[3]
    return (
        required[3] == leaf == reported[3]
        and (not required[0] or required[0] == reported[0])
        and (not required[1] or required[1] == reported[1])
        and required[2] == reported[2]
    )


def score_fact(fact, source, pages, candidates):
    page = fact["page"]
    if pages:
        a, b = pages[page - 1]
        quotes = locate(source[a:b], fact["quote"], a)
        reading = "found_on_page" if quotes else "missing_on_page"
    else:
        occurrences = locate(source, fact["quote"], 0)
        quotes = [
            (a, b)
            for a, b in occurrences
            if any(
                c["span"]["page"] == page
                and c["span"]["start"] <= a < b <= c["span"]["end"]
                for c in candidates
            )
        ]
        reading = (
            "found_on_page"
            if quotes
            else ("page_unverified" if occurrences else "missing")
        )
    on_page = [c for c in candidates if c["span"]["page"] == page]
    at_evidence = [
        c
        for c in on_page
        if any(
            c["span"]["start"] < b and a < c["span"]["end"] for a, b in quotes
        )
    ]
    checks = [(c, check_fact(fact, c, at_evidence)) for c in at_evidence]
    matches = [c for c, tests in checks if all(tests.values())]
    best, tests = max(
        checks, default=(None, {}), key=lambda x: sum(x[1].values())
    )
    weak_ids = [
        c["claim_id"] for c in at_evidence if fact_union(fact, c, quotes)
    ]
    addresses = matches or ([best] if best else [])
    accurate = (
        all(printed_location(fact, c) for c in addresses)
        if addresses
        else None
    )
    supports = supporting_claims(fact["expect"], matches, at_evidence)
    offsets = [
        c["claim_id"]
        for c in at_evidence
        if c["claim_id"] in supports and as_role(c, "offset")
    ]
    absolute = [
        c["claim_id"]
        for c in at_evidence
        if c["claim_id"] in supports
        and has(role(c), r"предельн\w* время от начала|maximum.from.start")
    ]
    return {
        "doc": fact["doc"],
        "page": page,
        "gold_clause": fact["clause"],
        "reading": reading,
        "source_offsets": quotes,
        "fact": (
            "matched"
            if matches
            else ("incomplete" if checks else "not_extracted")
        ),
        "claim_ids": [c["claim_id"] for c in matches],
        "supporting_claim_ids": supports,
        "offset_claim_ids": offsets,
        "absolute_deadline_claim_ids": absolute,
        "evidence_claim_ids": weak_ids,
        "closest_claim": best["claim_id"] if best else None,
        "verified_fields": [k for k, v in tests.items() if v],
        "exported_clause": best["span"]["clause"] if best else None,
        "exported_clause_label": (
            best["span"]["clause_label"] if best else None
        ),
        "clause_matches": accurate,
        "clause_basis": (
            "matched_fact"
            if matches
            else ("partial_evidence" if best else "no_claim")
        ),
        "missing_fields": (
            [k for k, v in tests.items() if not v]
            if best
            else ["no_claim_at_evidence"]
        ),
    }


def adjudication_issues(finding, pair, documents):
    """Apply the edition and cross-carrier criteria in the frozen key."""
    reasons = []
    resolution = finding["resolution"]
    if pair["expected"] == "version":
        note = simple(
            " ".join(
                filter(
                    None,
                    (
                        finding.get("explanation"),
                        finding.get("decisive_condition"),
                        resolution.get("reason"),
                        (finding.get("proposal") or {}).get("text"),
                    ),
                )
            )
        )
        for side in ("claim_a", "claim_b"):
            original, exported = documents[finding[side]["doc_id"]]
            expected = original["date_of_edition"]
            year, month, day = expected.split("-")
            if exported.get("version_date") != expected and not any(
                fmt in note for fmt in (expected, f"{day}.{month}.{year}")
            ):
                reasons.append(f"edition_date_missing:{original['id']}")
            if exported.get("effective_date") == expected:
                reasons.append(f"unverified_effective_date:{original['id']}")
        if resolution["rule"] == "explicit_supersede" or has(
            note,
            r"(?<!не )\b(?:отменяет|признан[ао]? утративш|"
            r"утратил[ао]? силу)\b",
        ):
            reasons.append("unverified_explicit_repeal")
    if pair["id"] == "PAX-E1" and resolution.get("winner_doc_id"):
        reasons.append("unsubstantiated_priority_between_carriers")
    return reasons


def score_pair(gold_pair, facts, cards, documents):
    left, right = (facts[k] for k in gold_pair["facts"])
    known = bool(left["claim_ids"] and right["claim_ids"])
    positive = not gold_pair["expected"].startswith("no_conflict")

    def associated(card, strict):
        a, b = card["claim_a"]["claim_id"], card["claim_b"]["claim_id"]
        lhs, rhs = set(left["claim_ids"]), set(right["claim_ids"])
        # Two explicitly linked absolute deadlines are an equivalent way to
        # compare compound windows. Comparing two offsets alone is not.
        alt_l = set(left.get("absolute_deadline_claim_ids", []))
        alt_r = set(right.get("absolute_deadline_claim_ids", []))
        if a != b and (
            (a in alt_l and b in alt_r) or (b in alt_l and a in alt_r)
        ):
            return True
        if not positive and gold_pair["id"] in {"PAX-N1", "PAX-N2", "PAX-N3"}:
            rhs.update(right.get("offset_claim_ids", []))
            rhs.update(alt_r)
            if gold_pair["id"] == "PAX-N1":
                lhs.update(left.get("offset_claim_ids", []))
                lhs.update(alt_l)
        if not strict:
            lhs = lhs or set(left["evidence_claim_ids"])
            rhs = rhs or set(right["evidence_claim_ids"])
        return a != b and ((a in lhs and b in rhs) or (b in lhs and a in rhs))

    strong = [f for f in cards if associated(f, True)]
    probable = [f for f in cards if associated(f, False)]
    expected = gold_pair["expected"]
    observed = [
        {
            "id": f["finding_id"],
            "verdict": f["verdict"],
            "claims": [f["claim_a"]["claim_id"], f["claim_b"]["claim_id"]],
        }
        for f in probable
    ]
    issues = {}
    if positive:
        suitable = [f for f in strong if f["verdict"] == expected]
        issues = {
            f["finding_id"]: notes
            for f in suitable
            if (notes := adjudication_issues(f, gold_pair, documents))
        }
        if not known:
            status = "missing_upstream"
        elif not strong:
            status = "analysis_unlinked"
        elif not suitable:
            status = "wrong_verdict"
        elif issues:
            status = "unsupported_resolution"
        elif any(f["verdict"] != expected for f in strong):
            status = "contradictory_cards"
        else:
            status = "matched"
    else:
        alerts = [
            f for f in probable if f["verdict"] in {"conflict", "version"}
        ]
        if alerts:
            status = "false_alert"
        elif not known:
            status = "no_alert_missing_upstream"
        elif strong:
            status = (
                "explicit_non_conflict"
                if all(f["verdict"] == "compatible" for f in strong)
                else "review_requested"
            )
        else:
            status = "no_alert_both_extracted"
    return {
        "facts": gold_pair["facts"],
        "expected": expected,
        "status": status,
        "cards": observed,
        "resolution_issues": issues,
        "one_side_only": [
            {
                "id": f["finding_id"],
                "verdict": f["verdict"],
                "claims": [f[k]["claim_id"] for k in ("claim_a", "claim_b")],
                "sources": [
                    [f[k]["doc_id"], f[k]["span"]["page"]]
                    for k in ("claim_a", "claim_b")
                ],
            }
            for f in cards
            if positive
            and not strong
            and f not in probable
            and any(
                f[k]["claim_id"] in left["claim_ids"] + right["claim_ids"]
                for k in ("claim_a", "claim_b")
            )
        ][:3],
    }


def score(gold, gold_digest, replay):
    if replay["summary"]["gold_sha256"] != gold_digest:
        raise ValueError("Frozen gold checksum differs from the replay")
    ids = replay["source_ids"]
    documents = {d["doc_id"]: d["sha256"] for d in replay["docs"]}
    if {ids[d["id"]]: d["sha256"] for d in gold["documents"]} != documents:
        raise ValueError("Replay document identity mismatch")
    cards = replay["findings"]
    claims = replay["full"]["claims"]
    by_id = {c["claim_id"]: dict(c) for c in claims}
    if len(claims) != len(by_id):
        raise ValueError("Duplicate claim IDs")
    for f in cards:
        for key in ("claim_a", "claim_b"):
            rich = f[key]
            c = by_id[rich["claim_id"]]
            if c["doc_id"] != rich["doc_id"] or c["span"] != rich["span"]:
                raise ValueError(
                    "Finding and export refer to different source evidence"
                )
            c["action"] = rich.get("action")
    by_doc = defaultdict(list)
    for c in by_id.values():
        span = c["span"]
        if (
            replay["texts"][c["doc_id"]][span["start"] : span["end"]]
            != span["quote"]
        ):
            raise ValueError(f"Quote mismatch: {c['claim_id']}")
        by_doc[c["doc_id"]].append(c)
    pages = {
        ids[d["id"]]: page_ranges(
            replay["texts"][ids[d["id"]]], d["pages"], by_doc[ids[d["id"]]]
        )
        for d in gold["documents"]
    }
    facts = {}
    for f in gold["facts"]:
        i = ids[f["doc"]]
        facts[f["id"]] = score_fact(f, replay["texts"][i], pages[i], by_doc[i])
    exported = {d["doc_id"]: d for d in replay["full"]["documents"]}
    metadata = {
        ids[d["id"]]: (d, exported[ids[d["id"]]]) for d in gold["documents"]
    }
    pairs = {
        p["id"]: score_pair(p, facts, cards, metadata) for p in gold["pairs"]
    }
    positives = [
        p
        for p in pairs.values()
        if not p["expected"].startswith("no_conflict")
    ]
    negatives = [
        p for p in pairs.values() if p["expected"].startswith("no_conflict")
    ]
    return {
        "backend_sha256": replay["summary"]["backend_sha256"],
        "totals": {
            "source": dict(Counter(f["reading"] for f in facts.values())),
            "facts": dict(Counter(f["fact"] for f in facts.values())),
            "printed_clauses": dict(
                Counter(
                    (
                        "no_claim"
                        if f["clause_matches"] is None
                        else ("match" if f["clause_matches"] else "mismatch")
                    )
                    for f in facts.values()
                )
            ),
            "positive_pairs": dict(Counter(p["status"] for p in positives)),
            "negative_controls": dict(Counter(p["status"] for p in negatives)),
            "total_api_cards": len(cards),
            "cards_outside_annotated_pairs": len(cards)
            - len({row["id"] for p in pairs.values() for row in p["cards"]}),
        },
        "facts": facts,
        "pairs": pairs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gold", type=Path)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path, nargs="?")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    data = args.gold.read_bytes()
    digest = sha256(data).hexdigest()
    gold = json.loads(data)
    report = {"gold_sha256": digest}
    for label, path in (("before", args.before), ("after", args.after)):
        if path:
            report[label] = score(gold, digest, json.loads(path.read_bytes()))
    if args.output:
        args.output.parent.mkdir(exist_ok=True, parents=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(
        json.dumps(
            {k: v["totals"] for k, v in report.items() if k != "gold_sha256"},
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
