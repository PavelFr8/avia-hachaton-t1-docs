"""Identify a printed property and its object without a product dictionary."""

import re

from sbornik.domain.extraction.context import _morphology, _subject_noun

_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
_CODE = re.compile(r"\b[^\W\d_]+[-‑]\d[\w-]*\b")
_ENDPOINT = re.compile(r"\b(?:до|после)\s+(?P<event>.+)$")
_UNSPECIFIC = frozenset(
    "значение величина параметр требование показатель пункт раздел документ "
    "условие случай таблица вариант результат единица число количество "
    "value parameter shall should must be the of is not in to".split()
)


def has_subject(frame: str, entity: str, attribute: str) -> bool:
    """A literal match still needs evidence identifying what was measured."""
    nouns = {
        noun
        for word in _WORD.findall(frame.casefold())
        if (noun := _subject_noun(word)) and noun not in _UNSPECIFIC
    }
    if entity or attribute:
        known = {
            _subject_noun(word)
            for word in _WORD.findall((entity or attribute).casefold())
        }
        if nouns - known:
            return True
        # A printed event can qualify the parameter itself, e.g.
        # «ресурс до первого ремонта». Keep the unnamed equipment empty.
        endpoint = _ENDPOINT.search(attribute) if not entity else None
        return bool(
            endpoint
            and nouns.intersection(
                _subject_noun(word)
                for word in _WORD.findall(endpoint["event"])
            )
        )
    return len(nouns) >= 2 or bool(nouns and _CODE.search(frame))


def noun_property(phrase: str) -> tuple[str, str] | None:
    """Read e.g. «шаг насечки» only when the grammar names both parts."""
    head, _, dependent = phrase.casefold().partition(" ")
    if not dependent or head in _UNSPECIFIC or not head.isalpha():
        return None
    parses = _morphology().parse(head)
    if not any(p.tag.POS == "NOUN" and p.tag.case == "nomn" for p in parses):
        return None
    nouns = []
    for word in dependent.split():
        if _CODE.fullmatch(word):
            continue
        if not word.isalpha():
            return None
        forms = [
            p
            for p in _morphology().parse(word)
            if p.tag.case in {"gent", "gen2"} and p.tag.POS in {"NOUN", "ADJF"}
        ]
        if not forms:
            return None
        nouns.extend(p.normal_form for p in forms if p.tag.POS == "NOUN")
    if not any(noun not in _UNSPECIFIC for noun in nouns):
        return None
    return head, dependent
