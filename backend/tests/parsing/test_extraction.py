from pathlib import Path
from zipfile import ZipFile

import pytest

from sbornik.adapters.parsers.txt import read_txt
from sbornik.domain.extraction import extract_claim_payloads, load_lexicons

REPO = Path(__file__).resolve().parents[3]
SET_A = REPO / "corpus" / "synthetic" / "set_A"
ARCHIVE = Path(__file__).with_name("fixtures") / "first-run-examples.zip"


@pytest.fixture(scope="module")
def lexicons():
    return load_lexicons(REPO / "backend" / "lexicons")


def claims_for(path, doc_id, lexicons):
    parsed = read_txt(path, doc_id)
    claims = extract_claim_payloads(parsed, lexicons)
    for claim in claims:
        span = claim["span"]
        assert (
            span["quote"] == parsed["source_text"][span["start"] : span["end"]]
        )
    return {claim["span"]["clause"]: claim for claim in claims}


def test_archived_pair_inherits_scope_and_normalizes_parameter(
    tmp_path, lexicons
):
    with ZipFile(ARCHIVE) as archive:
        for name in ("september.txt", "october.txt"):
            (tmp_path / name).write_bytes(archive.read(name))

    september = claims_for(tmp_path / "september.txt", "DOC-001", lexicons)
    october = claims_for(tmp_path / "october.txt", "DOC-002", lexicons)
    older, newer = september["4.2.1"], october["7.1.1"]

    assert older["entity_key"] == newer["entity_key"]
    assert older["attribute_key"] == newer["attribute_key"]
    assert (
        older["scope"]["aircraft"] == newer["scope"]["aircraft"] == ["RRJ-95B"]
    )
    assert older["value"]["low"] is None
    assert newer["value"]["low"] is None
    assert (older["value"]["high"], newer["value"]["high"]) == (12, 24)


def test_set_a_numeric_conversion_and_applicability(lexicons):
    normative = claims_for(SET_A / "doc1_normy_to.txt", "DOC-001", lexicons)
    standard = claims_for(SET_A / "doc2_sto_red2.txt", "DOC-002", lexicons)
    regulation = claims_for(
        SET_A / "doc4_reglament_rrj95.txt", "DOC-004", lexicons
    )

    assert normative["5.1"]["entity_key"] == regulation["3.1"]["entity_key"]
    assert (
        normative["5.1"]["value"]["high"],
        regulation["3.1"]["value"]["high"],
    ) == (0.5, 0.8)
    assert normative["5.2"]["value"]["base_high"] == 25.4
    assert regulation["3.3"]["value"]["base_high"] == 25.4
    assert standard["4.4"]["scope"]["aircraft"] == ["RRJ-95B"]
    assert regulation["3.5"]["scope"]["aircraft"] == ["RRJ-95LR"]


def test_set_a_scope_threshold_is_not_a_requirement_value(lexicons):
    claims = claims_for(
        SET_A / "doc4_reglament_rrj95.txt", "DOC-004", lexicons
    )
    claim = claims["4.1"]
    assert claim["dimension"] == "flight_hours"
    assert claim["value"]["high"] == 300
    assert any("40 °C" in scope for scope in claim["scope"]["environment"])


def test_set_a_edition_evidence_has_a_header_claim(lexicons):
    claims = claims_for(SET_A / "doc2_sto_red2.txt", "DOC-002", lexicons)
    replacement = claims["header"]
    assert replacement["kind"] == "metadata"
    assert replacement["span"]["quote"] == "Взамен: СТО-ТО-02 редакция 1"
    assert replacement["references"][0]["designation"] == "СТО-ТО-02"
    assert replacement["references"][0]["edition"] == "1"


def test_inherits_applicability_from_header(tmp_path, lexicons):
    document = tmp_path / "applicability.txt"
    document.write_text(
        "Обозначение: РТО-01\nПрименимость: RRJ-95B\n\n"
        "4.2 Осмотр гидроаккумулятора ГА-12 каждые 12 месяцев.\n",
        encoding="utf-8",
    )
    claim = claims_for(document, "DOC-003", lexicons)["4.2"]
    assert claim["scope"]["aircraft"] == ["RRJ-95B"]
    assert claim["scope"]["raw"] == ["Применимость: RRJ-95B"]


def test_inflected_quantities_keep_subject_in_procedural_prose(
    tmp_path, lexicons
):
    sections = {
        "3.1": "Номинальная длина стержня ЖН-89 составляет 27,5 мм.",
        "3.2": (
            "Для стержня ЖН-89 по чертежу РВ-38 записать в графе "
            "номинальной длины 3,25 см."
        ),
        "3.3": (
            "У самописца ФЧ-53 цену деления канала расхода "
            "принимают равной 0,14 кПа."
        ),
        "3.4": (
            "В лист канала расхода самописца ФЧ-53 внести "
            "цену деления 15 Па."
        ),
        "3.5": (
            "В лист канала напора самописца ФЧ-53 внести "
            "цену деления 15 Па."
        ),
    }
    path = tmp_path / "новый маршрут.txt"
    path.write_text(
        "\n".join(f"{key}. {text}" for key, text in sections.items()),
        encoding="utf-8",
    )
    claims = claims_for(path, "DOC-042", lexicons)
    assert set(claims) == set(sections)
    for clause, value in (("3.1", 27.5), ("3.2", 32.5)):
        assert claims[clause]["value"]["base_low"] == value
        assert claims[clause]["entity_key"] == "стержень жн-89"
        assert claims[clause]["attribute_key"] == "номинальная длина"
    a, b, other = (claims[label] for label in ("3.3", "3.4", "3.5"))
    assert a["entity_key"] == b["entity_key"] == other["entity_key"]
    assert (
        a["attribute_key"]
        == b["attribute_key"]
        == "цена деления канала расхода"
    )
    assert a["attribute_key"] != other["attribute_key"]
    assert a["value"]["base_high"] == 140
    assert b["value"]["base_high"] == 15
