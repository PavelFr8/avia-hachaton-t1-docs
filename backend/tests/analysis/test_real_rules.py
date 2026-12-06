"""Регрессии анализа на утверждениях, не зависящих от sample-файлов."""

import datetime as dt

import pytest

from sbornik.domain.analysis import analyze, explain
from sbornik.domain.enums import (
    ClaimKind,
    Dimension,
    DocType,
    FileFormat,
    Subtype,
    Verdict,
)
from sbornik.domain.models import (
    AnalysisSettings,
    Claim,
    Constraint,
    Document,
    Span,
)


def _document(doc_id: str, file_name: str) -> Document:
    return Document(
        doc_id=doc_id,
        file_name=file_name,
        format=FileFormat.TXT,
        designation=doc_id,
        doc_type=DocType.REGULATION,
        priority_level=3,
        version_date=dt.date(2026, 1, 1),
        sha256=doc_id,
    )


def _claim(
    claim_id: str,
    doc_id: str,
    clause: str,
    value: float,
    quote: str,
) -> Claim:
    return Claim(
        claim_id=claim_id,
        doc_id=doc_id,
        span=Span(
            doc_id=doc_id,
            clause=clause,
            clause_label=f"п. {clause}",
            start=0,
            end=len(quote),
            quote=quote,
        ),
        kind=ClaimKind.QUANTITY,
        entity="кронштейн КК-7",
        entity_key="кк-7",
        attribute="зазор",
        attribute_key="clearance",
        dimension=Dimension.LENGTH,
        value=Constraint(
            kind="exact",
            low=value,
            high=value,
            unit="мм",
            base_low=value,
            base_high=value,
            base_unit="mm",
            raw=quote,
        ),
        extraction_method="rule:test",
        extraction_confidence=1.0,
    )


def test_real_claims_are_compared_without_sample_files() -> None:
    documents = [
        _document("DOC-A", "first.txt"),
        _document("DOC-B", "second.txt"),
    ]
    claims = [
        _claim("opaque-a", "DOC-A", "1.1", 5, "ровно 5 мм"),
        _claim("opaque-b", "DOC-B", "1.2", 7, "ровно 7 мм"),
    ]

    findings = analyze(
        documents,
        claims,
        AnalysisSettings(
            run_id="RUN-TEST",
            analysis_date=dt.date(2026, 12, 6),
        ),
        None,
    )

    assert len(findings) == 1
    assert findings[0].verdict == Verdict.CONFLICT
    assert findings[0].subtype == Subtype.INCOMPATIBLE
    assert findings[0].resolution.requires_expert is True


def test_unknown_priority_requires_expert_despite_a_newer_date() -> None:
    passport = _document("DOC-A", "passport.txt").model_copy(
        update={"priority_level": None, "doc_type": None}
    )
    instruction = _document("DOC-B", "procedure.txt").model_copy(
        update={"version_date": dt.date(2026, 10, 4)}
    )
    claims = [
        _claim("a", passport.doc_id, "5.3", 5, "5 мм"),
        _claim("b", instruction.doc_id, "3.2.1", 7, "7 мм"),
    ]
    for claim in claims:
        claim.scope.aircraft = ["RRJ-95B"]
        claim.scope.raw = ["для RRJ-95B"]
    (finding,) = analyze(
        [passport, instruction],
        claims,
        AnalysisSettings(
            run_id="RUN-TEST",
            analysis_date=dt.date(2026, 12, 6),
            newer_wins_same_level=True,
        ),
        None,
    )

    assert finding.verdict == Verdict.CONFLICT
    assert finding.resolution.requires_expert
    assert finding.resolution.winner_doc_id is None
    assert finding.proposal is None
    assert passport.designation in " ".join(finding.resolution.missing_data)
    assert "одного уровня" not in finding.decisive_condition
    trace = {step.code: step.detail for step in finding.rule_trace}
    assert "RRJ-95B" in trace["scope"]


