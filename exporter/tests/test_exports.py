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
    assert archive.namelist() == [f"{FOLDER}/", f"{FOLDER}/отчёт.html"]
    assert archive.read(f"{FOLDER}/отчёт.html") == REPORTS["html"]
    assert "sbornik_RUN-0001.zip" in response.headers["content-disposition"]
    assert f"GET /api/analyses/{RUN_ID}/export" in backend.calls
    assert f"POST /api/analyses/{RUN_ID}/draft" not in backend.calls


def test_report_defaults_to_html(client):
    archive = _archive(client.get(f"/api/exports/{RUN_ID}"))
    assert f"{FOLDER}/отчёт.html" in archive.namelist()


def test_archive_keeps_original_name_after_input_removed(client, backend):
    backend.removed_docs.add("DOC-000")
    archive = _archive(client.get(f"/api/exports/{RUN_ID}"))
    assert archive.namelist() == [f"{FOLDER}/", f"{FOLDER}/отчёт.html"]


def test_json_report_is_readable_and_unchanged(client):
    archive = _archive(client.get(f"/api/exports/{RUN_ID}?report=json"))
    text = archive.read(f"{FOLDER}/отчёт.json").decode("utf-8")
    assert json.loads(text) == json.loads(REPORTS["json"])
    assert "\n  " in text


def test_drafts_and_diffs_are_taken_from_backend_drafts(client, backend):
    backend.add_draft("demo2_reglament", "п. 3.1 — 0,4 мм", "-0,7\n+0,4\n")
    url = f"/api/exports/{RUN_ID}?report=docx&include=diffs&include=drafts"
    archive = _archive(client.get(url))
    assert archive.namelist() == [
        f"{FOLDER}/",
        f"{FOLDER}/отчёт.docx",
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
    assert archive.namelist() == [f"{FOLDER}/", f"{FOLDER}/отчёт.html"]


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
    url = f"/api/exports/{RUN_ID}?include=sources"
    assert client.get(url).status_code == 422
