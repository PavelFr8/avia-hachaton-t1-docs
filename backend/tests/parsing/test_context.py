from pathlib import Path

import pytest

from sbornik.domain.extraction.context import (
    load_context_lexicon,
    recognize_context,
)


@pytest.fixture(scope="module")
def lexicon():
    backend = Path(__file__).resolve().parents[2]
    return load_context_lexicon(backend / "lexicons" / "context.yaml")


@pytest.mark.parametrize(
    ("text", "entity", "attribute"),
    [
        (
            "Зазор в шарнирном соединении кронштейна КК-7 — не более 0,5 мм.",
            "кронштейн КК-7",
            "зазор в шарнирном соединении",
        ),
        (
            "Внутренний диаметр уплотнительного кольца УК-25 — 1 дюйм.",
            "уплотнительное кольцо УК-25",
            "внутренний диаметр",
        ),
        (
            "Precharge pressure for accumulator ГА-12 is 3.2 MPa.",
            "гидроаккумулятор ГА-12",
            "давление зарядки",
        ),
        (
            "Рабочее давление гидроаккумулятора ГА-12 — 3 МПа.",
            "гидроаккумулятор ГА-12",
            "рабочее давление",
        ),
    ],
)
def test_recognizes_subject_without_matching_comparison_value(
    lexicon, text, entity, attribute
):
    match = recognize_context(text, lexicon=lexicon)
    assert match.entity == entity
    assert match.entity_key == entity.casefold()
    assert match.attribute == attribute
    assert match.attribute_key == attribute.casefold()


@pytest.mark.parametrize(
    "parameter", ("Интервал осмотра", "Периодичность осмотра")
)
def test_inherits_only_parent_context(lexicon, parameter):
    parents = (
        "Гидроаккумулятор ГА-12. Требования для самолётов RRJ-95B.",
        "Техническое обслуживание",
    )
    match = recognize_context(
        f"{parameter} — не реже раза в 24 месяца.",
        parents,
        lexicon=lexicon,
    )

    assert match.entity == "гидроаккумулятор ГА-12"
    assert match.attribute == "периодичность осмотра"
    assert match.action == "осмотр"
    assert match.scope["aircraft"] == ["RRJ-95B"]
    assert match.scope["raw"] == ["для самолётов RRJ-95B"]
    assert match.excluded_spans == ()


def test_excludes_environment_quantity_from_requirement(lexicon):
    condition = (
        "При эксплуатации при температуре наружного воздуха ниже −40 °C"
    )
    text = f"{condition} смазка шарниров створки каждые 300 лётных часов."
    match = recognize_context(text, lexicon=lexicon)

    assert match.entity == "шарниры створки"
    assert match.attribute == "периодичность смазки"
    assert match.scope["raw"] == [condition]
    assert [text[start:end] for start, end in match.excluded_spans] == [
        condition
    ]


def test_preserves_explicit_delegation(lexicon):
    condition = (
        "если иное не установлено регламентом "
        "технического обслуживания типа ВС"
    )
    text = f"Смазка шарниров створки каждые 600 лётных часов, {condition}."
    match = recognize_context(text, lexicon=lexicon)

    assert match.scope["delegation"] == {
        "raw": condition,
        "to_doc_types": ["regulation"],
    }
    assert match.scope["raw"] == [condition]


def test_keeps_action_distinct_from_condition(lexicon):
    condition = "После замены гидроаккумулятора ГА-12"
    text = f"{condition} проверка герметичности соединений обязательна."
    match = recognize_context(text, lexicon=lexicon)

    assert match.entity == "гидроаккумулятор ГА-12"
    assert match.action == "проверка герметичности соединений"
    assert match.scope["phase"] == ["после замены гидроаккумулятора ГА-12"]


def test_disjoint_parent_condition_is_unresolved(lexicon):
    match = recognize_context(
        "Для RRJ-95B интервал осмотра — каждые 12 месяцев.",
        ("Для RRJ-95LR. Гидроаккумулятор ГА-12.",),
        lexicon=lexicon,
    )

    assert match.scope["aircraft"] == ["RRJ-95B"]
    assert match.scope["unresolved"] == ["Для RRJ-95LR"]


def test_deadline_for_a_document_event_retains_subject_and_trigger(lexicon):
    deadline = recognize_context(
        "Архив выдаёт подтверждение получения накладной не позднее "
        "второго рабочего дня после регистрации.",
        lexicon=lexicon,
    )
    instruction = recognize_context(
        "Подтверждение получения новой накладной выдайте на пятый рабочий "
        "день после регистрации.",
        lexicon=lexicon,
    )
    other = recognize_context(
        "Подтверждение получения накладной выдать на второй рабочий день "
        "после оплаты.",
        lexicon=lexicon,
    )
    assert deadline.entity == instruction.entity == "накладная"
    assert (
        deadline.attribute
        == instruction.attribute
        == "срок подтверждения получения"
    )
    assert (
        deadline.scope["phase"]
        == instruction.scope["phase"]
        == ["после регистрации"]
    )
    assert other.scope["phase"] == ["после оплаты"]
    assert instruction.scope["mode"] == ["новый"]


def test_flight_time_condition_is_not_a_maintenance_deadline(lexicon):
    text = (
        "Для вертолетов с налетом менее 300 часов – через каждые "
        "25±5 летных часов."
    )
    match = recognize_context(text, lexicon=lexicon)
    assert [text[i:j] for i, j in match.excluded_spans] == [
        "с налетом менее 300 часов"
    ]
    assert match.scope["unresolved"] == ["с налетом менее 300 часов"]
