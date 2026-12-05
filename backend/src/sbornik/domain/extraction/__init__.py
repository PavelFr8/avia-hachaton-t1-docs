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
    patterns["body_supersedes"] = read("txt_reader.yaml")["patterns"][
        "body_supersedes"
    ]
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


def _requirement_fields(
    text: str, parents: tuple[str, ...], lexicons: Lexicons
) -> list[dict[str, Any]]:
    patterns = lexicons.patterns
    replacement = _replacement_fields(text, lexicons, header=False)
    if replacement:
        return replacement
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
    if not quantities and context.attribute_key in {"число", "количество"}:
        count = re.search(
            r"\bсоставля(?:ет|ть)\s+(?:ровно\s+)?(\d+)\s*[.]?$", text
        )
        if count:
            value = int(count[1])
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
                        "base_unit": "count",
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


def _pieces(text: str, offset: int) -> Iterator[tuple[int, int, str]]:
    for sentence in sentenize(text):
        # Semicolons commonly separate independently measured properties.
        for part in re.finditer(r"[^;]+", sentence.text):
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
        parents = list(ancestors[index]) if clause else []
        if clause and clause["title"] and start > clause["start"]:
            parents.insert(0, clause["title"])
        context = tuple(parents + document_context)
        if is_header:
            pieces = [
                (start, end, _replacement_fields(text, lexicons, header=True))
            ]
        else:
            pieces = [
                (left, right, _requirement_fields(fragment, context, lexicons))
                for left, right, fragment in _pieces(text, start)
            ]
        for left, right, fields_list in pieces:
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
                            "line": block["line"]
                            + source.count("\n", start, left),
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
