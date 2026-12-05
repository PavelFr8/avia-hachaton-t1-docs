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


def event_evidence(parsed, lineage, block_starts, predicate=parent_event):
    evidence = []
    source = parsed["source_text"]
    for title, clause in lineage:
        if not predicate(title):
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


PROCEDURE_METHOD = "rule:procedure_action"
_WORD = re.compile(r"[А-Яа-яЁёA-Za-z0-9]+(?:[-‑][А-Яа-яЁёA-Za-z0-9]+)*")
_MODE = re.compile(r"в режиме (?P<name>[а-яё-]+)", re.I)
_NAMED_DELEGATION = re.compile(
    r"для режима (?P<mode>[а-яё-]+) (?:допускается|разрешается) "
    r"исключение, установленное (?P<doc>инструкцией|регламентом|стандартом) "
    r"(?P<title>по [а-яё -]+)[.]?",
    re.I,
)
_DOCUMENT_NAMES = {
    "инструкцией": ("instruction", "инструкция"),
    "регламентом": ("regulation", "регламент"),
    "стандартом": ("standard", "стандарт"),
}

_UNINTERPRETED_HEADING = re.compile(
    r"^(?:только|если|кроме|при)\b|\b(?:порядок|пункт|требование)"
    r"\s+(?:применяется|действует)\b",
    re.I,
)
_EVENT_PREFIX = re.compile(r"(?:после|перед|при)\s+.+", re.I)
_VERBAL_TRANSFER = re.compile(
    r"когда\s+(?P<object>[а-яё -]+?)\s+"
    r"(?P<verb>передают|возвращают|выдают)\s+(?P<recipient>[а-яё]+)",
    re.I,
)
_TRANSFER_PHASE = {
    "передают": "при передаче",
    "возвращают": "при возврате",
    "выдают": "при выдаче",
}


@lru_cache(maxsize=4096)
def _forms(word):
    return _morphology().parse(word.casefold())


def _genitive_argument(words):
    """Inflect a direct object with agreeing modifiers, preserving number."""
    result = []
    head_read = False
    for word in words:
        if head_read:
            # Genitive complements (целостность пломбы) and IDs retain
            # their case and order when the governing head changes case.
            if _WORD.fullmatch(word) and (
                any(p.tag.case == "gent" for p in _forms(word))
                or bool(re.search(r"\d", word))
            ):
                result.append(word.casefold())
                continue
            return None
        for form in _forms(word):
            if form.tag.POS not in {"NOUN", "ADJF", "PRTF"}:
                continue
            if form.tag.case in {"accs", "nomn"}:
                changed = form.inflect({"gent"})
                if changed:
                    result.append(changed.word)
                    head_read = form.tag.POS == "NOUN"
                    break
        else:
            return None
    return " ".join(result) if head_read else None


def _event_key(event):
    if mode := _MODE.fullmatch(event):
        return mode["name"].casefold()
    if _EVENT_PREFIX.fullmatch(event) and all(
        _WORD.fullmatch(word) for word in event.split()
    ):
        # For a repeated rule «перед каждым вылетом» and «перед вылетом»
        # denote the same phase. Preserve all equipment, actor and mode words.
        return re.sub(
            r"^(перед) каждым (?=\w+ом$)",
            r"\1 ",
            " ".join(event.casefold().split()),
        )
    transfer = _VERBAL_TRANSFER.fullmatch(event)
    if transfer and any(
        p.tag.POS == "NOUN" and p.tag.case == "datv"
        for p in _forms(transfer["recipient"])
    ):
        obj = _genitive_argument(transfer["object"].split())
        if obj:
            phase = _TRANSFER_PHASE[transfer["verb"].casefold()]
            return f"{phase} {obj} {transfer['recipient'].casefold()}"
    return None


def _actor_event(prefix, modal):
    """Keep the grammatical actor separate from a preceding event."""
    actor = None
    event = prefix.strip(" ,")
    # A dative in an event can denote the recipient. Accept a dative actor
    # only in its own clause or immediately before an unqualified modal.
    personal = (
        modal.raw.lower()
        .removeprefix("не ")
        .startswith(("обязан", "не обязан", "долж", "вправе", "может"))
    )
    chunk, comma, remaining = prefix.rpartition(",")
    before, _, last = remaining.strip().rpartition(" ")
    case = "nomn" if personal else "datv"
    if last and (personal or not before):
        for form in _forms(last):
            if form.tag.POS == "NOUN" and form.tag.case == case:
                actor = form.normal_form
                event = (chunk if comma else before).strip()
                if comma and before:
                    return None, None
                break
    return actor, event


