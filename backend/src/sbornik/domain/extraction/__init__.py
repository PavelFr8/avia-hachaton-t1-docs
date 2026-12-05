"""Deterministic claim extraction from parsed document blocks."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
import re
from typing import Any, TYPE_CHECKING

from razdel import sentenize
import yaml

from sbornik.domain.extraction.context import (
    ContextLexicon,
    load_context_lexicon,
    recognize_context,
)
from sbornik.domain.extraction.measurements import (
    accepted_rows,
    difference_limit,
)
from sbornik.domain.extraction.modality import (
    compile_modality_rules,
    find_modality,
    ModalityRules,
)
from sbornik.domain.extraction.numeric import (
    compile_numeric_rules,
    find_quantities,
    NumericRules,
)
from sbornik.domain.extraction.procedures import (
    identify_check,
    term_definition,
)
from sbornik.domain.extraction.storage_directions import storage_directions
from sbornik.domain.extraction.surnames import surname_errors, SURNAME_METHOD
from sbornik.domain.extraction.worksheets import worksheet_quantities

if TYPE_CHECKING:
    from sbornik.domain.models import Claim, ParsedDocument
    from sbornik.domain.ports import LLMGateway


@dataclass(frozen=True)
class Lexicons:
    context: ContextLexicon
    numeric: NumericRules
    modality: ModalityRules
    patterns: dict[str, re.Pattern[str]]


def load_lexicons(path: Path) -> Lexicons:
    """Load lexicon files once, before extracting any documents."""

    def read(name: str) -> dict[str, Any]:
        return yaml.safe_load((path / name).read_text(encoding="utf-8"))

    patterns = read("claims.yaml")
    reader = read("txt_reader.yaml")["patterns"]
    for key in ("body_supersedes", "revoke_directive"):
        patterns[key] = reader[key]
    return Lexicons(
        context=load_context_lexicon(path / "context.yaml"),
        numeric=compile_numeric_rules(read("units.yaml")),
        modality=compile_modality_rules(read("modality.yaml")),
        patterns={
            name: re.compile(pattern, re.IGNORECASE)
            for name, pattern in patterns.items()
        },
    )


def _references(text: str, pattern: re.Pattern[str]) -> list[dict[str, Any]]:
    return [
        {
            "designation": match["designation"],
            "edition": match["edition"],
            "raw": match[0],
        }
        for match in pattern.finditer(text)
    ]


def _source_date(raw: str) -> date | None:
    fmt = "%d.%m.%Y" if "." in raw else "%Y-%m-%d"
    try:
        return datetime.strptime(raw, fmt).date()
    except ValueError:
        return None


def _replacement_fields(text, lexicons, *, header):
    pattern = "header_supersedes" if header else "body_supersedes"
    replacement = lexicons.patterns[pattern].match(text)
    if replacement is None:
        return []
    value = replacement["value"].strip()
    reference = lexicons.patterns["replacement_reference"].match(value)
    references = _references(value, lexicons.patterns["reference_edition"])
    if reference:
        entry = dict(reference.groupdict(), raw=reference[0])
        if entry["date"]:
            entry["date"] = _source_date(entry["date"])
        references = [entry]
    return [
        {
            "kind": "metadata",
            "value": {"kind": "text", "text": value, "raw": text},
            "references": references,
            "extraction_method": f"rule:{pattern}",
        }
    ]


def _edition_order(text, patterns):
    effective = patterns["edition_effective"].match(text)
    if effective:
        raw = effective["leading_date"] or effective["trailing_date"]
        if not raw:
            return []
        fields = {
            "attribute": "дата введения редакции",
            "references": [
                {
                    "designation": effective["designation"],
                    "edition": effective["edition"],
                    "raw": effective[0],
                }
            ],
            "extraction_method": "rule:edition_effective",
        }
    else:
        exception = patterns["edition_exception"].match(text)
        if not exception:
            return []
        raw = exception["date"]
        fields = {
            "attribute": "срок сохранения отдельных положений",
            "scope": {"exception": exception["scope"], "raw": [exception[0]]},
            "extraction_method": "rule:edition_exception",
        }
    value = _source_date(raw)
    if value is None:
        return []
    return [
        dict(
            fields,
            kind="metadata",
            dimension="date",
            value={"kind": "date", "date_value": value, "raw": raw},
        )
    ]


def _requirement_fields(
    text: str, parents: tuple[str, ...], lexicons: Lexicons, cell_values=()
) -> list[dict[str, Any]]:
    patterns = lexicons.patterns
    designation = patterns["assigned_designation"].fullmatch(text)
    if designation:
        return [
            {
                "kind": "requirement",
                "entity": designation["entity"],
                "entity_key": designation["entity"].casefold(),
                "attribute": "обозначение",
                "attribute_key": "обозначение",
                "value": {
                    "kind": "text",
                    "raw": designation["code"],
                    "text": designation["code"],
                },
                "extraction_method": "rule:assigned_designation",
            }
        ]
    order = _edition_order(text, patterns)
    if order:
        return order
    revoked = patterns["revoke_directive"].search(text)
    if revoked:
        ref = dict(revoked.groupdict(), raw=revoked[0])
        if ref["date"]:
            ref["date"] = _source_date(ref["date"])
        return [
            {
                "kind": "metadata",
                "references": [ref],
                "value": {
                    "kind": "text",
                    "raw": text,
                    "text": ref["designation"],
                },
                "extraction_method": "rule:revoke_directive",
            }
        ]
    replacement = _replacement_fields(text, lexicons, header=False)
    if replacement:
        return replacement
    in_glossary = any(
        patterns["definition_section"].search(item) for item in parents
    )
    definition = term_definition(text, patterns, in_glossary)
    if definition and (
        in_glossary or not find_quantities(text, rules=lexicons.numeric)
    ):
        term, value = definition
        return [
            {
                "kind": "definition",
                "term": term,
                "value": {"kind": "text", "text": value, "raw": text},
                "extraction_method": (
                    "rule:definition_dash"
                    if in_glossary
                    else "rule:definition"
                ),
            }
        ]

    context = recognize_context(text, parents, lexicon=lexicons.context)
    clause_refs = list(patterns["clause_edition_reference"].finditer(text))
    references = [
        {"designation": m["designation"], "edition": m["edition"], "raw": m[0]}
        for m in clause_refs
    ]
    for match in patterns["reference_edition"].finditer(text):
        if not any(a.start() <= match.start() < a.end() for a in clause_refs):
            references.append(dict(match.groupdict(), raw=match[0]))
    base = {
        "entity": context.entity,
        "entity_key": context.entity_key,
        "attribute": context.attribute,
        "attribute_key": context.attribute_key,
        "action": context.action,
        "scope": context.scope,
        "references": references,
    }
    deadline = patterns["deadline"].search(text)
    if deadline:
        raw = deadline["date"]
        value = _source_date(raw)
        if value is None:
            return []
        return [
            dict(
                base,
                kind="quantity",
                dimension="date",
                value={"kind": "date", "date_value": value, "raw": raw},
                extraction_method="rule:deadline",
            )
        ]
    quantities = find_quantities(
        text, rules=lexicons.numeric, excluded=context.excluded_spans
    )
    quantities.extend(cell_values)
    if quantities and not patterns["compound_schedule"].search(text):
        return [
            dict(
                base,
                kind="quantity",
                dimension=item.dimension,
                value=item.constraint_fields(),
                extraction_method=f"rule:{item.rule_id}",
            )
            for item in quantities
        ]

    reference = patterns["value_by_reference"].search(text)
    if reference and base["references"] and context.attribute:
        return [
            dict(
                base,
                kind="quantity",
                value={
                    "kind": "text",
                    "text": reference[0],
                    "raw": reference[0],
                },
                extraction_method="rule:value_by_reference",
            )
        ]
    if base["references"]:
        return [
            dict(
                base,
                kind="reference",
                extraction_method="rule:reference_edition",
            )
        ]

    if quantities:
        return [
            dict(
                base,
                kind="requirement",
                warnings=["compound_schedule_unresolved"],
                extraction_method="rule:compound_schedule",
            )
        ]

    modality = find_modality(text, rules=lexicons.modality)
    if modality:
        identify_check(text, base)
        return [
            dict(
                base,
                kind="requirement",
                modality=modality.modality_fields(),
                extraction_method=f"rule:{modality.rule_id}",
            )
        ]

    plain = patterns["plain_value"].search(text)
    if plain and context.attribute and not context.excluded_spans:
        return [
            dict(
                base,
                kind="quantity",
                value={
                    "kind": "text",
                    "text": plain["value"],
                    "raw": plain["value"],
                },
                extraction_method="rule:plain_value",
            )
        ]
    return []


# Razdel treats a unit abbreviation as internal punctuation even before the
# next sentence. Mark only the segmentation view and keep source offsets.
_UNIT_SENTENCE_END = re.compile(
    r"(\d\s*(?:л\.\s*ч|мес|сут|мин|сек|ч))\.(?=\s+[А-ЯЁ][а-яё]{2,}\b)"
)


def _pieces(text: str, offset: int) -> Iterator[tuple[int, int, str]]:
    view = _UNIT_SENTENCE_END.sub(r"\1!", text)
    for sentence in sentenize(view):
        # Semicolons commonly separate independently measured properties.
        original = text[sentence.start : sentence.stop]
        for part in re.finditer(r"[^;]+", original):
            raw = part[0]
            value = raw.strip()
            if value:
                left = offset + sentence.start + part.start()
                left += len(raw) - len(raw.lstrip())
                yield left, left + len(value), value


def extract_claim_payloads(
    parsed: dict[str, Any], lexicons: Lexicons
) -> list[dict[str, Any]]:
    """Return claim fields with exact source slices, before validation."""
    source = parsed["source_text"]
    doc_id = parsed["document"]["doc_id"]
    document_number = int(doc_id.removeprefix("DOC-"))
    clauses = parsed["clauses"]
    # Numbering can restart in an annex. Bind parents in reading order.
    previous = {}
    ancestors = []
    for clause in clauses:
        parent = previous.get(clause["parent_id"])
        chain = (parent[0], *parent[1]) if parent else ()
        ancestors.append(chain)
        title = (
            clause["title"]
            or source[clause["start"] : clause["end"]].split("\n", 1)[0]
        )
        previous[clause["clause_id"]] = (title, chain)
    starts = [clause["start"] for clause in clauses]
    block_starts = [block["start"] for block in parsed["blocks"]]
    document_context = [
        source[block["start"] : block["end"]]
        for block in parsed["blocks"]
        if block["kind"] == "header_field"
        and lexicons.patterns["document_applicability"].match(
            source[block["start"] : block["end"]]
        )
    ]
    claims: list[dict[str, Any]] = []
    worksheet_values = (
        worksheet_quantities(parsed, lexicons.numeric)
        if parsed["document"]["format"] == "xlsx"
        else {}
    )

    for block in parsed["blocks"]:
        start, end = block["start"], block["end"]
        text = source[start:end]
        is_header = block["kind"] == "header_field"
        index = bisect_right(starts, start) - 1
        clause = clauses[index] if index >= 0 else None
        if clause is not None and start >= clause["end"]:
            clause = None
        parents = list(ancestors[index]) if clause else []
        if clause and clause["title"] and start > clause["start"]:
            parents.insert(0, clause["title"])
        context = tuple(parents + document_context)
        if is_header:
            pieces = [
                (start, end, _replacement_fields(text, lexicons, header=True))
            ]
        else:
            cell_values = worksheet_values.get(block["line"], ())
            if cell_values:
                fields = _requirement_fields(
                    text, context, lexicons, cell_values
                )
                pieces = [(start, end, fields)]
            else:
                pieces = [
                    (
                        left,
                        right,
                        _requirement_fields(fragment, context, lexicons),
                    )
                    for left, right, fragment in _pieces(text, start)
                ]
            pieces.extend(accepted_rows(source, start, end, lexicons.numeric))
            pieces.extend(
                storage_directions(
                    source, start, end, clause["start"] if clause else start
                )
            )
        for (left, right), correction in surname_errors(text):
            pieces.append(
                (
                    start + left,
                    start + right,
                    [
                        {
                            "kind": "metadata",
                            "attribute": "регистр фамилии",
                            "value": {
                                "kind": "text",
                                "raw": text[left:right],
                                "text": correction,
                            },
                            "extraction_method": SURNAME_METHOD,
                        }
                    ],
                )
            )
        for left, right, fields_list in pieces:
            anchor = block
            if left < start:
                anchor = parsed["blocks"][bisect_right(block_starts, left) - 1]
            if not is_header:
                limit = difference_limit(source[left:right], lexicons.numeric)
                if limit is not None:
                    fields_list.append(limit)
            for fields in fields_list:
                position = fields.pop("table_position", None)
                # Pair the document and local indices without global state.
                diagonal = document_number - 1 + len(claims)
                claim_number = diagonal * (diagonal + 1) // 2 + document_number
                claims.append(
                    dict(
                        fields,
                        claim_id=f"CLM-{claim_number:04d}",
                        doc_id=doc_id,
                        span={
                            "doc_id": doc_id,
                            "clause": (
                                "header"
                                if is_header
                                else (
                                    clause["clause_id"] if clause else position
                                )
                            ),
                            "clause_label": (
                                "шапка документа"
                                if is_header
                                else (
                                    clause["label"]
                                    if clause
                                    else (
                                        f"позиция {position}"
                                        if position
                                        else ""
                                    )
                                )
                            ),
                            "page": anchor.get("page"),
                            "line": anchor["line"]
                            + source.count("\n", anchor["start"], left),
                            "start": left,
                            "end": right,
                            "quote": source[left:right],
                        },
                        extraction_confidence=0.85,
                    )
                )
    return claims


def extract_claims(
    parsed: ParsedDocument,
    lexicons: Lexicons,
    llm: LLMGateway | None,
) -> list[Claim]:
    """Extract claim models using the shared contract."""
    from sbornik.domain.models import Claim

    return [
        Claim.model_validate(payload)
        for payload in extract_claim_payloads(parsed.model_dump(), lexicons)
    ]
