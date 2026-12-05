"""Экспорт отчёта в HTML и DOCX (docs/contract.md, раздел 5)."""

import io

from docx import Document as WordDocument

from sbornik.adapters.exporters.html_export import export_html
from sbornik.adapters.exporters.report import build_report
from sbornik.domain.models import FindingFilters
from tests.conftest import analyze, FixedClock, SET_A_FILES, upload

DISCLAIMER = "Материал для проверки экспертом"
DOCX_MIME = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
)


def _decide_first(client, run, findings):
    finding = findings[0]
    url = (
        f"/api/analyses/{run['run_id']}/findings/"
        f"{finding['finding_id']}/decisions"
    )
    response = client.post(url, json={"action": "accept", "user": "expert"})
    assert response.status_code == 201
    return finding


def test_export_html_is_a_readable_report(set_a_run):
    client, run, findings, documents = set_a_run
    decided = _decide_first(client, run, findings)
    response = client.get(f"/api/analyses/{run['run_id']}/export?format=html")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    disposition = response.headers["content-disposition"]
    assert "attachment" in disposition
    assert f"sbornik_{run['run_id']}.html" in disposition
    html = response.text
    assert DISCLAIMER in html
    for finding in findings:
        assert finding["finding_id"] in html
    assert "Противоречие" in html
    assert "Требуется решение эксперта" in html
    for document in documents:
        assert document["file_name"] in html
    assert decided["claim_a"]["span"]["quote"] in html
    assert "Принято" in html


def test_export_html_escapes_document_text(set_a_run, container):
    _, run, _, _ = set_a_run
    repository = container.repository
    finding = repository.list_findings(run["run_id"], FindingFilters())[0]
    span = finding.claim_a.span.model_copy(update={"quote": "<b>К</b>"})
    claim = finding.claim_a.model_copy(update={"span": span})
    finding = finding.model_copy(update={"claim_a": claim})
    view = build_report(
        repository.get_run(run["run_id"]),
        repository.list_documents(),
        [finding],
        FixedClock().now(),
    )
    html = export_html(view)
    assert "<b>К</b>" not in html
    assert "&lt;b&gt;К&lt;/b&gt;" in html


def test_export_docx_opens_in_word(set_a_run):
    client, run, findings, _ = set_a_run
    _decide_first(client, run, findings)
    response = client.get(f"/api/analyses/{run['run_id']}/export?format=docx")
    assert response.status_code == 200
    assert response.headers["content-type"] == DOCX_MIME
    assert (
        f"sbornik_{run['run_id']}.docx"
        in response.headers["content-disposition"]
    )
    document = WordDocument(io.BytesIO(response.content))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    text += "\n".join(
        cell.text
        for table in document.tables
        for row in table.rows
        for cell in row.cells
    )
    assert DISCLAIMER in text
    for finding in findings:
        assert finding["finding_id"] in text
    assert "Принято" in text


def test_export_rejects_unknown_format(set_a_run):
    client, run, _, _ = set_a_run
    response = client.get(f"/api/analyses/{run['run_id']}/export?format=pdf")
    assert response.status_code == 422


def test_human_reports_keep_source_and_retrieval_date_after_removal(client):
    document = upload(client, SET_A_FILES)[0]
    source = "https://example.invalid/release/123"
    path = "/api/documents/" + document["doc_id"]
    client.patch(
        path, json={"source_url": source, "retrieved_at": "2026-11-18"}
    ).raise_for_status()
    run = analyze(client)
    client.delete(path).raise_for_status()
    url = f"/api/analyses/{run['run_id']}/export"
    html = client.get(url, params={"format": "html"}).text
    response = client.get(url, params={"format": "docx"})
    docx = WordDocument(io.BytesIO(response.content))
    for text in (html, "\n".join(docx.element.xpath(".//w:t/text()"))):
        assert document["file_name"] in text
        assert source in text
        assert "18.11.2026" in text


def test_expert_referral_keeps_its_proposed_next_action_in_reports(client):
    texts = [
        "1.1 Для ТП-35 допустима разность показаний по модулю "
        "не более 0,7 °C.",
        "1.1 Итоговое измерение\n"
        "2а | ТП-35 | 15,0 °C и 17,0 °C | Готовность подтверждена",
    ]
    client.post(
        "/api/documents",
        files=[
            ("files", (f"{i}.txt", s.encode())) for i, s in enumerate(texts)
        ],
    ).raise_for_status()
    url = "/api/analyses/" + analyze(client)["run_id"]
    (finding,) = client.get(url + "/findings").json()
    assert finding["resolution"]["requires_expert"]
    instruction = finding["proposal"]["text"]
    html = client.get(url + "/export", params={"format": "html"}).text
    response = client.get(url + "/export", params={"format": "docx"})
    docx = WordDocument(io.BytesIO(response.content))
    for text in (html, "\n".join(docx.element.xpath(".//w:t/text()"))):
        assert finding["resolution"]["reason"] in text
        assert instruction in text
