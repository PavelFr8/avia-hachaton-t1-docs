"""Compare filing directions for a unique original document."""

from functools import lru_cache
import re

from sbornik.domain.enums import DocStatus
from sbornik.domain.extraction.context import _morphology
from sbornik.domain.extraction.storage_directions import COPY_FOR

_STORAGE = "rule:storage_location"
_RECEPTACLES = {
    "дело": "папка",
    "досье": "папка",
    "папка": "папка",
    "шкаф": "шкаф",
    "сейф": "сейф",
    "полка": "полка",
    "ячейка": "ячейка",
}
_ALTERNATIVE = re.compile(
    r"\b(?:либо|или|кроме|прежн\w*|бывш\w*|также|раньше|услови\w*|"
    r"когда|если|временно|после|перед|сначала|затем)\b",
    re.I,
)
_NUMBER = re.compile(r"(?:№\s*|номер\s+)(\d+(?:[-/][\w]+)?)\b", re.I)


@lru_cache(maxsize=1024)
def _lemma(word):
    return _morphology().parse(word)[0].normal_form.replace("ё", "е")


def _terms(text):
    return [
        _RECEPTACLES.get(lemma, lemma)
        for word in re.findall(r"[а-яё]+|\d+|[a-z]+", text.lower())
        if (lemma := _lemma(word)) not in {"в", "на", "для"}
    ]


def _copy_reserved_for_other_original(claim, other_place):
    # The instruction explicitly allocates a copy to the location where
    # the other instruction files the original. Compare the purpose as well
    # as the receptacle; "for a folder" alone does not identify a location.
    copy = COPY_FOR.search(claim.span.quote)
    if not copy:
        return False
    copy_terms = set(_terms(copy["place"]))
    if (
        not copy_terms.intersection(_RECEPTACLES.values())
        or len(copy_terms) < 2
    ):
        return False
    return copy_terms <= set(other_place) and not copy_terms <= set(
        _terms(claim.value.text)
    )


def mutually_exclusive(a, b):
    if any(
        c.extraction_method != _STORAGE or c.value is None or not c.value.text
        for c in (a, b)
    ):
        return False
    if not a.entity_key or a.entity_key != b.entity_key:
        return False
    if not a.entity_key.startswith("подлинник: ") or not any(
        "единственный подлинник" in c.scope.mode for c in (a, b)
    ):
        return False
    locations = [a.value.text, b.value.text]
    if any(_ALTERNATIVE.search(place) for place in locations):
        return False
    terms = [_terms(place) for place in locations]
    heads = [
        [part for part in words if part in _RECEPTACLES.values()]
        for words in terms
    ]
    if any(len(group) != 1 for group in heads) or heads[0] != heads[1]:
        return False
    numbers = [_NUMBER.findall(place) for place in locations]
    if all(len(ids) == 1 for ids in numbers):
        return numbers[0] != numbers[1]
    return _copy_reserved_for_other_original(
        a, terms[1]
    ) or _copy_reserved_for_other_original(b, terms[0])


def authority_evidence(claims, documents, analysis_date):
    by_parties = {}
    for claim in claims:
        if claim.extraction_method != "rule:equal_authority":
            continue
        doc = documents.get(claim.doc_id)
        if (
            not doc
            or doc.status == DocStatus.SUPERSEDED
            or (doc.effective_date and doc.effective_date > analysis_date)
        ):
            continue
        parties = frozenset(r.designation for r in claim.references)
        if len(parties) == 2:
            by_parties.setdefault(parties, []).append(claim.span)
    return by_parties
