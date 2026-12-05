import pytest


@pytest.mark.parametrize(
    ("header_a", "text_a", "header_b", "text_b", "winner"),
    [
        (
            "Регламент РЛ-30",
            "Осмотр защёлки ЗЩ-51 обязателен.",
            "Регламент РЛ-31",
            "Осмотр защёлки ЗЩ-51 допускается не выполнять.",
            False,
        ),
        (
            "Норматив НЛ-47",
            "Толщина пластины ПЛ-18 должна составлять 6 мм.",
            "Инструкция ИЛ-12",
            "Толщина пластины ПЛ-18 должна составлять 9 мм.",
            True,
        ),
    ],
    ids=["required-action", "title-priority"],
)
def test_plain_title_and_required_action(
    client, header_a, text_a, header_b, text_b, winner
):
    files = [
        (
            "files",
            (name, f"created_for_testing: true\n{title}\n1.1 {text}".encode()),
        )
        for name, title, text in [
            ("a.txt", header_a, text_a),
            ("b.txt", header_b, text_b),
        ]
    ]
    documents = client.post("/api/documents", files=files).json()
    run = client.post("/api/analyses", json={"llm_mode": "off"}).json()
    (finding,) = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    assert finding["verdict"] == "conflict"
    expected = documents[0]["doc_id"] if winner else None
    assert finding["resolution"]["winner_doc_id"] == expected
    assert finding["resolution"]["requires_expert"] != winner


@pytest.mark.parametrize(
    ("text", "entity", "attribute", "dimension"),
    [
        (
            "У реле «Заря-17» длительность импульса ровно 25 секунд.",
            "реле заря-17",
            "длительность импульса",
            "calendar_time",
        ),
        (
            "В дневном режиме на пульте «Лира-27» активны 4 канала.",
            "пульт лира-27",
            "число каналов",
            "count",
        ),
    ],
)
def test_quoted_device_and_measured_property(
    client, container, text, entity, attribute, dimension
):
    from sbornik.domain.extraction import extract_claims

    response = client.post(
        "/api/documents", files=[("files", ("a.txt", f"1.2 {text}".encode()))]
    )
    doc = container.repository.get_parsed(response.json()[0]["doc_id"])
    (claim,) = extract_claims(doc, container.analysis.lexicons, None)
    assert claim.entity_key == entity
    assert claim.attribute_key == attribute
    assert claim.dimension == dimension
    if dimension == "count":
        assert claim.scope.mode


@pytest.mark.parametrize(
    ("a", "b", "verdict"),
    [
        (
            "Срок хранения ведомости составляет 8 месяцев.",
            "Срок хранения ведомости составляет 9 месяцев.",
            "conflict",
        ),
        (
            "Продолжительность проверки составляет 2 часа.",
            "Продолжительность проверки составляет 120 минут.",
            "compatible",
        ),
        (
            "Во время дневной смены число операторов должно составлять 3.",
            "Во время ночной смены число операторов должно составлять 1.",
            "compatible",
        ),
        (
            "Запрещается открывать шкаф без ключа.",
            "Разрешается открывать шкаф без ключа.",
            "conflict",
        ),
        (
            "Срок хранения ведомости составляет 8 рабочих дней.",
            "Срок хранения ведомости составляет 8 дней.",
            "insufficient_data",
        ),
    ],
    ids=["retention", "duration", "shifts", "permission", "business-days"],
)
def test_requirements_without_part_number(client, a, b, verdict):
    files = [
        ("files", (name, f"1.1 {text}".encode()))
        for name, text in [("a.txt", a), ("b.txt", b)]
    ]
    assert client.post("/api/documents", files=files).status_code == 201
    run = client.post("/api/analyses", json={"llm_mode": "off"}).json()
    (finding,) = client.get(f"/api/analyses/{run['run_id']}/findings").json()
    assert finding["verdict"] == verdict


@pytest.mark.parametrize(
    ("a", "b", "verdict"),
    [
        (
            "При осмотре корпуса АЛФ расстояние до упора составляет 30 мм.",
            "На корпусе АЛФ упор расположен на расстоянии 3 см.",
            "compatible",
        ),
        (
            "На стенде РЛЛ в дневном режиме лампа должна быть включена.",
            "На стенде РЛЛ в ночном режиме лампа должна быть выключена.",
            "compatible",
        ),
    ],
)
def test_equipment_abbreviation(client, a, b, verdict):
    test_requirements_without_part_number(client, a, b, verdict)


@pytest.mark.parametrize(
    ("a", "b", "verdict"),
    [
        (
            "Интервал записи прибора ПР-82 составляет 1 мин.",
            "Интервал записи прибора ПР-82 составляет 60 с.",
            "compatible",
        ),
        (
            "При хранении температура прибора ПР-82 должна составлять 5 °C.",
            "При калибровке температура прибора ПР-82 должна составлять 9 °C.",
            "compatible",
        ),
        (
            "При осмотре оператору запрещается отключать прибор ПР-82.",
            "При осмотре оператору разрешается отключать прибор ПР-82.",
            "conflict",
        ),
    ],
    ids=["seconds", "different-phases", "device-action"],
)
def test_device_requirements(client, a, b, verdict):
    test_requirements_without_part_number(client, a, b, verdict)


@pytest.mark.parametrize(
    ("a", "b", "verdict"),
    [
        (
            "Для папки протоколов установлен срок хранения ровно 10 суток.",
            "Папка протоколов хранится ровно 20 суток.",
            "conflict",
        ),
        (
            "Предельная масса пакета с пломбами составляет 2 кг.",
            "Масса пакета с пломбами не должна превышать 2000 г.",
            "compatible",
        ),
        (
            "Технику разрешается выдавать опись мастеру для проверки.",
            "Технику запрещается выдавать опись мастеру для проверки.",
            "conflict",
        ),
    ],
    ids=["word-order", "bound", "actor"],
)
def test_complete_subject_phrase(client, a, b, verdict):
    test_requirements_without_part_number(client, a, b, verdict)


@pytest.mark.parametrize(
    ("a", "b", "verdict"),
    [
        (
            "Число снимков при проверке прибора ПР-82 составляет ровно 2.",
            "При проверке прибора ПР-82 делают ровно 5 снимков.",
            "conflict",
        ),
        (
            "Прибор ПР-82 хранят ровно 2 суток.",
            "Срок хранения прибора ПР-82 составляет ровно 48 часов.",
            "compatible",
        ),
        (
            "В ручном режиме проверка прибора ПР-82 включает ровно 2 осмотра.",
            "В автоматическом режиме проверка прибора ПР-82 "
            "включает ровно 4 осмотра.",
            "compatible",
        ),
    ],
    ids=["count-forms", "retention-forms", "operating-modes"],
)
def test_counted_operations(client, a, b, verdict):
    test_requirements_without_part_number(client, a, b, verdict)
