"""Read the object and parameter named before a single measured value."""

import re

from sbornik.domain.extraction.context import _morphology
from sbornik.domain.extraction.subject_phrases import noun_property

# Match a bounded noun phrase, rather than borrowing nouns from conditions
# or from the heading of a different quantity in the same sentence.
_NOMINAL = re.compile(
    r"^(?:(?:минимальн|максимальн|предельн|допустим)(?:ая|ый|ое|ые)\s+)?"
    r"(?P<attribute>допуск\s+на\s+(?:длину|ширину|высоту|глубину|диаметр)|"
    r"(?:интервал|периодичность|время|срок)\s+[а-яё-]+|"
    r"высота|ширина|глубина|толщина|длина|диаметр|зазор|износ|"
    r"отклонение|скорость|масса|ресурс|число|количество)\s+"
    r"(?P<object>[\wА-ЯЁ-]+(?:[ \t]+[\wА-ЯЁ-]+){0,7})$",
    re.I,
)
_ASSIGNMENT = re.compile(
    r"\s*(?:[—–:=]|(?:долж[а-яё]*\s+)?составля(?:ет|ют|ть)|"
    r"долж(?:ен|на|но|ны)\s+быть|рав(?:ен|на|но|ны))\s*$",
    re.I,
)
_COUNT_PERIOD = re.compile(r"\s+(в\s+(?:год|месяц|неделю|сутки|день))$")


def _object_name(text, cases):
    """Inflect the first noun and its modifiers, preserving its dependents."""
    words = text.casefold().split()
    modifiers = []
    for i, word in enumerate(words):
        reading = next(
            (
                form
                for form in _morphology().parse(word)
                if form.tag.case in cases and form.tag.POS in {"ADJF", "NOUN"}
            ),
            None,
        )
        if reading is None:
            return None
        if reading.tag.POS == "ADJF":
            modifiers.append(reading)
            continue
        nominative = reading.inflect({"nomn"})
        if nominative is None:
            return None
        words[i] = nominative.word
        tags = {"nomn", reading.tag.number}
        if reading.tag.number == "sing":
            tags.add(reading.tag.gender)
        for j, modifier in enumerate(modifiers):
            agreed = modifier.inflect(tags - {None})
            if not agreed:
                return None
            words[j] = agreed.word
        return " ".join(words)
    return None


def _named_property(prefix, context):
    prefix = prefix.strip().rstrip("*_`").rstrip()
    phrase = _ASSIGNMENT.sub("", prefix)
    match = _NOMINAL.fullmatch(phrase)
    if match:
        attribute = match["attribute"].casefold()
        obj = match["object"].strip()
    elif not context.attribute and phrase != prefix:
        parts = noun_property(phrase)
        if not parts:
            return {}
        attribute, obj = parts
    else:
        return {}
    # Tolerance on a length is distinct from the length itself.
    if context.attribute and attribute in context.attribute:
        attribute = context.attribute
    if obj.split()[0].casefold() in {"до", "после"}:
        # «Ресурс до первого ремонта» names a parameter, not the equipment.
        if attribute != "ресурс":
            return {}
        attribute += " " + obj.casefold()
        return {"attribute": attribute, "attribute_key": attribute}
    if attribute in {"число", "количество"}:
        period = _COUNT_PERIOD.search(obj)
        if period:
            attribute = "число " + period[1]
            obj = obj[: period.start()]
    entity = context.entity
    if not entity:
        # The noun and its dependents together identify the object. Preserve
        # modifiers and prepositional phrases, e.g. «багажа на пассажира».
        entity = _object_name(obj, {"gent", "gen2"})
        if not entity:
            return {}
    return {
        "entity": entity,
        "entity_key": entity.casefold(),
        "attribute": attribute,
        "attribute_key": attribute.casefold(),
    }


def quantity_subject(text, quantity, context):
    """Use a printed parameter assignment or an explicitly periodic action."""
    prefix = text[: quantity.start]
    if context.attribute in {"высота", "ширина", "глубина"}:
        qualifier = re.search(
            r"\b(?P<modifier>(?:рабоч|транспортн|наружн|внутренн|"
            r"монтажн|габаритн|номинальн)[а-яё]+)\s+"
            r"(?P<axis>высот[а-яё]+|ширин[а-яё]+|глубин[а-яё]+)\b",
            prefix,
            re.I,
        )
        if qualifier:
            parsed = _morphology().parse(qualifier["modifier"])[0]
            agreed = parsed.inflect({"femn", "sing", "nomn"})
            if agreed:
                attribute = f"{agreed.word} {context.attribute}"
                return {"attribute": attribute, "attribute_key": attribute}
    named = _named_property(prefix, context)
    if named:
        return named
    if quantity.periodic and context.action and not context.attribute:
        action = context.action.split()
        head = _morphology().parse(action[0])[0].inflect({"gent"})
        if head:
            action[0] = head.word
            attribute = "периодичность " + " ".join(action)
            return {
                "attribute": attribute,
                "attribute_key": attribute,
                "extraction_method": "rule:period_from_action",
            }
    return {}


# The count noun itself names the unit. Require an explicit assignment to
# avoid interpreting item numbers/references as quantities.
_ITEM_COUNT = re.compile(
    r"^(?:(?P<phase>при\s+[а-яё-]+(?:\s+[а-яё-]+){0,4})[, ]+)?"
    r"(?:число|количество)\s+(?P<items>[а-яё-]+)"
    r"(?:\s+(?P<object>[а-яё0-9-]+(?:\s+[а-яё0-9-]+){0,5}?))?"
    r"\s*(?:(?:должн[а-яё]*\s+)?составля(?:ет|ть)|[—–=:])\s*"
    r"(?P<raw>(?:(?P<bound>не\s+менее|не\s+более|ровно)\s+)?"
    r"(?P<number>\d{1,12}))\s*[.]?$",
    re.I,
)


