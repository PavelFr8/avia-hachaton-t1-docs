"""Integration with real API models and documents independent of set_A."""

from datetime import date

import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.extraction import extract_claims

DOCUMENTS = [
    (
        "лист изменений.txt",
        "Обозначение: АТК-31\nРедакция: 2 от 10.10.2026\n"
        "Взамен: АТК-31 редакции 1 от 03.09.2026\n\n"
        "2 Привод ПР-77А для самолёта МС-21-310\n"
        "2.1 Длина должна составлять ровно 5 мм.",
    ),
    (
        "x97.TXT",
        "1 Привод ПР-77А для самолёта МС-21-310\n"
        "1.1 Требуемая длина — ровно 0,5 см.",
    ),
    (
        "интервалы.txt",
        "3 Привод ПР-77Б\n3.1 Периодичность осмотра:\n"
        "а) каждые 12 месяцев.",
    ),
    (
        "another.txt",
        "4 Привод ПР-77А\n4.1 Толщина — не более 8 мм. "
        "Длина — не менее 23 мм.",
    ),
    (
        "без номера в имени.txt",
        "Применимость: RRJ-95LR\n5 Гидроаккумулятор ГА-700\n"
        "5.1 Рабочее давление не должно превышать 3 МПа.",
    ),
]


def test_five_fresh_txt_files_through_fastapi(client, container, tmp_path):
    files = [
        ("files", (name, body.encode(), "text/plain"))
        for name, body in DOCUMENTS
    ]
    response = client.post("/api/documents", files=files)
    assert response.status_code == 201, response.text
    docs = response.json()
    assert len(docs) == 5
    results = []
    for doc, (_, body) in zip(docs, DOCUMENTS, strict=True):
        doc_id = doc["doc_id"]
        parsed = container.repository.get_parsed(doc_id)
        text = client.get(f"/api/documents/{doc_id}/text").json()
        assert text["source_text"] == parsed.source_text == body
        claims = extract_claims(parsed, container.analysis.lexicons, None)
        assert claims
        labels = {c.clause_id for c in parsed.clauses} | {"header"}
        for claim in claims:
            span = claim.span
            assert span.clause in labels
            assert span.quote == body[span.start : span.end]
        renamed = tmp_path / f"random-{doc_id}.txt"
        renamed.write_text(body, encoding="utf-8")
        copy = parse_document(renamed, doc_id)
        assert copy.document.model_dump(
            exclude={"file_name"}
        ) == parsed.document.model_dump(exclude={"file_name"})
        assert (
            extract_claims(copy, container.analysis.lexicons, None) == claims
        )
        results.append(claims)
    meta, mm = results[0]
    (cm,), (period,), (high, low), (pressure,) = results[1:]
    assert docs[0]["designation"] == "АТК-31"
    assert (docs[0]["edition"], docs[0]["version_date"]) == ("2", "2026-10-10")
    assert docs[0]["supersedes"] == ["АТК-31 редакции 1 от 03.09.2026"]
    (reference,) = meta.references
    assert (reference.designation, reference.edition, reference.date) == (
        "АТК-31",
        "1",
        date(2026, 9, 3),
    )
    assert mm.entity_key == cm.entity_key == high.entity_key == "привод пр-77а"
    assert period.entity_key == "привод пр-77б"
    assert mm.attribute_key == cm.attribute_key == "длина"
    assert mm.scope.aircraft == cm.scope.aircraft == ["МС-21-310"]
    assert mm.value.raw == "ровно 5 мм" and cm.value.raw == "ровно 0,5 см"
    assert (mm.value.low, mm.value.unit) == (5, "мм")
    assert (cm.value.low, cm.value.unit) == (0.5, "см")
    for value in (mm.value, cm.value):
        assert (value.base_low, value.base_high, value.base_unit) == (
            5,
            5,
            "mm",
        )
    assert (period.span.clause, period.attribute_key) == (
        "3.1.а",
        "периодичность осмотра",
    )
    assert (
        period.value.periodic and period.value.low == period.value.high == 12
    )
    assert high.attribute_key == "толщина" and low.attribute_key == "длина"
    assert high.span.quote == "Толщина — не более 8 мм."
    assert low.span.quote == "Длина — не менее 23 мм."
    assert (high.value.low, high.value.high) == (None, 8)
    assert (low.value.low, low.value.high) == (23, None)
    assert pressure.scope.aircraft == ["RRJ-95LR"]
    assert pressure.entity_key == "гидроаккумулятор га-700"
    assert (pressure.value.low, pressure.value.high) == (None, 3)
    response = client.post(
        "/api/analyses",
        json={"doc_ids": [doc["doc_id"] for doc in docs], "llm_mode": "off"},
    )
    assert response.status_code == 202
    run = client.get(f"/api/analyses/{response.json()['run_id']}").json()
    assert run["status"] == "done" and run["counts"]["claims"] == sum(
        map(len, results)
    )


