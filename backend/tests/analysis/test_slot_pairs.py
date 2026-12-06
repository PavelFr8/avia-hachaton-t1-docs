"""Pair numeric claims without a canonical subject by their wording.

The extractor often reads a value but not the object it limits. Two such
values are compared only when the text around the number says the same
thing, and never when the texts set different conditions.
"""

from datetime import date
from pathlib import Path

import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.analysis import analyze
from sbornik.domain.extraction import extract_claims, load_lexicons
from sbornik.domain.models import AnalysisSettings

LEXICONS = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")


def verdicts(client, left, right):
    files = [
        ("files", (f"doc{i}.txt", f"1.1 {text}".encode()))
        for i, text in enumerate((left, right))
    ]
    response = client.post("/api/documents", files=files)
    response.raise_for_status()
    run = client.post("/api/analyses", json={"llm_mode": "off"}).json()
    cards = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    return [card["verdict"] for card in cards]


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (
            "Уведомление пассажиров о задержке вылета более двух часов.",
            "Пассажиров уведомляют о задержке вылета более четырёх часов.",
        ),
        (
            "Повторный инструктаж экипажа проводить через каждые 90 дней.",
            "Повторный инструктаж экипажа выполнять через каждые 120 дней.",
        ),
        (
            "Буфет на борту пополняется в течение 20 минут после посадки.",
            "в течение 40 минут после посадки",
        ),
    ],
    ids=["inserted-words", "verb-paraphrase", "shortened-quote"],
)
def test_same_wording_with_other_number_is_conflict(client, left, right):
    assert verdicts(client, left, right) == ["conflict"]


@pytest.mark.parametrize(
    ("left", "right"),
    [
        (
            "Повторный инструктаж в дневное время проводить через 6 часов.",
            "Повторный инструктаж в ночное время проводить через 8 часов.",
        ),
        (
            "В летний период мойку двигателя выполнять через 50 часов.",
            "В зимний период мойку двигателя выполнять через 80 часов.",
        ),
        (
            "Для ВС RRJ-95B прогрев кабины выполнять не менее 10 минут.",
            "Для ВС RRJ-95LR прогрев кабины выполнять не менее 15 минут.",
        ),
        (
            "При влажности выше 80 % окраску сушить 6 часов.",
            "При влажности ниже 80 % окраску сушить 3 часа.",
        ),
        (
            "Для насосов первой серии промывку выполнять через 200 часов.",
            "Для насосов второй серии промывку выполнять через 400 часов.",
        ),
    ],
    ids=[
        "day-night",
        "summer-winter",
        "aircraft-variant",
        "above-below",
        "series",
    ],
)
def test_contrasting_conditions_are_not_paired(client, left, right):
    assert verdicts(client, left, right) == []


def test_named_subject_pairs_with_unnamed_restatement(client):
    # Only the left quote names the stored object and its retention term.
    left = "Журнал технического обслуживания хранится не менее 5 лет."
    right = "Журнал техобслуживания хранить не менее 3 лет."
    assert verdicts(client, left, right) == ["conflict"]


def test_unrelated_quantities_are_not_paired(client):
    left = "Протирку иллюминаторов выполнять через 30 дней."
    right = "Время ожидания трапа не более 15 минут."
    assert verdicts(client, left, right) == []


def test_same_number_needs_no_card(client):
    left = "Уведомление пассажиров о задержке вылета более двух часов."
    right = "Пассажиров уведомляют о задержке вылета более двух часов."
    assert "conflict" not in verdicts(client, left, right)


def test_short_label_names_no_object(client):
    # «Толщина ЛКП» из двух директив о разных деталях.
    left = "Толщина ЛКП 0,15-0,35 мм."
    right = "Толщина ЛКП 0,15-0,2 мм."
    assert verdicts(client, left, right) == []


@pytest.mark.parametrize(
    ("recognised", "expected"), [(False, ["conflict"]), (True, [])]
)
def test_numbers_from_recognised_pages_are_not_paired(
    tmp_path, recognised, expected
):
    # На скане «8мм» читается как «85MM»: такие числа слой не сравнивает.
    # Распознавание по-разному читает и скобки, поэтому дословного
    # совпадения формулировок нет.
    sentences = (
        "1.1 Сместите термопару в боковое положение примерно на 85 мм "
        "от центральной оси cM. рис.2 на место датчика.",
        "1.1 Сместите термопару в боковое положение примерно на 8 мм "
        "от центральной оси (см. рис.2) на место датчика.",
    )
    documents, claims = [], []
    for index, sentence in enumerate(sentences, 1):
        path = tmp_path / f"{index}.txt"
        path.write_text(sentence)
        parsed = parse_document(path, f"DOC-{index:03}")
        for block in parsed.blocks:
            block.page = 1
        if recognised:
            parsed.document.ocr_pages = [1]
        documents.append(parsed.document)
        claims.extend(extract_claims(parsed, LEXICONS, None))
    findings = analyze(
        documents,
        claims,
        AnalysisSettings(run_id="RUN-0001", analysis_date=date(2026, 12, 6)),
        None,
    )
    assert [finding.verdict for finding in findings] == expected