def explicit_item_count(text, base, units):
    match = _ITEM_COUNT.fullmatch(text)
    if not match:
        return None
    noun = match["items"].casefold()
    readings = _morphology().parse(noun)
    if not any(r.tag.POS == "NOUN" and r.tag.case == "gent" for r in readings):
        return None
    unit = units.get(noun)
    if unit and unit.dimension != "count":
        return None
    attr = f"число {noun}"
    object_phrase = (match["object"] or noun).casefold()
    entity = base["entity"]
    if not entity and object_phrase.startswith(("в ", "на ")):
        entity = _object_name(object_phrase.split(" ", 1)[1], {"loct", "loc2"})
    entity = entity or _object_name(object_phrase, {"gent"}) or object_phrase
    scope = dict(base["scope"])
    if match["phase"]:
        phase = match["phase"].casefold()
        scope["phase"] = list(dict.fromkeys([*scope.get("phase", []), phase]))
        scope["raw"] = list(
            dict.fromkeys([*scope.get("raw", []), match["phase"]])
        )
    bound = " ".join((match["bound"] or "").lower().split())
    n = int(match["number"])
    low = None if bound == "не более" else n
    high = None if bound == "не менее" else n
    return dict(
        base,
        kind="quantity",
        dimension="count",
        entity=entity,
        entity_key=entity.casefold(),
        attribute=attr,
        attribute_key=attr,
        scope=scope,
        value={
            "kind": "exact" if low == high else "range",
            "low": low,
            "high": high,
            "base_low": low,
            "base_high": high,
            "unit": unit.symbol if unit else noun,
            "base_unit": unit.base_unit if unit else noun,
            "raw": match["raw"],
        },
        extraction_method="rule:explicit_count",
    )


_PART_ALLOCATION = re.compile(
    r"^(?:в|на)\s+кажд(?:ый|ую|ое)\s+(?P<receiver>[а-яё-]+)\s+"
    r"(?:устанавливают|установить|помещают|поместить|укладывают|"
    r"уложить|вкладывают|вложить)\s+ровно\s+(?P<number>\d{1,9}|[а-яё]+)\s+"
    r"(?P<parts>[а-яё-]+(?:\s+[а-яё-]+){0,3})[.]?$",
    re.I,
)
_VARIANT = re.compile(
    r"^(?:(?:данный|настоящий|этот)\s+)?(?:пункт|порядок|правило)\s+"
    r"применяется\s+только\s+к\s+(?P<owner>[а-яё-]+(?:\s+[а-яё-]+){0,4}?)"
    r"\s+(?P<marker>с|со|без)\s+"
    r"(?P<feature>[а-яё-]+(?:\s+[а-яё-]+){0,3})[.]?$",
    re.I,
)
PART_COUNT = "rule:parts_per_item"


def item_allocation(text, base, number_words):
    match = _PART_ALLOCATION.fullmatch(text)
    if not match:
        return None
    raw = match["number"].lower()
    value = int(raw) if raw.isdigit() else number_words.get(raw)
    if value is None or value < 0 or int(value) != value:
        return None
    parts = match["parts"].casefold().split()
    if any(w in {"и", "или", "без", "для", "с"} for w in parts):
        return None
    noun = _morphology().parse(parts[-1])[0]
    if noun.tag.POS != "NOUN":
        return None
    label = " ".join(_morphology().parse(w)[0].normal_form for w in parts)
    entity = _morphology().parse(match["receiver"].casefold())[0].normal_form
    genitives = [
        _morphology().parse(w)[0].inflect({"plur", "gent"}) for w in parts
    ]
    attr = "количество " + " ".join(
        g.word if g else w for g, w in zip(genitives, parts)
    )

    return dict(
        base,
        kind="quantity",
        dimension="count",
        entity=entity,
        entity_key=entity,
        attribute=attr,
        attribute_key=attr,
        value={
            "kind": "exact",
            "low": int(value),
            "high": int(value),
            "base_low": int(value),
            "base_high": int(value),
            "unit": label,
            "base_unit": label,
            "raw": text[match.start("number") : match.end("parts")],
        },
        extraction_method=PART_COUNT,
    )


def parent_variant(text):
    """Match only an explicit applicability clause with a binary feature."""
    match = _VARIANT.fullmatch(text.strip())
    if not match:
        return None
    words = match["feature"].casefold().split()
    if any(w in {"и", "или", "не", "без", "с", "для"} for w in words):
        return None
    feature = tuple(_morphology().parse(w)[0].normal_form for w in words)
    return (
        match["owner"].casefold(),
        feature,
        match["marker"].casefold() != "без",
    )


def variant_relation(left, right):
    if (
        left.extraction_method != PART_COUNT
        or right.extraction_method != PART_COUNT
    ):
        return None
    a = [parent_variant(s.quote) for s in left.scope.evidence]
    b = [parent_variant(s.quote) for s in right.scope.evidence]
    if not a and not b:
        return None
    if (
        len(a) != 1
        or len(b) != 1
        or not a[0]
        or not b[0]
        or a[0][:2] != b[0][:2]
    ):
        return "unknown"
    return "disjoint" if a[0][-1] != b[0][-1] else None
