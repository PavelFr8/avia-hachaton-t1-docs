from hashlib import sha256
from pathlib import Path

import pytest

from sbornik.adapters.parsers import parse_document
from sbornik.domain.extraction import extract_claims, load_lexicons
from tests.conftest import analyze


@pytest.mark.parametrize("ending", ["\r\n", "\r"])
def test_markdown_preserves_windows_offsets_and_header_quote(tmp_path, ending):
    source = ending.join(
        [
            "\ufeff# СТО-26 — стандарт организации",
            "Редакция: 2026-03-01. Уровень документа: 2.",
            "",
            "## 2.4. Зазор",
            "",
            "Контроль обязателен.",
            "Зазор кронштейна — **7 мм**.",
        ]
    )
    path = tmp_path / "windows.md"
    path.write_bytes(source.encode())
    parsed = parse_document(path, "DOC-001")
    assert parsed.source_text == source
    header = parsed.document.header_span
    assert header.quote == source[header.start : header.end]
    assert parsed.document.designation == "СТО-26"
    assert ending in header.quote
    (clause,) = parsed.clauses
    assert clause.clause_id == "2.4"
    assert source[clause.start : clause.end].startswith("Зазор" + ending)
    assert clause.line == 4
    assert parsed.blocks[-1].line == 6
    lexicons = load_lexicons(Path(__file__).resolve().parents[2] / "lexicons")
    (quantity,) = [
        c
        for c in extract_claims(parsed, lexicons, None)
        if c.kind == "quantity"
    ]
    assert quantity.span.line == 7
    assert (
        quantity.span.quote == source[quantity.span.start : quantity.span.end]
    )


def test_markdown_preserves_evidence_and_supports_grouped_edits(client):
    template = (
        "# СТО-{level} — стандарт организации\n\n"
        "Редакция: 2026-03-01. Уровень документа: {level}.\n\n"
        "## 2. Требования\n\n"
        "### 2.4. Зазор кронштейна\n\n"
        "Зазор кронштейна КК-7 — **{value} мм**.\n"
    )
    sources = {
        "standard.MD": template.format(level=1, value=7),
        "local.md": template.format(level=3, value=9),
    }
    files = [
        ("files", (name, body.encode(), "text/markdown"))
        for name, body in sources.items()
    ]
    response = client.post("/api/documents", files=files)
    assert response.status_code == 201, response.text
    senior, junior = response.json()
    for doc in (senior, junior):
        body = sources[doc["file_name"]]
        assert doc["sha256"] == sha256(body.encode()).hexdigest()
        assert doc["format"] == "md"
        assert doc["designation"] == f"СТО-{doc['priority_level']}"
        assert doc["version_date"] == "2026-03-01"
        parsed = client.get(f"/api/documents/{doc['doc_id']}/text").json()
        assert parsed["source_text"] == body
        top, sub = parsed["clauses"]
        assert sub["parent_id"] == top["clause_id"] == "2"
        assert sub["label"] == "п. 2.4"

    url = f"/api/analyses/{analyze(client)['run_id']}"
    (finding,) = client.get(f"{url}/findings").json()
    assert finding["resolution"]["winner_doc_id"] == senior["doc_id"]
    for side in ("claim_a", "claim_b"):
        claim = finding[side]
        span = claim["span"]
        doc = senior if claim["doc_id"] == senior["doc_id"] else junior
        original = sources[doc["file_name"]]
        assert span["quote"] == original[span["start"] : span["end"]]
        assert "**" in span["quote"]
        assert span["clause"] == "2.4"
    (group,) = client.get(f"{url}/groups").json()
    assert group["actionable"]
    assert client.post(f"{url}/groups/{group['group_id']}/accept").is_success
    (draft,) = client.post(f"{url}/draft").json()["files"]
    original = sources[junior["file_name"]]
    assert Path(draft["path"]).read_text() == original.replace("9 мм", "7 мм")
    parsed = client.get(f"/api/documents/{junior['doc_id']}/text").json()
    assert parsed["source_text"] == original


def test_mixed_markdown_and_plain_text_share_a_requirement_group(
    client,
):
    subject = "Периодичность проверки манжет"
    files = [
        ("старший.txt", f"Уровень документа: 1\n2.1 {subject} — 12 месяцев."),
        (
            "местный.md",
            f"Уровень документа: 3\n2.1 {subject} — **15 месяцев**.",
        ),
    ]
    response = client.post(
        "/api/documents",
        files=[("files", (name, body.encode())) for name, body in files],
    )
    assert response.status_code == 201
    url = f"/api/analyses/{analyze(client)['run_id']}"
    (finding,) = client.get(f"{url}/findings").json()
    assert finding["verdict"] == "conflict"
    (group,) = client.get(f"{url}/groups").json()
    assert group["actionable"]
    target = next(m for m in group["members"] if m["status"] == "change")
    assert target["replace_from"] == "15 месяцев"
    assert "**15 месяцев**" in target["span"]["quote"]
