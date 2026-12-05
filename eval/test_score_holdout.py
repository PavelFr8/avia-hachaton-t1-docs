from copy import deepcopy

from score_holdout import (
    adjudication_issues,
    check_fact,
    locate,
    numeric,
    page_ranges,
    printed_location,
    score_pair,
)


def claim(cid, value, attr, **kwargs):
    return (
        dict(
            claim_id=cid,
            doc_id="D",
            span={"doc_id": "D", "page": 1, "start": 60, "end": 100},
            entity="питьевая вода",
            attribute=attr,
            normalized=value,
            references=[],
            scope={"phase": ["ожидание начала посадки"]},
        )
        | kwargs
    )


def interval(low, high, unit, strict=False):
    return {
        "low": low,
        "high": high,
        "low_inclusive": not strict,
        "high_inclusive": True,
        "unit": unit,
    }


def test_closed_threshold_or_flight_hour_cannot_match_open_waiting_hours():
    value = claim("a", interval(120, None, "min", True), "порог ожидания")
    assert numeric(value, ">", 2, "hours")
    value["normalized"]["low_inclusive"] = True
    assert not numeric(value, ">", 2, "hours")
    value["normalized"] = interval(2, None, "FH", True)
    assert not numeric(value, ">", 2, "hours")


def test_upper_bound_and_offset_must_be_related_to_this_obligation():
    fact = {
        "expect": {
            "subject": "питьевая вода",
            "operator": "within_after",
            "unit": "h",
            "value": 1,
            "after": {"value": 2},
        }
    }
    window = claim("a", interval(None, 60, "min"), "срок предоставления")
    offset = claim("b", interval(2, 2, "h"), "отсчёт срока предоставления")
    assert all(check_fact(fact, window, [window, offset]).values())
    offset["span"]["start"] += 1
    assert not check_fact(fact, window, [window, offset])["linked_offset"]
    copied_quote = deepcopy(window)
    copied_quote["entity"] = None
    copied_quote["attribute"] = None
    copied_quote["scope"]["raw"] = [
        "Питьевая вода: срок предоставления 1 час после 2 часов"
    ]
    assert not check_fact(fact, copied_quote, [copied_quote])["subject"]


def test_a_second_channel_in_free_text_does_not_create_its_quantity():
    fact = {
        "expect": {
            "subject": "объем бесплатных услуг связи",
            "unit": "сообщения или звонка",
            "operator": "one_of",
            "value": 2,
            "threshold": {"value": 2},
        }
    }
    scope = {"mode": ["альтернатива"], "raw": ["два звонка или два сообщения"]}
    phone = claim(
        "a",
        interval(2, 2, "1"),
        "телефонные звонки",
        entity="услуги связи",
        scope=scope,
    )
    email = dict(
        deepcopy(phone), claim_id="b", attribute="электронные сообщения"
    )
    wait = dict(
        deepcopy(phone),
        claim_id="c",
        attribute="порог ожидания отправления",
        normalized=interval(2, None, "h", True),
    )
    assert all(check_fact(fact, phone, [phone, email, wait]).values())
    email["normalized"] = interval(3, 3, "1")
    assert not check_fact(fact, phone, [phone, email, wait])["two_each"]


def test_wrong_card_on_same_page_and_silent_controls_stay_separate():
    facts = {
        "F1": {"claim_ids": ["A"], "evidence_claim_ids": ["X"]},
        "F2": {"claim_ids": ["B"], "evidence_claim_ids": ["Y"]},
    }
    pair = {"id": "P", "facts": ["F1", "F2"], "expected": "compatible"}
    wrong = {
        "finding_id": "K",
        "claim_a": claim("A", None, None),
        "claim_b": claim("Y", None, None),
        "verdict": "compatible",
        "resolution": {},
    }
    result = score_pair(pair, facts, [wrong], {})
    assert result["status"] == "analysis_unlinked" and not result["cards"]
    correct = dict(wrong, claim_b=claim("B", None, None))
    assert score_pair(pair, facts, [correct], {})["status"] == "matched"
    control = dict(pair, expected="no_conflict_distinct_roles")
    assert (
        score_pair(control, facts, [], {})["status"]
        == "no_alert_both_extracted"
    )
    facts["F2"]["claim_ids"] = []
    assert score_pair(pair, facts, [], {})["status"] == "missing_upstream"
    assert (
        score_pair(control, facts, [], {})["status"]
        == "no_alert_missing_upstream"
    )


