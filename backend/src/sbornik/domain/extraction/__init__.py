"""Deterministic claim extraction from parsed document blocks."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, TYPE_CHECKING

import yaml

from sbornik.domain.extraction.context import (
    ContextLexicon,
    load_context_lexicon,
    recognize_context,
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

if TYPE_CHECKING:
    from sbornik.adapters.llm.gateway import LLMGateway
    from sbornik.domain.models import Claim, ParsedDocument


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

    return Lexicons(
        context=load_context_lexicon(path / "context.yaml"),
        numeric=compile_numeric_rules(read("units.yaml")),
        modality=compile_modality_rules(read("modality.yaml")),
        patterns={
            name: re.compile(pattern)
            for name, pattern in read("claims.yaml").items()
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


def _header_fields(text: str, lexicons: Lexicons) -> list[dict[str, Any]]:
    replacement = lexicons.patterns["header_supersedes"].match(text)
    if replacement is None:
        return []
    value = replacement["value"].strip()
    return [
        {
            "kind": "metadata",
            "value": {"kind": "text", "text": value, "raw": text},
            "references": _references(
                value, lexicons.patterns["reference_edition"]
            ),
            "extraction_method": "rule:header_supersedes",
        }
    ]


def _requirement_fields(
    text: str, parents: tuple[str, ...], lexicons: Lexicons
) -> list[dict[str, Any]]:
    patterns = lexicons.patterns
    if any(patterns["definition_section"].search(item) for item in parents):
        definition = patterns["definition_dash"].fullmatch(text.strip())
        if definition:
            return [
                {
                    "kind": "definition",
                    "term": definition["term"].casefold(),
                    "value": {
                        "kind": "text",
                        "text": definition["value"],
                        "raw": definition[0],
                    },
                    "extraction_method": "rule:definition_dash",
                }
            ]

    context = recognize_context(text, parents, lexicon=lexicons.context)
    base = {
        "entity": context.entity,
        "entity_key": context.entity_key,
        "attribute": context.attribute,
        "attribute_key": context.attribute_key,
        "action": context.action,
        "scope": context.scope,
        "references": _references(text, patterns["reference_edition"]),
    }
    quantities = find_quantities(
        text, rules=lexicons.numeric, excluded=context.excluded_spans
    )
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


def extract_claim_payloads(
    parsed: dict[str, Any], lexicons: Lexicons
) -> list[dict[str, Any]]:
    """Return claim fields with exact source slices, before validation."""
    source = parsed["source_text"]
    doc_id = parsed["document"]["doc_id"]
    document_number = int(doc_id.removeprefix("DOC-"))
    clauses = parsed["clauses"]
    by_id = {clause["clause_id"]: clause for clause in clauses}
    starts = [clause["start"] for clause in clauses]
    document_context = [
        source[block["start"] : block["end"]]
        for block in parsed["blocks"]
        if block["kind"] == "header_field"
        and lexicons.patterns["document_applicability"].match(
            source[block["start"] : block["end"]]
        )
    ]
    claims: list[dict[str, Any]] = []

    for block in parsed["blocks"]:
        start, end = block["start"], block["end"]
        text = source[start:end]
        is_header = block["kind"] == "header_field"
        index = bisect_right(starts, start) - 1
        clause = clauses[index] if index >= 0 else None
        if clause is not None and start >= clause["end"]:
            clause = None
        parents = []
        parent_id = clause["parent_id"] if clause else None
        while parent_id in by_id:
            parent = by_id[parent_id]
            parents.append(
                parent["title"] or source[parent["start"] : parent["end"]]
            )
            parent_id = parent["parent_id"]

        fields_list = (
            _header_fields(text, lexicons)
            if is_header
            else _requirement_fields(
                text, tuple(parents + document_context), lexicons
            )
        )
        for fields in fields_list:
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
                            else (clause["clause_id"] if clause else None)
                        ),
                        "clause_label": (
                            "шапка документа"
                            if is_header
                            else (clause["label"] if clause else "")
                        ),
                        "page": block.get("page"),
                        "line": block["line"],
                        "start": start,
                        "end": end,
                        "quote": text,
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
