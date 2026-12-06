"""Recognize statements that revoke an entire numbered directive."""

from collections import defaultdict
import re

from razdel import sentenize

from sbornik.domain.extraction.dates import DATE

_LIMITED = re.compile(
    r"\b(?:в\s+части|частичн\w*|только\s+для|за\s+исключением|кроме|"
    r"если|в\s+случае|при\s+условии|предлага\w*|планиру\w*|проект\w*|"
    r"рекоменду\w*|запрещ\w*|нельзя|рассмотреть\s+возможность|"
    r"с\s+(?!выходом\b|\d{2}\.\d{2}\.\d{4}\b)момента|"
    r"по\s+истечении|после|через\s+\w+\s+(?:дн\w*|месяц\w*))\b",
    re.I,
)
_ON_ISSUE = re.compile(
    r"\b(?:с\s+(?:момента|даты)|со\s+дня)\s+(?:издания|выпуска|выхода)\s+"
    r"(?:настоящей|данной|этой)\s+директивы(?:\s+л[её]тной\s+годности)?\b",
    re.I,
)
_ENDS = re.compile(
    r"\b(?:директива\s+л[её]тной\s+годности|ДЛГ)\s+"
    r"(?:(?:[а-яa-z-]+\s+){1,3})?(?:№|No)\s*"
    r"(?P<designation>\d{4}(?:[-‑–][\w]+){2,})"
    rf"(?:\s+от\s+(?P<date>{DATE})(?:\s+год[а.]?)?)?\s+"
    r"(?:прекращает\s+(?:сво[её]\s+)?действие|утрачивает\s+силу)\b",
    re.I,
)
_FOLLOW = re.compile(
    r"\b(?P<modal>необходимо|надлежит|следует|долж(?:ен|на|но|ны))\s+"
    r"руководствоваться\s+"
    r"(?:[\w-]+\s+){0,5}?директивой\s+л[её]тной\s+годности\s+"
    r"(?:AD\s*|№\s*)(?P<designation>\d{4}(?:[-‑–][\w]+){2,})\b",
    re.I,
)
_SCHEDULED = re.compile(r"\bс\s+(\d{2}\.\d{2}\.\d{4})\b", re.I)


_ANSAT = re.compile(
    r"(?<!\w)[AА][HН][CС][AА][TТ](?:[-‑–][CС]?[KК])?(?=-|,|\s|$)"
)
_PRINTED_ID = re.compile(r"(?:№|N[eo°])\s*(\d{4}[-‑–][\w., ‑–-]+?)\s*$", re.I)


def canonical_directive_id(value):
    # The Cyrillic model Ансат is also printed with Latin lookalike glyphs.
    table = str.maketrans("AHCTK", "АНСТК")
    return _ANSAT.sub(lambda match: match[0].translate(table), value)


def directive_identity(text, document):
    raw = _PRINTED_ID.search(text)
    identifier = document.get("designation")
    if (
        not raw
        or not re.fullmatch(
            r"директива\s+л[её]тной\s+год[ни]ости",
            document.get("title") or "",
            re.I,
        )
        or canonical_directive_id(raw[1]) != identifier
    ):
        return []
    return [
        {
            "kind": "metadata",
            "value": {"kind": "text", "raw": raw[1], "text": identifier},
            "extraction_method": "rule:directive_identity",
        }
    ]


def revoked_directive(text, patterns):
    for pattern in (
        patterns["revoke_directive"],
        patterns["directive_revoked"],
        _ENDS,
    ):
        match = pattern.search(text)
        if not match:
            continue
        if _LIMITED.search(_ON_ISSUE.sub("", text)) or re.search(
            r"\bне\s+$", text[: match.start()], re.I
        ):
            return None
        if re.search(r"\bс\s+\d", text, re.I) and not _SCHEDULED.search(text):
            return None
        tail = text[match.end() :].lstrip()
        if _CAUSE.match(tail) and _QUALIFIER.search(tail):
            return None
        if re.match(r"^(?:для|при|с)\b", tail, re.I) and not _SCHEDULED.match(
            tail
        ):
            return None
        return match
    return None


# Match only identifiers governed by the same revocation verb. Do not
# treat references elsewhere in the paragraph as a list of repealed acts.
_DIRECTIVE = (
    r"(?:директив[а-яё]*(?:\s+л[её]тной\s+годности)?(?:\s*\(ДЛГ\))?|ДЛГ)"
)
_MARK = r"(?:№|N[eo°])"
_CODE = r"\d{4}[-‑–][\w]+(?:[.\-/‑–][\w]+)+(?![\w/‑–-])"
_ENTRY = re.compile(
    rf"(?:{_DIRECTIVE}\s+)?(?:от\s+(?P<before>{DATE})(?:\s*г(?:ода|\.)?)?\s*)?"
    rf"(?:{_MARK}\s*)?(?P<designation>{_CODE})"
    rf"(?:\s+от\s+(?P<after>{DATE})(?:\s*г(?:ода|\.)?)?)?",
    re.I,
)
_ENTRIES = re.compile(
    rf"(?P<head>(?:считать|признать)\s+утративш\w+\s+силу|"
    rf"отменить|отменяет\s+действие|прекратить\s+действие|действие)\s+"
    rf"(?:следующ\w+\s+)?{_DIRECTIVE}\s*[:\-]?\s*(?P<items>.+)",
    re.I | re.S,
)
_END_ACTION = re.compile(
    r"\s+(?:прекратить|прекращается|отменить|отменяется)\b", re.I
)
_CAUSE = re.compile(r"в\s+связи\s+с(?:о)?\s+\S", re.I)
_QUALIFIER = re.compile(
    r"\b(?:для|при|до|начиная|когда|пока|по\s+мере|в\s+отношении|"
    r"на\s+период|с(?=\s+\d))\b",
    re.I,
)
_JOIN = re.compile(r"\s*(?:[,;]\s*(?:и\s+)?|\s+и\s+|\n\s*[-–—]\s*)")


