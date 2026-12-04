"""Регрессии анализа на утверждениях, не зависящих от sample-файлов."""

import datetime as dt

from sbornik.domain.analysis import analyze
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
