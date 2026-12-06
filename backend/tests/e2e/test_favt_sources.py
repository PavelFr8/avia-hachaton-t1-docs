import csv
import hashlib
import runpy
from urllib.error import URLError
from urllib.parse import unquote, urlsplit

import pytest

from sbornik.settings import REPO_DIR
from tests.conftest import analyze, upload
from tests.parsing.test_formats import pdf_bytes

SOURCES = REPO_DIR / "corpus" / "real"
PDF = b"%PDF-1.5\nfixture bytes"
ROW = {
    "url": "https://favt.gov.ru/public/test.pdf",
    "archive_url": "https://web.archive.org/web/20210418025826id_/test.pdf",
    "sha256": hashlib.sha256(PDF).hexdigest(),
}


def test_favt_checkpoint_covers_all_three_families():
    with (SOURCES / "sources.csv").open(encoding="utf-8") as source:
        selected = [
            r for r in csv.DictReader(source) if r["checkpoint"] == "1"
        ]
    assert len(selected) == 7
    assert {r["aircraft_or_engine"] for r in selected} == {
        "RRJ-95",
        "ПС-90А",
        "Ансат",
    }
    assert all(r["archive_url"].endswith("id_/" + r["url"]) for r in selected)


@pytest.mark.parametrize("bad", [b"<html>Error</html>", b"%PDF-other"])
def test_wrong_origin_uses_verified_archive_and_reuses_cache(tmp_path, bad):
    fetch = runpy.run_path(str(SOURCES / "fetch.py"))["download_file"]
    attempts = []

    def retrieve(url):
        attempts.append(url)
        return PDF if url == ROW["archive_url"] else bad

    path, source = fetch(ROW, tmp_path, retrieve)
    assert source == ROW["archive_url"]
    assert path.read_bytes() == PDF
    assert path == tmp_path / "test.pdf"
    assert fetch(ROW, tmp_path, retrieve) == (path, "cache")
    assert attempts == [ROW["url"], ROW["archive_url"]]


def test_failure_does_not_replace_download_with_error_page(tmp_path):
    fetch = runpy.run_path(str(SOURCES / "fetch.py"))["download_file"]
    existing = tmp_path / "test.pdf"
    existing.write_bytes(b"corrupt previous copy")

    def unavailable(url):
        raise URLError("unavailable")

    with pytest.raises(OSError, match="unavailable"):
        fetch(ROW, tmp_path, unavailable)
    assert list(tmp_path.iterdir()) == [existing]
    assert existing.read_bytes() == b"corrupt previous copy"


def test_prepare_demo_tracks_five_sources_and_three_examples(tmp_path, client):
    module = runpy.run_path(str(SOURCES / "fetch.py"))
    prepare = module["prepare_demo"]
    with (SOURCES / "sources.csv").open(encoding="utf-8") as source:
        rows = [r for r in csv.DictReader(source) if r["checkpoint"] == "1"]
    engine = next(
        r for r in rows if r["number"] == module["DEMO_ENGINE_DIRECTIVE"]
    )
    originals = tmp_path / "originals"
    originals.mkdir()
    pdf = pdf_bytes(
        [
            ["Page not for upload"],
            ["5. This directive takes effect.", "hidden@example.invalid"],
        ]
    )
    pdf_name = unquote(urlsplit(engine["url"]).path).rsplit("/", 1)[-1]
    (originals / pdf_name).write_bytes(pdf)
    engine["sha256"] = hashlib.sha256(pdf).hexdigest()

    demo = tmp_path / "demo"
    prepare(rows, demo, originals)
    files = sorted(demo.glob("*.txt"))
    assert len(files) == len(list(demo.iterdir())) == 8
    real = {r["transcript"]: r for r in rows if r["transcript"]}
    assert len(real) == 4
    for name in real:
        assert (
            (demo / name)
            .read_bytes()
            .endswith((SOURCES / "transcripts" / name).read_bytes())
        )
    extracted = (demo / module["DEMO_ENGINE_NAME"]).read_text(encoding="utf-8")
    assert extracted.endswith("5. This directive takes effect.\n")
    assert "hidden@example.invalid" not in extracted
    assert "Page not for upload" not in extracted
    real[module["DEMO_ENGINE_NAME"]] = engine
    assert {row["aircraft_or_engine"] for row in real.values()} == {
        "RRJ-95",
        "ПС-90А",
        "Ансат",
    }

    documents = upload(client, files)
    assert sum(doc["created_for_testing"] for doc in documents) == 3
    for doc in documents:
        row = real.get(doc["file_name"])
        if row:
            page = 2 if row is engine else 1
            assert doc["source_url"] == f"{row['url']}#page={page}"
            assert doc["retrieved_at"] == row["retrieved_at"]
            designation = row["number"].removeprefix("ДЛГ № ")
            assert doc["designation"].replace(" ", "") == designation.replace(
                " ", ""
            )
    run = analyze(client, "off")
    response = client.get(f"/api/analyses/{run['run_id']}/findings")
    response.raise_for_status()
    conflict_types = {
        f["type"] for f in response.json() if f["verdict"] == "conflict"
    }
    assert {
        "numeric",
        "units",
        "dates",
        "terminology",
        "modality",
    } <= conflict_types
    (demo / ".DS_Store").touch()
    prepare(rows, demo, originals)
    (demo / "other.txt").write_text("leave this file alone")
    with pytest.raises(ValueError, match="other.txt"):
        prepare(rows, demo, originals)
    assert (demo / "other.txt").read_text() == "leave this file alone"
