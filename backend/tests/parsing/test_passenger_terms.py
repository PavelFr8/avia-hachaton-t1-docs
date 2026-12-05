from pathlib import Path

import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.extraction import extract_claims, load_lexicons

LEXICONS = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")
REFUSAL = (
    "Вынужденным отказом пассажира от перевозки признаётся отказ в случае:"
)


def parsed_claims(tmp_path, text):
    path = tmp_path / "passenger.txt"
    path.write_text(text)
    parsed = parse_document(path, "DOC-001")
    claims = extract_claims(parsed, LEXICONS, None)
    for c in claims:
        assert c.span.quote == parsed.source_text[c.span.start : c.span.end]
    return claims


@pytest.mark.parametrize(
    ("text", "unit", "lower", "inclusive"),
    [
        ("более чем на сорок пять минут", "мин", 45, False),
        ("не менее чем на 2 часа", "час", 2, True),
    ],
)
def test_involuntary_refusal_requires_measured_delay(
    tmp_path, text, unit, lower, inclusive
):
    claims = parsed_claims(
        tmp_path,
        "8.5 "
        + REFUSAL
        + "\n- отмены рейса;\n\n"
        + "- задержки рейса, указанного в билете, "
        + text
        + " от указанного в билете времени отправления рейса;",
    )
    [c] = [c for c in claims if "задержки рейса" in c.span.quote]
    assert c.entity == "вынужденный отказ от перевозки"
    assert c.attribute == "порог задержки рейса"
    assert c.span.clause == "8.5"
    assert c.value.low == lower and c.value.high is None
    assert c.value.low_inclusive is inclusive
    assert c.value.unit == unit
    assert c.value.raw == text
    assert c.value.base_unit == "day"


def test_delay_without_minimum_remains_unspecified(tmp_path):
    claims = parsed_claims(
        tmp_path, "4.2 " + REFUSAL + "\n— отмены или задержки рейса."
    )
    [c] = [c for c in claims if c.entity == "вынужденный отказ от перевозки"]
    assert c.value.text == "численный порог не указан"
    assert c.value.base_low is None
    assert c.value.kind == "text"


def test_alternative_channels_have_counts_and_separate_wait_condition(
    tmp_path,
):
    claims = parsed_claims(
        tmp_path,
        "6.3 При задержке авиарейса перевозчик предоставляет "
        "двадцать три телефонных звонка либо 4 сообщения по электронной почте "
        "при ожидании отправления рейса более пяти часов.",
    )
    channels = [c for c in claims if c.dimension == "count"]
    assert [
        (c.attribute, c.value.low, c.value.base_unit) for c in channels
    ] == [("телефонные звонки", 23, "1"), ("электронные сообщения", 4, "1")]
    assert all(c.scope.mode == ["альтернатива"] for c in channels)
    assert all("либо" in c.scope.raw[0] for c in channels)
    [wait] = [c for c in claims if c.dimension == "calendar_time"]
    assert wait.attribute == "порог ожидания отправления"
    assert wait.value.low == 5 and not wait.value.low_inclusive


@pytest.mark.parametrize(
    "text",
    [
        "Пассажир сообщил о задержке рейса более чем на 45 минут.",
        REFUSAL + " задержки рейса при ожидании ответа более 45 минут.",
        "Вынужденным отказом от перевозки не признаётся задержка рейса.",
        REFUSAL + " отмены рейса. Информацию о задержке рейса на 45 минут"
        " передать в офис.",
        "Для абонентов: два телефонных звонка или два сообщения "
        "по электронной почте.",
        "Пассажир сам совершил два звонка или отправил три сообщения "
        "по электронной почте.",
        "Перевозчик не предоставляет два звонка или два сообщения по "
        "электронной почте при ожидании рейса более часа.",
    ],
)
def test_unrelated_observations_do_not_create_passenger_benefits(
    tmp_path, text
):
    assert not any(
        c.extraction_method.startswith("rule:passenger_")
        for c in parsed_claims(tmp_path, text)
    )