def _procedure_parts(text, modal, heads):
    """Read exactly one nominalized action or infinitive and its arguments."""
    before = text[: modal.start].strip()
    after = text[modal.end :].strip().rstrip(".!").strip()
    # Postfix obligatory/omission forms put the action before the modal.
    passive = re.fullmatch(
        r"(?:выполняться|проводиться|осуществляться)(?:\s+(.+))?",
        after,
        re.I,
    )
    if passive and (not passive[1] or _event_key(passive[1])):
        after = passive[1] or ""
    trailing_event = ""
    if _event_key(after):
        trailing_event, after = after, ""
    side = after or before
    for head in _WORD.finditer(side):
        forms = _forms(head[0])
        form = next(
            (
                p
                for p in forms
                if p.tag.POS in {"NOUN", "INFN"}
                and p.normal_form.replace("ё", "е") in heads
            ),
            None,
        )
        if form is None:
            continue
        lead = side[: head.start()].strip()
        if after and lead.casefold() not in {
            "",
            "выполнить",
            "провести",
            "выполнять",
            "проводить",
            "произвести",
            "осуществить",
        }:
            continue
        prefix = before if after else lead
        actor, event = _actor_event(prefix, modal)
        if event is None or (event and not _event_key(event)):
            continue
        if trailing_event:
            if event:
                continue
            event = trailing_event
        tail = side[head.end() :].strip()
        trailing = re.search(r"\s+((?:после|перед|при)\s+.+)$", tail, re.I)
        if trailing:
            if event or not _event_key(trailing[1]):
                continue
            tail, event = tail[: trailing.start()], trailing[1]
        if not after:
            tail = re.sub(
                r"\s+(?:выполняется|проводится)$", "", tail, flags=re.I
            )
        words = tail.split()
        if not words or not all(_WORD.fullmatch(w) for w in words):
            continue
        if not all(
            w.casefold() in {"в", "на", "из", "к", "для", "с"}
            or _forms(w)[0].tag.POS in {"NOUN", "ADJF", "PRTF"}
            or bool(re.search(r"\d", w))
            for w in words
        ):
            continue
        obj = (
            _genitive_argument(words)
            if form.tag.POS == "INFN"
            else tail.casefold()
        )
        if obj:
            name = heads[form.normal_form.replace("ё", "е")]
            return f"{name} {obj}", obj, actor, event
    return None


def identify_procedure(text, base, modal, parents, heads):
    """Populate claims only if the action, arguments and condition are read."""
    if not modal.explicit:
        return False
    parts = _procedure_parts(text, modal, heads)
    if not parts:
        return False
    action, obj, actor, event = parts
    scope = base["scope"]
    events = [event] if event else []
    for parent in parents:
        inherited = parent_event(parent)
        if inherited:
            events.append(inherited)
        elif (
            _UNINTERPRETED_HEADING.search(parent)
            and parent not in scope["raw"]
        ):
            scope.setdefault("unresolved", []).append(parent)
            scope["raw"].append(parent)
    for raw in events:
        phase = _event_key(raw)
        if not phase:
            return False
        kind = "mode" if _MODE.fullmatch(raw) else "phase"
        for field, value in ((kind, phase), ("raw", raw)):
            if value not in scope.setdefault(field, []):
                scope[field].append(value)
    entity = actor or base["entity"] or obj
    base.update(
        entity=entity,
        entity_key=entity.casefold(),
        attribute=action,
        attribute_key=action,
        action=action,
    )
    return True


def named_delegation(raw):
    match = _NAMED_DELEGATION.fullmatch(raw.strip())
    if not match:
        return None
    kind, noun = _DOCUMENT_NAMES[match["doc"].casefold()]
    return (
        kind,
        noun + " " + match["title"].strip().casefold(),
        match["mode"].casefold(),
    )


def attach_named_delegations(source, pieces):
    """Attach a following exception sentence to its stated obligation."""
    result = []
    for left, right, fields in pieces:
        parent = result[-1] if result else None
        declared = named_delegation(source[left:right])
        if declared and parent and len(parent[2]) == 1:
            start, end, (requirement,) = parent
            gap = source[end:left]
            if (
                requirement["extraction_method"] == PROCEDURE_METHOD
                and requirement["modality"]["force"] == "must"
                and not requirement["scope"].get("delegation")
                and gap.isspace()
                and gap.count("\n") <= 1
            ):
                kind, _, _ = declared
                requirement["scope"]["delegation"] = {
                    "raw": source[left:right],
                    "to_doc_types": [kind],
                }
                result[-1] = (start, right, [requirement])
                continue
        result.append((left, right, fields))
    return result
