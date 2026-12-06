"""Deterministic claim extraction from parsed document blocks."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, TYPE_CHECKING

from razdel import sentenize
import yaml

from sbornik.domain.extraction.aircraft_serials import serial_scope_records
from sbornik.domain.extraction.authority import authority_statements
from sbornik.domain.extraction.context import (
    ContextLexicon,
    load_context_lexicon,
    recognize_context,
)
from sbornik.domain.extraction.dates import source_date
from sbornik.domain.extraction.directives import (
    directive_identity,
    directive_requirement,
    issue_condition,
    revoked_references,
    scheduled_date,
)
from sbornik.domain.extraction.edition_dates import (
    edition_declaration,
    edition_transition,
    pinned_editions,
)
from sbornik.domain.extraction.flight_schedules import (
    merge_schedules,
    schedule_records,
)
from sbornik.domain.extraction.infinitives import (
    operative_infinitive,
    operative_sections,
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
from sbornik.domain.extraction.named_quantities import (
    explicit_item_count,
    item_allocation,
    parent_variant,
    PART_COUNT,
    quantity_subject,
)
from sbornik.domain.extraction.nominal_obligations import (
    attach_named_delegations,
    event_evidence,
    identify_procedure,
    PROCEDURE_METHOD,
    verb_action,
)
from sbornik.domain.extraction.numeric import (
    compile_numeric_rules,
    find_quantities,
    NumericRules,
)
from sbornik.domain.extraction.observations import observed_property
from sbornik.domain.extraction.passenger_services import (
    merge_passenger_services,
)
from sbornik.domain.extraction.passenger_terms import passenger_term_fields
from sbornik.domain.extraction.printed_edition import printed_edition_claim
from sbornik.domain.extraction.procedures import (
    identify_check,
    term_definition,
)
from sbornik.domain.extraction.quantity_headings import merge_quantity_headings
from sbornik.domain.extraction.storage_directions import (
    equal_authority_statements,
    storage_directions,
)
from sbornik.domain.extraction.surnames import surname_errors, SURNAME_METHOD
from sbornik.domain.extraction.worksheets import (
    worksheet_quantities,
    worksheet_surnames,
)
from sbornik.domain.text import first_line, line_breaks

if TYPE_CHECKING:
    from sbornik.domain.models import Claim, ParsedDocument
    from sbornik.domain.ports import LLMGateway


@dataclass(frozen=True)
class Lexicons:
    context: ContextLexicon
    numeric: NumericRules
    modality: ModalityRules
    patterns: dict[str, re.Pattern[str]]
    procedure_heads: dict[str, str]


def load_lexicons(path: Path) -> Lexicons:
    """Load lexicon files once, before extracting any documents."""

    def read(name: str) -> dict[str, Any]:
        return yaml.safe_load((path / name).read_text(encoding="utf-8"))

    patterns = read("claims.yaml")
    reader = read("txt_reader.yaml")["patterns"]
    for key in (
        "body_supersedes",
        "revoke_directive",
        "directive_revoked",
        "directive_works_stopped",
    ):
        patterns[key] = reader[key]
    modality = read("modality.yaml")
    return Lexicons(
        context=load_context_lexicon(path / "context.yaml"),
        numeric=compile_numeric_rules(read("units.yaml")),
        modality=compile_modality_rules(modality),
        procedure_heads={
            word.replace("ё", "е"): noun
            for noun, verbs in modality["procedures"].items()
            for word in (noun, *verbs)
        },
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
            entry["date"] = source_date(entry["date"])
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
    value = source_date(raw)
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


def _directive_fields(text, refs, *, stop_work=None):
    for ref in refs:
        if ref["date"]:
            ref["date"] = source_date(ref["date"])
            if ref["date"] is None:
                return []
    value = {
        "kind": "text",
        "raw": text,
        "text": ", ".join(ref["designation"] for ref in refs),
    }
    start_date = scheduled_date(text)
    if start_date:
        activation = source_date(start_date)
        if activation is None:
            return []
        value = {"kind": "date", "date_value": activation, "raw": start_date}
    condition = issue_condition(text)
    attribute = "прекращение действия директивы" if condition else None
    scope = {"raw": [condition]} if condition else {}
    if stop_work:
        attribute = "прекращение работ по директиве"
        if stop_work["aircraft"]:
            scope = {"aircraft": [stop_work["aircraft"]]}
    return [
        {
            "kind": "metadata",
            "attribute": attribute,
            "scope": scope,
            "references": refs,
            "value": value,
            "extraction_method": (
                "rule:stop_directive_work"
                if stop_work
                else "rule:revoke_directive"
            ),
        }
    ]


def _requirement_fields(
    text: str,
    parents: tuple[str, ...],
    lexicons: Lexicons,
    cell_values=(),
    previous="",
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
    order = edition_declaration(text) or _edition_order(text, patterns)
    if order:
        return order
    refs = revoked_references(text, patterns)
    if refs:
        return _directive_fields(text, refs)
    stop = patterns["directive_works_stopped"].fullmatch(text.strip(" ."))
    if stop:
        ref = dict(
            designation=stop["designation"], date=stop["date"], raw=stop[0]
        )
        return _directive_fields(text, [ref], stop_work=stop)
    reference_requirement = directive_requirement(text)
    if reference_requirement:
        return reference_requirement
    replacement = _replacement_fields(text, lexicons, header=False)
    if replacement:
        return replacement
    in_glossary = any(
        patterns["definition_section"].search(item) for item in parents
    )
    definition = term_definition(text, patterns, in_glossary)
    if definition and (
        definition[3] != "rule:definition"
        or not find_quantities(text, rules=lexicons.numeric)
    ):
        term, value, scope, method = definition
        return [
            {
                "kind": "definition",
                "term": term,
                "entity": term,
                "entity_key": term,
                "attribute": "определение",
                "attribute_key": "определение",
                "scope": {"raw": [scope]} if scope else {},
                "value": {"kind": "text", "text": value, "raw": text},
                "extraction_method": method,
            }
        ]

    context = recognize_context(text, parents, lexicon=lexicons.context)
    clause_refs = list(patterns["clause_edition_reference"].finditer(text))
    references = [
        {"designation": m["designation"], "edition": m["edition"], "raw": m[0]}
        for m in clause_refs
    ]
    for match in pinned_editions(text):
        references.append(
            dict(
                designation=match["designation"],
                edition=match["edition"],
                raw=match["raw"],
            )
        )
        clause_refs.append(match)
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
        value = source_date(raw)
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
    if not quantities:
        count = explicit_item_count(text, base, lexicons.numeric.units)
        if count is None:
            count = item_allocation(text, base, lexicons.numeric.number_words)
        if count:
            return [count]
    count_attribute, _, noun = (context.attribute_key or "").partition(" ")
    if not quantities and count_attribute in {"число", "количество"}:
        count = re.search(
            r"\bсоставля(?:ет|ть)\s+(?:ровно\s+)?(\d+)\s*[.]?$", text
        )
        if count:
            value = int(count[1])
            unit = lexicons.numeric.units.get(noun)
            if unit is not None and unit.dimension != "count":
                unit = None
            return [
                dict(
                    base,
                    kind="quantity",
                    dimension="count",
                    value={
                        "kind": "exact",
                        "low": value,
                        "high": value,
                        "base_low": value,
                        "base_high": value,
                        "base_unit": unit.base_unit if unit else "count",
                        "unit": unit.symbol if unit else None,
                        "raw": count[1],
                    },
                    extraction_method="rule:explicit_count",
                )
            ]
    if quantities and not patterns["compound_schedule"].search(text):
        return [
            dict(
                base,
                kind="quantity",
                dimension=item.dimension,
                value=item.constraint_fields(),
                extraction_method=f"rule:{item.rule_id}",
            )
            | (
                (
                    quantity_subject(text, item, context)
                    | observed_property(text, previous, item)
                )
                if len(quantities) == 1
                else {}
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
        method = f"rule:{modality.rule_id}"
        if identify_procedure(
            text, base, modality, parents, lexicons.procedure_heads
        ):
            method = PROCEDURE_METHOD
        elif not base["action"]:
            base["action"] = verb_action(text, modality)
        return [
            dict(
                base,
                kind="requirement",
                modality=modality.modality_fields(),
                extraction_method=method,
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


# Handbooks often put another tool's specification in square brackets. Keep
# bibliographic brackets in the surrounding quotation.
_NESTED_LIMIT = re.compile(
    r"\[(?=[^\[\]]{1,140}?\b(?:не (?:более|менее|выше|ниже)|"
    r"at (?:most|least))\s+\d)([^\[\]]+)(?:\]|$)",
    re.I,
)


def _property_parts(text):
    start = 0
    for match in _NESTED_LIMIT.finditer(text):
        yield start, text[start : match.start()]
        yield match.start(1), match[1]
        start = match.end()
    yield start, text[start:]


def _pieces(text: str, offset: int) -> Iterator[tuple[int, int, str]]:
    view = _UNIT_SENTENCE_END.sub(r"\1!", text)
    for sentence in sentenize(view):
        # Semicolons commonly separate independently measured properties.
        original = text[sentence.start : sentence.stop]
        for part in re.finditer(r"[^;]+", original):
            for pos, raw in _property_parts(part[0]):
                value = raw.strip()
                if value:
                    left = offset + sentence.start + part.start() + pos
                    left += len(raw) - len(raw.lstrip())
                    yield left, left + len(value), value


def _extraction_confidence(fields):
    modality = fields.get("modality") or {}
    if not modality.get("explicit", True):
        return 0.85
    if fields["kind"] in {"quantity", "requirement"} and not (
        fields.get("entity")
        and (fields.get("attribute") or fields.get("action"))
    ):
        return 0.85
    return 1.0


def _claim_id(document_number, index):
    # Pair document and local indices without global state.
    diagonal = document_number - 1 + index
    return f"CLM-{diagonal * (diagonal + 1) // 2 + document_number:04d}"


def extract_claim_payloads(
    parsed: dict[str, Any], lexicons: Lexicons
) -> list[dict[str, Any]]:
    """Return claim fields with exact source slices, before validation."""
    source = parsed["source_text"]
    operative = operative_sections(source)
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
        title = clause["title"] or first_line(
            source, clause["start"], clause["end"]
        )
        previous[clause["clause_id"]] = ((title, clause), chain)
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
    worksheet_values = {}
    name_columns = {}
    if parsed["document"]["format"] == "xlsx":
        worksheet_values = worksheet_quantities(parsed, lexicons.numeric)
        name_columns = worksheet_surnames(parsed)

    for block in parsed["blocks"]:
        start, end = block["start"], block["end"]
        text = source[start:end]
        is_header = block["kind"] == "header_field"
        index = bisect_right(starts, start) - 1
        clause = clauses[index] if index >= 0 else None
        if clause is not None and start >= clause["end"]:
            clause = None
        lineage = ancestors[index] if clause else ()
        parents = [title for title, _ in lineage]
        if clause and clause["title"] and start > clause["start"]:
            parents.insert(0, clause["title"])
        context = tuple(parents + document_context)
        transition = edition_transition(text) if not is_header else []
        if transition:
            pieces = [(start, end, transition)]
        elif is_header:
            fields = _replacement_fields(text, lexicons, header=True)
            fields.extend(directive_identity(text, parsed["document"]))
            pieces = [(start, end, fields)]
        else:
            cell_values = worksheet_values.get(block["line"], ())
            listed = (
                revoked_references(text, lexicons.patterns)
                if ";" in text or "\n" in text
                else []
            )
            if len(listed) > 1:
                pieces = [(start, end, _directive_fields(text, listed))]
            elif cell_values:
                fields = _requirement_fields(
                    text, context, lexicons, cell_values
                )
                pieces = [(start, end, fields)]
            else:
                pieces = []
                previous = ""
                for left, right, fragment in _pieces(text, start):
                    fields = passenger_term_fields(
                        source,
                        left,
                        right,
                        clause["start"] if clause else start,
                        lexicons.numeric,
                    ) or _requirement_fields(
                        fragment, context, lexicons, previous=previous
                    )
                    if not fields and clause and operative:
                        fields = operative_infinitive(
                            fragment, left, operative
                        )
                    pieces.append((left, right, fields))
                    previous = fragment
            pieces = attach_named_delegations(source, pieces)
            pieces = merge_schedules(
                source,
                pieces,
                schedule_records(source, start, end, context, lexicons),
            )
            pieces = merge_passenger_services(
                source, pieces, start, end, lexicons
            )
            pieces = merge_quantity_headings(
                source, pieces, start, end, context, lexicons
            )
            pieces.extend(accepted_rows(source, start, end, lexicons.numeric))
            pieces.extend(equal_authority_statements(source, start, end))
            pieces.extend(serial_scope_records(source, start, end))
            pieces.extend(
                storage_directions(
                    source, start, end, clause["start"] if clause else start
                )
            )
        pieces.extend(authority_statements(text, start))
        errors = dict(surname_errors(text))
        errors.update(name_columns.get(block["line"], ()))
        for (left, right), correction in sorted(errors.items()):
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
                if fields["extraction_method"] == PART_COUNT:
                    evidence = event_evidence(
                        parsed, lineage, block_starts, parent_variant
                    )
                    scope = fields["scope"]
                    if evidence:
                        scope["evidence"] = evidence
                        scope.setdefault("raw", []).extend(
                            e["quote"] for e in evidence
                        )
                    elif any(
                        "только" in title.casefold() for title, _ in lineage
                    ):
                        scope.setdefault("unresolved", []).extend(
                            title
                            for title, _ in lineage
                            if "только" in title.casefold()
                        )
                if fields.get("modality") and (
                    not fields.get("entity_key")
                    or fields["extraction_method"] == PROCEDURE_METHOD
                ):
                    evidence = event_evidence(parsed, lineage, block_starts)
                    if evidence:
                        fields.setdefault("scope", {})["evidence"] = evidence
                claims.append(
                    dict(
                        fields,
                        claim_id=_claim_id(document_number, len(claims)),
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
                            + line_breaks(source, anchor["start"], left),
                            "start": left,
                            "end": right,
                            "quote": source[left:right],
                        },
                        extraction_confidence=_extraction_confidence(fields),
                    )
                )
    edition = printed_edition_claim(parsed)
    if edition:
        claims.append(
            dict(edition, claim_id=_claim_id(document_number, len(claims)))
        )
    # A numbered source can be revoked even if it has no measurable provisions.
    document = parsed["document"]
    header = document.get("header_span")
    code = document.get("designation")
    if (
        not claims
        and header
        and code
        and code.casefold() in header["quote"].casefold()
    ):
        claims.append(
            dict(
                claim_id=_claim_id(document_number, 0),
                doc_id=document["doc_id"],
                span=header,
                kind="metadata",
                attribute="обозначение документа",
                value={"kind": "text", "raw": code, "text": code},
                extraction_method="rule:document_identity",
                extraction_confidence=1.0,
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