@pytest.mark.parametrize(
    "heading", ["1 Привод ПР-77А", "1 Требования к приводу ПР-77А"]
)
def test_scoped_article_and_separate_model_code(tmp_path, container, heading):
    path = tmp_path / "technical.txt"
    path.write_text(
        heading + "\n1.1 Длина — 8 мм.\n"
        "1.2 Требования к приводу ПР-77Б: длина — 7 мм.",
        encoding="utf-8",
    )
    a, b = extract_claims(
        parse_document(path, "DOC-001"), container.analysis.lexicons, None
    )
    assert a.entity_key == "привод пр-77а"
    assert b.entity_key == "привод пр-77б"


def test_repeated_clause_numbers_use_the_nearest_preceding_heading(
    tmp_path, container
):
    path = tmp_path / "chapters.txt"
    path.write_text(
        "1 Кронштейн КК-7\n1.1 Длина — 7 мм.\n"
        "1 Кронштейн КК-8\n1.1 Длина — 8 мм.",
        encoding="utf-8",
    )
    first, second = extract_claims(
        parse_document(path, "DOC-001"), container.analysis.lexicons, None
    )
    assert [first.entity_key, second.entity_key] == [
        "кронштейн кк-7",
        "кронштейн кк-8",
    ]


def test_body_replacement_points_to_the_previous_edition(tmp_path, container):
    text = (
        "Обозначение: НМ-08\nДата редакции: 11.10.2026\n"
        "1.1 Настоящий документ введён взамен НМ-08 ред. 4 от 02.09.2026."
    )
    path = tmp_path / "versions.txt"
    path.write_text(text, encoding="utf-8")
    parsed = parse_document(path, "DOC-001")
    (claim,) = extract_claims(parsed, container.analysis.lexicons, None)
    (reference,) = claim.references
    assert (reference.designation, reference.edition, reference.date) == (
        "НМ-08",
        "4",
        date(2026, 9, 2),
    )
    assert parsed.document.supersedes == ["НМ-08 ред. 4 от 02.09.2026"]
    assert parsed.document.version_date == date(2026, 10, 11)
    assert claim.span.clause == "1.1"
    assert claim.span.quote == text[claim.span.start : claim.span.end]


def test_two_explicit_product_variants_and_english_parameter(
    tmp_path, container
):
    path = tmp_path / "parts.txt"
    path.write_text(
        "1 Привод ПР-71, исполнение А\n"
        "1.1 Длина — ровно 7 мм.\n"
        "2 Привод ПР-71, исполнение Б\n"
        "2.1 Length shall be exactly 9 mm.",
        encoding="utf-8",
    )
    first, second = extract_claims(
        parse_document(path, "DOC-001"), container.analysis.lexicons, None
    )
    assert first.attribute_key == second.attribute_key == "длина"
    assert first.entity_key == "привод пр-71, исполнение а"
    assert second.entity_key == "привод пр-71, исполнение б"


def test_body_deadline_keeps_date_and_original_clause(tmp_path, container):
    path = tmp_path / "dates.txt"
    path.write_text(
        "1 Привод ПР-71\n1.2 Срок замены: 16.08.2027.\n"
        "1.3 Срок замены: 31.02.2027.",
        encoding="utf-8",
    )
    parsed = parse_document(path, "DOC-001")
    claims = extract_claims(parsed, container.analysis.lexicons, None)
    assert len(claims) == 1
    claim = claims[0]
    assert claim.span.clause == "1.2"
    assert claim.entity_key == "привод пр-71"
    assert claim.value.kind == "date" and claim.value.date_value == date(
        2027, 8, 16
    )
    assert claim.value.raw == "16.08.2027"
    assert parsed.document.version_date is None


def test_unknown_uncoded_object_and_distinct_properties(tmp_path, container):
    path = tmp_path / "without-codes.txt"
    path.write_text(
        "4.1 Толщина втулки — не более 2 мм; "
        "длина шпинделя — не менее 8 мм.\n"
        "4.2 Длина не должна превышать 7 мм.",
        encoding="utf-8",
    )
    a, b, unspecified = extract_claims(
        parse_document(path, "DOC-001"), container.analysis.lexicons, None
    )
    assert (a.entity_key, a.attribute_key) == ("втулка", "толщина")
    assert (b.entity_key, b.attribute_key) == ("шпиндель", "длина")
    assert unspecified.entity_key is None
