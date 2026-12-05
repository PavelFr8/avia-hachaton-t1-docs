"""ZIP-архив: эксперт сам выбирает, какие файлы в него положить."""

import io
import json
import zipfile

from tests.api.test_draft import _decide, _source_text, _with_proposal


def _zip_url(run_id: str, *parts: str) -> str:
    query = "&".join(f"include={part}" for part in parts)
    return f"/api/analyses/{run_id}/export/zip?{query}"


def _archive(response) -> zipfile.ZipFile:
    assert response.status_code == 200, response.text
    return zipfile.ZipFile(io.BytesIO(response.content))


def test_zip_contains_only_selected_reports(set_a_run):
    client, run, _, _ = set_a_run
    run_id = run["run_id"]
    response = client.get(_zip_url(run_id, "json", "html"))
    archive = _archive(response)
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"] == (
        f'attachment; filename="sbornik_{run_id}.zip"'
    )
    assert sorted(archive.namelist()) == [
        f"sbornik_{run_id}.html",
        f"sbornik_{run_id}.json",
    ]
    report = json.loads(archive.read(f"sbornik_{run_id}.json"))
    expected = client.get(f"/api/analyses/{run_id}/export?format=json")
    assert report == expected.json()


def test_zip_with_docx_holds_word_report(set_a_run):
    client, run, _, _ = set_a_run
    run_id = run["run_id"]
    archive = _archive(client.get(_zip_url(run_id, "docx")))
    assert archive.namelist() == [f"sbornik_{run_id}.docx"]
    assert archive.read(f"sbornik_{run_id}.docx").startswith(b"PK")


def test_zip_drafts_and_diffs_come_from_accepted_decisions(set_a_run):
    client, run, findings, documents = set_a_run
    run_id = run["run_id"]
    finding = _with_proposal(findings)
    _decide(client, run_id, finding["finding_id"], {"action": "accept"})
    target = finding["proposal"]["target_doc_id"]
    before = _source_text(client, target)
    stem = next(
        document["file_name"].rsplit(".", 1)[0]
        for document in documents
        if document["doc_id"] == target
    )

    archive = _archive(client.get(_zip_url(run_id, "drafts", "diffs")))

    draft_name = f"согласованные/{stem}.согласовано.txt"
    diff_name = f"diff/{stem}.diff"
    assert sorted(archive.namelist()) == sorted([draft_name, diff_name])
    draft = archive.read(draft_name).decode("utf-8")
    assert finding["proposal"]["replace_to"] in draft
    assert "+" in archive.read(diff_name).decode("utf-8")
    assert _source_text(client, target) == before


def test_zip_without_decisions_has_no_drafts(set_a_run):
    client, run, _, _ = set_a_run
    run_id = run["run_id"]
    archive = _archive(client.get(_zip_url(run_id, "json", "drafts")))
    assert archive.namelist() == [f"sbornik_{run_id}.json"]


def test_zip_needs_at_least_one_known_part(set_a_run):
    client, run, _, _ = set_a_run
    run_id = run["run_id"]
    assert client.get(_zip_url(run_id)).status_code == 422
    assert client.get(_zip_url(run_id, "pdf")).status_code == 422


def test_zip_for_unknown_run_is_404(client):
    response = client.get(_zip_url("RUN-9999", "json"))
    assert response.status_code == 404