@pytest.mark.parametrize(
    ("model_text", "accepted"),
    [
        (
            "The user requested only JSON according to the provided "
            "payload schema, using only payload data.",
            False,
        ),
        ("Пользователь запросил ответ в формате JSON о зазоре.", False),
        ("Сегодня в Москве ожидается хорошая погода.", False),
        ("В документах указан зазор 500 мм.", False),
        ("В документах указан зазор −5 мм.", False),
        ("Пункт требует «проверить зазор перед каждым запуском».", False),
        ("Для одного кронштейна указан разный зазор: 5 мм и 7 мм.", True),
        ("Первый пункт требует «Зазор кронштейна ровно 5 мм.»", True),
        ("Первый пункт требует «зазор кронштейна ровно 5 мм.»", True),
        ("Первый пункт требует «зазор КРОНШТЕЙНА ровно 5 мм.»", False),
        (
            "В НТО-01 п. 5.1 зазор равен 5 мм, "
            "а в РТО-95-04, пункт 3.1, зазор равен 7 мм.",
            True,
        ),
        ("В РТО-95-04 зазор равен 95 мм.", False),
        ("В пункте 5.1 зазор равен 5,1 мм.", False),
        ("В НТО-01 п. 5.10 зазор равен 5 мм.", False),
        ("В НТО-01 п. 3.1 зазор равен 5 мм.", False),
        ("В НТО-01 п. 7 зазор равен 5 мм.", False),
    ],
)
def test_explanation_must_describe_the_evidence(model_text, accepted):
    class Gateway:
        def complete_json(self, task, prompt_version, payload, schema):
            return schema(explanation=model_text, proposal_text=None)

    documents = [_document("A", "a.txt"), _document("B", "b.txt")]
    documents[0].designation = "НТО-01"
    documents[1].designation = "РТО-95-04"
    claims = [
        _claim("a", "A", "5.1", 5, "Зазор кронштейна ровно 5 мм."),
        _claim("b", "B", "3.1", 7, "Зазор кронштейна ровно 7 мм."),
    ]
    settings = AnalysisSettings(
        run_id="RUN-TEST", analysis_date=dt.date(2026, 12, 6)
    )
    (template,) = analyze(documents, claims, settings, None)
    (finding,) = explain([template], documents, Gateway())

    if accepted:
        assert finding.explanation_source == "llm"
        assert finding.explanation == model_text.replace("«зазор", "«Зазор")
        assert finding.verdict == template.verdict
    else:
        assert finding == template


def test_wear_limit_conflict_is_high_severity() -> None:
    documents = [
        _document("DOC-A", "first.txt"),
        _document("DOC-B", "second.txt"),
    ]
    wear = {"attribute": "износ", "attribute_key": "износ"}
    claims = [
        _claim("CLM-1", "DOC-A", "1.1", 3, "Износ — 3 мм.").model_copy(
            update=wear
        ),
        _claim("CLM-2", "DOC-B", "2.1", 4, "Износ — 4 мм.").model_copy(
            update=wear
        ),
    ]
    settings = AnalysisSettings(
        run_id="RUN-TEST", analysis_date=dt.date(2026, 12, 6)
    )
    findings = analyze(documents, claims, settings, None)
    assert [finding.verdict for finding in findings] == [Verdict.CONFLICT]
    assert findings[0].severity == "high"


@pytest.mark.parametrize("swapped", [False, True])
def test_hierarchy_explains_priority_and_preserves_edit_direction(swapped):
    class ReversedEdit:
        def complete_json(self, task, prompt_version, payload, schema):
            return schema(
                explanation="В документах указан разный зазор кронштейна.",
                proposal_text="Заменить зазор «5 мм» на «7 мм».",
            )

    top = _document("S", "standard.txt").model_copy(
        update={"priority_level": 2}
    )
    lower = _document("I", "instruction.txt")
    docs = [top, lower]
    claims = [
        _claim("s", "S", "3.1", 5, "5 мм"),
        _claim("i", "I", "7.4", 7, "7 мм"),
    ]
    for claim in claims:
        claim.span.quote = f"Зазор кронштейна — {claim.value.raw}."
        claim.span.end = len(claim.span.quote)
    if swapped:
        docs.reverse()
        claims.reverse()

    settings = AnalysisSettings(
        run_id="RUN-TEST", analysis_date=dt.date(2026, 12, 6)
    )
    (finding,) = analyze(docs, claims, settings, None)
    (explained,) = explain([finding], docs, ReversedEdit())
    assert explained.resolution.winner_doc_id == top.doc_id
    proposal = explained.proposal
    assert proposal.target_doc_id == lower.doc_id
    assert proposal.target_clause == "7.4"
    assert (proposal.replace_from, proposal.replace_to) == ("7 мм", "5 мм")
    assert "заменить «7 мм» на «5 мм»" in proposal.text
    assert "уровень 2" in explained.resolution.reason
    assert "уровень 3" in explained.resolution.reason


@pytest.mark.parametrize(
    ("third_level", "isolated", "expected_auto"),
    [(1, False, False), (2, False, False), (1, True, True)],
)
@pytest.mark.parametrize("as_lower_bound", [False, True])
def test_review_competing_sources_in_the_same_scope(
    third_level, isolated, expected_auto, as_lower_bound
):
    a, b, c = [_document(name, name + ".txt") for name in "ABC"]
    a.priority_level = 2
    c.priority_level = third_level
    claims = [
        _claim("a", "A", "1.1", 10, "10 мм"),
        _claim("b", "B", "2.2", 12, "12 мм"),
        _claim("c", "C", "3.3", 15, "15 мм"),
    ]
    for claim in claims:
        claim.scope.mode = ["зима"]
        if as_lower_bound:
            claim.value.kind = "range"
            claim.value.high = claim.value.base_high = None
    if isolated:
        claims[2].scope.mode = ["лето"]

    findings = analyze(
        [a, b, c],
        claims,
        AnalysisSettings(run_id="RUN-1", analysis_date=dt.date(2026, 12, 6)),
        None,
    )
    by_docs = {(f.claim_a.doc_id, f.claim_b.doc_id): f for f in findings}
    pair = by_docs["A", "B"]
    if expected_auto:
        assert pair.proposal.replace_to == "10 мм"
        assert pair.resolution.winner_doc_id == "A"
    else:
        assert pair.resolution.requires_expert
        assert pair.resolution.winner_doc_id is None
        assert pair.proposal is None
        assert claims[2].span in pair.supporting_spans
        assert "3.3" in pair.resolution.reason
        if third_level == 1:
            for key in [("A", "C"), ("B", "C")]:
                assert by_docs[key].resolution.winner_doc_id == "C"
                assert by_docs[key].proposal.replace_to == "15 мм"


