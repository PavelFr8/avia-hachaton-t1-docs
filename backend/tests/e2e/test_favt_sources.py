import csv
import hashlib
import runpy
from urllib.error import URLError

import pytest

from sbornik.settings import REPO_DIR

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


def test_prepare_demo_uses_one_representation_per_directive(tmp_path):
    prepare = runpy.run_path(str(SOURCES / "fetch.py"))["prepare_demo"]
    with (SOURCES / "sources.csv").open(encoding="utf-8") as source:
        rows = [r for r in csv.DictReader(source) if r["checkpoint"] == "1"]
    originals = tmp_path / "pdfs"
    originals.mkdir()
    records = []
    for i, row in enumerate(rows):
        path = originals / f"{i}.pdf"
        path.write_bytes(PDF)
        records.append((row, path))
    demo = tmp_path / "demo"
    prepare(records, demo)
    files = list(demo.iterdir())
    assert len(files) == 7
    assert len([p for p in files if p.suffix == ".pdf"]) == 2
    for row, original in records:
        source = (
            SOURCES / "transcripts" / row["transcript"]
            if row["transcript"]
            else original
        )
        assert (demo / source.name).read_bytes() == source.read_bytes()
    (demo / ".DS_Store").touch()
    prepare(records, demo)
    (demo / "other.txt").write_text("leave this file alone")
    with pytest.raises(ValueError, match="other.txt"):
        prepare(records, demo)
    assert (demo / "other.txt").read_text() == "leave this file alone"
