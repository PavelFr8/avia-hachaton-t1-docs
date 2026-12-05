"""Passenger entitlements, their triggering events and alternative services."""

from functools import lru_cache
import re

from sbornik.domain.extraction.numeric import _number, find_quantities

UNSPECIFIED_THRESHOLD = "численный порог не указан"

_REFUSAL_FRAME = re.compile(
    r"\b(?:вынужденн\w*\s+отказ\w*\s+(?:пассажир\w*\s+)?от\s+"
    r"(?:воздушн\w*\s+)?перевозк\w*\s+(?:считается|призна[её]тся)\s+"
    r"отказ\w*\s+(?:в\s+случае|в\s+связи\s+с|при)|"
    r"основани\w*\s+для\s+вынужденного\s+отказа\s+от\s+перевозки\s*:)",
    re.I,
)
_DELAY = re.compile(r"\bзадержк[аиуеой]{1,2}\s+(?:авиа)?рейса\b", re.I)
_QUALIFIED = re.compile(
    r"\b(?P<bound>не\s+менее|не\s+более|более|менее)" r"\s+(?:чем\s+)?на\s*$",
    re.I,
)
_UNQUALIFIED = re.compile(
    r"(?:,\s*указанн\w*\s+в\s+(?:авиа)?билете)?[\s;.,]*$",
    re.I,
)
_CHANNEL = (
    r"(?:телефонн\w*\s+)?звон(?:ок|ка|ки|ков)|"
    r"сообщени[еяй]+\s+по\s+электронной\s+почте|"
    r"электронн\w*\s+(?:сообщени[еяй]+|письм[ао])"
)
_WAIT = re.compile(
    r"\bпри\s+ожидании\s+(?:(?:отправления|вылета)\s+)?(?:авиа)?рейса\b",
    re.I,
)
_OFFER = re.compile(
    r"\b(?:предостав\w*|обеспеч\w*|организов\w*|право\s+на)\b", re.I
)


def _delay_claim(text, match, context, numeric):
    frames = list(_REFUSAL_FRAME.finditer(context))
    if not frames or re.search(r"[.!?](?:\s|$)", context[frames[-1].end() :]):
        return []
    tail = text[match.end() :]
    quantities = find_quantities(tail, rules=numeric)
    if len(quantities) == 1 and quantities[0].dimension == "calendar_time":
        q = quantities[0]
        value = q.constraint_fields()
        bound = _QUALIFIED.search(tail[: q.start])
        reference = tail[: bound.start() if bound else q.start]
        if not _UNQUALIFIED.fullmatch(reference):
            return []
        if bound:
            # The numeric grammar already knows the direction and equality
            # of the comparator. Only the intervening «чем на» is optional.
            plain = f"{bound['bound']} {q.raw}"
            qualified = find_quantities(plain, rules=numeric)
            if len(qualified) != 1 or qualified[0].kind != "range":
                return []
            value = qualified[0].constraint_fields()
            value["raw"] = tail[bound.start() : q.end]
        elif q.kind != "range":
            return []
        kind = "quantity"
    elif _UNQUALIFIED.fullmatch(tail):
        value = {
            "kind": "text",
            "raw": match[0],
            "text": UNSPECIFIED_THRESHOLD,
        }
        kind = "requirement"
    else:
        return []
    return [
        {
            "entity": "вынужденный отказ от перевозки",
            "entity_key": "вынужденный отказ от перевозки",
            "action": "отказаться от перевозки",
            "attribute": "порог задержки рейса",
            "attribute_key": "порог задержки рейса",
            "kind": kind,
            "value": value,
            "dimension": "calendar_time" if kind == "quantity" else "none",
            "scope": {"raw": [text[match.start() :].strip("; ")]},
            "extraction_method": "rule:passenger_refusal",
        }
    ]


@lru_cache(maxsize=4)
def _contact_pattern(number_words):
    word = "(?:" + "|".join(map(re.escape, number_words)) + ")"
    return re.compile(
        rf"\b(?P<count>\d{{1,8}}|{word}(?:\s+{word}){{0,4}})"
        rf"\s+(?P<unit>{_CHANNEL})\b",
        re.I,
    )


def _contact_claims(text, context, numeric):
    contacts = list(
        _contact_pattern(tuple(numeric.number_words)).finditer(text)
    )
    if len(contacts) != 2 or not re.fullmatch(
        r"\s+(?:или|либо)\s+",
        text[contacts[0].end() : contacts[1].start()],
        re.I,
    ):
        return []
    wait = _WAIT.search(text)
    lead = context[: len(context) - len(text) + contacts[0].start()]
    offers = list(_OFFER.finditer(lead))
    if (
        not wait
        or not offers
        or re.search(
            r"\bне\s+(?:обязан\w*\s+)?$", lead[: offers[-1].start()], re.I
        )
    ):
        return []
    quantities = find_quantities(text[wait.end() :], rules=numeric)
    if len(quantities) != 1 or quantities[0].dimension != "calendar_time":
        return []
    choice = text[contacts[0].start() : contacts[1].end()]
    scope = {"mode": ["альтернатива"], "raw": [choice, text[wait.start() :]]}
    base = {
        "entity": "услуги связи при ожидании рейса",
        "entity_key": "услуги связи при ожидании рейса",
        "kind": "quantity",
        "extraction_method": "rule:passenger_contact",
        "scope": scope,
    }
    fields = []
    for option in contacts:
        raw = option["count"].casefold()
        amount = _number(raw, numeric.number_words)
        if amount is None or amount <= 0 or int(amount) != amount:
            return []
        phone = "звон" in option["unit"].casefold()
        channel = "телефонные звонки" if phone else "электронные сообщения"
        fields.append(
            dict(
                base,
                attribute=channel,
                attribute_key=channel,
                dimension="count",
                value={
                    "kind": "exact",
                    "raw": option[0],
                    "low": amount,
                    "high": amount,
                    "base_low": amount,
                    "base_high": amount,
                    "unit": "звонок" if phone else "сообщение",
                    "base_unit": "1",
                },
            )
        )
    if fields[0]["attribute"] == fields[1]["attribute"]:
        return []
    fields.append(
        dict(
            base,
            attribute="порог ожидания отправления",
            attribute_key="порог ожидания отправления",
            dimension="calendar_time",
            value=quantities[0].constraint_fields(),
        )
    )
    return fields


def passenger_term_fields(source, start, end, clause_start, numeric):
    text = source[start:end]
    context_start = max(clause_start, start - 3000)
    if match := _DELAY.search(text):
        fields = _delay_claim(
            text, match, source[context_start : start + match.start()], numeric
        )
        if fields:
            return fields
    if "звон" in text.casefold():
        return _contact_claims(text, source[context_start:end], numeric)
    return []