@pytest.mark.parametrize("top_first", [False, True])
def test_senior_source_confirms_one_side_of_equal_rank(top_first):
    a, b, top = [_document(name, name + ".txt") for name in "ABT"]
    top.priority_level = 1
    claims = [
        _claim("a", "A", "1.1", 10, "10 мм"),
        _claim("b", "B", "2.2", 12, "12 мм"),
        _claim("t", "T", "3.3", 12, "12 миллиметров"),
    ]
    docs = [a, b, top]
    if top_first:
        docs.reverse()
        claims.reverse()
    results = analyze(
        docs,
        claims,
        AnalysisSettings(run_id="RUN-1", analysis_date=dt.date(2026, 12, 6)),
        None,
    )
    (pair,) = [
        f
        for f in results
        if {f.claim_a.doc_id, f.claim_b.doc_id} == {"A", "B"}
    ]
    assert pair.resolution.winner_doc_id == "B"
    assert pair.resolution.requires_expert is False
    assert pair.resolution.rule == "hierarchy"
    assert "T.txt" in pair.resolution.reason
    assert pair.supporting_spans[0].doc_id == "T"
    assert pair.proposal.target_doc_id == "A"
    assert (pair.proposal.replace_from, pair.proposal.replace_to) == (
        "10 мм",
        "12 миллиметров",
    )
    (direct,) = [
        f
        for f in results
        if {f.claim_a.doc_id, f.claim_b.doc_id} == {"A", "T"}
    ]
    assert pair.proposal.replace_to == direct.proposal.replace_to


@pytest.mark.parametrize("with_local_qualifier", [False, True])
def test_nominal_bound_edit_preserves_the_comparison(with_local_qualifier):
    a, b = [_document(name, name + ".txt") for name in "AB"]
    a.priority_level = 1
    lower = _claim("a", "A", "1.1", 10, "10 мм")
    upper = _claim("b", "B", "2.2", 7, "7 мм")
    lower.value.kind = upper.value.kind = "range"
    lower.value.high = lower.value.base_high = None
    upper.value.low = upper.value.base_low = None
    lower.extraction_method = "rule:qty_min_allowed"
    upper.extraction_method = "rule:qty_max_allowed"
    lower.span.quote = "Минимальная глубина канавки — 10 мм."
    upper.span.quote = "Максимальная глубина канавки — 7 мм."
    if with_local_qualifier:
        upper.span.quote += " Значение приводят для первого осмотра."
    lower.span.end, upper.span.end = len(lower.span.quote), len(
        upper.span.quote
    )
    [finding] = analyze(
        [a, b],
        [lower, upper],
        AnalysisSettings(run_id="RUN-1", analysis_date=dt.date(2026, 12, 6)),
        None,
    )
    assert finding.resolution.winner_doc_id == "A"
    assert finding.proposal.target_doc_id == "B"
    assert lower.span.quote in finding.proposal.text
    if with_local_qualifier:
        assert finding.proposal.replace_to is None
    else:
        assert finding.proposal.replace_from == upper.span.quote
        assert finding.proposal.replace_to == lower.span.quote


@pytest.mark.parametrize("top_values", [(14, 14), (14, 16)])
def test_independent_senior_sources_must_agree_before_propagating(top_values):
    a, b, t, u = [_document(name, name + ".txt") for name in "ABTU"]
    b.version_date = dt.date(2026, 11, 5)
    t.priority_level = u.priority_level = 1
    docs = [a, b, t, u]
    quantities = [14, 11, *top_values]
    claims = [
        _claim(doc.doc_id.lower(), doc.doc_id, "2", number, f"{number} мм")
        for doc, number in zip(docs, quantities)
    ]
    results = analyze(
        docs,
        claims,
        AnalysisSettings(run_id="RUN-1", analysis_date=dt.date(2026, 12, 6)),
        None,
    )
    (pair,) = [
        f
        for f in results
        if {f.claim_a.doc_id, f.claim_b.doc_id} == {"A", "B"}
    ]
    if top_values[0] == top_values[1]:
        assert pair.proposal.replace_to == "14 мм"
        assert pair.resolution.winner_doc_id == "A"
    else:
        assert pair.proposal is None
        assert pair.resolution.requires_expert
        assert {s.doc_id for s in pair.supporting_spans} == {"T", "U"}
