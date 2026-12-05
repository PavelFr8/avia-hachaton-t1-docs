"""Экспорт отчёта в HTML и DOCX (docs/contract.md, раздел 5)."""

import io

from docx import Document as WordDocument

from sbornik.adapters.exporters.html_export import export_html
from sbornik.adapters.exporters.report import build_report
from sbornik.domain.models import FindingFilters
from tests.conftest import FixedClock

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
