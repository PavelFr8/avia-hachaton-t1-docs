"""Оговорка «кроме X» выводит частный случай из общего требования."""

import pytest

HEADER = (
    "created_for_testing: true\n"
    "Обозначение: {code}\n"
    "Тип документа: {kind}\n"
    "Дата редакции: {date}\n"
    "\n"
)
GENERAL = (
    "4.2 Гидроаккумулятор ГА-12.\n"
    "4.2.1 Интервал осмотра гидроаккумулятора ГА-12 — не реже одного "
    "раза в 12 месяцев, {exception}.\n"
)
SPECIFIC = (
    "4.2 Гидроаккумулятор ГА-12. Для самолётов {aircraft}.\n"
    "4.2.1 Интервал осмотра гидроаккумулятора ГА-12 — не реже одного "
    "раза в 24 месяца.\n"
)


def _run(client, exception: str, aircraft: str) -> dict:
    general = HEADER.format(
        code="НТО-1", kind="норматив", date="10.01.2024"
    ) + GENERAL.format(exception=exception)
    specific = HEADER.format(
        code="РТО-1", kind="внутренний регламент", date="10.06.2026"
    ) + SPECIFIC.format(aircraft=aircraft)
    files = [
        ("files", ("general.txt", general.encode(), "text/plain")),
        ("files", ("specific.txt", specific.encode(), "text/plain")),
    ]
    response = client.post("/api/documents", files=files)
    assert response.status_code == 201, response.text
    response = client.post(
        "/api/analyses",
        json={"analysis_date": "2026-12-06", "llm_mode": "off"},
    )
    run_id = response.json()["run_id"]
    (finding,) = client.get(f"/api/analyses/{run_id}/findings").json()
    return finding


@pytest.mark.parametrize(
    "exception",
    ["кроме самолётов RRJ-95LR", "за исключением самолётов RRJ-95LR"],
)
def test_excluded_case_is_special_scope(client, exception):
    finding = _run(client, exception, "RRJ-95LR")

    assert finding["verdict"] == "compatible"
    assert finding["subtype"] == "special_scope"
    assert finding["resolution"]["rule"] == "special_scope"
    assert finding["proposal"] is None
    assert exception in finding["decisive_condition"]


def test_exception_for_another_aircraft_keeps_conflict(client):
    finding = _run(client, "кроме самолётов RRJ-95LR", "RRJ-95B")

    assert finding["verdict"] == "conflict"
    assert finding["resolution"]["rule"] == "hierarchy"
