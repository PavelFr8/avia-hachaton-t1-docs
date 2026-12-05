"""Align a required nominal action with permission to omit the same action."""

from bisect import bisect_right
from functools import lru_cache
import re

from sbornik.domain.extraction.context import _morphology
from sbornik.domain.text import line_breaks

_EVENT = re.compile(
    r"(?:(?:настоящий|данный|этот|нижеследующий)\s+)?"
    r"(?:порядок|пункт|правило|требование)\s+"
    r"(?:применяется|действует)\s+(?P<event>(?:при|после|перед)\s+"
    r"[^,;:.!?]+)[.]?",
    re.I,
)
_REQUIRED = re.compile(r"\s+обязател(?:ен|ьна|ьно|ьны)[.!]?$", re.I)
_OMISSION = re.compile(
    r"(?:допускается|разрешается|можно)\s+не\s+"
    r"(?:выполнять|проводить|осуществлять|производить)\b",
    re.I,
)
_WORDS = re.compile(r"[\w-]+(?:\s+[\w-]+)+", re.UNICODE)


def parent_event(title):
    match = _EVENT.fullmatch(title.strip())
    return match["event"] if match else None


def event_evidence(parsed, lineage, block_starts):
    evidence = []
    source = parsed["source_text"]
    for title, clause in lineage:
        if not parent_event(title):
            # A restricted heading can narrow a more distant ancestor.
            if re.search(
                r"\b(?:применя\w*|действует|только|если|кроме|при)\b",
                title,
                re.I,
            ):
                return []
            continue
        pos = source.find(title, clause["start"], clause["end"])
        if pos < 0:
            return []
        block = parsed["blocks"][bisect_right(block_starts, pos) - 1]
        evidence.append(
            {
                "doc_id": parsed["document"]["doc_id"],
                "clause": clause["clause_id"],
                "clause_label": clause["label"],
                "start": pos,
                "end": pos + len(title),
                "quote": title,
                "page": block.get("page"),
                "line": block["line"]
                + line_breaks(source, block["start"], pos),
            }
        )
    return evidence


@lru_cache(maxsize=2048)
def _nominative(head):
    for form in _morphology().parse(head):
        if form.tag.POS == "NOUN" and form.tag.case in {"accs", "nomn"}:
            agreed = form.inflect({"nomn"})
            if agreed:
                return agreed.word
    return None


def _action_phrase(quote, force, polarity):
    text = " ".join(quote.casefold().split())
    if force == "must" and polarity == "positive":
        modal = _REQUIRED.search(text)
        if modal and not text[: modal.start()].endswith(" не"):
            return text[: modal.start()]
    if force == "may" and polarity == "negative":
        modal = _OMISSION.search(text)
        if modal is None:
            return None
        # The permission may precede or follow the complete object phrase.
        before, after = text[: modal.start()], text[modal.end() :]
        if before.strip() and after.strip(" .!"):
            return None
        phrase = (before or after).strip(" .!")
        head, _, rest = phrase.partition(" ")
        nominative = _nominative(head)
        if nominative and rest:
            return f"{nominative} {rest}"
    return None


def obligation_key(claim):
    if claim.modality is None or claim.scope.unresolved:
        return None
    phrase = _action_phrase(
        claim.span.quote, claim.modality.force, claim.modality.polarity
    )
    if not phrase or not _WORDS.fullmatch(phrase):
        return None
    # Keep every modifier, actor, qualifier and word position. Only inflect
    # the head governed by the light verb "выполнять" from accusative.
    for span in claim.scope.evidence:
        event = parent_event(span.quote)
        if event is None:
            return None
        phrase = f"{event.casefold()} {phrase}"
    return phrase
