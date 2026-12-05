from datetime import date
from pathlib import Path

import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.analysis import analyze
from sbornik.domain.extraction import extract_claims, load_lexicons
from sbornik.domain.models import AnalysisSettings

LEXICONS = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")


def compare(tmp_path, left, right, order=None):
    paragraphs = [
        f"Обозначение: СТ-47\nТип документа: стандарт\n4.2 {left}",
        f"Обозначение: ИН-8\nТип документа: инструкция\n3.6 {right}",
    ]
    if order:
        paragraphs.append("Обозначение: ПР-5\n2.2 " + order)
    docs = []
    claims = []
    for i, content in enumerate(paragraphs, 1):
        path = tmp_path / f"source-{i}.txt"
        path.write_text(content)
        doc = parse_document(path, f"DOC-{i:03}")
        docs.append(doc.document)
        claims.extend(extract_claims(doc, LEXICONS, None))
    result = analyze(
        docs,
        claims,
        AnalysisSettings(run_id="RUN-0001", analysis_date=date(2026, 12, 5)),
        None,
    )
    return [
        f
        for f in result
        if f.claim_a.extraction_method == "rule:storage_location"
    ]


ORIGINAL = "Единственный оригинал протокола осмотра привода подшейте "
COPY = "Для контрольного дела снимите копию подписанного протокола."


def test_explicit_copies_prove_distinct_filing_targets(tmp_path):
    [finding] = compare(
        tmp_path,
        ORIGINAL + "в контрольное дело линии.",
        ORIGINAL + "в годовую папку «Сборка». " + COPY,
        "Стандарт СТ-47 и инструкция ИН-8 имеют равную силу. "
        "В остальных случаях начальник службы даёт письменное решение.",
    )
    assert finding.verdict == "conflict"
    assert finding.type == "modality"
    assert finding.severity == "medium"
    assert finding.resolution.requires_expert
    assert finding.resolution.winner_doc_id is None
    assert finding.resolution.winner_claim_id is None
    assert finding.proposal is None
    assert COPY in finding.claim_b.span.quote
    assert finding.supporting_spans[0].clause == "2.2"
    assert "равную силу" in finding.supporting_spans[0].quote
    assert "письменное решение" in finding.supporting_spans[0].quote


def test_distinct_numbered_storage_inherits_applicable_hierarchy(tmp_path):
    [finding] = compare(
        tmp_path,
        ORIGINAL + "в шкаф № 2.",
        ORIGINAL + "в шкаф № 5.",
        "Стандарт СТ-47 и инструкция ИН-7 имеют равную силу.",
    )
    assert finding.verdict == "conflict"
    assert finding.resolution.rule == "hierarchy"
    assert finding.resolution.winner_doc_id == "DOC-001"


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (ORIGINAL + "в шкаф № 2.", ORIGINAL + "в шкаф номер 2."),
        (ORIGINAL + "в папку № 2.", ORIGINAL + "в шкаф № 7."),
        (ORIGINAL + "в папку цеха.", ORIGINAL + "в папку участка."),
        (
            ORIGINAL + "в контрольное дело линии.",
            ORIGINAL + "в паспортную папку в контрольном деле. " + COPY,
        ),
        (ORIGINAL + "в шкаф № 2.", ORIGINAL + "в шкаф № 5 или № 2."),
        (
            ORIGINAL + "в шкаф № 2.",
            "Копию протокола осмотра привода подшейте в шкаф № 5.",
        ),
        (
            ORIGINAL + "в шкаф № 2.",
            "Единственный оригинал протокола осмотра шины "
            "храните в шкафу № 5.",
        ),
        (
            "Подлинник протокола осмотра привода подшейте в шкаф № 2.",
            "Подлинник протокола осмотра привода подшейте в шкаф № 5.",
        ),
    ],
)
def test_shared_nested_uncertain_locations_and_distinct_items(
    tmp_path, left, right
):
    assert not any(
        f.verdict == "conflict" for f in compare(tmp_path, left, right)
    )
