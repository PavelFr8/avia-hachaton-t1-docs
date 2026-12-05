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
