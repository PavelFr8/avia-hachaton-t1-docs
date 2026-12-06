"""Verify archive membership and hashes of the historical release locally."""

import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
from zipfile import ZipFile


def verify_package(archive, suite, records):
    with archive.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != suite["zip_sha256"]:
            raise ValueError(f"{archive.name}: wrong archive checksum")
    with ZipFile(archive) as source:
        expected = [record["name"] for record in records]
        if sorted(source.namelist()) != sorted(expected):
            raise ValueError(f"{archive.name}: archive membership changed")
        for record in records:
            name = record["name"]
            if Path(name).name != name or not name.lower().endswith(".pdf"):
                raise ValueError(f"Unexpected document name: {name}")
            data = source.read(name)
            if (
                len(data) != record["bytes"]
                or sha256(data).hexdigest() != record["sha256"]
            ):
                raise ValueError(
                    f"{archive.name}: checksum mismatch for {name}"
                )
    return len(records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="directory with the four release ZIPs"
    )
    parser.add_argument(
        "manifest", type=Path, help="packages.json from the data branch"
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--suite",
        choices=("quick-2", "golden-7", "medium-25", "full-107"),
        help="run a single release package (default: all four)",
    )
    args = parser.parse_args()
    catalog = json.loads(args.manifest.read_text())
    suites = catalog["suites"]
    if args.suite:
        suites = {args.suite: suites[args.suite]}
    args.output.mkdir(parents=True, exist_ok=True)
    stats = {}
    for name, suite in suites.items():
        records = catalog["documents"][: suite["count"]]
        count = verify_package(args.folder / f"{name}.zip", suite, records)
        stats[name] = {
            "verified_files": count,
            "zip_sha256": suite["zip_sha256"],
        }
    (args.output / "verified-sources.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
