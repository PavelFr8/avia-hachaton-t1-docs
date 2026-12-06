"""Pair numeric claims that have no named subject by their wording.

The extractor often reads a value («более двух часов») but not the object
it limits. Such a claim gets no canonical key, so it is never compared.
Here the number is replaced by a slot and the remaining wording is
compared across documents:

1. similarity — how close the wording around the slot is;
2. mutual best match — each claim pairs with at most one claim per
   document, so «одного часа» is not compared with «двух часов» in the
   same sentence;
3. veto — if the texts differ in a qualifier («дневное» / «ночное»,
   «RRJ-95B» / «RRJ-95LR», «выше» / «ниже») or inside «для … / при …»,
   they set different conditions and are not paired at all.

The verdict is still computed by the regular pair evaluation.
"""

from collections.abc import Callable, Sequence
from difflib import SequenceMatcher
from functools import lru_cache
import re

from rapidfuzz import fuzz

from sbornik.domain.enums import ClaimKind
from sbornik.domain.extraction.context import _morphology
from sbornik.domain.extraction.subject_phrases import has_subject
from sbornik.domain.models import Claim

# Scores are in [0, 1]. Chosen on the dev pairs before the 18 frozen
# control scenarios were replayed; see eval/slot-pairs/README.md.
SIMILARITY_THRESHOLD = 0.75

Similarity = Callable[[Sequence[str], Sequence[str]], list[list[float]]]

_SLOT = "N"
_WORD = re.compile(r"[\w-]+|[°%]")
_QUALIFIER_POS = {"ADJF", "ADJS", "COMP", "PRTF", "ORDINAL"}
_PREPOSITION = "PREP"
_CODE = "CODE"
_ORDINAL = "ORDINAL"
_CONDITION_HEADS = {"для", "при"}
_CONDITION_TAILS = {"время", "период", "серия", "сезон"}
_CONDITION_LOOKBACK = 3
# «Толщина ЛКП N» names a parameter but not the part it belongs to.
# At least one side must say more than such a two-word label.
_MIN_CONTENT_WORDS = 3
_CONTENT_POS = {
    "NOUN",
    "ADJF",
    "ADJS",
    "COMP",
    "VERB",
    "INFN",
    "PRTF",
    "PRTS",
    "GRND",
    "ADVB",
    "ORDINAL",
}


@lru_cache(maxsize=4096)
def _lemma(token: str) -> tuple[str, str]:
    if token == _SLOT.lower():
        return _SLOT, "SLOT"
    if re.search(r"\d|[a-z]", token):
        return token, _CODE
    parse = _morphology().parse(token)[0]
    if "Anum" in parse.tag:
        return parse.normal_form, _ORDINAL
    return parse.normal_form, str(parse.tag.POS)


def _lemmas(text: str) -> list[tuple[str, str]]:
    return [_lemma(token) for token in _WORD.findall(text.casefold())]


def slot_context(claim: Claim) -> str:
    """Quote with the measured value replaced by a slot."""
    quote = claim.span.quote
    raw = claim.value.raw if claim.value else ""
    position = quote.find(raw) if raw else -1
    if position < 0:
        return quote
    after = position + len(raw)
    return f"{quote[:position]} {_SLOT} {quote[after:]}"


def lexical_similarity(
    left: Sequence[str], right: Sequence[str]
) -> list[list[float]]:
    """Word-set overlap of lemmatised contexts, insensitive to order."""
    left_lemmas = [" ".join(w for w, _ in _lemmas(text)) for text in left]
    right_lemmas = [" ".join(w for w, _ in _lemmas(text)) for text in right]
    return [
        [fuzz.token_set_ratio(a, b) / 100 for b in right_lemmas]
        for a in left_lemmas
    ]


def _words_of(lemmas: list[tuple[str, str]], parts: set[str]) -> set[str]:
    return {word for word, pos in lemmas if pos in parts}


def _narrowing(lemmas: list[tuple[str, str]]) -> str | None:
    """A one-sided negation changes the action; an ordinal or code
    picks out a specific object,
    e.g. «торца второго держателя» against «торца». Other one-sided words
    are a longer or shorter quote of the same requirement."""
    if _words_of(lemmas, {_ORDINAL, _CODE}) or any(
        word == "не" for word, _ in lemmas
    ):
        return " ".join(word for word, _ in lemmas)
    return None


