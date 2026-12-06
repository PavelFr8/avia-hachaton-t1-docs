"""Incompatible sibling provisions share one source and require review."""

import pytest

from sbornik.domain.analysis import analyze as compare_claims
from sbornik.domain.models import AnalysisSettings, Claim
from tests.conftest import ANALYSIS_DATE, analyze


def _check(client, text):
    response = client.post(
        "/api/documents",
        files=[("files", ("rules.txt", ("Стандарт РП-91\n" + text).encode()))],
    )
    response.raise_for_status()
    url = f"/api/analyses/{analyze(client)['run_id']}"
    return (
        client.get(url + "/findings").json(),
        client.get(url + "/export?format=json").json()["findings"],
    )


@pytest.mark.parametrize(
    ("a", "b", "kind"),
    [
        ("Ширина рамки — 16 мм.", "Ширина рамки — 22 мм.", "numeric"),
        ("Ширина рамки — 16 мм.", "Ширина рамки — 2,2 см.", "units"),
        (
            "Проверка стойки СТ-46 проводится каждые 12 месяцев.",
            "Проверка стойки СТ-46 проводится каждые 24 месяца.",
            "dates",
        ),
        (
            "При выдаче набора проверка пломбы обязательна.",
            "При выдаче набора разрешается пропустить проверку пломбы.",
            "modality",
        ),
        (
            "Термин «Карта осмотра» означает бланк до осмотра.",
            "Термин «Карта осмотра» означает бланк после осмотра.",
            "terminology",
        ),
    ],
)
def test_incompatible_sibling_rules_cite_both_points(client, a, b, kind):
    found, exported = _check(client, f"1 Требования\n1.1 {a}\n1.2 {b}")
    (row,) = found
    assert (row["verdict"], row["type"]) == ("conflict", kind)
    assert row["claim_a"]["span"]["quote"] == a
    assert row["claim_b"]["span"]["quote"] == b
    assert row["resolution"]["requires_expert"]
    assert row["resolution"]["winner_claim_id"] is None
    assert row["resolution"]["winner_doc_id"] is None
    assert row["proposal"] is None
    (entry,) = exported
    assert entry["doc_a"] == entry["doc_b"]
    assert entry["section_a"] != entry["section_b"]


@pytest.mark.parametrize(
    "text",
    [
        "1 Требования\n1.1 Ширина рамки — 16 мм.\n1.2 Ширина балки — 22 мм.",
        "1 Размеры\nНа холодной линии\n1.1 Ширина рамки — 16 мм.\n"
        "На горячей линии\n1.2 Ширина рамки — 22 мм.",
        "1 Для основного ряда\n1.1 Ширина рамки — 16 мм.\n"
        "2 Для запасного ряда\n2.1 Ширина рамки — 22 мм.",
        "1 Требования\n1.1 Ширина рамки — 16 мм.\n1.2 Ширина рамки — 1,6 см.",
        "1 Требования\n1.1 Ширина рамки — 16 мм.\n1.2 Ширина рамки — 16 мм.",
        "1 Требования\n1.1 До нагрева ширина рамки — 16 мм.\n"
        "1.2 После нагрева ширина рамки — 22 мм.",
    ],
)
def test_unrelated_or_compatible_provisions_are_omitted(client, text):
    assert _check(client, text) == ([], [])


def test_plain_numbered_provisions_share_the_document_root(client):
    rows, _ = _check(
        client, "1. Ширина рамки — 16 мм.\n2. Ширина рамки — 22 мм."
    )
    assert [(r["type"], r["verdict"]) for r in rows] == [
        ("numeric", "conflict")
    ]


def test_alternate_extractions_of_one_printed_span_are_deduplicated(
    client, container
):
    (card,), _ = _check(
        client,
        "1 Размеры\n1.1 Высота опоры — 17 мм.\n1.2 Высота опоры — 21 мм.",
    )
    a = Claim.model_validate(card["claim_a"])
    b = Claim.model_validate(card["claim_b"])
    second_representation = a.model_copy(update={"claim_id": "CLM-9999"})
    source = container.repository.get_parsed(a.doc_id)
    rows = compare_claims(
        [source.document],
        [a, second_representation, b],
        AnalysisSettings(run_id="RUN-0001", analysis_date=ANALYSIS_DATE),
        None,
        source_documents=[source],
    )
    assert [(r.claim_a.claim_id, r.claim_b.claim_id) for r in rows] == [
        (a.claim_id, b.claim_id)
    ]
