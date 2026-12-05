from datetime import date

import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.analysis import AnalysisSettings, analyze
from sbornik.domain.extraction import extract_claims


def findings(
    tmp_path,
    container,
    *,
    target="МТ-904",
    pinned=True,
    day=date(2027, 3, 10),
    source_head=None,
    transition=True,
    prefix="Для учета применяют инструкцию",
):
    entries = [
        f"1.4. {prefix} {target}" + (" в редакции 3." if pinned else "."),
        "Бюро.\nИнструкция МТ-904. Учёт проб\n"
        "Редакция 3. Дата введения 01.03.2025.\n"
        "2.3. Редакция 3 инструкции МТ-904 вступает в силу "
        "с 1 марта 2025 года.",
        "Бюро.\n"
        + (source_head or "Инструкция МТ-904. Учёт проб")
        + "\nРедакция 4. Дата введения 02.03.2027.\n"
        "3.2. Редакция 4 инструкции МТ-904 вступает в силу с 2 марта 2027 года"
        + (" взамен редакции 3." if transition else "."),
    ]
    docs, claims = [], []
    for i, t in enumerate(entries, 1):
        p = tmp_path / f"note-{i}.txt"
        p.write_text(t)
        d = parse_document(p, f"DOC-{i:03d}")
        docs.append(d.document)
        claims.extend(extract_claims(d, container.analysis.lexicons, None))
    result = analyze(
        docs, claims, AnalysisSettings(run_id="r", analysis_date=day), None
    )
    return entries, [f for f in result if f.subtype == "outdated_reference"]


def test_replacement_across_three_original_provisions(tmp_path, container):
    texts, [f] = findings(tmp_path, container)
    assert f.verdict == "version"
    assert (f.claim_a.span.clause, f.claim_b.span.clause) == ("1.4", "3.2")
    assert (f.stale_edition_of, f.resolution.winner_doc_id) == (
        "DOC-002",
        "DOC-003",
    )
    assert any(
        (s.doc_id, s.clause) == ("DOC-002", "2.3") for s in f.supporting_spans
    )
    assert "02.03.2027" in f.decisive_condition
    assert f.proposal.replace_from == "МТ-904 в редакции 3"
    assert f.proposal.replace_to == "МТ-904 в редакции 4"
    for s in (f.claim_a.span, f.claim_b.span, *f.supporting_spans):
        assert texts[int(s.doc_id[-3:]) - 1][s.start : s.end] == s.quote


@pytest.mark.parametrize(
    "changes",
    [
        {"target": "МТ-9040"},
        {"pinned": False},
        {"day": date(2027, 3, 1)},
        {"transition": False},
        {"prefix": "Ранее применяли по инструкции"},
        {"source_head": "См. инструкцию МТ-904. Перечень ссылок"},
        {"source_head": "Инструкция НК-77. Ссылка на МТ-904"},
    ],
)
def test_dated_replacement_requires_explicit_same_document(
    tmp_path, container, changes
):
    _, result = findings(tmp_path, container, **changes)
    assert not result


def test_counted_rule_and_edition_reference_share_source(tmp_path, container):
    _, result = findings(
        tmp_path, container, prefix="Разрешается 2 км или 4 км по инструкции"
    )
    assert len(result) == 1
