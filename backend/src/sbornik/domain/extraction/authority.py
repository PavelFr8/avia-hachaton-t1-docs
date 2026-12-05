"""Recognize statements that explicitly assign a source for a requirement."""

import re

from razdel import sentenize

_CODE = r"[А-ЯЁA-Z]{1,8}[-‑–]\d+[А-ЯЁA-Z0-9]*(?:[-‑–][А-ЯЁA-Z0-9]+)*"
_BOUND = re.compile(rf"\b[Вв]\s+пределах\s+(?P<code>{_CODE})(?!\w)")
_SOURCE = re.compile(
    r"^(?P<parameters>[а-яё ,–-]{2,100}?)\s+"
    r"(?:берут|принимают|определяют|берутся)\s+(?:из|по)\s+"
    r"(?P<sources>[а-яё ,–-]+)[.]?$",
    re.I,
)
_ORDER = re.compile(
    r"\bпри\s+(?:несовпадении|расхождении|противоречии)\b[^.;]*?"
    r"\bруководству\w*\s+настоящим\s+приказом\b",
    re.I,
)
_SOURCE_KINDS = {
    "паспорт": "паспорт",
    "карт": "карта",
    "стандарт": "стандарт",
    "инструкц": "инструкция",
}
_PARAMETERS = {"номинал": "номинал", "цен": "цена деления", "допуск": "допуск"}


def authority_statements(text, start):
    if not re.search(
        r"пределах|берут|принимают|определяют|приказом", text, re.I
    ):
        return
    for sentence in sentenize(text):
        raw = sentence.text
        bound = _BOUND.search(raw)
        designated = _SOURCE.fullmatch(raw)
        method = None
        left = sentence.start
        if bound and not re.search(
            r"\b(?:не\s+(?:только\s+)?в пределах|если|возможно)\b", raw, re.I
        ):
            method = "source_document"
            sources = [(bound["code"], bound["code"])]
            parameters = []
        elif designated and not re.search(
            r"\b(?:не|кроме|кроме как|если)\b", raw, re.I
        ):
            method = "source_parameter"
            sources = [
                (kind, token[0])
                for prefix, kind in _SOURCE_KINDS.items()
                if (
                    token := re.search(
                        rf"\b{prefix}[а-яё]*", designated["sources"], re.I
                    )
                )
            ]
            parameters = [
                key
                for prefix, key in _PARAMETERS.items()
                if re.search(rf"\b{prefix}", designated["parameters"], re.I)
            ]
            if not parameters:
                continue
        elif _ORDER.search(raw):
            method = "order_precedence"
            codes = list(re.finditer(_CODE, text[: sentence.start]))
            sources = [(m[0], m[0]) for m in codes]
            if codes:
                left = next(
                    s.start
                    for s in sentenize(text)
                    if s.start <= codes[0].start() < s.stop
                )
                raw = text[left : sentence.stop]
            parameters = []
        if method and sources:
            yield start + left, start + sentence.stop, [
                {
                    "kind": "metadata",
                    "attribute": "основание выбора источника",
                    "value": {
                        "kind": "text",
                        "raw": raw,
                        "text": ", ".join(parameters),
                    },
                    "references": [
                        {"designation": code, "raw": original}
                        for code, original in dict.fromkeys(sources)
                    ],
                    "extraction_method": "rule:" + method,
                }
            ]