_REVERSED = re.compile(
    rf"\bдирективу(?:\s+л[её]тной\s+годности)?\s+"
    rf"(?P<items>{_MARK}\s*{_CODE}(?:\s+от\s+{DATE}(?:\s*г(?:ода|\.)?)?)?)"
    r"\s+(?:считать|признать)\s+утратившей\s+силу\.?\s*$",
    re.I,
)
_SEPARATE_ACTION = re.compile(
    r"\s+и\s+(?:является\s+дополнением|(?:дополняет|изменяет|сохраняет)\b)",
    re.I,
)
_ISSUE_TRIGGER = re.compile(
    rf"\bс\s+выходом\s+{_DIRECTIVE}\s+{_MARK}\s*(?P<code>{_CODE})",
    re.I,
)


def issue_trigger(text):
    match = _ISSUE_TRIGGER.search(text)
    return match["code"] if match else None


def _list_references(text):
    if _LIMITED.search(_ON_ISSUE.sub("", text)):
        return []
    match = _REVERSED.search(text) or _ENTRIES.search(text)
    if not match or re.search(
        r"\b(?:не|предлагали|предложили)\s*$", text[: match.start()], re.I
    ):
        return []
    items = match["items"]
    action = (match.groupdict().get("head") or "").casefold()
    if action == "действие":
        end = _END_ACTION.search(items)
        if not end:
            return []
        tail = items[end.end() :].strip(" .")
        if tail and not (
            _ON_ISSUE.fullmatch(tail)
            or _SCHEDULED.fullmatch(tail)
            or (_CAUSE.match(tail) and not _QUALIFIER.search(tail))
        ):
            return []
        items = items[: end.start()].rstrip(" ,")
    else:
        if action == "отменяет действие":
            items = _SEPARATE_ACTION.split(items, maxsplit=1)[0]
        items = re.sub(
            r"\s+с\s+\d{2}\.\d{2}\.\d{4}\s*\.?$", "", items, flags=re.I
        )
    items = items.strip().rstrip(".; ")
    found = []
    pos = 0
    while pos < len(items):
        entry = _ENTRY.match(items, pos)
        if not entry or (entry["before"] and entry["after"]):
            return []
        found.append(
            {
                "designation": entry["designation"],
                "date": entry["before"] or entry["after"],
                "raw": entry[0],
            }
        )
        pos = entry.end()
        if pos == len(items):
            break
        separator = _JOIN.match(items, pos)
        if not separator:
            return []
        pos = separator.end()
    return found


def revoked_references(text, patterns):
    refs = _list_references(text)
    if refs:
        return refs
    match = revoked_directive(text, patterns)
    if not match:
        return []
    return [dict(match.groupdict(), raw=match[0])]


def scheduled_date(text):
    date = _SCHEDULED.search(text)
    return date[1] if date else None


def issue_condition(text):
    match = _ON_ISSUE.search(text)
    return match[0] if match else None


def directive_requirement(text):
    match = _FOLLOW.search(text)
    if not match:
        return []
    prefix = text[: match.start()].strip()
    if re.search(r"\bне$", prefix, re.I):
        return []
    condition = prefix if re.match(r"^при\s+", prefix, re.I) else None
    identifier = match["designation"]
    return [
        {
            "kind": "requirement",
            "entity": "директива летной годности",
            "attribute": "применяемая директива",
            "action": "руководствоваться",
            "modality": {
                "force": (
                    "should"
                    if match["modal"].casefold() == "следует"
                    else "must"
                ),
                "raw": match["modal"],
            },
            "value": {"kind": "text", "raw": match[0], "text": identifier},
            "references": [{"designation": identifier, "raw": match[0]}],
            "scope": {"raw": [condition]} if condition else {},
            "extraction_method": "rule:directive_requirement",
        }
    ]


def _old_work_links(parsed, stop_pattern):
    links = set()
    if not parsed.document.supersedes:
        return links
    for block in parsed.blocks:
        text = parsed.source_text[block.start : block.end]
        if "выполнять" not in text.casefold():
            continue
        for sentence in sentenize(text):
            # Older uploads treated a matching prefix as a document repeal,
            # even if a qualification followed the stop-work instruction.
            stop = stop_pattern.match(sentence.text)
            if stop:
                links.add(stop["designation"])
    return links


def apply_directive_links(parsed_documents, claims, stop_pattern):
    """Refresh automatically extracted links only for the current run."""
    revoked = defaultdict(list)
    declared = defaultdict(set)
    for claim in claims:
        if claim.extraction_method == "rule:revoke_directive":
            revoked[claim.doc_id].extend(
                ref.designation for ref in claim.references
            )
        elif claim.extraction_method in {
            "rule:header_supersedes",
            "rule:body_supersedes",
        }:
            declared[claim.doc_id].add(claim.value.text)
            declared[claim.doc_id].update(
                ref.designation for ref in claim.references
            )
    result = []
    for parsed in parsed_documents:
        doc = parsed.document
        if not doc.metadata_edited:
            obsolete = (
                _old_work_links(parsed, stop_pattern) - declared[doc.doc_id]
            )
            if obsolete or revoked[doc.doc_id]:
                links = [
                    code for code in doc.supersedes if code not in obsolete
                ]
                for code in revoked[doc.doc_id]:
                    if code not in links:
                        links.append(code)
                if links != doc.supersedes:
                    doc = doc.model_copy(update={"supersedes": links})
        result.append(doc)
    return result