def contrasting_condition(left: str, right: str) -> str | None:
    """Return the differing condition, or None if one text restates the
    other. Inserted or dropped words are allowed unless they add an
    ordinal, a code or negation; replaced qualifiers, replaced prepositions
    («до» / «после») and replacements inside «для … / при …» are not."""
    left_lemmas, right_lemmas = _lemmas(left), _lemmas(right)
    left_words = [word for word, _ in left_lemmas]
    right_words = [word for word, _ in right_lemmas]
    matcher = SequenceMatcher(a=left_words, b=right_words, autojunk=False)
    for operation, i1, i2, j1, j2 in matcher.get_opcodes():
        if operation in ("insert", "delete"):
            narrowing = _narrowing(left_lemmas[i1:i2] + right_lemmas[j1:j2])
            if narrowing:
                return narrowing
            continue
        if operation != "replace":
            continue
        left_prepositions = _words_of(left_lemmas[i1:i2], {_PREPOSITION})
        right_prepositions = _words_of(right_lemmas[j1:j2], {_PREPOSITION})
        if (
            left_prepositions
            and right_prepositions
            and left_prepositions != right_prepositions
        ):
            return (
                f"{', '.join(sorted(left_prepositions))} / "
                f"{', '.join(sorted(right_prepositions))}"
            )
        left_qualifiers = {
            word
            for word, pos in left_lemmas[i1:i2]
            if pos in _QUALIFIER_POS or pos == _CODE
        }
        right_qualifiers = {
            word
            for word, pos in right_lemmas[j1:j2]
            if pos in _QUALIFIER_POS or pos == _CODE
        }
        if (
            left_qualifiers
            and right_qualifiers
            and left_qualifiers != right_qualifiers
        ):
            return (
                f"{', '.join(sorted(left_qualifiers))} / "
                f"{', '.join(sorted(right_qualifiers))}"
            )
        lookback = set(left_words[max(0, i1 - _CONDITION_LOOKBACK) : i1])
        following = set(left_words[i2 : i2 + 1]) | set(
            right_words[j2 : j2 + 1]
        )
        if lookback & _CONDITION_HEADS or following & _CONDITION_TAILS:
            return (
                f"{' '.join(left_words[i1:i2])} / "
                f"{' '.join(right_words[j1:j2])}"
            )
    return None


def _content_words(text: str) -> int:
    return sum(
        1
        for word, pos in _lemmas(text)
        if pos in _CONTENT_POS or (pos == _CODE and word.isalpha())
    )


def _recognised(claim: Claim, ocr_pages: dict[str, set[int]]) -> bool:
    """OCR misreads digits («8мм» → «85MM»), so the value is not reliable
    enough to pair by wording alone."""
    return claim.span.page in ocr_pages.get(claim.doc_id, set())


def _measured(claim: Claim) -> bool:
    value = claim.value
    return (
        claim.kind == ClaimKind.QUANTITY
        and value is not None
        and value.base_unit is not None
        and (value.base_low is not None or value.base_high is not None)
    )


def _same_bounds(claim_a: Claim, claim_b: Claim) -> bool:
    a, b = claim_a.value, claim_b.value
    return (a.base_low, a.base_high) == (b.base_low, b.base_high)


def _unnamed(key: tuple[str, ...] | None) -> bool:
    """No subject was extracted. A «wording» key pairs only claims whose
    surrounding text is identical, so a paraphrase still needs a match."""
    return key is None or key[0] == "wording"


def _eligible(claim: Claim, key: tuple[str, ...] | None) -> bool:
    """A named claim may pair with an unnamed restatement. An unnamed one
    still needs a subject in its own words, not a bare «значение»."""
    if not _measured(claim):
        return False
    if not _unnamed(key):
        return True
    return has_subject(slot_context(claim), "", "")


def _best(scores: list[float]) -> int:
    return max(range(len(scores)), key=lambda index: scores[index])


def slot_pairs(
    claims: Sequence[Claim],
    keys: dict[str, tuple[str, ...] | None],
    similarity: Similarity = lexical_similarity,
    ocr_pages: dict[str, set[int]] | None = None,
) -> list[tuple[Claim, Claim]]:
    """Pairs of numeric claims from different documents where at least
    one side has no named subject."""
    by_document: dict[str, list[Claim]] = {}
    for claim in claims:
        if _recognised(claim, ocr_pages or {}):
            continue
        if _eligible(claim, keys.get(claim.claim_id)):
            by_document.setdefault(claim.doc_id, []).append(claim)

    pairs = []
    documents = sorted(by_document)
    for index, left_doc in enumerate(documents):
        for right_doc in documents[index + 1 :]:
            left = by_document[left_doc]
            right = by_document[right_doc]
            left_texts = [slot_context(claim) for claim in left]
            right_texts = [slot_context(claim) for claim in right]
            scores = similarity(left_texts, right_texts)
            columns = [list(column) for column in zip(*scores)]
            for i, claim_a in enumerate(left):
                j = _best(scores[i])
                if _best(columns[j]) != i:
                    continue
                if scores[i][j] < SIMILARITY_THRESHOLD:
                    continue
                claim_b = right[j]
                if not (
                    _unnamed(keys.get(claim_a.claim_id))
                    or _unnamed(keys.get(claim_b.claim_id))
                ):
                    continue
                if claim_a.value.base_unit != claim_b.value.base_unit:
                    continue
                if _same_bounds(claim_a, claim_b):
                    continue
                if contrasting_condition(left_texts[i], right_texts[j]):
                    continue
                if (
                    max(
                        _content_words(left_texts[i]),
                        _content_words(right_texts[j]),
                    )
                    < _MIN_CONTENT_WORDS
                ):
                    continue
                pairs.append((claim_a, claim_b))
    return pairs
