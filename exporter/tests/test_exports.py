"""Выгрузка архива: состав, имена и ошибки (contract.md, раздел 9)."""

import io
import json
import zipfile

from tests.conftest import REPORTS, RUN_ID

FOLDER = "Сверка_demo1_normativ_demo2_reglament_2026-12-06"


def _archive(response) -> zipfile.ZipFile:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    return zipfile.ZipFile(io.BytesIO(response.content))


def test_health(client):
    response = client.get("/api/exports/health")
    assert response.json() == {"status": "ok"}


def test_single_report_is_still_a_folder_in_a_zip(client, backend):
    response = client.get(f"/api/exports/{RUN_ID}?report=html")
    archive = _archive(response)
    assert archive.namelist() == [f"{FOLDER}/", f"{FOLDER}/html/отчёт.html"]
    assert archive.read(f"{FOLDER}/html/отчёт.html") == REPORTS["html"]
    assert "sbornik_RUN-0001.zip" in response.headers["content-disposition"]
    assert f"GET /api/analyses/{RUN_ID}/export" in backend.calls
    assert f"POST /api/analyses/{RUN_ID}/draft" not in backend.calls


def test_report_defaults_to_html(client):
    archive = _archive(client.get(f"/api/exports/{RUN_ID}"))
    assert f"{FOLDER}/html/отчёт.html" in archive.namelist()


def test_each_chosen_format_gets_its_own_folder(client, backend):
    url = f"/api/exports/{RUN_ID}?report=json&report=html&report=json"
    archive = _archive(client.get(url))
    assert archive.namelist() == [
        f"{FOLDER}/",
        f"{FOLDER}/json/отчёт.json",
        f"{FOLDER}/html/отчёт.html",
    ]
    assert archive.read(f"{FOLDER}/html/отчёт.html") == REPORTS["html"]
    assert backend.calls.count(f"GET /api/analyses/{RUN_ID}/export") == 2


def test_archive_keeps_original_name_after_input_removed(client, backend):
    backend.removed_docs.add("DOC-000")
    archive = _archive(client.get(f"/api/exports/{RUN_ID}"))
    assert archive.namelist() == [f"{FOLDER}/", f"{FOLDER}/html/отчёт.html"]


def test_json_report_is_readable_and_unchanged(client):
    archive = _archive(client.get(f"/api/exports/{RUN_ID}?report=json"))
    text = archive.read(f"{FOLDER}/json/отчёт.json").decode("utf-8")
    assert json.loads(text) == json.loads(REPORTS["json"])
    assert "\n  " in text


def test_drafts_and_diffs_are_taken_from_backend_drafts(client, backend):
    backend.add_draft("demo2_reglament", "п. 3.1 — 0,4 мм", "-0,7\n+0,4\n")
    url = f"/api/exports/{RUN_ID}?report=docx&include=diffs&include=drafts"
    archive = _archive(client.get(url))
    assert archive.namelist() == [
        f"{FOLDER}/",
        f"{FOLDER}/docx/отчёт.docx",
        f"{FOLDER}/согласованные/demo2_reglament.согласовано.txt",
        f"{FOLDER}/diff/demo2_reglament.diff",
    ]
    draft = archive.read(
        f"{FOLDER}/согласованные/demo2_reglament.согласовано.txt"
    )
    assert draft.decode("utf-8") == "п. 3.1 — 0,4 мм"
    assert backend.calls.count(f"POST /api/analyses/{RUN_ID}/draft") == 1


def test_without_accepted_edits_only_the_report_is_packed(client):
    url = f"/api/exports/{RUN_ID}?include=drafts&include=diffs"
    archive = _archive(client.get(url))
    assert archive.namelist() == [f"{FOLDER}/", f"{FOLDER}/html/отчёт.html"]


def test_scanned_document_gets_diff_but_no_edited_copy(client, backend):
    # в фейковом бэкенде DOC-000 — demo1_normativ.txt, DOC-001 — demo2
    backend.ocr_pages = {"DOC-000": [2, 3]}
    backend.removed_docs.add("DOC-000")
    backend.add_draft("demo1_normativ", "скан", "-7\n+5\n", "DOC-000")
    backend.add_draft("demo2_reglament", "текст", "-0,7\n+0,4\n", "DOC-001")
    url = f"/api/exports/{RUN_ID}?include=drafts&include=diffs"
    archive = _archive(client.get(url))
    names = archive.namelist()
    copies = f"{FOLDER}/согласованные"
    assert f"{copies}/demo1_normativ.согласовано.txt" not in names
    assert f"{copies}/demo2_reglament.согласовано.txt" in names
    assert f"{FOLDER}/diff/demo1_normativ.diff" in names
    note = archive.read(f"{copies}/сканы_без_копии.txt").decode("utf-8")
    assert "demo1_normativ.txt — OCR: стр. 2, 3" in note
    assert "demo2_reglament" not in note
    assert "diff" in note


def test_scan_without_edits_adds_no_note(client, backend):
    backend.ocr_pages = {"DOC-000": [1]}
    url = f"/api/exports/{RUN_ID}?include=drafts"
    names = _archive(client.get(url)).namelist()
    assert names == [f"{FOLDER}/", f"{FOLDER}/html/отчёт.html"]


def test_draft_outside_data_dir_is_not_read(client, backend, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("не для архива", encoding="utf-8")
    backend.drafts.append(
        {"doc_id": "X", "path": str(secret), "diff_path": str(secret)}
    )
    response = client.get(f"/api/exports/{RUN_ID}?include=drafts")
    assert response.status_code == 502
    assert "не для архива" not in response.text


def test_unknown_run_is_404(client):
    assert client.get("/api/exports/RUN-9999").status_code == 404


def test_unfinished_analysis_is_409(client, backend):
    backend.status = "running"
    assert client.get(f"/api/exports/{RUN_ID}").status_code == 409


def test_backend_down_is_502(client, backend):
    backend.down = True
    assert client.get(f"/api/exports/{RUN_ID}").status_code == 502


def test_unknown_format_or_part_is_422(client):
    assert client.get(f"/api/exports/{RUN_ID}?report=pdf").status_code == 422
    url = f"/api/exports/{RUN_ID}?report=html&report=pdf"
    assert client.get(url).status_code == 422
    url = f"/api/exports/{RUN_ID}?include=sources"
    assert client.get(url).status_code == 422
