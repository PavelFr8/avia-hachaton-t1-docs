"""Identify a measured property and the limit that applies to its object."""

import re

LIMIT = "rule:observed_limit"
OBSERVED = "rule:observed"
_LIGHT = re.compile(
    r"(?i:\bосветител[а-яё]*)\s+([A-ZА-ЯЁ0-9]+[-‑][A-ZА-ЯЁ0-9-]+)\b"
)
_FRAME_INTERVAL = re.compile(
    r"(?:после|от)\s+включения\b[^.;!?]{0,80}"
    r"до\s+первого\s+(?:рабочего\s+)?кадра\b",
    re.I,
)
_OBSERVED = re.compile(
    r"\b(?:прошло|показал[аио]?|зафиксирован[аоы]?|измерен[аоы]?"
    r"|составил[аио]?|выпущен[аоы]?|показан[аоы]?)\b",
    re.I,
)
_REDUCED = re.compile(r"\bуменьшенн\w*\s+копи\w*\b", re.I)


def observed_property(text, previous, quantity):
    marker = _OBSERVED.search(text)
    if marker and (
        quantity.kind != "exact"
        or re.search(r"\bне\s+$", text[: marker.start()], re.I)
    ):
        return {}
    observed = marker is not None
    exact_profile = "применяется профиль" in text.casefold()
    if not observed and quantity.kind != "range" and not exact_profile:
        return {}
    if re.search(
        r"\b(?:если|пример|ориентировочно|предположительно)\b", text, re.I
    ):
        return {}
    if quantity.base_unit == "px":
        subject = text.casefold()
        if "ширин" not in subject:
            return {}
        if _REDUCED.search(text):
            entity = "уменьшенная копия изображения"
        elif (
            "обзорн" in subject
            and ("исходн" in subject or "оригинал" in subject)
            and not re.search(r"\b(?:копи|уменьшен|миниатюр)", subject)
        ):
            entity = "исходное обзорное изображение"
        else:
            return {}
        key = "ширина"
        attribute = "измеренная ширина" if observed else "допустимая ширина"
    elif quantity.base_unit == "day" and _FRAME_INTERVAL.search(text):
        # A log may identify the lamp in the immediately preceding sentence.
        models = _LIGHT.findall(text) or _LIGHT.findall(previous)
        if len(set(models)) != 1:
            return {}
        entity, key = "осветитель " + models[0], "выдержка до первого кадра"
        attribute = "фактическая выдержка" if observed else "норматив выдержки"
    else:
        return {}
    return {
        "entity": entity,
        "entity_key": entity.casefold(),
        "attribute": attribute,
        "attribute_key": key,
        "extraction_method": OBSERVED if observed else LIMIT,
    }
