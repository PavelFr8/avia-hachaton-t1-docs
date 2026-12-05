"""Reproduce the FAVT PDF packages from a local pool or their public sources."""

import argparse
import hashlib
import json
import os
import tempfile
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZIP_STORED, ZipFile, ZipInfo


HERE = Path(__file__).resolve().parent
CATALOG = HERE / "packages.json"


def verify_pdf(data, document):
    if (len(data) != document["bytes"] or
            hashlib.sha256(data).hexdigest() != document["sha256"]):
        raise ValueError(f"{document['name']} — размер или SHA-256 не совпадает")


def pdf_data(document, local_root, cache):
    if local_root is not None:
        data = (local_root / document["local_path"]).read_bytes()
        verify_pdf(data, document)
        return data

    cache_file = cache / (document["sha256"] + ".pdf")
    if cache_file.exists():
        data = cache_file.read_bytes()
        try:
            verify_pdf(data, document)
            return data
        except ValueError:
            pass

    errors = []
    for address in (document["archive_url"], document["source_url"]):
        try:
            with urlopen(address, timeout=30) as reply:
                data = reply.read(document["bytes"] + 1)
            verify_pdf(data, document)
        except (HTTPException, OSError, ValueError) as error:
            errors.append(f"{address} — {error}")
            continue
        cache.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temp:
            temp.write(data)
        os.replace(temp.name, cache_file)
        return data
    raise RuntimeError(f"{document['name']}\n" + "\n".join(errors))


def check_archive(archive_path, documents, release):
    with ZipFile(archive_path) as archive:
        if archive.namelist() != [doc["name"] for doc in documents]:
            raise ValueError(f"{archive_path} — состав архива отличается")
        for document in documents:
            verify_pdf(archive.read(document["name"]), document)
    digest = hashlib.sha256()
    with archive_path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if release.get("zip_sha256") and digest.hexdigest() != release["zip_sha256"]:
        raise ValueError(f"{archive_path} — SHA-256 архива отличается")


def build_archive(name, documents, release, output, local_root, cache):
    target = output / (name + ".zip")
    with tempfile.TemporaryDirectory(dir=output) as tempdir:
        temp = Path(tempdir) / target.name
        with ZipFile(temp, "w", compression=ZIP_STORED) as archive:
            for document in documents:
                info = ZipInfo(document["name"], (2000, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, pdf_data(document, local_root, cache))
        check_archive(temp, documents, release)
        os.replace(temp, target)
    print(f"{target} — {len(documents)} PDF, {target.stat().st_size} байт")


def main():
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    suites = catalog["suites"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["all", *suites], default="all")
    parser.add_argument("--output", required=True, type=Path,
                        help="Directory for generated ZIP files")
    parser.add_argument("--local-root", type=Path,
                        help="Offline source directory containing Все скачанные PDF/")
    parser.add_argument("--cache", type=Path,
                        help="Download cache (default: OUTPUT/.favt-cache)")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    names = suites.keys() if args.suite == "all" else [args.suite]
    for name in names:
        suite = suites[name]
        documents = catalog["documents"][:suite["count"]]
        build_archive(name, documents, suite, args.output, args.local_root,
                      args.cache or args.output / ".favt-cache")


if __name__ == "__main__":
    main()
