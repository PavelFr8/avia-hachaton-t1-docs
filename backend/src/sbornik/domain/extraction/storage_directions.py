"""Locate prescriptive filing directions and their immediate antecedents."""

import re

from razdel import sentenize

from sbornik.domain.extraction.context import _morphology

_DOCUMENT = r"акт|протокол|паспорт|отч[её]т|договор|приказ"
_STORAGE = re.compile(
    r"^(?:единственный\s+|бумажный\s+)?(?P<medium>подлинник|оригинал|копию)"
    r"\s+(?:(?:подписанного|этого|указанного)\s+)?"
    rf"(?P<kind>{_DOCUMENT})а\b(?P<subject>(?:\s+[а-яё-]+){{0,6}}?)\s+"
    r"(?P<verb>подшивают|подшейте|подшить|помещают|поместите|поместить|"
    r"хранят|храните|хранить)\s+(?P<place>(?:в|на)\s+[^.;]+)\.?$",
    re.I,
)
_SINGLE = re.compile(
    r"\b(?:в\s+одном\s+(?:бумажном\s+)?(?:подлиннике|экземпляре)|"
    r"единственн[а-яё]+\s+(?:бумажн[а-яё]+\s+)?(?:оригинал|подлинник)\w*)",
    re.I,
)


def _qualifier(text):
    words = []
    for word in re.match(r"(?:\s+[а-яё-]+)*", text, re.I)[0].split():
        forms = _morphology().parse(word)
        if forms[0].tag.POS in {"PREP", "CONJ", "PRCL"} or not any(
            form.tag.POS in {"NOUN", "ADJF", "PRTF"}
            and form.tag.case in {"gent", "gen2"}
            for form in forms
        ):
            break
        words.append(word.casefold())
    return " ".join(words)


def _previous_name(previous, kind):
    names = {
        _qualifier(previous[match.end() :])
        for match in re.finditer(
            rf"\b{re.escape(kind)}[ау]?\b", previous, re.I
        )
    }
    names.discard("")
    return names.pop() if len(names) == 1 else ""


def storage_directions(source, start, end, clause_start):
    for sentence in sentenize(source[start:end]):
        text = sentence.text
        direction = _STORAGE.fullmatch(text)
        if not direction:
            continue
        left = start + sentence.start
        right = start + sentence.stop
        kind = direction["kind"].casefold()
        qualifier = _qualifier(direction["subject"])
        if qualifier != " ".join(direction["subject"].lower().split()):
            continue
        unique = _SINGLE.search(text)
        if not qualifier:
            prior_start = max(clause_start, left - 3000)
            earlier = list(sentenize(source[prior_start:left]))
            if earlier:
                previous = earlier[-1]
                qualifier = _previous_name(previous.text, kind)
                if qualifier:
                    left = prior_start + previous.start
                    unique = unique or _SINGLE.search(previous.text)
        if not qualifier:
            # An unspecified original may refer to another document.
            continue
        medium = (
            "копия"
            if direction["medium"].casefold() == "копию"
            else "подлинник"
        )
        name = f"{medium}: {kind} {qualifier}"
        place = direction["place"].strip()
        scope = {}
        if unique and medium == "подлинник":
            scope = {"mode": ["единственный подлинник"], "raw": [unique[0]]}
        yield left, right, [
            {
                "kind": "requirement",
                "entity": name,
                "entity_key": name,
                "attribute": "место хранения",
                "attribute_key": "место хранения",
                "action": "хранение",
                "value": {"kind": "text", "raw": place, "text": place},
                "scope": scope,
                "extraction_method": "rule:storage_location",
            }
        ]