def test_an_edition_date_cannot_be_promoted_to_effective_date_or_repeal():
    card = {
        "claim_a": {"doc_id": "A"},
        "claim_b": {"doc_id": "B"},
        "resolution": {"rule": "later_edition"},
    }
    editions = {
        "A": (
            {"id": "O", "date_of_edition": "2020-07-12"},
            {"version_date": "2020-07-12"},
        ),
        "B": (
            {"id": "N", "date_of_edition": "2022-05-04"},
            {"version_date": "2022-05-04"},
        ),
    }
    expected = {"id": "V", "expected": "version"}
    assert not adjudication_issues(card, expected, editions)
    editions["B"][1]["effective_date"] = "2022-05-04"
    card["resolution"]["rule"] = "explicit_supersede"
    assert set(adjudication_issues(card, expected, editions)) == {
        "unverified_effective_date:N",
        "unverified_explicit_repeal",
    }


def test_reading_allows_layout_but_preserves_numbers_and_pdf_pages():
    text = "Питье-\nвой водой более\nдвух часов.\n\nТаблица 12."
    assert locate(text, "питьевой водой более двух часов", 0)
    assert not locate(text, "питьевой водой более трех часов", 0)
    assert page_ranges(text, 3, []) is None
    misplaced = {"span": {"page": 2, "start": 0, "end": 10}}
    assert page_ranges(text, 2, [misplaced]) is None


def test_printed_location_requires_the_recorded_hierarchy():
    def matches(doc, gold, code, label):
        return printed_location(
            {"doc": doc, "clause": gold},
            {"span": {"clause": code, "clause_label": label}},
        )

    assert matches("S3", "11.9 (2)", "11.9(2)", "пункт 11.9(2)")
    assert not matches("K4", "гл. 2, п. 5.3", "5.3", "гл. 1, п. 5.3")
    assert matches("K4", "гл. 2, п. 5.3", "5.3", "глава 2, пункт 5.3")
    assert matches("MT", "99(2)", "99(2)", "п. 28 изменений, п. 99(2)")
    assert not matches("MT", "99(2)", "99(2)", "п. 27 изменений, п. 99(2)")
    assert not matches("MT", "99(2)", "99(2)", "п. 99(2)")
    assert not matches("MAK", "Примечание, 1", "1", "п. 1")
    assert matches("MAK", "Примечание, 1", "1", "Примечание, п. 1")
    assert not matches("MAK", "1", "1", "Примечание, п. 1")


def test_semantically_equivalent_absolute_deadlines_keep_their_own_ids():
    facts = {
        "F1": {
            "claim_ids": ["W1"],
            "evidence_claim_ids": [],
            "offset_claim_ids": ["O1"],
            "absolute_deadline_claim_ids": ["L1"],
        },
        "F2": {
            "claim_ids": ["W2"],
            "evidence_claim_ids": [],
            "offset_claim_ids": ["O2"],
            "absolute_deadline_claim_ids": ["L2"],
        },
    }
    pair = {"id": "P02", "facts": ["F1", "F2"], "expected": "compatible"}
    card = {
        "finding_id": "K",
        "claim_a": claim("L1", None, None),
        "claim_b": claim("L2", None, None),
        "verdict": "compatible",
        "resolution": {},
    }
    assert score_pair(pair, facts, [card], {})["status"] == "matched"
    other = dict(
        card, claim_a=claim("O1", None, None), claim_b=claim("O2", None, None)
    )
    assert (
        score_pair(pair, facts, [other], {})["status"] == "analysis_unlinked"
    )
