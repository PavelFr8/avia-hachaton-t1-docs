"""Verify a printed issue against its cover and recurring physical footers."""

from dataclasses import dataclass
from datetime import date, datetime
import re

_COVER_CODE = re.compile(r"(?:РД|СТП)\s+\d+(?:[-–./]\d+)+", re.I)
_FOOTER = re.compile(
    r"издание\s*№?\s*(\d+)\s+дата\s+издания\s*:?\s*"
    r"(\d{2}\.\d{2}\.\d{4})\s+страница\s+\d+",
    re.I,
)


@dataclass(frozen=True)
class PrintedEdition:
    designation: str
    edition: str
    version_date: date
    page_index: int
    start: int
    end: int

    def metadata(self):
        return {
            "designation": self.designation,
            "edition": self.edition,
            "version_date": self.version_date,
        }


def confirmed_edition(pages):
    if len(pages) < 3:
        return None
    codes = {
        row.strip()
        for row in pages[0].splitlines()
        if _COVER_CODE.fullmatch(row.strip())
    }
    if len(codes) != 1:
        return None
    first = None
    distinct_pages = set()
    for i, page in enumerate(pages[1:], 1):
        content = page.rstrip()
        rows = content.splitlines(keepends=True)[-3:]
        at = len(content) - sum(map(len, rows))
        for row in rows:
            match = _FOOTER.fullmatch(row.strip())
            if match:
                if first is None:
                    left = at + len(row) - len(row.lstrip())
                    first = match.groups(), i, left, left + len(match[0])
                elif first[0] != match.groups():
                    return None
                distinct_pages.add(i)
            at += len(row)
    if len(distinct_pages) < 2:
        return None
    (edition, issued), page_index, left, right = first
    try:
        version_date = datetime.strptime(issued, "%d.%m.%Y").date()
    except ValueError:
        return None
    return PrintedEdition(
        codes.pop(), edition, version_date, page_index, left, right
    )


def printed_edition_claim(parsed):
    document = parsed["document"]
    if document["format"] != "pdf" or not all(
        document.get(k) for k in ("edition", "designation", "version_date")
    ):
        return None
    source = parsed["source_text"]
    # Physical page numbers survive blank pages. Restore each first whole
    # source line because a numbered paragraph block can start after its label.
    starts = {}
    for block in parsed["blocks"]:
        page = block.get("page")
        if page is not None and page not in starts:
            starts[page] = source.rfind("\n", 0, block["start"]) + 1
    pages = list(starts)
    if not pages or pages[0] != 1:
        return None
    offsets = list(starts.values()) + [len(source)]
    evidence = confirmed_edition(
        [source[a:b] for a, b in zip(offsets, offsets[1:])]
    )
    if not evidence or any(
        document.get(k) != v for k, v in evidence.metadata().items()
    ):
        return None
    left = offsets[evidence.page_index] + evidence.start
    right = offsets[evidence.page_index] + evidence.end
    quote = source[left:right]
    return {
        "doc_id": document["doc_id"],
        "kind": "metadata",
        "entity": evidence.designation,
        "attribute": "печатное издание",
        "value": {
            "kind": "date",
            "date_value": evidence.version_date,
            "text": evidence.edition,
            "raw": quote,
        },
        "span": {
            "doc_id": document["doc_id"],
            "clause": "header",
            "clause_label": "колонтитул издания",
            "page": pages[evidence.page_index],
            "line": 1 + source.count("\n", 0, left),
            "start": left,
            "end": right,
            "quote": quote,
        },
        "extraction_method": "rule:printed_edition",
        "extraction_confidence": 0.85,
    }
