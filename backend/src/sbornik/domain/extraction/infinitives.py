"""Imperative infinitives in the operative part of an adopted decision."""

import re

_SECONDARY = (
    r"(?:пример(?:ы|а)?|образец|проект\s+решения|план\s+работ|"
    r"цель(?:\s+работы)?|обоснование|приложение)"
)
_LIST_NUMBER = r"(?:\d+(?:\.\d+)*[.)]?\s+)?"
_SECTION = re.compile(
    r"(?P<open>\b(?:принимается|принято)\s+следующее\s+"
    r"(?:(?:совместное|техническое)\s+)?решение\s*:|"
    r"^[ \t]*(?:требую|приказываю|предписываю)\s*:)|"
    r"^[ \t]*" + _LIST_NUMBER + r"(?:" + _SECONDARY + r"\b|исп\.:)",
    re.I | re.M,
)
_ILLUSTRATION = re.compile(
    r"(?:^|\n)[ \t]*" + _LIST_NUMBER + _SECONDARY + r"\b[^\n]*\n?\s*$",
    re.I,
)
_COMPANY = r"(?:ПАО|АО|ООО|ФГУП|ФАУ)\s+«[^»\n]{1,80}»"
_ACTOR = (
    rf"(?:{_COMPANY}\s+|(?:эксплуатирующей|обслуживающей|ремонтной)\s+"
    rf"организации,\s*(?:совместно\s+с\s+представителями\s+{_COMPANY}"
    r"[,.]\s*)?)?"
)
_SERVICE_EVENT = (
    r"(?:на\s+(?:ближайшей\s+)?(?:[а-яё-]+\s+)?форме\s+"
    r"(?:ТО|технического\s+обслуживания),\s*)?"
)
_WORK = re.compile(
    rf"^{_ACTOR}{_SERVICE_EVENT}"
    r"(?P<action>(?:выполнить|произвести|провести)\s+"
    r"(?:работы\s+по\s+)?(?:демонтаж[ау]?|монтаж[ау]?|отсоединени[ею]|"
    r"проверку|осмотр|замену)|обеспечить\s+доступ|"
    r"демонтировать|отсоединить|установить|оформить|передать)\b",
    re.I,
)
_REPORT = re.compile(
    r"^результаты\s+(?:осмотр(?:а|ов)|провер(?:ки|ок)|испытаний|измерений)"
    r"(?:\s+по\s+п(?:\.|ункту|унктам)\s*\d+(?:\.\d+)*)?\s+"
    r"(?P<action>направить|представить|передать)\s+(?=[а-яё«])",
    re.I,
)
_NON_OPERATIVE = re.compile(
    r"\b(?:не\s+(?:требуется|следует|предусмотрен[оа]?|планируется)|"
    r"предлагается|планируется|рекомендуется|невозможно|нецелесообразно)\b",
    re.I,
)


def operative_sections(source):
    """Track where a decision has taken effect and its annexes start."""
    regions = []
    start = None
    for heading in _SECTION.finditer(source):
        if start is not None:
            regions.append((start, heading.start()))
            start = None
        if heading["open"] and not _ILLUSTRATION.search(
            source[max(0, heading.start() - 180) : heading.start()]
        ):
            start = heading.end()
    if start is not None:
        regions.append((start, len(source)))
    return regions


def operative_infinitive(text, position, regions):
    end = position + len(text)
    if not any(a <= position and end <= b for a, b in regions):
        return []
    match = _WORK.match(text) or _REPORT.match(text)
    if not match or _NON_OPERATIVE.search(text):
        return []
    # Keep the action and quotation. An infinitive alone cannot establish
    # that another document regulates the same component and procedure.
    action = match["action"]
    return [
        {
            "kind": "requirement",
            "action": " ".join(action.lower().split()),
            "value": {"kind": "text", "raw": text, "text": text},
            "modality": {"force": "must", "explicit": False, "raw": action},
            "extraction_method": "rule:directive_infinitive",
        }
    ]
