import base64
import csv
import hashlib
from pathlib import Path
import runpy

import pytest

from sbornik.settings import REPO_DIR

REAL = REPO_DIR / "corpus" / "real"
ARCHIVE = REAL / "archive-2026-12-05"
PDF = b"%PDF-1.6\nsmall archive fixture\n%%EOF\n"
ORIGIN = "https://favt.gov.ru/public/files/print%20%20A.pdf"
SNAPSHOT = (
    "https://web.archive.org/web/20200321112143/"
    "http://m.favt.gov.ru/public/files/print%20%20A.pdf"
)
RAW = SNAPSHOT.replace("112143/", "112143id_/")


@pytest.fixture()
def api(monkeypatch):
    monkeypatch.syspath_prepend(str(REAL))
    return runpy.run_path(str(REAL / "fetch_archive.py"))


@pytest.fixture()
def entry(api):
    return api["ArchivePDF"](
        pool=Path("Все скачанные PDF/RRJ-95/Проверка 2.pdf"),
        sample="02 Проверка.pdf",
        size=len(PDF),
        sha256=hashlib.sha256(PDF).hexdigest(),
        sha1=base64.b32encode(hashlib.sha1(PDF).digest()).decode(),
        origin=ORIGIN,
        snapshot=SNAPSHOT,
    )


def test_registered_archive_and_seven_samples(api):
    records = api["read_register"](ARCHIVE / "Реестр.csv")
    assert len(records) == len({p.sha256 for p in records}) == 107
    assert len({p.sample for p in records if p.sample}) == 7
    assert sum(p.size for p in records) == 96701048
    with (ARCHIVE / "Недоступные ссылки.csv").open(
        encoding="utf-8-sig", newline=""
    ) as f:
        assert len(list(csv.DictReader(f))) == 43


def test_bad_original_and_wrapper_fall_back_to_mobile_raw_capture(
    tmp_path, api, entry
):
    calls = []

    def get(url, size):
        assert size == len(PDF)
        calls.append(url)
        return PDF if url == RAW else b"blocked"

    target, origin = api["materialize"](entry, tmp_path, None, False, get)
    assert origin == RAW and target.read_bytes() == PDF
    assert calls == [ORIGIN, SNAPSHOT, RAW]
    assert api["materialize"](entry, tmp_path, None, True, get) == (
        target,
        "cache",
    )
    assert len(calls) == 3


def test_local_source_hydrates_offline_and_broken_source_stays_out(
    tmp_path, api, entry
):
    source, out = tmp_path / "input", tmp_path / "out"
    original = source / entry.pool
    original.parent.mkdir(parents=True)
    original.write_bytes(PDF)
    target, origin = api["materialize"](entry, out, source, True)
    assert target.read_bytes() == original.read_bytes()
    target.write_bytes(b"damaged cache")
    original.write_bytes(PDF.replace(b"small", b"false"))
    with pytest.raises(OSError):
        api["materialize"](entry, out, source, True)
    assert target.read_bytes() == b"damaged cache"
    original.write_bytes(PDF[:-6])
    with pytest.raises(OSError):
        api["materialize"](entry, out, source, True)


def test_seven_file_folder_ignores_unavailable_catalog_rows(
    tmp_path, api, entry
):
    folder = tmp_path / "Все скачанные PDF" / "RRJ-95"
    folder.mkdir(parents=True)
    (tmp_path / entry.pool).write_bytes(PDF)
    api["publish_sample"]([entry], tmp_path)
    sample = tmp_path / "Выборка — 7 PDF" / entry.sample
    assert sample.read_bytes() == PDF
    sample.write_bytes(PDF[:-2])
    api["publish_sample"]([entry], tmp_path)
    assert sample.read_bytes() == PDF


def test_truncated_sample_is_not_published(tmp_path, api, entry):
    original = tmp_path / entry.pool
    original.parent.mkdir(parents=True)
    original.write_bytes(PDF[:5])
    with pytest.raises((ValueError, OSError)):
        api["publish_sample"]([entry], tmp_path)
    assert not (tmp_path / "Выборка — 7 PDF" / entry.sample).exists()
