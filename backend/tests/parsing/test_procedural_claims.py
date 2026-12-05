from pathlib import Path

from sbornik.adapters.parsers import parse_document
from sbornik.domain.extraction import extract_claims, load_lexicons

LEXICONS = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")


def claims_for(tmp_path, text):
    path = tmp_path / "input.txt"
    path.write_text(text)
    parsed = parse_document(path, "DOC-001")
    claims = extract_claims(parsed, LEXICONS, None)
    for claim in claims:
        span = claim.span
        assert span.quote == parsed.source_text[span.start : span.end]
    return claims


def test_identification_check_matches_in_both_languages(tmp_path):
    claims = claims_for(
        tmp_path,
        "4.1 При каждой выдаче контейнера КР сверка серийного номера "
        "на корпусе обязательна и при целой пломбе.\n"
        "4.2 On release of a KP container, the serial-number check on "
        "the housing may be omitted if the seal is intact.\n"
        "4.3 On release of a KM container, the serial-number check on "
        "the housing is required.\n"
        "4.4 On release of a KP container, the first-number check on "
        "the housing is required.",
    )
    left, right, other_model, other_check = claims
    assert left.entity_key == right.entity_key
    assert "контейнер" in left.entity_key
    assert "корпус" in left.entity_key
    assert left.entity_key != other_model.entity_key
    assert left.action == right.action == "сверка серийного номера"
    assert left.action != other_check.action
    assert left.scope.phase == right.scope.phase == ["выдача"]
    assert not left.scope.mode
    assert right.scope.mode == ["целая пломба"]
    assert (left.modality.force, right.modality.polarity) == (
        "must",
        "negative",
    )


def test_stated_and_conditional_term_definitions(tmp_path):
    claims = claims_for(
        tmp_path,
        "1.1 Резервный канал — дополнительная линия без текущего назначения.\n"
        "2.3 Для учёта линия считается резервной при наличии заглушки.\n"
        "2.4 Резервная линия — дополнительный канал без действующей связи.\n"
        "3.1 Толщина кольца — 12 мм.\n"
        "3.2 Дата выпуска — 14.11.2025.",
    )
    terms = [claim.term for claim in claims if claim.kind == "definition"]
    assert terms == ["резервный канал", "резервная линия", "резервная линия"]
    assert "при наличии заглушки" in claims[1].value.text
    assert any(claim.kind == "quantity" for claim in claims)


def test_storage_of_distinct_original_and_copy_with_clause_evidence(tmp_path):
    claims = claims_for(
        tmp_path,
        "4.1 Комиссия составляет протокол осмотра привода в одном "
        "бумажном подлиннике.\n\n"
        "Подлинник протокола подшейте в папку цеха. "
        "Копию протокола осмотра привода храните в сейфе.\n"
        "4.2 Подлинник протокола осмотра шины подшивают в архивное дело.\n"
        "4.3 Подлинник протокола вчера подшили в другую папку.\n"
        "4.4 Подлинник протокола осмотра привода не хранят в сейфе.",
    )
    stored = [c for c in claims if c.attribute_key == "место хранения"]
    assert [c.entity_key for c in stored] == [
        "подлинник: протокол осмотра привода",
        "копия: протокол осмотра привода",
        "подлинник: протокол осмотра шины",
    ]
    assert [c.value.text for c in stored] == [
        "в папку цеха",
        "в сейфе",
        "в архивное дело",
    ]
    assert stored[0].scope.mode == ["единственный подлинник"]
    assert "в одном бумажном подлиннике." in stored[0].span.quote
    assert stored[0].span.clause == "4.1"
    assert stored[0].span.line == 1


def test_numeric_value_takes_precedence_over_a_standalone_definition(tmp_path):
    [claim] = claims_for(tmp_path, "2.3 Рабочее давление — максимум 3 Па.")
    assert claim.kind == "quantity"
    assert claim.value.base_unit == "Pa"


def test_conditional_permission_with_unresolved_scope(tmp_path):
    [check] = claims_for(
        tmp_path,
        "2.3 On release of a KP holder, the serial-number check "
        "may be omitted only if the supervisor has signed the card.",
    )
    assert check.scope.unresolved == ["if the supervisor has signed the card"]


def test_cross_page_storage_quote_points_at_its_first_page(tmp_path):
    path = tmp_path / "source.txt"
    path.write_text(
        "1.1 Комиссия составляет акт осмотра привода."
        "\n\nПодлинник акта подшейте в папку участка."
    )
    parsed = parse_document(path, "DOC-001")
    for page, block in enumerate(parsed.blocks, 1):
        block.page = page
    [claim] = extract_claims(parsed, LEXICONS, None)
    assert claim.span.page == 1
    assert claim.span.quote.startswith("Комиссия составляет")
