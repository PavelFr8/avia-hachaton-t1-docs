"""Find comparable sibling provisions in the same edition of a document."""

from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import combinations
import re

from sbornik.domain.enums import ClaimKind
from sbornik.domain.extraction import measurements
from sbornik.domain.extraction.observations import OBSERVED


def _sibling_locations(parsed, claims):
    # Numbering can restart in an annex. Use the actual parent's source offset.
    clauses = sorted(parsed.clauses, key=lambda clause: clause.start)
    starts = [clause.start for clause in clauses]
    counts = Counter(clause.clause_id for clause in clauses)
    flat = all(
        c.clause_id.isdigit() and c.parent_id is None and c.title is None
        for c in clauses
    )
    previous = {}
    parents = []
    for clause in clauses:
        parent = previous.get(clause.parent_id)
        if parent is None and counts[clause.clause_id] == 1:
            # E.g. 4.1 and 4.2 where the section heading itself was omitted.
            prefix, dot, _ = clause.clause_id.rpartition(".")
            if dot and re.fullmatch(r"\d+(?:\.\d+)*", prefix):
                parent = prefix
            elif flat:
                parent = "document"
        parents.append(parent)
        previous[clause.clause_id] = clause.start

    for claim in claims:
        span = claim.span
        index = bisect_right(starts, span.start) - 1
        if index < 0:
            continue
        clause = clauses[index]
        if (
            parents[index] is not None
            and clause.clause_id == span.clause
            # Extra text may introduce an unnumbered change of subject.
            and not parsed.source_text[clause.start : span.start].strip()
            and span.end <= clause.end
            and not parsed.source_text[span.end : clause.end].strip()
            and re.fullmatch(r"\d+(?:\.(?:\d+|[а-я]))*", clause.clause_id)
        ):
            yield claim, parents[index]


def _statement_key(claim, key, quote):
    if (
        not key
        or claim.extraction_method in (OBSERVED, "llm-assist")
        or claim.extraction_method in measurements.METHODS
        or claim.scope.unresolved
        or claim.scope.exception
        or claim.scope.delegation
    ):
        return None
    if key[0] == "definition":
        return key
    if claim.kind == ClaimKind.REQUIREMENT:
        if not claim.modality or not claim.modality.explicit:
            return None
        if key[0] == "procedure":
            return key
        slot = claim.modality.raw
    elif claim.kind == ClaimKind.QUANTITY and claim.value:
        slot = claim.value.raw
    else:
        return None
    if not slot or quote.count(slot) != 1:
        return None
    # Keep directions, inline conditions and object qualifiers even when the
    # field extractor reduced two different objects to the same general name.
    before, _, after = quote.partition(slot)
    if not any(c.isalpha() for c in before + after):
        return None
    return key, claim.kind, before.strip().casefold(), after.strip().casefold()


def sibling_pairs(sources, claims, keys, comparison_quote):
    by_doc = defaultdict(list)
    for claim in claims:
        by_doc[claim.doc_id].append(claim)
    for source in sources:
        groups = defaultdict(dict)
        for claim, parent in _sibling_locations(
            source, by_doc[source.document.doc_id]
        ):
            subject = _statement_key(
                claim,
                keys[claim.claim_id],
                comparison_quote(claim, source.document),
            )
            if subject is not None:
                # Two extraction paths can point to the same printed claim.
                scope = claim.scope.model_dump_json(exclude={"evidence"})
                groups[parent, subject, scope].setdefault(
                    (claim.span.start, claim.span.end), claim
                )
        for group in groups.values():
            for a, b in combinations(group.values(), 2):
                if a.span.clause != b.span.clause and (
                    a.span.end <= b.span.start or b.span.end <= a.span.start
                ):
                    yield a, b
