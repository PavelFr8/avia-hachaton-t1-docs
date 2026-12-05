import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.extraction import extract_claims


def _claims(tmp_path, container, text):
    path = tmp_path / "services.txt"
    path.write_text(text)
    parsed = parse_document(path, "DOC-001")
    claims = extract_claims(parsed, container.analysis.lexicons, None)
    for claim in claims:
        span = claim.span
        assert span.quote == text[span.start : span.end]
    return [
        c for c in claims if c.extraction_method == "rule:passenger_service"
    ]


def test_window_has_an_offset_and_derived_limit(tmp_path, container):
    text = (
        "Обеспечение питьевой водой не позднее, чем в течение 30 минут "
        "по истечении трех часов ожидания начала посадки пассажиров."
    )
    fields = {c.attribute: c for c in _claims(tmp_path, container, text)}
    window = fields["срок предоставления после порога"]
    assert window.entity == "питьевая вода"
    assert window.value.low is None
    assert window.value.high == 30
    assert window.value.high_inclusive
    assert fields["отсчёт срока предоставления"].value.low == 3
    assert fields["предельное время от начала ожидания"].value.base_high == (
        pytest.approx(210 / 1440)
    )


def test_initial_and_subsequent_meals_do_not_share_period(tmp_path, container):
    text = (
        "Обеспечение горячим питанием при ожидании отправления рейса более "
        "пяти часов и далее каждые три часа — в дневное время и через "
        "семь часов в ночное время."
    )
    claims = _claims(tmp_path, container, text)
    limit = next(c for c in claims if c.attribute == "порог ожидания")
    assert limit.value.low == 5 and not limit.value.low_inclusive
    periods = [c for c in claims if c.value.periodic]
    assert [(c.scope.environment, c.value.low) for c in periods] == [
        (["дневное время"], 3),
        (["ночное время"], 7),
    ]


def test_age_is_attained_years_only(tmp_path, container):
    text = (
        "Перевозчик обязан предоставить ребенку в возрасте до четырнадцати "
        "лет и сопровождающему его пассажиру соседние пассажирские места."
    )
    (age,) = _claims(tmp_path, container, text)
    assert age.value.base_unit == "year_of_age"
    assert age.value.high == age.value.base_high == 14
    assert age.value.high_inclusive is False
    assert "с сопровождающим пассажиром" in age.scope.mode


def test_clocks_are_scopes_and_hotel_windows_keep_exception(
    tmp_path, container
):
    text = (
        "Размещение в гостинице при ожидании начала посадки более семи "
        "часов — с 5 часов 20 минут до 20 часов 45 минут "
        "(далее — дневное время) и более пяти часов — с 20:46 до 05:19 "
        "(далее — ночное время);\n"
        "Размещение в гостинице не позднее одного часа по истечении трех "
        "часов ожидания начала посадки в ночное время, за исключением "
        "случая начала посадки до истечения срока размещения."
    )
    claims = _claims(tmp_path, container, text)
    limits = [c for c in claims if c.attribute == "порог ожидания"]
    assert [(c.scope.environment, c.value.low) for c in limits] == [
        (["дневное время", "05:20–20:45"], 7),
        (["ночное время", "20:46–05:19"], 5),
    ]
    offset = next(
        c for c in claims if c.attribute == "отсчёт срока предоставления"
    )
    assert offset.value.low == 3 and offset.scope.environment == [
        "ночное время"
    ]
    assert "до истечения срока размещения" in offset.scope.exception


@pytest.mark.parametrize(
    "text",
    [
        "Питьевая вода хранится более трех часов после вскрытия.",
        "Питьевая вода не предоставляется при ожидании "
        "начала посадки более пяти часов.",
        "При длительности полета более пяти часов "
        "предоставляется горячее питание.",
        "Соседние пассажирские места эксплуатируются до четырнадцати лет.",
        "Выдать питьевую воду в течение часа после "
        "осмотра автобуса каждые два часа.",
        "После обеда питание осматривают каждые семь часов в дневное время.",
    ],
)
def test_unrelated_conditions_are_not_passenger_entitlements(
    tmp_path, container, text
):
    assert not _claims(tmp_path, container, text)


def test_unrelated_quantity_in_same_clause_remains(tmp_path, container):
    text = (
        "Обеспечение питьевой водой при ожидании начала посадки более пяти "
        "часов и подача воды при температуре не выше 20 °C."
    )
    path = tmp_path / "combined.txt"
    path.write_text(text)
    parsed = parse_document(path, "DOC-001")
    claims = extract_claims(parsed, container.analysis.lexicons, None)
    temperature = [c for c in claims if c.value and c.value.unit == "°C"]
    assert len(temperature) == 1
    assert temperature[0].value.high == 20
    waiting = [c for c in claims if c.value and c.value.unit == "час"]
    assert len(waiting) == 1 and waiting[0].attribute == "порог ожидания"


@pytest.mark.parametrize(
    "text",
    [
        "Обеспечение питьевой водой при ожидании "
        "начала посадки, если срок хранения более трех часов.",
        "Авиакомпания не обязана предоставлять питьевую "
        "воду при ожидании рейса более четырёх часов.",
        "Обеспечение питьевой водой и размещение в гостинице при ожидании "
        "начала посадки более пяти часов.",
        "Стоимость размещения в гостинице при ожидании "
        "начала посадки более восьми часов указана на сайте.",
    ],
)
def test_unrelated_time_and_nonbinding_mentions(tmp_path, container, text):
    assert not _claims(tmp_path, container, text)


@pytest.mark.parametrize(
    "offer",
    [
        "предоставляется гостиница с завтраком и горячим питанием",
        "предоставляется гостиница с обеспечением питания",
        "предоставляется номер в гостинице с горячим питанием",
        "будет предоставлен гостиничный номер с питанием",
        "гостиница с питанием предоставляется бесплатно",
        "предоставляется размещение в гостинице с питанием",
    ],
)
def test_meal_included_with_lodging_is_not_an_independent_offer(
    tmp_path, container, offer
):
    source = (
        "При задержке рейса более трех часов ночью или более пяти часов "
        f"днем пассажирам {offer}."
    )
    claims = _claims(tmp_path, container, source)
    assert [(c.entity, c.value.low) for c in claims] == [
        ("размещение в гостинице", 3),
        ("размещение в гостинице", 5),
    ]


@pytest.mark.parametrize(
    "offer",
    [
        "предоставляются гостиница и горячее питание",
        "предоставляются горячее питание и гостиница",
        "предоставляются гостиница с питанием и питьевая вода",
        "предоставляются питание и номер в гостинице",
        "предоставляется экскурсия с горячим питанием",
    ],
)
def test_multiple_coordinated_services_do_not_become_one(
    tmp_path, container, offer
):
    source = f"При ожидании рейса более семи часов пассажирам {offer}."
    assert not _claims(tmp_path, container, source)


@pytest.mark.parametrize(
    "offer",
    [
        "предоставляется горячее питание в гостинице",
        "гостиница предоставляет горячее питание",
    ],
)
def test_lodging_as_location_or_provider_is_not_the_service(
    tmp_path, container, offer
):
    source = f"При ожидании рейса более семи часов {offer}."
    (c,) = _claims(tmp_path, container, source)
    assert c.entity == "горячее питание"
