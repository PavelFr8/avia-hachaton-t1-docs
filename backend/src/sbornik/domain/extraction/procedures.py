"""Cross-language identification checks and adjectival term definitions."""

import re

from sbornik.domain.extraction.context import _morphology

_QUALIFIERS = {
    "первого": "первого",
    "first": "первого",
    "второго": "второго",
    "second": "второго",
    "серийного": "серийного",
    "serial": "серийного",
    "инвентарного": "инвентарного",
    "inventory": "инвентарного",
}
_NUMBER_CHECK = re.compile(
    r"\b(?:сверк[аиуеой]+|проверк[аиуеой]+)\s+"
    r"(?:(первого|второго|серийного|инвентарного)\s+)?номера\b"
    r"|\b(?:(first|second|serial|inventory)[\s-]+)?number[\s-]+"
    r"(?:check|verification)\b",
    re.I,
)
_FAMILIES = {
    "кассета": (r"кассет[а-яё]*", "cassette"),
    "контейнер": (r"контейнер[а-яё]*", "container"),
    "держатель": (r"держател[а-яё]*", "holder"),
}
_CODE = r"(?P<code>(?-i:[A-ZА-ЯЁ]{1,6})(?:[-‑][A-ZА-ЯЁ0-9]+)*)"
_EQUIPMENT = [
    (name, re.compile(pattern, re.I))
    for name, (ru, en) in _FAMILIES.items()
    for pattern in (rf"\b{ru}\s+{_CODE}\b", rf"\b{_CODE}\s+{en}\b")
]
# Use the same key for visually identical Cyrillic and Latin label glyphs.
_HOMOGLYPHS = str.maketrans("АВЕКМНОРСТХ‑", "ABEKMHOPCTX-")
_COMPONENT = re.compile(
    r"\b(?:на\s+|on\s+(?:the\s+)?)"
    r"(?:(?P<removable>с[ъь][её]мн[а-яё]*|removable)\s+)?"
    r"(?P<part>губк[а-яё]+|jaw|корпус[а-яё]*|housing|body)\b",
    re.I,
)
_RELEASE = re.compile(r"\b(?:при\s+(?:каждой\s+)?выдаче|on\s+release)\b", re.I)
_SEAL = re.compile(
    r"\b(?P<include>и\s+|даже\s+|в\s+том\s+числе\s+)?"
    r"(?:при\s+(?P<ru>целой|нарушенной)\s+пломбе|"
    r"(?:if|when)\s+(?:the\s+)?seal\s+is\s+(?P<en>intact|broken))\b",
    re.I,
)


def identify_check(text, base):
    check = _NUMBER_CHECK.search(text)
    if not check:
        return
    qualifier = _QUALIFIERS.get((check[1] or check[2] or "").lower())
    action = " ".join(x for x in ("сверка", qualifier, "номера") if x)
    base.update(action=action, attribute=action, attribute_key=action)
    for family, pattern in _EQUIPMENT:
        equipment = pattern.search(text)
        if equipment:
            code = equipment["code"].translate(_HOMOGLYPHS)
            entity = f"{family} {code}"
            component = _COMPONENT.search(text)
            if component:
                jaw = component["part"].lower().startswith(("губк", "jaw"))
                part = "губка" if jaw else "корпус"
                if component["removable"]:
                    part = ("съёмная " if jaw else "съёмный ") + part
                entity += ", " + part
            base.update(entity=entity, entity_key=entity.casefold())
            break
    scope = base["scope"]
    release = _RELEASE.search(text)
    seal = _SEAL.search(text)
    if release:
        scope.setdefault("phase", []).append("выдача")
        scope["raw"].append(release[0])
    for condition in re.finditer(
        r"\b(?:if|when|unless)\s+[^,.;]+", text, re.I
    ):
        if not seal or condition.span() != seal.span():
            scope.setdefault("unresolved", []).append(condition[0])
            scope["raw"].append(condition[0])
    if seal:
        scope["raw"].append(seal[0])
        if not seal["include"]:
            intact = (seal["ru"] or seal["en"]).lower() in {"целой", "intact"}
            scope.setdefault("mode", []).append(
                "целая пломба" if intact else "нарушенная пломба"
            )


_CLASSIFICATION = re.compile(
    r"\b(?P<noun>[а-яё-]+)\s+считается\s+(?P<adjective>[а-яё-]+)\s+"
    r"(?=(?:даже\s+)?(?:при|если|когда|без|до|после)\b)",
    re.I,
)
_WORD = re.compile(r"[а-яё-]+", re.I)


def _parse_as(word, pos, case):
    return next(
        (
            p
            for p in _morphology().parse(word)
            if p.tag.POS == pos and p.tag.case == case
        ),
        None,
    )


# A genus plus a restrictive relative clause distinguishes a definition
# from a status report such as «Итог дня — бланк получен вчера».
_GENUS_CLAUSE = re.compile(
    r"^(?:бланк|запись|карточка|форма|документ|знак|событие|состояние|"
    r"обозначение|показатель|величина|устройство|средство),\s+"
    r"(?:котор[а-яё]+|предназначенн[а-яё]+|содержащ[а-яё]+)\b",
    re.I,
)


_EXPLICIT_TERM = re.compile(
    r"(?:(?P<scope>(?:для|при|в рамках|в целях)\s+[^.;!?«»]+?)\s+)?"
    r"термин\s+«(?P<term>[^«»\n]{1,100})»\s+"
    r"(?:означает|обозначает)\s+(?P<body>.+?)\.?$",
    re.I,
)


def term_definition(text, patterns, in_glossary):
    explicit = _EXPLICIT_TERM.fullmatch(text.strip())
    if explicit:
        return (
            explicit["term"].casefold(),
            explicit["body"],
            explicit["scope"],
            "rule:explicit_definition",
        )
    dash = patterns["definition_dash"].fullmatch(text.strip())
    if dash:
        term = dash["term"].strip().casefold()
        if in_glossary:
            return term, dash["value"], None, "rule:definition_dash"
        # Outside a glossary require an adjective-noun term and a noun
        # definition, so dashes before dates and parameter values stay values.
        words = term.split()
        right = _WORD.findall(dash["value"])[:4]
        if (
            len(words) == 2
            and _GENUS_CLAUSE.match(dash["value"])
            and _parse_as(words[0], "NOUN", "nomn")
            and _parse_as(words[1], "NOUN", "gent")
        ):
            return term, dash["value"], None, "rule:definition"
        if (
            len(words) == 2
            and _parse_as(words[0], "ADJF", "nomn")
            and _parse_as(words[1], "NOUN", "nomn")
            and right
            and dash["value"][0].isalpha()
            and any(_parse_as(word, "NOUN", "nomn") for word in right)
        ):
            return term, dash["value"], None, "rule:definition"
    statement = _CLASSIFICATION.search(text)
    if statement:
        noun = _parse_as(statement["noun"], "NOUN", "nomn")
        adjective = _parse_as(statement["adjective"], "ADJF", "ablt")
        if noun and adjective and noun.tag.gender:
            agreed = adjective.inflect({"nomn", "sing", noun.tag.gender})
            if agreed:
                return (
                    agreed.word + " " + noun.normal_form,
                    text.rstrip("."),
                    None,
                    "rule:definition",
                )
    return None
